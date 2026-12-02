"""Build one feature row per match, using only information available before it starts.

Features are written as (team1 - team2) differences, so flipping the two teams
flips the sign of every feature. That lets the model be trained on both
orientations and keeps predictions independent of HLTV's team order.
"""

from __future__ import annotations

import bisect
import re
import sqlite3
from collections import defaultdict

import numpy as np
import pandas as pd

from csmpa.features.elo import EloConfig, compute_elo, expected, series_win_prob
from csmpa.features.players import PlayerSkill
from csmpa.features.veto import VetoModel

DAY = 86400
UNRANKED = 60  # rank used for teams outside the HLTV/VRS lists shown on the match page

# Name, human label (shown on the website), and whether it flips sign with team order.
FEATURES: list[tuple[str, str]] = [
    ("elo_diff", "Elo difference"),
    ("veto_logit", "Map pool and expected veto"),
    ("map_adv", "Strength on the expected maps"),
    ("log_rank_ratio", "HLTV ranking"),
    ("log_vrs_ratio", "Valve (VRS) ranking"),
    ("map_winrate_diff", "Recent form (last 15 maps)"),
    ("player_rating_diff", "Player form (avg rating, last 10 maps)"),
    ("star_diff", "Star player (best long-term skill)"),
    ("depth_diff", "Supporting cast (other four players)"),
    ("weakest_diff", "Weakest link"),
    ("h2h_diff", "Head-to-head (last 12 months)"),
    ("roster_stability_diff", "Roster stability"),
    ("experience_diff", "Big-event experience (last 180 days)"),
    ("rest_days_diff", "Days since last match"),
    ("event_form_diff", "Form at this event"),
    ("round_share_diff", "Share of rounds won (last 30 maps)"),
    ("ct_share_diff", "CT-side round win rate"),
    ("t_share_diff", "T-side round win rate"),
    ("load_7d_diff", "Maps played in the last 7 days"),
    ("standin_diff", "Stand-in"),
    ("awp_skill_diff", "AWPer vs AWPer"),
    ("rifle_skill_diff", "Riflers vs riflers"),
    ("top_rifler_diff", "Best rifler vs best rifler"),
    ("has_awper_diff", "Dedicated AWPer"),
]
FEATURE_NAMES = [f for f, _ in FEATURES]
FEATURE_LABELS = dict(FEATURES)


def load_tables(con: sqlite3.Connection) -> dict[str, pd.DataFrame]:
    q = lambda sql: pd.read_sql_query(sql, con)  # noqa: E731
    return {
        "events": q("SELECT * FROM events"),
        "matches": q("SELECT * FROM matches WHERE team1_id IS NOT NULL AND team2_id IS NOT NULL AND ts IS NOT NULL"),
        "maps": q("SELECT * FROM match_maps WHERE played = 1"),
        "lineups": q("SELECT * FROM lineups"),
        "player_maps": q(
            "SELECT ps.match_id, ps.player_id, ps.team_id, ps.rating, m.ts FROM player_stats ps "
            "JOIN matches m USING (match_id) WHERE ps.mapstats_id != 0 AND ps.rating IS NOT NULL"
        ),
        "teams": q("SELECT * FROM teams"),
        "vetoes": q("SELECT * FROM vetoes"),
        "players": q("SELECT * FROM players"),
        "roles": q("SELECT player_id, awp, igl FROM player_roles")
        if q("SELECT name FROM sqlite_master WHERE name = 'player_roles'").shape[0]
        else pd.DataFrame(columns=["player_id", "awp", "igl"]),
    }


HALVES_RE = re.compile(r"\(\s*(\d+)\s*:\s*(\d+)\s*;\s*(\d+)\s*:\s*(\d+)\s*\)")


def parse_halves(half_scores: str | None, team1_first_side: str | None):
    """'( 10 : 2 ; 3 : 5 )' + 'ct' -> ((t1 CT won, CT played, t1 T won, T played), same for team2), or None."""
    m = HALVES_RE.search(half_scores or "")
    if not m or team1_first_side not in ("ct", "t"):
        return None
    a, b, c, d = map(int, m.groups())  # half 1: team1 a, team2 b; half 2: team1 c, team2 d
    h1, h2 = a + b, c + d
    if team1_first_side == "ct":
        t1 = (a, h1, c, h2)   # CT won, CT played, T won, T played
        t2 = (d, h2, b, h1)
    else:
        t1 = (c, h2, a, h1)
        t2 = (b, h1, d, h2)
    return t1, t2


