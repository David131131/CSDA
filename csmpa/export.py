"""Train, evaluate, predict, and write the website's JSON files (see docs/CODEX_HANDOFF.md, section 4).

    python -m csmpa.export [--db data/csmpa.db] [--out web/data]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sqlite3
import time
from pathlib import Path

import numpy as np
import pandas as pd

from csmpa import db
from csmpa.features.build import FEATURE_LABELS, build_features, fill_missing_lineups, load_tables
from csmpa.model.map_model import MapContext, fit_final_map_model, series_prob
from csmpa.model.train import MODEL_FEATURES, evaluate, explain, fit_final, metrics

log = logging.getLogger(__name__)


def iso(ts: float | int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=_json_default))


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else round(float(o), 4)
    raise TypeError(type(o))


def _fmt_factor(name: str, value: float) -> str:
    if name == "elo_diff":
        return f"{value:+.0f}"
    if name in ("map_winrate_diff", "roster_stability_diff"):
        return f"{value * 100:+.0f} pts"
    if name in ("player_rating_diff", "star_diff", "depth_diff", "weakest_diff"):
        return f"{value:+.2f}"
    if name == "veto_logit":
        return f"{100 / (1 + 2.718281828 ** -value):.0f}% series win on likely maps"
    if name == "map_adv":
        return f"{value:+.0f} Elo"
    if name in ("h2h_diff", "experience_diff", "standin_diff", "event_form_diff", "load_7d_diff"):
        return f"{value:+.0f}"
    if name == "rest_days_diff":
        return f"{value:+.1f} days"
    return f"{value:+.2f}"


def run(con: sqlite3.Connection, out_dir: Path) -> dict:
    now = int(time.time())
    generated = iso(now)
    tables = load_tables(con)
    feats, elo = build_features(tables)
    teams = tables["teams"].set_index("team_id")["name"].to_dict()
    events = tables["events"].set_index("event_id")
    team_name = lambda t: teams.get(t, f"Team {t}")  # noqa: E731
    nicks = tables["players"].set_index("player_id")["nick"].to_dict()
    lineup_of = tables["lineups"].groupby(["match_id", "team_id"])["player_id"].apply(list).to_dict()
    fill_missing_lineups(tables["matches"].sort_values(["ts", "match_id"]), lineup_of)

    def players_json(player_ids, ts):
        out = []
        for pid in player_ids:
            sk, n = elo.skill.skill(pid, ts)
            out.append({"id": int(pid), "nick": nicks.get(pid, str(pid)), "skill": round(sk, 3), "maps": n})
        return sorted(out, key=lambda p: -p["skill"])

    def event_info(eid):
        if eid in events.index:
            ev = events.loc[eid]
            return {"id": int(eid), "name": ev["name"], "is_major": bool(ev["event_type"] == "MAJOR" or "major" in str(ev["name"]).lower())}
        return {"id": int(eid) if eid == eid else None, "name": "", "is_major": False}

    ctx = MapContext(tables, feats, elo)
    evaluation = evaluate(feats, ctx=ctx)
    final = fit_final(feats)
    map_final = fit_final_map_model(ctx, feats)
    version = f"ensemble-{dt.date.today().isoformat()}"

    # ---------------------------------------------------------------- upcoming.json
    up = feats[(feats.status == "upcoming") & (feats.is_s_tier == 1) & (feats.ts >= now - 3 * 3600)].sort_values("ts")
    matches = tables["matches"].set_index("match_id")
    upcoming = []
    if len(up):
        match_probs = final.predict_proba(up[MODEL_FEATURES].to_numpy())
        for (_, row), p_match in zip(up.iterrows(), match_probs):
            # Published probability: average of the match model and the map model (see README).
            p_map, sim = series_prob(ctx, map_final, row.match_id)
            p = (p_match + p_map) / 2
            sim = sim or elo.veto.get(row.match_id)
            m = matches.loc[row.match_id]
            factors = []
            for name, c in explain(final, row[MODEL_FEATURES].to_numpy(dtype=float))[:3]:
                if abs(c) < 0.02:
                    continue
                factors.append({"label": FEATURE_LABELS[name], "value": _fmt_factor(name, row[name]),
                                "favors": "team1" if c > 0 else "team2", "weight": round(float(c), 3)})
            upcoming.append({
                "match_id": int(row.match_id),
                "start_time": iso(row.ts),
                "event": event_info(row.event_id),
                "stage": m.format_note or "",
                "best_of": None if pd.isna(row.best_of) else int(row.best_of),
                "lan": bool(row.lan),
                "team1": {"id": int(row.team1_id), "name": team_name(row.team1_id), "hltv_rank": _rank(m.team1_hltv_rank),
                          "vrs_rank": _rank(m.team1_vrs_rank), "elo": round(float(row.team1_elo)),
                          "players": players_json(lineup_of.get((row.match_id, row.team1_id), []), row.ts)},
                "team2": {"id": int(row.team2_id), "name": team_name(row.team2_id), "hltv_rank": _rank(m.team2_hltv_rank),
                          "vrs_rank": _rank(m.team2_vrs_rank), "elo": round(float(row.team2_elo)),
                          "players": players_json(lineup_of.get((row.match_id, row.team2_id), []), row.ts)},
                "p_team1": round(float(p), 4),
                "factors": factors,
                "maps": [{"map": d["map"], "p_played": round(d["p_played"], 3), "p_team1": round(d["p_team1"], 3)}
                         for d in (sim or {}).get("maps", [])],
                "hltv_url": f"https://www.hltv.org/matches/{int(row.match_id)}/x",
            })
            if row.ts > now:  # only log predictions made before the match starts
                db.upsert(con, "predictions", {"match_id": int(row.match_id), "made_at": now, "model_version": version, "p_team1": float(p)})
        con.commit()
    _write(out_dir / "upcoming.json", {"generated_at": generated, "model_version": version, "matches": upcoming})

    # ---------------------------------------------------------------- history.json
    done = feats[feats.y.notna()].set_index("match_id")
    history = []
    col = f"p_{evaluation.best_model}"
    bt = evaluation.test_predictions[["match_id", col]].rename(columns={col: "p"})
    bt["source"] = "backtest"
    live = pd.read_sql_query("SELECT p.match_id, p.p_team1 AS p FROM predictions p JOIN matches m USING (match_id) "
                             "WHERE m.status = 'finished' AND p.made_at < m.ts", con)
    live["source"] = "live"
    bt = bt[~bt.match_id.isin(live.match_id)]  # one row per match: the real pre-match prediction wins
    for r in pd.concat([bt, live]).itertuples(index=False):
        if r.match_id not in done.index:
            continue
        f, m = done.loc[r.match_id], matches.loc[r.match_id]
        winner = "team1" if f.y == 1 else "team2"
        history.append({
            "match_id": int(r.match_id), "start_time": iso(f.ts), "event": event_info(f.event_id),
            "best_of": None if pd.isna(f.best_of) else int(f.best_of),
            "team1": {"id": int(f.team1_id), "name": team_name(f.team1_id)},
            "team2": {"id": int(f.team2_id), "name": team_name(f.team2_id)},
            "p_team1": round(float(r.p), 4), "winner": winner,
            "score": f"{_int(m.team1_score)}-{_int(m.team2_score)}",
            "correct": bool((r.p > 0.5) == (f.y == 1)), "source": r.source,
        })
    history.sort(key=lambda h: h["start_time"], reverse=True)
    _write(out_dir / "history.json", {"generated_at": generated, "matches": history})

    # ---------------------------------------------------------------- metrics.json
    live_rows = [h for h in history if h["source"] == "live"]
    live_metrics = None
    if live_rows:
        y = np.array([h["winner"] == "team1" for h in live_rows], dtype=int)
        p = np.array([h["p_team1"] for h in live_rows])
        lm = metrics(y, p)
        live_metrics = {"n": lm["n"], "accuracy": lm["accuracy"], "log_loss": lm["log_loss"]}
    by_month: dict[str, list[bool]] = {}
    for h in history:
        if h["source"] == "backtest":
            by_month.setdefault(h["start_time"][:7], []).append(h["correct"])
    test_ts = feats[(feats.ts >= evaluation.cutoff_ts) & feats.y.notna()].ts
    _write(out_dir / "metrics.json", {
        "generated_at": generated,
        "model_version": version,
        "test_period": {"from": iso(evaluation.cutoff_ts)[:10], "to": iso(test_ts.max())[:10] if len(test_ts) else None},
        "models": evaluation.table,
        "calibration": evaluation.calibration,
        "live": live_metrics,
        "accuracy_by_month": [{"month": k, "n": len(v), "accuracy": float(np.mean(v))} for k, v in sorted(by_month.items())
                              if len(v) >= 10],  # a month with a handful of matches is noise
        "veto": veto_accuracy(tables, elo.veto, feats[(feats.ts >= evaluation.cutoff_ts) & (feats.is_s_tier == 1)]),
    })

    # ---------------------------------------------------------------- teams.json

    recent_cut = now - 90 * 86400
    team_rows = []
    latest_rank = {}
    latest_match = {}
    for m in tables["matches"].sort_values("ts").itertuples(index=False):
        latest_rank[m.team1_id] = m.team1_hltv_rank
        latest_rank[m.team2_id] = m.team2_hltv_rank
        latest_match[m.team1_id] = latest_match[m.team2_id] = m.match_id
    maps = tables["maps"].merge(tables["matches"][["match_id", "ts", "team1_id", "team2_id"]], on="match_id")
    maps = maps[maps.ts >= recent_cut]
    for team_id, rating in sorted(elo.ratings.items(), key=lambda t: -t[1]):
        hist = elo.history.get(team_id, [])
        if not hist or hist[-1][0] < now - 365 * 86400:
            continue  # inactive for a year
        mine = maps[(maps.team1_id == team_id) | (maps.team2_id == team_id)]
        wins = ((mine.team1_id == team_id) & (mine.team1_rounds > mine.team2_rounds)) | ((mine.team2_id == team_id) & (mine.team2_rounds > mine.team1_rounds))
        team_rows.append({
            "id": int(team_id), "name": team_name(team_id), "elo": round(rating), "hltv_rank": _rank(latest_rank.get(team_id)),
            "maps_played_90d": int(len(mine)), "map_winrate_90d": round(float(wins.mean()), 3) if len(mine) else None,
            "elo_history": [{"date": iso(ts)[:10], "elo": round(r)} for ts, r in hist],
            "players": players_json(lineup_of.get((latest_match.get(team_id), team_id), []), now),
        })
    _write(out_dir / "teams.json", {"generated_at": generated, "teams": team_rows[:50]})

    # ---------------------------------------------------------------- eda/*.json
    from csmpa.eda import write_eda

    charts = write_eda(tables, feats, final, out_dir, ctx)

    summary = {"upcoming": len(upcoming), "charts": len(charts), "history": len(history), "teams": len(team_rows[:50]), "models": evaluation.table}
    log.info("export: %s", {k: v for k, v in summary.items() if k != "models"})
    return summary


def veto_accuracy(tables: dict, sims: dict, test: pd.DataFrame) -> dict | None:
    """How well the simulated veto predicts which maps end up in the series (picks + decider).

    For a best-of-n we take the n maps with the highest predicted chance and count how many
    really were in the series. Random guessing scores n/7.
    """
    v = tables["vetoes"]
    in_series = v[v.action.isin(["picked", "left_over"])].groupby("match_id")["map"].apply(set).to_dict()
    hits, n = {1: [], 3: [], 5: []}, 0
    for r in test.itertuples(index=False):
        sim, actual = sims.get(r.match_id), in_series.get(r.match_id)
        bo = None if pd.isna(r.best_of) else int(r.best_of)
        if not sim or not actual or bo not in hits:
            continue
        top = {d["map"] for d in sim["maps"][:bo]}
        hits[bo].append(len(top & actual) / min(bo, len(actual)))
        n += 1
    if not n:
        return None
    return {"n": n, **{f"bo{bo}_map_hit_rate": (float(np.mean(h)) if h else None) for bo, h in hits.items()},
            "random_bo1": 1 / 7, "random_bo3": 3 / 7, "random_bo5": 5 / 7}


def _rank(v):
    return None if v is None or pd.isna(v) else int(v)


def _int(v):
    return "-" if v is None or pd.isna(v) else int(v)


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m csmpa.export")
    ap.add_argument("--db", default="data/csmpa.db")
    ap.add_argument("--out", default="web/data")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    summary = run(db.connect(args.db), Path(args.out))
    for r in summary["models"]:
        ll = f"{r['log_loss']:.3f}" if r["log_loss"] is not None else "  -  "
        print(f"{r['name']:24s} n={r['n']:<5d} acc={r['accuracy']:.3f} logloss={ll}")


if __name__ == "__main__":
    main()
