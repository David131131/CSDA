"""Analysis charts for the website's Analysis page (web/data/eda/*.json, see docs/CODEX_HANDOFF.md section 4).

Every chart is computed from the scraped database, so it refreshes with each export.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from csmpa.features.build import FEATURE_LABELS, parse_halves
from csmpa.model.train import MODEL_FEATURES, SymmetricModel

MIN_MAPS = 60  # hide maps with too few games to say anything

SHORT_LABELS = {  # chart axes need short names; the full labels are on the match cards
    "veto_logit": "Veto & map pool", "map_adv": "Map strength", "player_rating_diff": "Player form",
    "depth_diff": "Supporting cast", "star_diff": "Star player", "experience_diff": "Experience",
    "event_form_diff": "Event form", "load_7d_diff": "Maps last 7d",
}


def _spec(id_, title, description, chart, x, y, series):
    return {"id": id_, "title": title, "description": description, "chart": chart, "x": x, "y": y, "series": series}


def _rate(wins: pd.Series) -> dict:
    return {"win_rate": round(float(wins.mean()), 3), "n": int(len(wins))}


def rank_gap(feats: pd.DataFrame) -> dict:
    df = feats[(feats.is_s_tier == 1) & feats.y.notna()].copy()
    m = df.dropna(subset=["team1_hltv_rank", "team2_hltv_rank"]) if "team1_hltv_rank" in df else df.iloc[0:0]
    m = m[m.team1_hltv_rank != m.team2_hltv_rank]
    gap = (m.team1_hltv_rank - m.team2_hltv_rank).abs()
    better_won = np.where(m.team1_hltv_rank < m.team2_hltv_rank, m.y == 1, m.y == 0)
    bins = [(1, 2, "1–2"), (3, 5, "3–5"), (6, 10, "6–10"), (11, 20, "11–20"), (21, 999, "21+")]
    series = []
    for bo, name in ((1, "Best of 1"), (3, "Best of 3")):
        sel = (m.best_of == bo).to_numpy()
        pts = []
        for lo, hi, label in bins:
            mask = sel & (gap >= lo).to_numpy() & (gap <= hi).to_numpy()
            if mask.sum() >= 10:
                pts.append({"gap": label, **_rate(pd.Series(better_won[mask]))})
        series.append({"name": name, "points": pts})
    return _spec("rank-gap-vs-winrate", "The bigger the ranking gap, the safer the favourite",
                 "How often the higher HLTV-ranked team won an S-tier match, by the gap between the two ranks. "
                 "Best of 1 is noticeably more upset-prone than best of 3 at every gap, which is why the model "
                 "converts map win chances into series chances by format.",
                 "bar", {"label": "Rank gap (places)", "field": "gap"},
                 {"label": "Favourite win rate", "field": "win_rate", "format": "percent"}, series)


def elo_gap(feats: pd.DataFrame) -> dict:
    df = feats[(feats.is_s_tier == 1) & feats.y.notna()]
    gap = df.elo_diff.abs()
    fav_won = np.where(df.elo_diff > 0, df.y == 1, df.y == 0)
    pts = []
    for lo, hi in ((0, 25), (25, 50), (50, 100), (100, 150), (150, 250), (250, 10_000)):
        mask = ((gap >= lo) & (gap < hi)).to_numpy()
        if mask.sum() >= 10:
            label = f"{lo}+" if hi > 1000 else f"{lo}–{hi}"
            pts.append({"gap": label, **_rate(pd.Series(fav_won[mask]))})
    return _spec("elo-gap-vs-winrate", "Elo gap and how often the favourite wins",
                 "Pre-match Elo difference between the two teams (map-level Elo, before the match is played) against "
                 "how often the Elo favourite won. Even a 150+ point edge loses about one match in five.",
                 "bar", {"label": "Elo gap (points)", "field": "gap"},
                 {"label": "Favourite win rate", "field": "win_rate", "format": "percent"},
                 [{"name": "Elo favourite", "points": pts}])


def _played_maps(tables: dict) -> pd.DataFrame:
    maps = tables["maps"]
    maps = maps[(maps.played == 1) & maps.team1_rounds.notna() & (maps.map_name != "Default")]
    return maps.merge(tables["matches"][["match_id", "ts", "team1_id", "team2_id", "event_id"]], on="match_id")


def pick_advantage(tables: dict) -> dict:
    maps = _played_maps(tables)
    maps = maps[maps.picked_by.notna() & ((maps.picked_by == maps.team1_id) | (maps.picked_by == maps.team2_id))]
    picker_won = np.where(maps.picked_by == maps.team1_id, maps.team1_rounds > maps.team2_rounds,
                          maps.team2_rounds > maps.team1_rounds)
    maps = maps.assign(picker_won=picker_won)
    pts = [{"map": "All maps", **_rate(maps.picker_won)}]
    for name, g in sorted(maps.groupby("map_name"), key=lambda t: -len(t[1])):
        if len(g) >= MIN_MAPS:
            pts.append({"map": name, **_rate(g.picker_won)})
    return _spec("pick-advantage", "Does picking a map help?",
                 "Share of maps won by the team that picked the map (deciders excluded), across every scraped "
                 "match. A value above 50% is the home-map edge the veto model tries to capture.",
                 "bar", {"label": "Map", "field": "map"},
                 {"label": "Picker win rate", "field": "win_rate", "format": "percent"},
                 [{"name": "Team that picked", "points": pts}])


def ct_side(tables: dict) -> dict:
    maps = _played_maps(tables)
    rows = []
    for r in maps.itertuples(index=False):
        h = parse_halves(r.half_scores, r.team1_first_side)
        if h:
            (ct_w, ct_n, _, _), (ct_w2, ct_n2, _, _) = h
            rows.append((r.map_name, ct_w + ct_w2, ct_n + ct_n2))
    df = pd.DataFrame(rows, columns=["map", "ct_won", "ct_played"])
    pts = []
    for name, g in df.groupby("map"):
        if len(g) >= MIN_MAPS:
            pts.append({"map": name, "ct_share": round(float(g.ct_won.sum() / g.ct_played.sum()), 3), "n": int(len(g))})
    pts.sort(key=lambda p: -p["ct_share"])
    return _spec("ct-side-by-map", "Which maps favour the CT side?",
                 "Share of regulation rounds won by the CT side on each map, from the half-time scores. "
                 "Most maps lean slightly CT; Anubis is the one clearly T-sided map, and Dust2 and Inferno are close to even.",
                 "bar", {"label": "Map", "field": "map"},
                 {"label": "CT round win rate", "field": "ct_share", "format": "percent"},
                 [{"name": "CT side", "points": pts}])


def map_pool(tables: dict) -> dict:
    maps = _played_maps(tables)
    maps = maps.assign(q=pd.to_datetime(maps.ts, unit="s").dt.to_period("Q").dt.start_time.dt.strftime("%Y-%m"))
    counts = maps.groupby(["q", "map_name"]).size().unstack(fill_value=0)
    counts = counts[counts.sum(axis=1) >= 50]
    share = counts.div(counts.sum(axis=1), axis=0)
    # Only maps that were out of the pool at some point: the stable core would just add flat lines.
    keep = [m for m in counts.columns if counts[m].sum() >= MIN_MAPS and (counts[m] == 0).any()]
    series = [{"name": m, "points": [{"quarter": q, "share": round(float(share.at[q, m]), 3), "n": int(counts.at[q, m])}
                                     for q in share.index]} for m in keep]
    return _spec("map-pool-over-time", "Maps rotate in and out of the pool",
                 "Share of all played maps per quarter, for the maps that left Valve's active duty pool at some "
                 "point. Vertigo and Train left, Anubis was out in late 2025, Overpass came and went twice, and Dust2 and Cache came in. "
                 "The always-present maps (Mirage, Nuke, Ancient, Inferno) are left out to keep the chart readable. "
                 "Because the pool keeps changing, the veto model only uses maps seen in the last 75 days.",
                 "line", {"label": "Quarter", "field": "quarter"},
                 {"label": "Share of maps played", "field": "share", "format": "percent"}, series)


def model_weights(model: SymmetricModel) -> dict:
    pipe = model.model
    scaler, lr = pipe.named_steps["standardscaler"], pipe.named_steps["logisticregression"]
    # Coefficient per standard deviation of the feature, in log-odds.
    w = lr.coef_[0] * model.temperature
    pts = [{"feature": SHORT_LABELS.get(f, FEATURE_LABELS[f]), "weight": round(float(c), 3)} for f, c in zip(MODEL_FEATURES, w)]
    pts.sort(key=lambda p: -abs(p["weight"]))
    return _spec("model-weights", "What the match model relies on",
                 "Weight of each feature in the match-level logistic regression (half of the published ensemble), in log-odds per standard deviation. "
                 "The veto-based map strength and the supporting cast's skill carry most of the signal. Small weights "
                 "can come out negative because they overlap with the bigger features. Thirteen other candidate "
                 "features were tested and dropped because they did not improve validation log loss.",
                 "bar", {"label": "Feature", "field": "feature"},
                 {"label": "Weight (log-odds per SD)", "field": "weight"}, [{"name": "Weight", "points": pts}])


def write_eda(tables: dict, feats: pd.DataFrame, final: SymmetricModel, out_dir: Path, ctx=None) -> list[str]:
    feats = feats.merge(tables["matches"][["match_id", "team1_hltv_rank", "team2_hltv_rank"]], on="match_id", how="left",
                        suffixes=("", "_m"))
    charts = [rank_gap(feats), elo_gap(feats), pick_advantage(tables), ct_side(tables), map_pool(tables)]
    if hasattr(final.model, "named_steps"):
        charts.append(model_weights(final))
    from csmpa.model.walk_forward import chart as wf_chart
    from csmpa.model.walk_forward import walk_forward

    wf = walk_forward(feats, "2025-01", ctx=ctx)
    if len(wf):
        charts.insert(0, wf_chart(wf))
    eda = out_dir / "eda"
    eda.mkdir(parents=True, exist_ok=True)
    for c in charts:
        (eda / f"{c['id']}.json").write_text(json.dumps(c, ensure_ascii=False, indent=1))
    ids = [c["id"] for c in charts]
    (eda / "index.json").write_text(json.dumps({"charts": ids}, indent=1))
    return ids
