import { t, viewLink } from "./i18n.js";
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
  options,
} from "./ui.js";
import { lineup } from "./lineup.js";
import arena from "./assets/arena-cup.jpg";
import emblem from "./assets/singapore/pgl.webp";

function factors(match, featured) {
  const top = (match.factors || []).slice(0, 3);
  const items = top
    .map((item) => {
      const side = ["team1", "team2"].includes(item.favors)
        ? item.favors
        : "neutral";
      const direction =
        side === "neutral"
          ? t("Neutral")
          : t("Favors {team}", { team: match[side].name });
      return `<li class="factor ${side}"><div><span>${e(t(item.label))}</span><strong>${e(String(item.value ?? "").replace(/([\d.]+%) series win on likely maps$/, (_, percent) => t("{percent} series win on likely maps", { percent })))}</strong></div><small>${e(direction)}</small></li>`;
    })
    .join("");
  const body = items
    ? "<ul>" + items + "</ul>"
    : empty(t("No factors available for this prediction."));
  return featured
    ? `<details class="factors insight" ${matchMedia("(min-width: 781px)").matches ? "open" : ""}><summary>${icon("layers")} ${t("Prediction factors")} <span class="factor-count">${top.length}</span>${icon("down")}</summary>${body}</details>`
    : `<details class="factors breakdown"><summary>${t("Prediction factors")} ${icon("down")}</summary>${body}</details>`;
}

