"""Long-term individual skill for every player, and team features built from it.

A player's skill is an exponentially weighted average of their per-map kill/death form,
  * adjusted for opponent strength: a 1.10 against a top team is worth more than a
    1.10 against a weak one;
  * shrunk toward an average player (1.00) when there are few maps, so one great
    event does not make someone a star.

Only maps played before the match count. From the five players in today's lineup
we take the star (best skill), depth (mean of the other four) and the weakest link.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
import pandas as pd

AVERAGE = 1.0


@dataclass
class SkillConfig:
    half_life_maps: float = 25.0   # a map 25 maps ago counts half as much as the latest one
    max_maps: int = 80
    shrink_maps: float = 8.0       # pseudo-maps of an average player added to every estimate
    opp_adjust: float = 0.10       # rating bonus per 100 Elo the opponent is above 1500


class PlayerSkill:
    def __init__(self, player_maps: pd.DataFrame, opp_elo: dict[tuple[int, int], float], cfg: SkillConfig | None = None):
        """`player_maps`: match_id, player_id, team_id, form, ts (one row per player per map).
        `opp_elo`: (match_id, team_id) -> pre-match Elo of that team's opponent."""
        self.cfg = cfg or SkillConfig()
        self.ts: dict[int, list[int]] = defaultdict(list)
        self.val: dict[int, list[float]] = defaultdict(list)
        for r in player_maps.sort_values("ts", kind="stable").itertuples(index=False):
            opp = opp_elo.get((r.match_id, r.team_id), 1500.0)
            self.ts[r.player_id].append(int(r.ts))
            self.val[r.player_id].append(float(r.form) + self.cfg.opp_adjust * (opp - 1500.0) / 100.0)
        self.decay = 0.5 ** (1.0 / self.cfg.half_life_maps)

    def skill(self, player_id: int, ts: int) -> tuple[float, int]:
        """(skill estimate, number of maps it is based on) using maps strictly before ts."""
        i = bisect.bisect_left(self.ts.get(player_id, []), ts)
        vals = self.val.get(player_id, [])[max(0, i - self.cfg.max_maps): i]
        if not vals:
            return AVERAGE - 0.03, 0  # unknown players are usually slightly below the S-tier average
        w = self.decay ** np.arange(len(vals))[::-1]
        est = (np.dot(w, vals) + self.cfg.shrink_maps * AVERAGE) / (w.sum() + self.cfg.shrink_maps)
        return float(est), len(vals)

    def team_profile(self, lineup: list[int], ts: int) -> dict:
        skills = sorted((self.skill(p, ts)[0] for p in lineup), reverse=True)
        if not skills:
            return {"star": AVERAGE, "depth": AVERAGE, "weakest": AVERAGE}
        return {
            "star": skills[0],
            "depth": float(np.mean(skills[1:])) if len(skills) > 1 else skills[0],
            "weakest": skills[-1],
        }
