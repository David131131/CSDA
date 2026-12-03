"""Paired pre-match trial of the match model with an additional VRS feature."""

import numpy as np
import pandas as pd

from csmpa.model.protocol import DEVELOPMENT_END
from csmpa.model.train import MODEL_FEATURES, fit_final, metrics

REVISION = "ensemble-kd-vrs90-v1"
FEATURE = "prior_vrs_log_ratio"
FEATURES = [*MODEL_FEATURES, FEATURE]
MAX_AGE_DAYS = 90
DAY = 86400


def rank_features(matches):
    """Use both teams' most recent finished-match VRS observations from an earlier UTC day."""
    latest = {}
    rows = {}
    for day, batch in matches.sort_values(["ts", "match_id"]).groupby(matches.ts // DAY):
        for m in batch.itertuples(index=False):
            pair = [latest.get(team) for team in (m.team1_id, m.team2_id)]
            fresh = all(rank is not None and day - rank["day"] <= MAX_AGE_DAYS for rank in pair)
            gap = float(np.log(pair[1]["rank"] / pair[0]["rank"])) if fresh else 0.0
            rows[m.match_id] = {"gap": gap, "observations": pair, "used": fresh}
        for m in batch[batch.status == "finished"].itertuples(index=False):
            for team, rank in ((m.team1_id, m.team1_vrs_rank), (m.team2_id, m.team2_vrs_rank)):
                if pd.notna(rank) and rank > 0:
                    latest[team] = {"rank": int(rank), "day": int(day), "match_id": int(m.match_id)}
    return rows


def fit_trial(feats, observations):
    rows = feats.assign(**{FEATURE: feats.match_id.map(lambda mid: observations[mid]["gap"])})
    return rows, fit_final(rows, columns=FEATURES)


def grade_trial(finished, snapshots):
    """Grade the two versions from the same verified deployment for each match."""
    outcomes = []
    for s in snapshots:
        if s["match_id"] not in finished.index:
            continue
        match = finished.loc[s["match_id"]]
        if match.ts < DEVELOPMENT_END:
            continue
        trial = s["inputs"]["challenger"]
        y = int(match.y) if s["team1_id"] == match.team1_id else 1 - int(match.y)
        outcomes.append((y, s["p_team1"], trial["p_team1"], trial["vrs"]["used"]))
    report = {"revision": REVISION, "n": len(outcomes)}
    if outcomes:
        y, base, candidate, used = np.array(outcomes).T
        report.update(current=metrics(y, base), candidate=metrics(y, candidate), vrs_covered=int(used.sum()))
    return report
