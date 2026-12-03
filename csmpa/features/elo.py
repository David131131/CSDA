"""Map-level Elo ratings for teams.

Every played map is one game. Ratings are updated in time order, and for each
match we store the ratings *before* it was played, so features never see the
result they are trying to predict.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import math
from math import comb

import pandas as pd

BASE = 1500.0


@dataclass
class EloConfig:
    k: float = 12.0              # tuned on the validation period (scripts/tune.py)
    new_team_k_boost: float = 2.0  # bigger steps for a team's first maps, so new teams settle quickly
    new_team_maps: int = 10
    mov_weight: float = 0.5        # how much the round margin scales an update (0 = ignore margin)
    k_map: float = 20.0            # step size for team-on-a-specific-map offsets
    map_offset_cap: float = 200.0  # keep one map from drifting absurdly far from the team's overall level
    # Roster changes: when at least `roster_min_changes` of the five players differ from the team's previous
    # match, pull the rating toward the average by roster_regress * (changed / 5) and let it move faster again.
    roster_regress: float = 0.0
    roster_min_changes: int = 2


def expected(r_a: float, r_b: float) -> float:
    return 1.0 / (1.0 + 10 ** ((r_b - r_a) / 400.0))


def series_win_prob(p_map: float, best_of: int | None) -> float:
    """P(win a best-of-n series) when each map is won independently with p_map."""
    n = best_of if best_of and best_of > 1 else 1
    need = n // 2 + 1
    return sum(comb(need - 1 + j, j) * p_map**need * (1 - p_map) ** j for j in range(need))


@dataclass
class EloResult:
    pre_match: pd.DataFrame                      # match_id, team1_elo, team2_elo
    ratings: dict[int, float]                    # final rating per team
    history: dict[int, list[tuple[int, float]]] = field(default_factory=dict)  # team -> [(ts, rating)]
    # Team strength on each map relative to its overall rating, before each match / at the end.
    pre_match_offsets: dict[int, tuple[dict[str, float], dict[str, float]]] = field(default_factory=dict)
    map_offsets: dict[int, dict[str, float]] = field(default_factory=dict)
    veto: dict[int, dict | None] = field(default_factory=dict)  # filled in by build_features
    lineups: dict = field(default_factory=dict)
    lineup_sources: dict = field(default_factory=dict)
    skill: object = None                                        # PlayerSkill, filled in by build_features


def seed_rating(hltv_rank: float | None) -> float:
    """Starting rating for a team's first appearance, from its HLTV rank at that time.

    The data starts in September 2023, so without a seed every team would start at
    1500 and the first months of ratings would be noise. #1 -> ~1590, #30 -> 1500, #100 -> ~1450.
    """
    if hltv_rank is None or pd.isna(hltv_rank):
        return BASE - 50
    return BASE + 60 * (math.log(30) - math.log(max(float(hltv_rank), 1.0)))


def compute_elo(matches: pd.DataFrame, maps: pd.DataFrame, cfg: EloConfig | None = None,
                lineups: dict | None = None) -> EloResult:
    """`matches`: match_id, ts, team1_id, team2_id, team1_hltv_rank, team2_hltv_rank (finished and upcoming).
    `maps`: match_id, map_order, team1_rounds, team2_rounds (played maps only).
    `lineups`: optional {(match_id, team_id): [player_id, ...]}, used for roster-change regression."""
    cfg = cfg or EloConfig()
    lineups = lineups or {}
    last_lineup: dict[int, set] = {}
    rating: dict[int, float] = {}
    played: dict[int, int] = defaultdict(int)
    offsets: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    pre_offsets = {}
    history: dict[int, list[tuple[int, float]]] = defaultdict(list)
    maps_by_match = {mid: g.sort_values("map_order") for mid, g in maps.groupby("match_id")}

    rows = []
    for m in matches.sort_values(["ts", "match_id"]).itertuples(index=False):
        t1, t2 = m.team1_id, m.team2_id
        if t1 not in rating:
            rating[t1] = seed_rating(getattr(m, "team1_hltv_rank", None))
        if t2 not in rating:
            rating[t2] = seed_rating(getattr(m, "team2_hltv_rank", None))
        for t in (t1, t2):
            now = set(lineups.get((m.match_id, t), []))
            if len(now) < 5:
                continue
            before = last_lineup.get(t)
            changed = 5 - len(now & before) if before else 0
            if cfg.roster_regress and changed >= cfg.roster_min_changes:
                rating[t] = BASE + (rating[t] - BASE) * (1 - cfg.roster_regress * changed / 5)
                played[t] = 0  # new-team boost: let the rating find the new roster's level quickly
            last_lineup[t] = now
        rows.append({"match_id": m.match_id, "team1_elo": rating[t1], "team2_elo": rating[t2]})
        pre_offsets[m.match_id] = (dict(offsets[t1]), dict(offsets[t2]))
        if m.match_id not in maps_by_match:
            continue  # upcoming, or no map data
        for mp in maps_by_match[m.match_id].itertuples(index=False):
            r1, r2 = mp.team1_rounds, mp.team2_rounds
            if pd.isna(r1) or pd.isna(r2) or r1 == r2:
                continue
            e1 = expected(rating[t1], rating[t2])
            s1 = 1.0 if r1 > r2 else 0.0
            margin = abs(r1 - r2) / max(r1 + r2, 1)
            mult = 1.0 + cfg.mov_weight * (margin * 4 - 1) * 0.5  # ~0.75x for 13-11, ~1.3x for 13-2
            k1 = cfg.k * (cfg.new_team_k_boost if played[t1] < cfg.new_team_maps else 1.0) * mult
            k2 = cfg.k * (cfg.new_team_k_boost if played[t2] < cfg.new_team_maps else 1.0) * mult
            name = getattr(mp, "map_name", None)
            if name:  # map offsets use the ratings from before this map
                o1, o2 = offsets[t1][name], offsets[t2][name]
                e_map = expected(rating[t1] + o1, rating[t2] + o2)
                cap = cfg.map_offset_cap
                offsets[t1][name] = max(-cap, min(cap, o1 + cfg.k_map * (s1 - e_map)))
                offsets[t2][name] = max(-cap, min(cap, o2 - cfg.k_map * (s1 - e_map)))
            rating[t1] += k1 * (s1 - e1)
            rating[t2] -= k2 * (s1 - e1)
            played[t1] += 1
            played[t2] += 1
        history[t1].append((int(m.ts), rating[t1]))
        history[t2].append((int(m.ts), rating[t2]))

    return EloResult(pd.DataFrame(rows), dict(rating), dict(history), pre_offsets,
                     {t: dict(o) for t, o in offsets.items()})
