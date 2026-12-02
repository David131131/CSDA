"""Map veto (ban/pick) prediction and map-aware series win probability.

For each match we
  1. learn each team's recent veto habits from the vetoes table (what it bans first,
     what it picks), using only vetoes from before the match;
  2. simulate the veto many times, with choices drawn from those habits and nudged
     by how strong each team is on each map;
  3. combine the per-map win probabilities (team Elo + team-on-map offsets) over the
     simulated map lists into a probability of winning the series.

Outputs per match: P(team1 wins series), and for every map the chance it is played
and team1's chance of winning it.
"""

from __future__ import annotations

import bisect
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import pandas as pd

from csmpa.features.elo import expected

DAY = 86400

# Veto order by format when nothing better is known. 'A' moves first.
DEFAULT_ORDER = {
    1: [("A", "removed"), ("B", "removed"), ("A", "removed"), ("B", "removed"), ("A", "removed"), ("B", "removed")],
    3: [("A", "removed"), ("B", "removed"), ("A", "picked"), ("B", "picked"), ("A", "removed"), ("B", "removed")],
    5: [("A", "removed"), ("B", "removed"), ("A", "picked"), ("B", "picked"), ("A", "picked"), ("B", "picked")],
}


# Valve Major Supplemental Rulebook, Map Pick-Ban. A denotes the first actor.
MAJOR_ORDER = {
    1: [(actor, "removed") for actor in "AABBBA"],
    3: [("A", "removed"), ("B", "removed"), ("A", "picked"), ("B", "picked"),
        ("B", "removed"), ("A", "removed")],
}


@dataclass
class VetoConfig:
    # Published exceptions may override a tournament stage and format.
    stage_orders: dict = field(default_factory=dict, kw_only=True)
    window_days: int = 180    # how far back veto habits are counted
    prior: float = 0.5        # pseudo-count so unseen choices stay possible
    strength_weight: float = 1 / 100  # nudge per Elo point of map advantage (bans avoid weak maps, picks favour strong)
    pool_days: int = 75       # a map is in the active pool if it appeared in a veto this recently
    sims: int = 300


def veto_stage(note):
    text = str(note).lower()
    if "swiss" in text:
        return "swiss"
    if "group" in text:
        return "group"
    if "final" in text or "playoff" in text:
        return "playoffs"
    return "main"


def series_prob_from_maps(map_probs: list[float], best_of: int) -> float:
    """P(team1 wins the series) given team1's win probability on each map in play order."""
    need = best_of // 2 + 1
    # dp[(w, l)] = probability of reaching that score
    dp = {(0, 0): 1.0}
    win = 0.0
    for p in map_probs[:best_of]:
        nxt: dict[tuple[int, int], float] = defaultdict(float)
        for (w, l), pr in dp.items():
            if w == need or l == need:
                continue
            nxt[(w + 1, l)] += pr * p
            nxt[(w, l + 1)] += pr * (1 - p)
        dp = nxt
        win += sum(pr for (w, _), pr in dp.items() if w == need)
        dp = {k: v for k, v in dp.items() if k[0] < need and k[1] < need}
    return win


