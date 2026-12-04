"""Train, evaluate, predict, and write the website's JSON files (see docs/CODEX_HANDOFF.md, section 4).

    python -m csmpa.export [--db data/csmpa.db] [--out web/data]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import tempfile
import sqlite3
import stat
import time
from pathlib import Path

import numpy as np
import pandas as pd

from csmpa import db
from csmpa.model import committee, vrs_trial
from csmpa.features.build import FEATURE_LABELS, build_features, load_tables
from csmpa.model.map_model import MapContext, fit_final_map_model, series_prob
from csmpa.model.protocol import REVISION
from csmpa.model.train import MODEL_FEATURES, elo_prob, evaluate, explain, fit_final, metrics, rank_pick

log = logging.getLogger(__name__)


def iso(ts: float | int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as temp:
        try:
            json.dump(data, temp, ensure_ascii=False, indent=1, default=_json_default, allow_nan=False)
            os.chmod(temp.name, mode)
            temp.close()
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else round(float(o), 4)
    raise TypeError(type(o))


def _fmt_factor(name: str, value: float) -> str:
    if name == "elo_diff":
        return f"{value:+.0f}"
    if name.startswith("series_elo_"):
        return f"{value:+.0f} Elo"
    if name == "valve_points_diff":
        return f"{value * 100:+.0f}"
    if name in ("prior_hltv_ratio", vrs_trial.FEATURE):
        return f"{np.exp(value):.2f}×"
    if name in ("map_winrate_diff", "roster_stability_diff"):
        return f"{value * 100:+.0f} pts"
    if name in ("player_form_diff", "star_diff", "depth_diff", "weakest_diff"):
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


def run(con: sqlite3.Connection, out_dir: Path, valve_rankings=None) -> dict:
    now = int(time.time())
    generated = iso(now)
    tables = load_tables(con)
    feats, elo = build_features(tables)
    teams = tables["teams"].set_index("team_id")["name"].to_dict()
    events = tables["events"].set_index("event_id")
    team_name = lambda t: teams.get(t, f"Team {t}")  # noqa: E731
    nicks = tables["players"].set_index("player_id")["nick"].to_dict()
    lineup_of = tables["lineups"].groupby(["match_id", "team_id"])["player_id"].apply(list).to_dict()
    # Team rankings show the most recent actual roster when it is available.
    for key, players in elo.lineups.items():
        if not lineup_of.get(key):
            lineup_of[key] = players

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
    version = f"{committee.REVISION}-{generated[:10]}"

    # ---------------------------------------------------------------- upcoming.json
    up = feats[(feats.status == "upcoming") & (feats.is_s_tier == 1) & (feats.ts > now)].sort_values("ts")
    matches = tables["matches"].set_index("match_id")
    upcoming = []
    if len(up):
        long_ids = up.loc[up.best_of.isin(committee.FORMATS), "match_id"]
        committee_forecasts = committee.predict(
            {ring: load_tables(con, ring) for ring in ("core", "extended")} if len(long_ids) else {},
            long_ids, valve_rankings or {"snapshots": []},
        )
        vrs = vrs_trial.rank_features(tables["matches"])
        trial_rows, trial = vrs_trial.fit_trial(feats, vrs)
        trial_probs = trial.predict_proba(trial_rows.loc[up.index, vrs_trial.FEATURES].to_numpy())
        match_probs = final.predict_proba(up[MODEL_FEATURES].to_numpy())
        for (row_index, row), p_match, trial_p_match in zip(up.iterrows(), match_probs, trial_probs):
            p_map, sim = series_prob(ctx, map_final, row.match_id)
            prediction = committee_forecasts.get(row.match_id)
            revision = committee.REVISION if prediction else REVISION
            p = prediction["p_team1"] if prediction else (p_match + p_map) / 2
            if prediction:
                sim = prediction["maps"]
            sim = sim or elo.veto.get(row.match_id)
            m = matches.loc[row.match_id]
            factors = []
            effects = prediction["factors"] if prediction else [
                (name, row[name], c) for name, c in explain(final, row[MODEL_FEATURES].to_numpy(dtype=float))[:3]
            ]
            for name, value, c in effects:
                if abs(c) < 0.02:
                    continue
                factors.append({"label": committee.LABELS.get(name) or FEATURE_LABELS[name], "value": _fmt_factor(name, value),
                                "favors": "team1" if c > 0 else "team2", "weight": round(float(c), 3)})
            made_at = int(time.time())
            if made_at >= row.ts:
                continue
            upcoming.append({
                "match_id": int(row.match_id),
                "start_time": iso(row.ts),
                "event": event_info(row.event_id),
                "stage": m.format_note or "",
                "best_of": None if pd.isna(row.best_of) else int(row.best_of),
                "lan": bool(row.lan),
                "team1": {"id": int(row.team1_id), "name": team_name(row.team1_id), "hltv_rank": _rank(m.team1_hltv_rank),
                          "vrs_rank": _rank(m.team1_vrs_rank), "elo": round(float(row.team1_elo)),
                          "lineup_source": elo.lineup_sources[(row.match_id, row.team1_id)],
                          "players": players_json(elo.lineups[(row.match_id, row.team1_id)], row.ts)},
                "team2": {"id": int(row.team2_id), "name": team_name(row.team2_id), "hltv_rank": _rank(m.team2_hltv_rank),
                          "vrs_rank": _rank(m.team2_vrs_rank), "elo": round(float(row.team2_elo)),
                          "lineup_source": elo.lineup_sources[(row.match_id, row.team2_id)],
                          "players": players_json(elo.lineups[(row.match_id, row.team2_id)], row.ts)},
                "p_team1": round(float(p), 4),
                "model_revision": revision,
                "factors": factors,
                "maps": [{"map": d["map"], "p_played": round(d["p_played"], 3), "p_team1": round(d["p_team1"], 3)}
                         for d in (sim or {}).get("maps", [])],
                "hltv_url": f"https://www.hltv.org/matches/{int(row.match_id)}/x",
            })
            inputs = {
                "lineups": [{"team_id": int(team), "players": [int(pid) for pid in elo.lineups[row.match_id, team]],
                             "source": elo.lineup_sources[row.match_id, team]} for team in (row.team1_id, row.team2_id)],
                "features": {key: float(row[key]) for key in MODEL_FEATURES},
                "player_form": "2*(kills+1)/(kills+deaths+2)",
                "best_of": _rank(row.best_of),
                "veto_stage": row.veto_stage,
                "veto_order": ctx.veto.order_for(_rank(row.best_of) or 3, row.ts, row.event_id, row.is_major, row.veto_stage),
                "p_match": float(p_match), "p_map": float(p_map),
                "challenger": {"revision": vrs_trial.REVISION, "p_team1": float((trial_p_match + p_map) / 2),
                               "p_match": float(trial_p_match), "vrs": vrs[row.match_id]},
                "veto_habits": {str(team): [dict(counts) for counts in ctx.veto.habits(team, int(row.ts))]
                                for team in (row.team1_id, row.team2_id)},
                "map_inputs": {mp: list(map(float, ctx.row(row.match_id, mp, 0))) for mp in ctx.veto.active_pool(row.ts)},
                "map_forecast": upcoming[-1]["maps"],
                "p_elo": float(elo_prob(up.loc[[row_index]])[0]), "p_rank": float(rank_pick(up.loc[[row_index]])[0]),
            }
            if prediction:
                inputs["committee_members"] = prediction["members"]
            snapshot = {"match_id": int(row.match_id), "revision": revision, "made_at": made_at,
                        "start_ts": int(row.ts), "team1_id": int(row.team1_id), "team2_id": int(row.team2_id),
                        "p_team1": float(p), "inputs": inputs}
            upcoming[-1]["forecast_snapshot"] = snapshot

    # ---------------------------------------------------------------- history.json
    done = feats[feats.y.notna()].set_index("match_id")
    history = []
    col = f"p_{evaluation.best_model}"
    bt = evaluation.test_predictions[["match_id", col]].rename(columns={col: "p"})
    bt["source"] = "backtest"
    # Use historical public exports for legacy odds, and prefer the new protocol when
    # both are present for a match. Only the frozen revision enters the prospective cohort.
    frozen = {row["match_id"]: row for row in db.forecast_snapshots(con, db.LEGACY_REVISION)}
    frozen.update((row["match_id"], row) for row in tables["forecast_snapshots"])
    prospective_rows = []
    recorded = []
    for mid, snapshot in frozen.items():
        if mid not in done.index:
            continue
        f = done.loc[mid]
        p = snapshot["p_team1"]
        same_order = snapshot["team1_id"] == f.team1_id
        recorded.append({"match_id": mid, "p": p if same_order else 1 - p, "source": "live"})
    for snapshot in db.forecast_snapshots(con, committee.REVISION):
        mid = snapshot["match_id"]
        if mid in done.index and done.loc[mid, "ts"] >= committee.PROSPECTIVE_START:
            f = done.loc[mid]
            y = int(f.y) if snapshot["team1_id"] == f.team1_id else 1 - int(f.y)
            prospective_rows.append((y, snapshot["p_team1"],
                                     snapshot["inputs"]["p_elo"], snapshot["inputs"]["p_rank"]))
    prospective = {"revision": committee.REVISION, "from": iso(committee.PROSPECTIVE_START)[:10], "n": len(prospective_rows)}
    if prospective_rows:
        y, model_p, elo_p, rank_p = np.asarray(prospective_rows).T
        prospective.update(model=metrics(y, model_p), elo=metrics(y, elo_p),
                           rank=metrics(y, rank_p, probabilistic=False))
    live = pd.DataFrame(recorded, columns=["match_id", "p", "source"])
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
    test_ts = feats[feats.match_id.isin(evaluation.test_predictions.match_id)].ts
    _write(out_dir / "metrics.json", {
        "generated_at": generated,
        "model_version": version,
        "benchmark_revision": REVISION,
        "current_model": {"revision": committee.REVISION, "formats": list(committee.FORMATS),
                          "replay": committee.artifact()["replay"]},
        "test_period": {"from": iso(evaluation.cutoff_ts)[:10] if len(test_ts) else None, "to": iso(test_ts.max())[:10] if len(test_ts) else None},
        "models": evaluation.table,
        "calibration": evaluation.calibration,
        "live": live_metrics,
        "prospective": prospective,
        "vrs_trial": vrs_trial.grade_trial(done, db.forecast_snapshots(con, REVISION, challenger=vrs_trial.REVISION)),
        "evaluation_kind": "development_replay",
        "accuracy_by_month": [{"month": k, "n": len(v), "accuracy": float(np.mean(v))} for k, v in sorted(by_month.items())
                              if len(v) >= 10],  # a month with a handful of matches is noise
        "veto": veto_accuracy(tables, elo.veto, feats[feats.match_id.isin(evaluation.test_predictions.match_id)]),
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

    # Only the deployed copy of this batch can enter the published forecast ledger.
    ready = int(time.time())
    upcoming = [m for m in upcoming if m["forecast_snapshot"]["start_ts"] > ready]
    for match in upcoming:
        match["forecast_snapshot"]["made_at"] = ready
    # The schedule also needs today's results without a published forecast and matches awaiting a result.
    recent = tables["matches"].merge(tables["events"][["event_id", "is_s_tier"]], on="event_id")
    recent = recent[(recent.is_s_tier == 1) & (recent.ts >= ready - 2 * 86400)
                    & ((recent.ts <= ready) | recent.status.isin(["live", "finished"]))]
    schedule = []
    for m in recent.sort_values(["ts", "match_id"]).itertuples(index=False):
        status = m.status if m.status == "finished" or (m.status == "live" and m.scraped_at >= now - 3600) else "pending_result"
        snapshot = frozen.get(m.match_id)
        p = snapshot["p_team1"] if snapshot else None
        if p is not None and snapshot["team1_id"] != m.team1_id:
            p = 1 - p
        winner = "team1" if m.winner_id == m.team1_id else "team2" if m.winner_id == m.team2_id else None
        schedule.append({
            "match_id": int(m.match_id), "start_time": iso(m.ts), "event": event_info(m.event_id),
            "team1": {"id": int(m.team1_id), "name": team_name(m.team1_id)},
            "team2": {"id": int(m.team2_id), "name": team_name(m.team2_id)},
            "status": status, "stage": m.format_note or "", "best_of": _rank(m.best_of), "lan": bool(m.lan),
            "p_team1": p, "winner": winner if status == "finished" else None,
            "score": f"{_int(m.team1_score)}-{_int(m.team2_score)}"
            if status == "finished" and pd.notna(m.team1_score) and pd.notna(m.team2_score) else None,
        })
    event_schedule = [{**event_info(eid),
                       "start_date": iso(event.start_ts)[:10] if pd.notna(event.start_ts) else None,
                       "end_date": iso(event.end_ts)[:10]}
                      for eid, event in events[(events.is_s_tier == 1) & (events.end_ts >= ready - 2 * 86400)].iterrows()]
    _write(out_dir / "upcoming.json", {"generated_at": iso(ready), "model_version": version,
                                      "matches": upcoming, "schedule": schedule, "events": event_schedule})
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
    ap.add_argument("--sync-pages", action="store_true", help="verify prior forecasts against GitHub Pages deployments")
    ap.add_argument("--valve-standings", type=Path, default=Path("data/valve-standings.json"))
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    con = db.connect(args.db)
    if args.sync_pages:
        from csmpa.publication import sync_pages

        sync_pages(con)
    try:
        valve_rankings = json.loads(args.valve_standings.read_text(encoding="utf-8"))
    except FileNotFoundError:
        log.warning("No local Valve standings snapshot. Official ranking points are neutral in this export.")
        valve_rankings = None
    summary = run(con, Path(args.out), valve_rankings)
    for r in summary["models"]:
        ll = f"{r['log_loss']:.3f}" if r["log_loss"] is not None else "  -  "
        print(f"{r['name']:24s} n={r['n']:<5d} acc={r['accuracy']:.3f} logloss={ll}")


if __name__ == "__main__":
    main()
