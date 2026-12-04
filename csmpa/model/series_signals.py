"""Prior-day HLTV rank and slow, fast, and LAN-specific BO3/BO5 Elo."""
from collections import defaultdict
from math import log

import numpy as np
import pandas as pd

from csmpa.features.elo import expected

DAY = 86400
SIGNALS = ("prior_hltv_ratio", "series_elo_slow", "series_elo_fast", "series_elo_lan")


def build_signals(matches, features, lineups):
    ordered = matches.merge(features[["extended"]], left_on="match_id", right_index=True)
    ordered = ordered.sort_values(["ts", "match_id"])
    ratings = [{}, {}, {}]
    speeds = np.array([16.0, 36.0, 24.0])
    last_played, last_rank, last_roster = {}, {}, {}
    outputs = []
    for day, batch in ordered.groupby(ordered.ts // DAY):
        before_day = {}
        for team in set(batch.team1_id) | set(batch.team2_id):
            inactive_days = max(0, day - last_played.get(team, day) - 45)
            current = np.array([state.get(team, 1450.0) for state in ratings])
            before_day[team] = 1450 + 0.5 ** (inactive_days / 180) * (current - 1450)
        deltas = defaultdict(lambda: np.zeros(3))
        roster_adjustments, rosters, ranks = {}, {}, {}
        for match in batch.itertuples(index=False):
            first, second = match.team1_id, match.team2_id
            ranks_before = [last_rank.get(team) for team in (first, second)]
            covered = all(rank is not None and day - rank[0] <= 75 for rank in ranks_before)
            hltv = log(ranks_before[1][1] / ranks_before[0][1]) if covered else 0.0
            pre_match = []
            for team in (first, second):
                current_roster = set(lineups.get((match.match_id, team), ()))
                previous_roster = last_roster.get(team, current_roster)
                retained = len(current_roster & previous_roster)
                current = before_day[team].copy()
                if len(current_roster) == len(previous_roster) == 5 and retained <= 3:
                    current[1:] = 1450 + (current[1:] - 1450) * (0.65 + 0.07 * retained)
                pre_match.append(current)
            outputs.append((match.match_id, hltv, *(pre_match[0] - pre_match[1])))
            if match.status != "finished" or match.best_of not in (3, 5) or pd.isna(match.winner_id):
                continue

            predicted = np.array([expected(a, b) for a, b in zip(*pre_match)])
            result = float(match.winner_id == first)
            update = (result - predicted) * speeds * (0.5 if match.extended else 1.0)
            if match.lan != 1:
                update[2] = 0.0
            sides = ((first, pre_match[0], update, match.team1_hltv_rank),
                     (second, pre_match[1], -update, match.team2_hltv_rank))
            for team, current, delta, rank in sides:
                roster_adjustments.setdefault(team, current - before_day[team])
                deltas[team] += delta
                lineup = lineups.get((match.match_id, team), ())
                if len(lineup) == 5:
                    rosters[team] = set(lineup)
                if pd.notna(rank) and rank > 0:
                    ranks[team] = (day, rank)

        # Same-day results never update another forecast from this batch.
        for team, change in deltas.items():
            for state, new in zip(ratings, before_day[team] + roster_adjustments[team] + change):
                state[team] = new
            last_played[team] = day
        last_roster.update(rosters)
        last_rank.update(ranks)
    return pd.DataFrame(outputs, columns=["match_id", *SIGNALS]).set_index("match_id")