class VetoModel:
    def __init__(self, vetoes: pd.DataFrame, matches: pd.DataFrame, cfg: VetoConfig | None = None):
        self.cfg = cfg or VetoConfig()
        ts = matches.set_index("match_id")["ts"].to_dict()
        v = vetoes[vetoes.match_id.isin(ts)].copy()
        v["ts"] = v.match_id.map(ts)
        v = v.sort_values(["ts", "match_id", "step"])
        self.event_orders = defaultdict(list)
        if {"event_id", "best_of", "status", "team1_id", "team2_id"} <= set(matches.columns):
            meta = matches.set_index("match_id")
            for mid, steps in v.groupby("match_id", sort=False):
                m = meta.loc[mid]
                moves = steps[steps.action.isin(["picked", "removed"])]
                if (m.status != "finished" or m.best_of not in DEFAULT_ORDER or len(moves) != 6
                        or set(moves.team_id) != {m.team1_id, m.team2_id}
                        or steps["map"].nunique() != 7 or (moves.action == "picked").sum() != m.best_of - 1):
                    continue
                first_team = moves.iloc[0].team_id
                order = tuple(("A" if r.team_id == first_team else "B", r.action) for r in moves.itertuples())
                self.event_orders[m.event_id, veto_stage(m.get("format_note", "")), m.best_of].append((int(m.ts), order))
        # team -> sorted list of (ts, action, map, is_first_ban)
        self.log: dict[int, list[tuple[int, str, str, int]]] = defaultdict(list)
        first_ban_seen: set[tuple[int, int]] = set()
        for r in v.itertuples(index=False):
            if pd.isna(r.team_id) or r.action not in ("removed", "picked"):
                continue
            key = (r.match_id, int(r.team_id))
            first = int(r.action == "removed" and key not in first_ban_seen)
            if r.action == "removed":
                first_ban_seen.add(key)
            self.log[int(r.team_id)].append((int(r.ts), r.action, r.map, first))
        self.map_seen = sorted((int(r.ts), r.map) for r in v.itertuples(index=False))
        self.map_seen_ts = [t for t, _ in self.map_seen]

    def active_pool(self, ts: int) -> list[str]:
        """The seven maps most recently seen in vetoes (handles map pool rotations)."""
        lo = bisect.bisect_left(self.map_seen_ts, ts - self.cfg.pool_days * DAY)
        hi = bisect.bisect_left(self.map_seen_ts, ts)
        last_seen: dict[str, int] = {}
        for t, m in self.map_seen[lo:hi]:
            last_seen[m] = t
        return sorted(sorted(last_seen, key=lambda m: -last_seen[m])[:7])

    def habits(self, team: int, ts: int) -> tuple[Counter, Counter]:
        """(removed counts, picked counts) for a team's vetoes in the window before ts."""
        log = self.log.get(team, [])
        lo = bisect.bisect_left(log, (ts - self.cfg.window_days * DAY,))
        hi = bisect.bisect_left(log, (ts,))
        removed, picked = Counter(), Counter()
        for _, action, mp, first in log[lo:hi]:
            (removed if action == "removed" else picked)[mp] += 1 + first  # first bans say the most
        return removed, picked

    def order_for(self, bo, ts, event_id=None, is_major=False, stage="main"):
        key = (event_id, stage, bo)
        if key in self.cfg.stage_orders:
            return self.cfg.stage_orders[key]
        if is_major and bo in MAJOR_ORDER:
            return MAJOR_ORDER[bo]
        prior = self.event_orders.get(key, [])
        counts = Counter(order for _, order in prior[:bisect.bisect_left(prior, (ts,))])
        return counts.most_common(1)[0][0] if counts else DEFAULT_ORDER[bo]

    def simulate(self, team1: int, team2: int, ts: int, best_of: int | None, elo1: float, elo2: float,
                 off1: dict[str, float], off2: dict[str, float], seed: int = 0,
                 map_prob=None, *, event_id=None, is_major=False, stage="main") -> dict | None:
        """`map_prob(map, pick)` optionally replaces the Elo map probability; pick is +1 if team1 picked
        the map, -1 if team2 did, 0 for the decider."""
        bo = best_of if best_of in DEFAULT_ORDER else 3
        pool = self.active_pool(ts)
        if len(pool) < 7:
            return None  # not enough veto history to know the map pool yet
        cfg, rng = self.cfg, random.Random(seed)
        hab = {team1: self.habits(team1, ts), team2: self.habits(team2, ts)}
        p_map = {m: expected(elo1 + off1.get(m, 0.0), elo2 + off2.get(m, 0.0)) for m in pool}
        adv = {team1: {m: off1.get(m, 0.0) - off2.get(m, 0.0) for m in pool}}
        adv[team2] = {m: -a for m, a in adv[team1].items()}

        order = self.order_for(bo, ts, event_id, is_major, stage)
        played_count: Counter = Counter()
        total = 0.0
        for _ in range(cfg.sims):
            first, second = (team1, team2) if rng.random() < 0.5 else (team2, team1)
            remaining = list(pool)
            picks: list[str] = []
            pickers = []
            for who, action in order:
                team = first if who == "A" else second
                removed, picked = hab[team]
                counts = removed if action == "removed" else picked
                sign = -1 if action == "removed" else 1
                weights = [(counts[m] + cfg.prior) * math.exp(sign * cfg.strength_weight * adv[team][m]) for m in remaining]
                choice = rng.choices(remaining, weights)[0]
                remaining.remove(choice)
                if action == "picked":
                    picks.append(choice)
                    pickers.append(team)
            maps = picks + remaining[:1] if bo > 1 else remaining[:1]
            for m in maps[:bo]:
                played_count[m] += 1
            if map_prob is None:
                probs = [p_map[m] for m in maps]
            else:
                probs = [map_prob(m, (1 if pickers[i] == team1 else -1) if i < len(picks) else 0)
                         for i, m in enumerate(maps)]
            total += series_prob_from_maps(probs, bo)
        return {
            "p_series": total / cfg.sims,
            "maps": sorted(
                ({"map": m, "p_played": played_count[m] / cfg.sims, "p_team1": p_map[m]} for m in pool),
                key=lambda d: -d["p_played"],
            ),
        }
