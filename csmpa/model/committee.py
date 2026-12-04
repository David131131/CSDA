"""Serve the frozen five-member BO3/BO5 model selected on 2025 results."""
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path

import numpy as np
import pandas as pd

from csmpa.features.build import build_features
from csmpa.model import valve_standings, vrs_trial
from csmpa.model.map_model import MapContext, series_prob
from csmpa.model.series_signals import build_signals

REVISION = "bo35-committee-v1"
PROSPECTIVE_START = int(datetime(2026, 12, 4, tzinfo=timezone.utc).timestamp())
FORMATS = (3, 5)
LABELS = {
    "prior_hltv_ratio": "Prior HLTV ranking",
    vrs_trial.FEATURE: "Prior VRS ranking",
    valve_standings.FEATURE: "Valve ranking points",
    "series_elo_slow": "Long-term series Elo",
    "series_elo_fast": "Recent series Elo",
    "series_elo_lan": "LAN series Elo",
}


@lru_cache(maxsize=1)
def artifact():
    path = Path(__file__).with_name("artifacts") / f"{REVISION}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _sigmoid(logit):
    probability = 1 / (1 + np.exp(-np.clip(logit, -35, 35)))
    return np.clip(probability, 1e-6, 1 - 1e-6)


def _logit(probability):
    probability = np.clip(probability, 1e-6, 1 - 1e-6)
    return np.log(probability / (1 - probability))


@dataclass(frozen=True)
class LinearModel:
    coefficients: np.ndarray

    def predict_proba(self, rows):
        return _sigmoid(rows @ self.coefficients)


def _contexts(tables, ids, archive):
    """Apply the experiment's eligibility filters while retaining pre-match rows to score."""
    matches = tables["matches"]
    events = tables["events"]
    extended = set(matches[matches.event_id.isin(events.loc[events.coverage == "extended", "event_id"])].match_id)
    counts = tables["lineups"].groupby(["match_id", "team_id"]).player_id.nunique()
    invalid = {
        row.match_id
        for row in matches[matches.match_id.isin(extended)].itertuples(index=False)
        if row.best_of not in (1, 3, 5) or any(
            counts.get((row.match_id, team), 0) != 5 for team in (row.team1_id, row.team2_id)
        )
    }
    invalid.update(extended.intersection(tables["maps"].loc[tables["maps"].map_name == "Default", "match_id"]))
    finished = matches.loc[(matches.status == "finished") & matches.winner_id.notna(), "match_id"]
    keep = (set(finished) - invalid).union(ids)
    eligible = {**tables}
    for key in ("matches", "maps", "lineups", "player_maps", "vetoes"):
        eligible[key] = tables[key][tables[key].match_id.isin(keep)]
    eligible["forecast_snapshots"] = [row for row in tables["forecast_snapshots"] if row["match_id"] in keep]

    features, elo = build_features(eligible)
    features = features.assign(extended=features.match_id.isin(extended))
    # In the evaluated protocol, day-lagged HLTV/series signals see all scraped matches with a
    # feature row. The separate lagged VRS and map contexts follow the experiment's filters.
    all_matches = eligible["matches"]
    signals = build_signals(all_matches, features.set_index("match_id"), elo.lineups)
    ranked = vrs_trial.rank_features(all_matches)
    upcoming = all_matches[all_matches.match_id.isin(ids)]
    valve = valve_standings.points_features(upcoming, tables["players"], elo.lineups, archive)
    rows = features.set_index("match_id").loc[ids].join(signals)
    rows[vrs_trial.FEATURE] = [ranked[mid]["gap"] for mid in ids]
    rows[valve_standings.FEATURE] = [valve[mid]["gap"] for mid in ids]
    return rows, MapContext(eligible, features, elo), elo, ranked, valve


def predict(tables_by_ring, match_ids, archive):
    """Return per-series win probabilities, auditable inputs and a map forecast."""
    ids = list(match_ids)
    if not ids:
        return {}
    model = artifact()
    contexts = {name: _contexts(tables, ids, archive) for name, tables in tables_by_ring.items()}
    forecasts = {mid: {"members": [], "factors": {}, "maps": None} for mid in ids}
    for member in model["members"]:
        ring, columns, weight = member["history"], member["features"], member["weight"]
        rows, ctx, elo, vrs, valve = contexts[ring]
        values = rows[columns].to_numpy(dtype=float)
        contributions = values * np.asarray(member["coefficients"])
        series_logits = values @ np.asarray(member["coefficients"])
        map_mix = member["map_mix"]
        map_model = LinearModel(np.asarray(member["map_coefficients"])) if map_mix else None
        for index, mid in enumerate(ids):
            row = rows.loc[mid]
            p_map, sim = series_prob(ctx, map_model, mid) if map_model else (None, None)
            map_part = map_mix * p_map if map_model else 0.0
            match_logit = series_logits[index]
            combined = float((1 - map_mix) * _sigmoid(match_logit) + map_part)
            result = forecasts[mid]
            if ring == "core" and sim is not None:
                result["maps"] = sim
            inputs = {name: float(value) for name, value in zip(columns, values[index], strict=True)}
            result["members"].append({
                "family": member["family"], "history": ring, "p_team1": combined,
                "p_map": p_map, "features": inputs,
                "lineups": [{"team_id": int(team), "players": [int(p) for p in elo.lineups[mid, team]],
                             "source": elo.lineup_sources[mid, team]} for team in (row.team1_id, row.team2_id)],
                "vrs": vrs[mid], "valve": valve[mid],
            })
            full_logit = _logit(combined)
            neutral = (1 - map_mix) * _sigmoid(match_logit - contributions[index]) + map_part
            effects = weight * (full_logit - _logit(neutral))
            for name, value, effect in zip(columns, values[index], effects, strict=True):
                total, shown, strongest = result["factors"].get(name, (0.0, 0.0, 0.0))
                if abs(effect) > strongest:
                    shown, strongest = value, abs(effect)
                result["factors"][name] = (total + effect, shown, strongest)
    weights = [member["weight"] for member in model["members"]]
    for result in forecasts.values():
        logits = [_logit(member["p_team1"]) for member in result["members"]]
        result["p_team1"] = float(_sigmoid(np.dot(logits, weights)))
        result["factors"] = sorted(
            ((name, value, float(effect)) for name, (effect, value, _) in result["factors"].items()),
            key=lambda x: -abs(x[2]),
        )[:3]
    return forecasts