function probability(match) {
  const p = match.p_team1;
  if (!Number.isFinite(p) || p < 0 || p > 1)
    return empty(t("Win probability pending."));
  return `<div class="probability"><div class="prob"><b>${pct(p)} <small>${e(match.team1.name)}</small></b><span>${t("Win probability")}</span><b><small>${e(match.team2.name)}</small> ${pct(1 - p)}</b></div>
    <div class="meter" aria-hidden="true"><i style="width:${p * 100}%"></i></div></div>`;
}
function hltv(m) {
  return `<a class="match-link" href="https://www.hltv.org/matches/${encodeURIComponent(m.match_id)}/x" target="_blank" rel="noopener noreferrer">${t("Match on HLTV")} ${icon("external")}</a>`;
}
function stage(m) {
  const name = (m.stage || "").split("*").at(-1).trim();
  const round = /^Swiss round (\d+)$/i.exec(name);
  return round ? t("Swiss round {n}", { n: round[1] }) : t(name);
}
function tags(m) {
  return `<span class="tag">BO${e(m.best_of)}</span><span class="tag">${m.lan ? t("LAN") : t("Online")}</span>`;
}
function ratings(m) {
  const fields = [
    ["elo", "Elo"],
    ["hltv_rank", t("HLTV rank")],
    ["vrs_rank", t("VRS rank")],
  ].filter(([key]) => m.team1[key] != null || m.team2[key] != null);
  if (!fields.length) return "";
  return `<details class="ratings"><summary>${t("Compare team ratings")} ${icon("down")}</summary><table><caption class="sr">${t("Pre-match team ratings")}</caption><thead><tr><th>${t("Rating")}</th><th>${e(m.team1.name)}</th><th>${e(m.team2.name)}</th></tr></thead><tbody>${fields.map(([key, label]) => `<tr><th scope="row">${label}</th><td>${e(m.team1[key] ?? "—")}</td><td>${e(m.team2[key] ?? "—")}</td></tr>`).join("")}</tbody></table></details>`;
}
function scouting(match) {
  const maps = match.maps || [];
  const previews = maps
    .slice(0, 2)
    .map((m) => e(m.map) + " " + pct(m.p_played))
    .join(" · ");
  const stars = [match.team1, match.team2]
    .map((t) => t.players?.[0]?.nick)
    .filter(Boolean);
  const mapRows = maps
    .map((m) => {
      const valid = Number.isFinite(m.p_team1);
      const pick = !valid
        ? "—"
        : m.p_team1 === 0.5
          ? t("Even")
          : e((m.p_team1 > 0.5 ? match.team1 : match.team2).name);
      return `<li><strong>${e(m.map)}</strong><div class="map-chance"><span>${pct(m.p_played)}</span><i aria-hidden="true"><b style="width:${Number.isFinite(m.p_played) ? 100 * Math.min(1, Math.max(0, m.p_played)) : 0}%"></b></i></div><span>${pick} ${valid ? pct(Math.max(m.p_team1, 1 - m.p_team1)) : ""}</span></li>`;
    })
    .join("");
  return `<div class="scouting"><details><summary><span><b>${t("Map forecast")}</b><small>${previews || t("Veto history unavailable")}</small></span>${icon("down")}</summary>
    ${maps.length ? `<div class="scout-content"><div class="map-head"><span>${t("Map")}</span><span>${t("In series")}</span><span>${t("Map favorite")}</span></div><ul class="map-list">${mapRows}</ul></div>` : empty(t("Not enough veto history for a forecast."))}</details>
    <details><summary><span><b>${t("Player lineups")}</b><small>${stars.length ? stars.map(e).join(" · ") : t("Awaiting lineups")}</small></span>${icon("down")}</summary><div class="scout-content"><p class="skill-note">${t("Opponent-adjusted player rating · 1.00 is average.")}</p><div class="rosters">${lineup(match.team1)}${lineup(match.team2)}</div></div></details></div>`;
}
function featuredMatch(m) {
  return `<article class="match featured">
    <div class="cover"><img class="cover-art" src="${arena}" alt="" fetchpriority="high">
      <div class="cover-content"><div class="cover-meta"><span class="next">${icon("signal")} ${t("Next match")}</span>${tags(m)}</div>
      <div class="cover-teams"><h2><span>${e(m.team1.name)}</span> <i>${t("vs")}</i> <span>${e(m.team2.name)}</span></h2>
      <p>${icon("trophy")} ${e(t(m.event.name))}${stage(m) ? " · " + e(stage(m)) : ""}</p></div>
      <div class="cover-time">${icon("calendar")} ${e(day(m.start_time))} <span>·</span> <time datetime="${e(m.start_time)}">${e(time(m.start_time))}</time></div></div>
      <div class="cover-odds">${probability(m)}</div></div>
    <div class="feature-side">${factors(m, true)}${ratings(m)}<div class="side-foot">${hltv(m)}</div></div>
  ${scouting(m)}</article>`;
}
function scheduleCard(m) {
  return `<article class="match fixture">
    <div class="fixture-main"><div class="kickoff"><time datetime="${e(m.start_time)}">${e(time(m.start_time))}</time><span>${e(stage(m))}</span></div>
      <div class="fixture-opponents"><h4><span>${e(m.team1.name)}</span><i>${t("vs")}</i><span>${e(m.team2.name)}</span></h4><div>${tags(m)}</div></div>
      ${probability(m)}</div>
    <div class="fixture-foot">${factors(m, false)}${hltv(m)}</div>${scouting(m)}</article>`;
}
export async function upcoming(root) {
  const source = await feed("upcoming");
  const matches = [...source.data.matches].sort(
    (a, b) => new Date(a.start_time) - new Date(b.start_time),
  );
  const [next, ...remaining] = matches;
  const groups = new Map();
  for (const m of remaining) {
    const d = day(m.start_time);
    if (!groups.has(d)) groups.set(d, new Map());
    const events = groups.get(d);
    if (!events.has(m.event.id)) events.set(m.event.id, []);
    events.get(m.event.id).push(m);
  }
  const days = [...groups.keys()];
  const zone = Intl.DateTimeFormat()
    .resolvedOptions()
    .timeZone.replaceAll("_", " ");
  root.innerHTML =
    heading(
      t("Upcoming matches"),
      t("Compare win chances, map forecasts and lineups before each match."),
    ) +
    (next
      ? featuredMatch(next)
      : empty(t("No upcoming S-tier matches are scheduled."))) +
    (remaining.length
      ? `<section class="schedule" id="schedule" tabindex="-1"><header class="schedule-head"><div><h2>${t("Match schedule")}</h2><span class="zone">${icon("clock")} ${e(zone)}</span></div>
      <label class="day-filter"><span class="sr">${t("Filter schedule by day")}</span>${icon("calendar")}<select>${options([["", t("All dates")], ...days.map((d) => [d, d])])}</select></label></header>
      <div class="days">${[...groups].map(([d, events]) => `<section class="day" data-date="${e(d)}"><h3>${e(d)}</h3>${[...events.values()].map((rows) => `<div class="event-name">${icon("trophy")} ${e(t(rows[0].event.name))}</div>${rows.map(scheduleCard).join("")}`).join("")}</section>`).join("")}</div></section>`
      : "") +
    notice(source, source.data.model_version);
  const header = root.querySelector(".page-head");
  header.insertAdjacentHTML(
    "beforeend",
    `<a class="event-entry" href="${viewLink("pickem")}">
    <img src="${emblem}" alt="" width="52" height="52"><span><small>${t("Singapore Major · Stage 3")}</small><strong>${t("Open Pick’Em board")}</strong></span></a>`,
  );
  if (days.length) {
    header
      .querySelector("p")
      .insertAdjacentHTML(
        "afterend",
        `<a class="schedule-jump" href="#schedule">${icon("calendar")} ${t("View match schedule")}</a>`,
      );
  }
  const select = root.querySelector(".day-filter select");
  if (select)
    select.onchange = () => {
      for (const section of root.querySelectorAll(".day"))
        section.hidden = Boolean(
          select.value && section.dataset.date !== select.value,
        );
    };
  // The featured kickoff uses the same local clock even when it is the only fixture.
  const clock = root.querySelector(".cover-time");
  if (clock)
    clock.insertAdjacentHTML("beforeend", "<small>" + e(zone) + "</small>");
  return source.mock;
}