def _stage_flags(note: str) -> tuple[int, int]:
    note = (note or "").lower()
    playoff = int(bool(re.search(r"grand final|semi-final|quarter-final|playoff|final\b", note)) and "group" not in note
                  and "upper bracket" not in note and "lower bracket" not in note)
    standin_text = note.count("substitutes")
    return playoff, standin_text


def fill_missing_lineups(matches: pd.DataFrame, lineups: dict) -> None:
    """HLTV lists lineups for upcoming matches only shortly before they start. Until then, assume each team
    plays with the lineup of its most recent earlier match, so player features are not silently zero."""
    last: dict[int, list[int]] = {}
    for m in matches.itertuples(index=False):  # sorted by time
        for team in (m.team1_id, m.team2_id):
            key = (m.match_id, team)
            if lineups.get(key):
                last[team] = lineups[key]
            elif team in last:
                lineups[key] = last[team]


def build_features(tables: dict[str, pd.DataFrame], elo_cfg: EloConfig | None = None) -> tuple[pd.DataFrame, object]:
    """Return (features DataFrame, EloResult). One row per match, finished or upcoming."""
    matches = tables["matches"].sort_values(["ts", "match_id"]).reset_index(drop=True)
    maps = tables["maps"]
    roster = tables["lineups"].groupby(["match_id", "team_id"])["player_id"].apply(list).to_dict()
    elo = compute_elo(matches, maps, elo_cfg, roster)
    df = matches.merge(elo.pre_match, on="match_id", how="left")
    events = tables["events"].set_index("event_id")
    veto_model = VetoModel(tables["vetoes"], matches)
    veto_out: dict[int, dict | None] = {}

    # --- map results per team in time order: team -> [(ts, won)]
    map_log: dict[int, list[tuple[int, int]]] = defaultdict(list)
    info = {m.match_id: (m.ts, m.team1_id, m.team2_id) for m in matches.itertuples(index=False)}
    for mp in maps.itertuples(index=False):
        if mp.match_id not in info or pd.isna(mp.team1_rounds) or pd.isna(mp.team2_rounds):
            continue
        ts, t1, t2 = info[mp.match_id]
        won1 = int(mp.team1_rounds > mp.team2_rounds)
        map_log[t1].append((ts, won1))
        map_log[t2].append((ts, 1 - won1))
    for log in map_log.values():
        log.sort()

    # --- round-level log per team: team -> [(ts, rounds won, rounds played, ct won, ct played, t won, t played)]
    round_log: dict[int, list[tuple]] = defaultdict(list)
    for mp in maps.itertuples(index=False):
        if mp.match_id not in info or pd.isna(mp.team1_rounds) or pd.isna(mp.team2_rounds):
            continue
        ts, t1, t2 = info[mp.match_id]
        sides = parse_halves(mp.half_scores, mp.team1_first_side)
        r1, r2 = int(mp.team1_rounds), int(mp.team2_rounds)
        s1, s2 = sides if sides else ((0, 0, 0, 0), (0, 0, 0, 0))
        round_log[t1].append((ts, r1, r1 + r2, *s1))
        round_log[t2].append((ts, r2, r1 + r2, *s2))
    for log in round_log.values():
        log.sort()

    def round_stats(team, ts, n=30):
        """Smoothed shares of rounds won overall, on CT and on T over the last n maps."""
        past = prior(round_log.get(team, []), ts)[-n:]
        tot = np.sum([x[1:] for x in past], axis=0) if past else np.zeros(6)
        share = lambda won, played: (won + 10) / (played + 20)  # noqa: E731  shrink toward 50%
        return share(tot[0], tot[1]), share(tot[2], tot[3]), share(tot[4], tot[5])

    # --- player map ratings in time order: player -> ts list, rating list
    opp_elo = {}
    for r in df.itertuples(index=False):
        opp_elo[(r.match_id, r.team1_id)] = r.team2_elo
        opp_elo[(r.match_id, r.team2_id)] = r.team1_elo
    skill = PlayerSkill(tables["player_maps"], opp_elo)

    pm = tables["player_maps"].sort_values("ts")
    p_ts: dict[int, list[int]] = defaultdict(list)
    p_rt: dict[int, list[float]] = defaultdict(list)
    for r in pm.itertuples(index=False):
        p_ts[r.player_id].append(r.ts)
        p_rt[r.player_id].append(r.rating)

    lineups = tables["lineups"].groupby(["match_id", "team_id"])["player_id"].apply(list).to_dict()
    fill_missing_lineups(matches, lineups)

    # --- match log per team: team -> [(ts, match_id, opponent, won)]
    team_matches: dict[int, list[tuple[int, int, int, int | None]]] = defaultdict(list)
    for m in matches.itertuples(index=False):
        w1 = None if pd.isna(m.winner_id) else int(m.winner_id == m.team1_id)
        team_matches[m.team1_id].append((m.ts, m.match_id, m.team2_id, w1))
        team_matches[m.team2_id].append((m.ts, m.match_id, m.team1_id, None if w1 is None else 1 - w1))

    def prior(log, ts):
        return log[: bisect.bisect_left(log, (ts,))]

    def map_winrate(team, ts, n=15):
        past = prior(map_log.get(team, []), ts)[-n:]
        return (sum(w for _, w in past) + 1) / (len(past) + 2)  # Laplace smoothing toward 50%

    def player_form(match_id, team, ts, n=10):
        vals = []
        for pid in lineups.get((match_id, team), []):
            i = bisect.bisect_left(p_ts.get(pid, []), ts)
            recent = p_rt.get(pid, [])[max(0, i - n): i]
            if recent:
                vals.append(np.mean(recent))
        return float(np.mean(vals)) if vals else 1.0

    def h2h(team, opp, ts):
        past = [x for x in prior(team_matches[team], ts) if x[2] == opp and x[0] >= ts - 365 * DAY and x[3] is not None]
        return sum(x[3] for x in past) - sum(1 - x[3] for x in past), len(past)

    def roster_stability(match_id, team, ts):
        """Share of today's lineup that also played the team's previous 3 matches."""
        now = set(lineups.get((match_id, team), []))
        prev = [x[1] for x in prior(team_matches[team], ts)][-3:]
        if not now or not prev:
            return 0.6
        overlap = [len(now & set(lineups.get((pmid, team), []))) / 5 for pmid in prev]
        return float(np.mean(overlap))

    def experience(team, ts):
        return len([x for x in prior(team_matches[team], ts) if x[0] >= ts - 180 * DAY])

    def rest_days(team, ts):
        past = prior(team_matches[team], ts)
        return min((ts - past[-1][0]) / DAY, 30.0) if past else 30.0

    event_of = matches.set_index("match_id")["event_id"].to_dict()

    def event_form(team, event_id, ts):
        """Series wins minus losses earlier in the same event (momentum)."""
        past = [x for x in prior(team_matches[team], ts) if event_of.get(x[1]) == event_id and x[3] is not None]
        return sum(1 if x[3] else -1 for x in past)

    def load_7d(team, ts):
        log = map_log.get(team, [])
        return bisect.bisect_left(log, (ts,)) - bisect.bisect_left(log, (ts - 7 * DAY,))

    # HLTV shows a VRS rank on the match page that is recomputed daily and can already include
    # results from the match day itself. To stay leak-free we use the VRS rank shown on the
    # team's most recent match from an earlier calendar day.
    vrs_log: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for m in matches.itertuples(index=False):
        day = int(m.ts) // DAY
        for t, v in ((m.team1_id, m.team1_vrs_rank), (m.team2_id, m.team2_vrs_rank)):
            if not pd.isna(v):
                vrs_log[t].append((day, float(v)))

    def lagged_vrs(team, ts):
        log = vrs_log.get(team, [])
        i = bisect.bisect_left(log, (int(ts) // DAY,))
        return log[i - 1][1] if i else None

    roles = tables.get("roles")
    awpers = set(roles[roles.awp == 1].player_id) if roles is not None and len(roles) else set()

    def role_profile(lineup, ts):
        """(AWPer skill, mean rifler skill, best rifler skill, has AWPer) from our own historical ratings.
        Roles come from HLTV's current labels; players without one are riflers."""
        if not lineup:
            return 1.0, 1.0, 1.0, 0
        sk = {pid: skill.skill(pid, ts)[0] for pid in lineup}
        awp = [pid for pid in lineup if pid in awpers]
        awp_pid = max(awp, key=sk.get) if awp else None
        rifles = [v for pid, v in sk.items() if pid != awp_pid]
        return (sk[awp_pid] if awp_pid else float(np.mean(rifles)), float(np.mean(rifles)), max(rifles),
                int(awp_pid is not None))

    def role_matchup(l1, l2, ts):
        a, b = role_profile(l1, ts), role_profile(l2, ts)
        return {"awp_skill_diff": a[0] - b[0], "rifle_skill_diff": a[1] - b[1], "top_rifler_diff": a[2] - b[2],
                "has_awper_diff": a[3] - b[3]}

    rows = []
    for m in df.itertuples(index=False):
        t1, t2, ts = m.team1_id, m.team2_id, m.ts
        r1 = m.team1_hltv_rank if not pd.isna(m.team1_hltv_rank) else UNRANKED
        r2 = m.team2_hltv_rank if not pd.isna(m.team2_hltv_rank) else UNRANKED
        v1 = lagged_vrs(t1, ts) or r1
        v2 = lagged_vrs(t2, ts) or r2
        h_diff, h_n = h2h(t1, t2, ts)
        playoff, subs = _stage_flags(m.format_note)
        # Stand-ins: lineup of fewer than 5 known regulars is hard to detect reliably, so use the
        # HLTV note ("X substitutes Y"); it does not say which team, so attribute by lineup overlap.
        st1 = st2 = 0
        if subs:
            s1, s2 = roster_stability(m.match_id, t1, ts), roster_stability(m.match_id, t2, ts)
            st1, st2 = (1, 0) if s1 < s2 else (0, 1) if s2 < s1 else (0, 0)
        ev = events.loc[m.event_id] if m.event_id in events.index else None
        prof1 = skill.team_profile(lineups.get((m.match_id, t1), []), ts)
        prof2 = skill.team_profile(lineups.get((m.match_id, t2), []), ts)
        off1, off2 = elo.pre_match_offsets.get(m.match_id, ({}, {}))
        sim = veto_model.simulate(t1, t2, ts, None if pd.isna(m.best_of) else int(m.best_of), m.team1_elo, m.team2_elo,
                                  off1, off2, seed=int(m.match_id))
        veto_out[m.match_id] = sim
        bo = 3 if pd.isna(m.best_of) else int(m.best_of)
        p_series = sim["p_series"] if sim else series_win_prob(expected(m.team1_elo, m.team2_elo), bo)
        p_series = min(max(p_series, 1e-4), 1 - 1e-4)
        map_adv = sum(d["p_played"] * (off1.get(d["map"], 0.0) - off2.get(d["map"], 0.0)) for d in sim["maps"]) / bo if sim else 0.0
        rows.append(
            {
                "match_id": m.match_id,
                "ts": ts,
                "event_id": m.event_id,
                "is_s_tier": int(ev["is_s_tier"]) if ev is not None and not pd.isna(ev["is_s_tier"]) else 0,
                "status": m.status,
                "best_of": m.best_of,
                "lan": m.lan,
                "playoff": playoff,
                "team1_id": t1,
                "team2_id": t2,
                "team1_elo": m.team1_elo,
                "team2_elo": m.team2_elo,
                "team1_hltv_rank": r1,
                "team2_hltv_rank": r2,
                "y": None if pd.isna(m.winner_id) else int(m.winner_id == t1),
                "elo_diff": m.team1_elo - m.team2_elo,
                "veto_logit": float(np.log(p_series / (1 - p_series))),
                "map_adv": map_adv,
                "log_rank_ratio": np.log(r2) - np.log(r1),
                "log_vrs_ratio": np.log(v2) - np.log(v1),
                "map_winrate_diff": map_winrate(t1, ts) - map_winrate(t2, ts),
                "player_rating_diff": player_form(m.match_id, t1, ts) - player_form(m.match_id, t2, ts),
                "star_diff": prof1["star"] - prof2["star"],
                "depth_diff": prof1["depth"] - prof2["depth"],
                "weakest_diff": prof1["weakest"] - prof2["weakest"],
                "h2h_diff": h_diff,
                "h2h_n": h_n,
                "roster_stability_diff": roster_stability(m.match_id, t1, ts) - roster_stability(m.match_id, t2, ts),
                "experience_diff": experience(t1, ts) - experience(t2, ts),
                "rest_days_diff": rest_days(t1, ts) - rest_days(t2, ts),
                "standin_diff": st1 - st2,
                "event_form_diff": event_form(t1, m.event_id, ts) - event_form(t2, m.event_id, ts),
                **dict(zip(("round_share_diff", "ct_share_diff", "t_share_diff"),
                           np.subtract(round_stats(t1, ts), round_stats(t2, ts)))),
                "load_7d_diff": load_7d(t1, ts) - load_7d(t2, ts),
                **role_matchup(lineups.get((m.match_id, t1), []), lineups.get((m.match_id, t2), []), ts),
            }
        )
    elo.veto = veto_out  # per-match simulated veto, used by the export
    elo.skill = skill    # player skill model, used by the export
    return pd.DataFrame(rows), elo
