"""Freeze all 120 BO3 matchup probabilities for a 16-team Major Swiss stage."""

import argparse
from contextlib import closing
import datetime as dt
from itertools import combinations
import json
from pathlib import Path
import sqlite3
import time

import pandas as pd

from csmpa.export import iso
from csmpa.features.build import build_features, load_tables
from csmpa.model import committee
from csmpa.model.map_model import MapContext, fit_final_map_model, series_prob
from csmpa.model.protocol import REVISION
from csmpa.model.train import MODEL_FEATURES, fit_final


def timestamp(value):
    return int(dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())


def stage_cutoff(stage, now, replay):
    kickoff = timestamp(stage["firstMatch"])
    cutoff = timestamp(stage["asOf"]) if replay else now
    if not timestamp(stage["asOf"]) <= cutoff < kickoff or cutoff > now:
        raise ValueError("The matrix needs a cutoff between the recorded stage snapshot and kickoff.")
    return cutoff


def frozen_tables(tables, cutoff):
    """Keep finished matches whose results were already recorded by the cutoff."""
    matches = tables["matches"]
    prior = matches[(matches.status == "finished") & (matches.ts < cutoff)
                    & (matches.scraped_at <= cutoff) & matches.winner_id.notna()]
    eligible = set(prior.match_id)
    return {**tables, "matches": prior,
            **{key: tables[key][tables[key].match_id.isin(eligible)]
               for key in ("maps", "lineups", "player_maps", "vetoes")},
            "forecast_snapshots": [s for s in tables["forecast_snapshots"]
                                   if s["published_at"] <= cutoff and s["match_id"] in eligible]}


def build_matrix(tables, stage, event_id, now, *, replay=False, extended_tables=None, valve_rankings=None):
    cutoff = stage_cutoff(stage, now, replay)
    ids = sorted(m[seed]["id"] for m in stage["openers"] for seed in ("higherSeed", "lowerSeed"))
    if len(ids) != 16 or len(set(ids)) != 16:
        raise ValueError("Provide the opening fixtures for all 16 teams.")
    if event_id not in set(tables["events"].event_id):
        raise ValueError(f"Event {event_id} is missing from the results database.")
    tables = frozen_tables(tables, cutoff)
    seen = set(tables["matches"].team1_id) | set(tables["matches"].team2_id)
    if missing := set(ids) - seen:
        raise ValueError(f"No pre-cutoff results for teams {sorted(missing)}.")

    # Hypothetical fixtures have no result or announced lineup. Each uses the
    # same pre-stage data and the last completed lineup selected by the usual model.
    pairs = [(mid, a, b) for mid, (a, b) in enumerate(combinations(ids, 2), start=1)]
    probes = pd.DataFrame([
        dict(match_id=-mid, team1_id=a, team2_id=b, ts=cutoff, event_id=event_id, best_of=3,
             status="upcoming", lan=1, format_note="Swiss", winner_id=None,
             team1_hltv_rank=None, team2_hltv_rank=None, team1_vrs_rank=None,
             team2_vrs_rank=None, scraped_at=None)
        for mid, a, b in pairs
    ])
    tables["matches"] = pd.concat([tables["matches"], probes], ignore_index=True)
    ids = [-mid for mid, _, _ in pairs]
    if extended_tables is not None and not replay:
        extended = frozen_tables(extended_tables, cutoff)
        extended["matches"] = pd.concat([extended["matches"], probes], ignore_index=True)
        forecasts = committee.predict({"core": tables, "extended": extended}, ids,
                                      valve_rankings or {"snapshots": []})
        odds = [forecasts[mid]["p_team1"] for mid in ids]
        revision = committee.REVISION
        training_matches = committee.artifact()["training"]["rows"]["member-1"]["series"]
    else:
        feats, elo = build_features(tables)
        ctx = MapContext(tables, feats, elo)
        match_model = fit_final(feats)
        map_model = fit_final_map_model(ctx, feats)
        match_probs = match_model.predict_proba(feats.set_index("match_id").loc[ids, MODEL_FEATURES].to_numpy())
        odds = [(p + series_prob(ctx, map_model, mid)[0]) / 2 for mid, p in zip(ids, match_probs, strict=True)]
        revision = REVISION
        training_matches = int(feats.y.notna().sum())
    probabilities = [[a, b, round(float(p), 6)] for (_, a, b), p in zip(pairs, odds, strict=True)]
    generated = now if replay else int(time.time())
    if not replay and generated >= timestamp(stage["firstMatch"]):
        raise ValueError("Stage started before the matrix finished.")
    return {"mode": "replay" if replay else "frozen", "model": revision,
            "asOf": iso(cutoff), "generatedAt": iso(generated),
            "trainingMatches": training_matches, "probabilities": probabilities}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/csmpa.db", type=Path)
    parser.add_argument("--stage", required=True, type=Path, help="Opening fixtures and kickoff (JSON)")
    parser.add_argument("--event-id", required=True, type=int)
    parser.add_argument("--out", required=True, type=Path, help="New stage manifest with the matrix included")
    parser.add_argument("--replay", action="store_true", help="Reconstruct an archived stage from its original data cutoff")
    parser.add_argument("--valve-standings", type=Path, default=Path("data/valve-standings.json"))
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output path to preserve the existing stage snapshot.")
    stage = json.loads(args.stage.read_text())
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        tables = load_tables(con, "core")
        extended = None if args.replay else load_tables(con, "extended")
    rankings = json.loads(args.valve_standings.read_text()) if not args.replay and args.valve_standings.exists() else None
    stage["matrix"] = build_matrix(tables, stage, args.event_id, int(time.time()), replay=args.replay,
                                  extended_tables=extended, valve_rankings=rankings)
    with args.out.open("x", encoding="utf-8") as output:
        output.write(json.dumps(stage, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
