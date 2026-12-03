"""Map-level model: predict each map, then combine the maps through the simulated veto.

The match model sees one row per series. Here every played map is a training row (about twice
as many rows), with features that are specific to that map:

  elo_diff          overall team Elo difference before the match
  map_offset_diff   difference of the two teams' Elo offsets on this map
  map_record_diff   smoothed win rate of each team on this map over the last 365 days
  pick              +1 if team1 picked the map, -1 if team2 did, 0 for the decider
  + the match-level player and form features of the published model

A series probability is then obtained by simulating the veto (csmpa.features.veto) and
evaluating the map model on every map that comes up, with the right picker.
"""

from __future__ import annotations

import bisect
from collections import defaultdict

import numpy as np
import pandas as pd

from csmpa.features.elo import series_win_prob
from csmpa.features.veto import VetoModel
from csmpa.model.train import SymmetricModel, make_logreg, recency_weights

DAY = 86400
MATCH_FEATURES = ["player_form_diff", "depth_diff", "experience_diff", "event_form_diff", "load_7d_diff"]
MAP_FEATURES = ["elo_diff", "map_offset_diff", "map_record_diff", "pick", *MATCH_FEATURES]
MAP_MODEL = {"C": 0.05, "half_life_days": 180}


class MapContext:
    """Everything needed to build map-level feature rows without looking into the future."""

    def __init__(self, tables: dict, feats: pd.DataFrame, elo):
        self.feats = feats.set_index("match_id")
        self.offsets = elo.pre_match_offsets
        matches = tables["matches"]
        self.veto = VetoModel(tables["vetoes"], matches)
        info = matches.set_index("match_id")[["ts", "team1_id", "team2_id"]]
        maps = tables["maps"]
        maps = maps[(maps.played == 1) & maps.team1_rounds.notna() & (maps.map_name != "Default")]
        maps = maps.join(info, on="match_id")
        self.maps = maps[maps.ts.notna()].copy()
        # (team, map) -> sorted [(ts, won)]
        self.record: dict[tuple[int, str], list[tuple[int, int]]] = defaultdict(list)
        for r in self.maps.itertuples(index=False):
            won1 = int(r.team1_rounds > r.team2_rounds)
            self.record[(r.team1_id, r.map_name)].append((int(r.ts), won1))
            self.record[(r.team2_id, r.map_name)].append((int(r.ts), 1 - won1))
        for log in self.record.values():
            log.sort()

    def map_record(self, team: int, map_name: str, ts: int) -> float:
        log = self.record.get((team, map_name), [])
        past = log[bisect.bisect_left(log, (ts - 365 * DAY,)): bisect.bisect_left(log, (ts,))]
        return (sum(w for _, w in past) + 2) / (len(past) + 4)  # shrink toward 50%

    def row(self, match_id: int, map_name: str, pick: int) -> list[float]:
        f = self.feats.loc[match_id]
        off1, off2 = self.offsets.get(match_id, ({}, {}))
        ts = int(f.ts)
        return [f.elo_diff, off1.get(map_name, 0.0) - off2.get(map_name, 0.0),
                self.map_record(f.team1_id, map_name, ts) - self.map_record(f.team2_id, map_name, ts),
                pick, *[f[c] for c in MATCH_FEATURES]]

    def training_rows(self) -> pd.DataFrame:
        if getattr(self, "_rows", None) is not None:
            return self._rows
        rows = []
        for r in self.maps.itertuples(index=False):
            if r.match_id not in self.feats.index:
                continue
            pick = 0
            if not pd.isna(r.picked_by):
                pick = 1 if r.picked_by == r.team1_id else -1 if r.picked_by == r.team2_id else 0
            rows.append([r.match_id, int(r.ts), int(r.team1_rounds > r.team2_rounds),
                         *self.row(r.match_id, r.map_name, pick)])
        self._rows = pd.DataFrame(rows, columns=["match_id", "ts", "y", *MAP_FEATURES])
        return self._rows


def fit_final_map_model(ctx: MapContext, feats: pd.DataFrame) -> SymmetricModel:
    """The published map model, trained on every played map after the warm-up."""
    rows = ctx.training_rows()
    start = feats[feats.y.notna()].ts.min() + 60 * DAY
    rows = rows[rows.ts >= start] if (rows.ts >= start).sum() >= 200 else rows
    return fit_map_model(rows, int(rows.ts.max()))


def fit_map_model(rows: pd.DataFrame, ref_ts: int) -> SymmetricModel:
    model = SymmetricModel(lambda: make_logreg(MAP_MODEL["C"]))
    w = recency_weights(rows.ts.to_numpy(), ref_ts, MAP_MODEL["half_life_days"])
    return model.fit(rows[MAP_FEATURES].to_numpy(dtype=float), rows.y.to_numpy(), w)


def series_prob(ctx: MapContext, model: SymmetricModel, match_id: int) -> tuple[float, dict | None]:
    """P(team1 wins the series) from the map model and the simulated veto, plus the map forecast."""
    f = ctx.feats.loc[match_id]
    ts = int(f.ts)
    pool = ctx.veto.active_pool(ts)
    bo = 3 if pd.isna(f.best_of) else int(f.best_of)
    if len(pool) < 7:  # no veto history yet: one "average" map, no picker
        p = float(model.predict_proba(np.array([ctx.row(match_id, "", 0)], dtype=float))[0])
        return series_win_prob(p, bo), None
    grid = [(m, pick) for m in pool for pick in (1, -1, 0)]
    probs = model.predict_proba(np.array([ctx.row(match_id, m, pick) for m, pick in grid], dtype=float))
    lookup = dict(zip(grid, probs))
    off1, off2 = ctx.offsets.get(match_id, ({}, {}))
    sim = ctx.veto.simulate(int(f.team1_id), int(f.team2_id), ts, bo, f.team1_elo, f.team2_elo, off1, off2,
                            seed=int(match_id), map_prob=lambda m, pick: lookup[(m, pick)],
                            event_id=f.event_id, is_major=f.is_major, stage=f.veto_stage)
    if sim is None:
        p = float(model.predict_proba(np.array([ctx.row(match_id, "", 0)], dtype=float))[0])
        return series_win_prob(p, bo), None
    for d in sim["maps"]:
        d["p_team1"] = float(lookup[(d["map"], 0)])  # neutral-pick chance, for display
    return float(sim["p_series"]), sim
