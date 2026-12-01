import {
  feed,
  escape as e,
  icon,
  heading,
  notice,
  empty,
  day,
  time,
  pct,
  pill,
} from "./ui.js";

function factors(match, featured) {
  const items = (match.factors || [])
    .slice(0, 3)
    .map((item) => {
      const side = ["team1", "team2"].includes(item.favors)
        ? match[item.favors].name
        : "Neutral";
      return `<li><span>${e(item.label)}</span><strong>${e(item.value)}</strong><small>${e(side)}</small></li>`;
    })
    .join("");
  return `<details class="factors" ${featured ? "open" : ""}><summary>${icon("layers")} Prediction factors ${icon("down")}</summary>
    ${items ? `<ul>${items}</ul>` : empty("No factors available for this prediction.")}</details>`;
}
function team(t, side, featured) {
  const initials = t.name
    .replace(/[^a-z0-9 ]/gi, "")
    .split(/ +/)
    .map((w) => w[0])
    .join("");
  const monogram = (
    initials.length > 1 ? initials : t.name.slice(0, 2)
  ).toUpperCase();
  return `<div class="contender ${side}">
    ${featured ? `<span class="crest" aria-hidden="true"><b>${e(monogram)}</b></span>` : ""}
    <div><h3>${e(t.name)}</h3><small>${t.hltv_rank != null ? "HLTV #" + e(t.hltv_rank) : "Unranked"}${t.elo != null ? " · " + e(t.elo) + " Elo" : ""}</small></div>
  </div>`;
}
function card(m, featured) {
  const p = m.p_team1,
    available = Number.isFinite(p) && p >= 0 && p <= 1;
  const stage = (m.stage || "").split("*").at(-1).trim();
  return `<article class="match ${featured ? "featured" : ""}">
    <div class="match-meta"><div>${featured ? '<b class="next"><i></i> NEXT MATCH</b>' : ""}${pill("BO" + m.best_of)}${pill(m.lan ? "LAN" : "Online")} <span>${e(stage)}</span></div><time datetime="${e(m.start_time)}">${icon("clock")} ${e(time(m.start_time))}</time></div>
    <div class="match-body">
      <div class="versus">${team(m.team1, "left", featured)}<span class="vs">VS</span>${team(m.team2, "right", featured)}</div>
      ${
        available
          ? `<div class="prob"><b>${pct(p)}</b><span>Win probability</span><b>${pct(1 - p)}</b></div>
        <div class="meter" aria-hidden="true"><i style="width:${p * 100}%"></i></div>`
          : empty("Win probability pending.")
      }
    </div>
    ${factors(m, featured)}
    <div class="match-foot"><a href="https://www.hltv.org/matches/${encodeURIComponent(m.match_id)}/x" target="_blank" rel="noopener noreferrer">Match on HLTV ${icon("external")}</a></div>
  </article>`;
}
export async function upcoming(root) {
  const source = await feed("upcoming");
  const matches = [...source.data.matches].sort(
    (a, b) => new Date(a.start_time) - new Date(b.start_time),
  );
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const groups = new Map();
  for (const m of matches) {
    const date = day(m.start_time);
    if (!groups.has(date)) groups.set(date, new Map());
    const events = groups.get(date);
    if (!events.has(m.event.id)) events.set(m.event.id, []);
    events.get(m.event.id).push(m);
  }
  root.innerHTML =
    heading(
      "Upcoming matches",
      "Win probabilities and the factors behind each S-tier CS2 matchup.",
    ) +
    `<div class="toolbar"><div class="tabline">${icon("calendar")} Match schedule <b>${matches.length}</b></div><span>${icon("clock")} ${e(zone.replaceAll("_", " "))}</span></div>` +
    ([...groups]
      .map(
        ([date, events]) =>
          `<section class="day"><h2>${e(date)}</h2>${[...events.values()]
            .map(
              (rows) =>
                `<div class="event-name">${icon("trophy")} ${e(rows[0].event.name)} ${rows[0].event.is_major ? pill("Major") : ""}</div>
      ${rows.map((m) => card(m, m === matches[0])).join("")}`,
            )
            .join("")}</section>`,
      )
      .join("") || empty("No upcoming S-tier matches are scheduled.")) +
    notice(source, source.data.model_version);
  return source.mock;
}
