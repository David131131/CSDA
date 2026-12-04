"""Read the first published Valve global standings and match them to known rosters."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unicodedata

SOURCE = "https://github.com/ValveSoftware/counter-strike_regional_standings.git"
DAY = 86400
FEATURE = "valve_points_diff"
GLOBAL_TABLE = re.compile(r"live/\d{4}/standings_global_(\d{4}_\d{2}_\d{2})\.md")
EPOCH = date(1970, 1, 1)


def _nickname(value):
    return "".join(c for c in unicodedata.normalize("NFKC", str(value)).casefold() if c.isalnum())


def _roster_points(nicks, rows, roster_index):
    if len(nicks) < 3:
        return None
    matches = Counter(index for nick in nicks for index in roster_index.get(nick, ()))
    best = matches.most_common(2)
    if not best or best[0][1] < 3 or (len(best) > 1 and best[0][1] == best[1][1]):
        return None
    return rows[best[0][0]]["points"]


def points_features(matches, players, known_lineups, archive):
    """Use the latest ranking available on an earlier UTC day, with a 45-day age limit."""
    nicknames = {r.player_id: _nickname(r.nick) for r in players.itertuples(index=False)}
    dated = []
    for snapshot in sorted(archive["snapshots"], key=lambda s: s["available_ts"]):
        path = GLOBAL_TABLE.fullmatch(snapshot["path"])
        if path is None:
            raise ValueError("Unexpected Valve standings path")
        stated = date.fromisoformat(path[1].replace("_", "-"))
        day = max(snapshot["available_ts"] // DAY, (stated - EPOCH).days)
        index = defaultdict(list)
        for i, row in enumerate(snapshot["teams"]):
            for nick in {_nickname(name) for name in row["roster"]} - {""}:
                index[nick].append(i)
        dated.append((day, snapshot, index))
    dated.sort(key=lambda row: row[0])
    days = [day for day, _, _ in dated]
    result = {}
    for match in matches.itertuples(index=False):
        day = int(match.ts) // DAY
        i = bisect_left(days, day) - 1
        first = second = revision = None
        if i >= 0 and day - days[i] <= 45:
            _, snapshot, index = dated[i]
            revision = snapshot["commit"]
            def points(team):
                lineup = known_lineups.get((match.match_id, team), ())
                nicks = {nicknames.get(player, "") for player in lineup} - {""}
                return _roster_points(nicks, snapshot["teams"], index)
            first, second = points(match.team1_id), points(match.team2_id)
        result[match.match_id] = {
            "gap": (first - second) / 100 if first is not None and second is not None else 0.0,
            "commit": revision,
            "team1_points": first,
            "team2_points": second,
        }
    return result


def _git(repo, *args):
    return subprocess.check_output(["git", "--git-dir", str(repo), *args], text=True, timeout=45)


def refresh(repository, output):
    """Read recent immutable first publications from Valve's official Git history."""
    if repository.is_dir():
        _git(repository, "fetch", "--quiet", "origin", "HEAD")
        ref = "FETCH_HEAD"
    else:
        repository.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=repository.parent) as staging:
            clone = Path(staging) / "standings.git"
            subprocess.run(["git", "clone", "--quiet", "--bare", "--single-branch", "--no-tags",
                            "--filter=blob:none", SOURCE, str(clone)], check=True, timeout=45)
            clone.rename(repository)
        ref = "HEAD"
    changes = _git(repository, "log", "--first-parent", "--reverse", "--since=90 days ago",
                   "--diff-filter=A", "--format=%H %ct", "--name-only", ref, "--",
                   ":(glob)live/*/standings_global_*.md")
    snapshots = {}
    for line in changes.splitlines():
        if re.fullmatch(r"[0-9a-f]{40} \d+", line):
            commit, timestamp = line.split()
        elif GLOBAL_TABLE.fullmatch(line) and line not in snapshots:
            teams = []
            for row in _git(repository, "show", f"{commit}:{line}").splitlines():
                cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
                if len(cells) >= 4 and cells[0].isdigit() and cells[1].isdigit():
                    teams.append({"points": int(cells[1]), "roster": [n.strip() for n in cells[3].split(",")]})
            if not teams:
                raise ValueError(f"No Valve standings rows in {line}")
            snapshots[line] = {"path": line, "commit": commit, "available_ts": int(timestamp), "teams": teams}
    if not snapshots:
        raise ValueError("No recent Valve standings were found")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as staging:
        path = Path(staging) / output.name
        path.write_text(json.dumps({"snapshots": list(snapshots.values())}), encoding="utf-8")
        path.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=Path("data/valve-standings.git"))
    parser.add_argument("--out", type=Path, default=Path("data/valve-standings.json"))
    args = parser.parse_args()
    refresh(args.repository, args.out)


if __name__ == "__main__":
    main()
