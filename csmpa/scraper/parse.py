"""HTML parsers for the HLTV pages the project uses.

Every function takes raw HTML and returns plain dicts/lists, so the parsers can
be tested offline against saved pages in tests/fixtures.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

ID_RE = {
    "team": re.compile(r"/team/(\d+)/"),
    "player": re.compile(r"/player/(\d+)/"),
    "event": re.compile(r"/events/(\d+)/"),
    "match": re.compile(r"/matches/(\d+)/"),
    "mapstats": re.compile(r"/mapstatsid/(\d+)/"),
}


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def _id(kind: str, href: str | None) -> int | None:
    if not href:
        return None
    m = ID_RE[kind].search(href)
    return int(m.group(1)) if m else None


def _text(el: Tag | None) -> str:
    return el.get_text(" ", strip=True) if el else ""


def _money(text: str) -> int | None:
    """'$1,250,000' -> 1250000. Text without a dollar sign (e.g. '2' qualifying spots) -> None."""
    if "$" not in (text or ""):
        return None
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None


def _num(text: str) -> float | None:
    m = re.search(r"[-+]?\d+(?:\.\d+)?", text or "")
    return float(m.group(0)) if m else None


def _unix(el: Tag | None) -> int | None:
    """HLTV stores timestamps as epoch milliseconds in data-unix; return seconds."""
    if el is None or not el.get("data-unix"):
        return None
    return int(el["data-unix"]) // 1000


# --------------------------------------------------------------------------- events


def parse_events_archive(html: str, event_type: str) -> list[dict]:
    """Rows of /events/archive?..."""
    out = []
    for a in _soup(html).select("a.small-event"):
        cells = a.select("tr:first-child td.col-value")
        dates = a.select("[data-unix]")
        out.append(
            {
                "event_id": _id("event", a.get("href")),
                "slug": a["href"].rstrip("/").split("/")[-1],
                "name": _text(a.select_one(".event-col .text-ellipsis")),
                "n_teams": int(_num(_text(cells[1])) or 0) if len(cells) > 1 else None,
                "prize_usd": _money(cells[2].get("title") or _text(cells[2])) if len(cells) > 2 else None,
                "event_type": event_type,
                "location": _text(a.select_one(".smallCountry .col-desc")).rstrip(" |"),
                "start_ts": _unix(dates[0]) if dates else None,
                "end_ts": _unix(dates[-1]) if dates else None,
            }
        )
    return out


def parse_event_page(html: str, event_id: int) -> dict:
    """An /events/{id}/{slug} page: used for upcoming events not yet in the archive."""
    s = _soup(html)
    info = s.select_one("table.info")
    dates = info.select("[data-unix]") if info else []
    return {
        "event_id": event_id,
        "name": _text(s.select_one(".event-hub-title")) or _text(s.select_one("h1")),
        "prize_usd": _money(info.select_one(".prizepool").get("title", "")) if info and info.select_one(".prizepool") else None,
        "n_teams": int(_num(_text(info.select_one(".teamsNumber"))) or 0) if info else None,
        "location": _text(info.select_one(".location")) if info else "",
        "start_ts": _unix(dates[0]) if dates else None,
        "end_ts": _unix(dates[-1]) if dates else None,
    }


def parse_pagination(html: str) -> tuple[int, int, int] | None:
    """'1 - 100 of 230' -> (1, 100, 230)."""
    el = _soup(html).select_one(".pagination-data")
    nums = re.findall(r"\d+", _text(el))
    return tuple(int(n) for n in nums[:3]) if len(nums) >= 3 else None  # type: ignore[return-value]


# --------------------------------------------------------------------------- results


def parse_results_list(html: str) -> list[dict]:
    """Match links on a /results?event=... page (deduplicated, in page order)."""
    seen, out = set(), []
    for con in _soup(html).select(".result-con"):
        a = con.select_one("a[href^='/matches/']")
        mid = _id("match", a.get("href") if a else None)
        if mid is None or mid in seen:
            continue
        seen.add(mid)
        out.append({"match_id": mid, "url": a["href"], "ts": (int(con["data-zonedgrouping-entry-unix"]) // 1000) if con.get("data-zonedgrouping-entry-unix") else None})
    return out


# --------------------------------------------------------------------------- match page

VETO_RE = re.compile(r"^\d+\.\s+(?P<team>.+?)\s+(?P<action>removed|picked)\s+(?P<map>.+)$")
LEFT_RE = re.compile(r"^\d+\.\s+(?P<map>.+?)\s+was left over$")


def parse_match_page(html: str, match_id: int) -> dict:
    s = _soup(html)
    box = s.select_one(".teamsBox")
    if box is None:
        raise ValueError(f"Match {match_id} page is missing the teams box")
    teams = []
    for side in box.select(".team"):
        link = side.select_one("a[href^='/team/']")
        score_el = side.select_one(".won, .lost, .tie")
        teams.append(
            {
                "team_id": _id("team", link.get("href") if link else None),
                "name": _text(side.select_one(".teamName")),
                "score": int(_num(_text(score_el))) if score_el and _num(_text(score_el)) is not None else None,
            }
        )
    while len(teams) < 2:
        teams.append({"team_id": None, "name": "TBD", "score": None})
    t1, t2 = teams[0], teams[1]

    event_link = box.select_one(".timeAndEvent .event a")
    countdown = _text(box.select_one(".countdown"))
    status = "finished" if "Match over" in countdown else ("live" if "LIVE" in countdown.upper() else "upcoming")
    if box.select_one(".won") is None and status == "finished":
        status = "finished"  # draws/forfeits keep 'finished'

    veto_boxes = s.select(".veto-box")
    format_text = ""
    veto = []
    for vb in veto_boxes:
        lines = [_text(d) for d in vb.select(".padding > div")]
        if lines and any(VETO_RE.match(l) or LEFT_RE.match(l) for l in lines):
            for step, line in enumerate(lines, start=1):
                if m := VETO_RE.match(line):
                    veto.append({"step": step, "team_name": m["team"], "action": m["action"], "map": m["map"]})
                elif m := LEFT_RE.match(line):
                    veto.append({"step": step, "team_name": None, "action": "left_over", "map": m["map"]})
        else:
            format_text += " " + _text(vb)
    # Upcoming pages add HLTV's own veto-prediction widget inside a veto box; the format line
    # itself always sits in .preformatted-text, so prefer that when it is there.
    pre = s.select(".veto-box .preformatted-text")
    if pre:
        format_text = " ".join(_text(p) for p in pre)
    format_text = re.sub(r"\s+", " ", format_text).strip()
    bo = re.search(r"Best of (\d+)", format_text)
    name_to_id = {t1["name"]: t1["team_id"], t2["name"]: t2["team_id"]}
    for v in veto:
        v["team_id"] = name_to_id.get(v.pop("team_name"))

    maps = []
    for order, mh in enumerate(s.select(".mapholder"), start=1):
        played = mh.select_one(".results.played") is not None
        left = mh.select_one(".results-left")
        right = mh.select_one(".results-right")
        r1 = _num(_text(left.select_one(".results-team-score"))) if left else None
        r2 = _num(_text(right.select_one(".results-team-score"))) if right else None
        picked_by = None
        if left is not None and "pick" in left.get("class", []):
            picked_by = t1["team_id"]
        elif right is not None and "pick" in right.get("class", []):
            picked_by = t2["team_id"]
        stats_link = mh.select_one("a.results-stats")
        halves = _text(mh.select_one(".results-center-half-score"))
        first_side = None
        first_half = mh.select_one(".results-center-half-score span.ct, .results-center-half-score span.t")
        if first_half is not None:
            first_side = "ct" if "ct" in first_half.get("class", []) else "t"
        maps.append(
            {
                "map_order": order,
                "map_name": _text(mh.select_one(".mapname")),
                "played": played,
                "mapstats_id": _id("mapstats", stats_link.get("href") if stats_link else None),
                "team1_rounds": int(r1) if r1 is not None else None,
                "team2_rounds": int(r2) if r2 is not None else None,
                "picked_by": picked_by,
                "team1_first_side": first_side,
                "half_scores": halves,
            }
        )

    lineups, ranks = [], {}
    for lu in s.select(".lineups .lineup"):
        team_id = _id("team", (lu.select_one(".box-headline a[href^='/team/']") or {}).get("href"))
        hltv = lu.select_one(".hltv-ranking")
        vrs = lu.select_one(".vrs-ranking")
        ranks[team_id] = {
            "hltv_rank": int(_num(_text(hltv).replace("HLTV:", ""))) if hltv and _num(_text(hltv).replace("HLTV:", "")) else None,
            "vrs_rank": int(_num(_text(vrs).replace("VRS:", ""))) if vrs and _num(_text(vrs).replace("VRS:", "")) else None,
        }
        seen = set()
        for a in lu.select(".players a[href^='/player/']"):
            pid = _id("player", a["href"])
            if pid and pid not in seen:
                seen.add(pid)
                lineups.append({"team_id": team_id, "player_id": pid, "nick": a["href"].rstrip("/").split("/")[-1]})

    player_stats = []
    for content in s.select(".stats-content"):
        cid = content.get("id", "")
        mapstats_id = None if cid.startswith("all") else int(cid.split("-")[0]) if cid.split("-")[0].isdigit() else None
        for table in content.select("table.totalstats"):
            player_stats.extend(_parse_stats_table(table, match_id, mapstats_id))

    winner = None
    if t1["score"] is not None and t2["score"] is not None and t1["score"] != t2["score"] and status == "finished":
        winner = t1["team_id"] if t1["score"] > t2["score"] else t2["team_id"]

    return {
        "match": {
            "match_id": match_id,
            "event_id": _id("event", event_link.get("href") if event_link else None),
            "ts": _unix(box.select_one(".timeAndEvent .time")),
            "team1_id": t1["team_id"],
            "team2_id": t2["team_id"],
            "team1_name": t1["name"],
            "team2_name": t2["name"],
            "team1_score": t1["score"],
            "team2_score": t2["score"],
            "winner_id": winner,
            "best_of": int(bo.group(1)) if bo else None,
            "lan": "(LAN)" in format_text,
            "format_note": format_text,
            "status": status,
            "team1_hltv_rank": ranks.get(t1["team_id"], {}).get("hltv_rank"),
            "team2_hltv_rank": ranks.get(t2["team_id"], {}).get("hltv_rank"),
            "team1_vrs_rank": ranks.get(t1["team_id"], {}).get("vrs_rank"),
            "team2_vrs_rank": ranks.get(t2["team_id"], {}).get("vrs_rank"),
        },
        "veto": veto,
        "maps": maps,
        "lineups": lineups,
        "player_stats": player_stats,
    }


STAT_COLUMNS = {"kd": "kd", "plus-minus": None, "roundSwing": "swing", "adr": "adr", "kast": "kast", "rating": "rating"}


def _parse_stats_table(table: Tag, match_id: int, mapstats_id: int | None) -> list[dict]:
    rows = table.select("tr")
    if not rows:
        return []
    header = rows[0]
    team_id = _id("team", (header.select_one("a[href^='/team/']") or {}).get("href"))
    rating_version = _text(header.select_one(".ratingDesc")) or None
    out = []
    for tr in rows[1:]:
        link = tr.select_one("a[href^='/player/']")
        if not link:
            continue
        rec = {
            "match_id": match_id,
            "mapstats_id": mapstats_id,
            "team_id": team_id,
            "player_id": _id("player", link["href"]),
            "nick": _text(tr.select_one(".player-nick")) or link["href"].rstrip("/").split("/")[-1],
            "rating_version": rating_version,
        }
        for td in tr.select("td"):
            classes = td.get("class", [])
            if "eco-adjusted-data" in classes or "players" in classes:
                continue
            for cls, key in STAT_COLUMNS.items():
                if cls in classes and key:
                    raw = _text(td)
                    if key == "kd":
                        m = re.match(r"(\d+)\s*-\s*(\d+)", raw)
                        rec["kills"], rec["deaths"] = (int(m[1]), int(m[2])) if m else (None, None)
                    else:
                        rec[key] = _num(raw)
        out.append(rec)
    return out


# --------------------------------------------------------------------------- upcoming


def parse_upcoming_matches(html: str, *, include_live: bool = False) -> list[dict]:
    """Matches on /matches with both teams known, optionally including live matches."""
    out, seen = [], set()
    for w in _soup(html).select(".match-wrapper"):
        live = w.get("live") == "true"
        mid = w.get("data-match-id")
        if (live and not include_live) or not (mid and w.get("team1") and w.get("team2")) or mid in seen:
            continue
        link = w.select_one("a[href^='/matches/']")
        if not link:
            continue
        seen.add(mid)
        meta = [_text(m) for m in w.select(".match-meta")]
        bo = next((int(m[2:]) for m in meta if re.fullmatch(r"bo\d", m)), None)
        out.append(
            {
                "match_id": int(mid),
                "live": live,
                "event_id": int(w["data-event-id"]) if w.get("data-event-id") else None,
                "team1_id": int(w["team1"]),
                "team2_id": int(w["team2"]),
                "ts": _unix(w.select_one(".match-time")),
                "lan": w.get("lan") == "true",
                "best_of": bo,
                "url": link["href"] if link else None,
            }
        )
    return out


def _pills(el: Tag | None) -> tuple[int, int]:
    pills = el.select(".role-pill") if el else []
    classes = " ".join(" ".join(p.get("class", [])) for p in pills)
    return int("role-pill--awp" in classes), int("role-pill--igl" in classes)


def parse_player_page(html: str, player_id: int) -> list[dict]:
    """Roles from a player profile: the player's own pills and attributes, plus the role pills shown
    on the current teammates' cards. Players without a pill are riflers."""
    soup = _soup(html)
    own = soup.select_one(".player-summary-stat-box-left-banner-wrapper") or soup.select_one(".playerContainer")
    awp, igl = _pills(own)
    attrs = {}
    for top in soup.select(".player-stat-top"):
        label, val = _text(top.find("b")), top.select_one(".statsVal b")
        if label and val is not None:
            attrs[label.lower()] = _num(_text(val))
    rows = [{"player_id": player_id, "awp": awp, "igl": igl, "sniping": attrs.get("sniping"), "from_page": player_id}]
    for card in soup.select("a.teammate"):
        pid = _id("player", card.get("href"))
        if pid and pid != player_id:
            t_awp, t_igl = _pills(card.select_one(".teammate-banner"))
            rows.append({"player_id": pid, "awp": t_awp, "igl": t_igl, "sniping": None, "from_page": player_id})
    return rows
