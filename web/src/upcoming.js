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
  options,
} from "./ui.js";
import { displayEvent, matchLink, matchName, probability, stage, tags } from "./match-ui.js";
import arena from "./assets/arena-cup.jpg";
import emblem from "./assets/singapore/pgl.webp";

function detailsLabel(match) {
  return e(t("View details for {match}", { match: matchName(match) }));
}

function featuredMatch(m) {
  return `<article class="match featured">
    <a class="cover" href="${e(matchLink(m))}" aria-label="${detailsLabel(m)}">
      <img class="cover-art" src="${arena}" alt="" fetchpriority="high">
      <div class="cover-content">
        <div class="cover-meta"><span class="next">${icon("signal")} ${t("Next match")}</span>${tags(m)}</div>
        <div class="cover-teams"><h2><span>${e(m.team1.name)}</span> <i>${t("vs")}</i> <span>${e(m.team2.name)}</span></h2>
          <p>${icon("trophy")} ${e(displayEvent(m).name)}${stage(m) ? " · " + e(stage(m)) : ""}</p></div>
        <div class="cover-time">${icon("calendar")} ${e(day(m.start_time))} <span>·</span> <time datetime="${e(m.start_time)}">${e(time(m.start_time))}</time></div>
      </div>
      <div class="cover-odds">${probability(m)}<span class="cover-open">${t("Match details")} ${icon("right")}</span></div>
    </a>
  </article>`;
}

function scheduleCard(m) {
  const matchStage = stage(m);
  return `<article class="match fixture">
    <a class="fixture-main" href="${e(matchLink(m))}" aria-label="${detailsLabel(m)}">
      <div class="kickoff"><time datetime="${e(m.start_time)}">${e(time(m.start_time))}</time>${matchStage ? `<span>${e(matchStage)}</span>` : ""}</div>
      <div class="fixture-opponents"><h4><span>${e(m.team1.name)}</span><i>${t("vs")}</i><span>${e(m.team2.name)}</span></h4><div>${tags(m)}</div></div>
      ${probability(m, true)}
      <span class="fixture-open">${t("Details")} ${icon("right")}</span>
    </a>
  </article>`;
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
    const { id } = displayEvent(m);
    if (!events.has(id)) events.set(id, []);
    events.get(id).push(m);
  }
  const days = [...groups.keys()];
  const zone = Intl.DateTimeFormat()
    .resolvedOptions()
    .timeZone.replaceAll("_", " ");
  root.innerHTML =
    heading(
      t("Upcoming matches"),
      t("Browse the schedule and open any match for the full forecast."),
    ) +
    (next
      ? featuredMatch(next)
      : empty(t("No upcoming S-tier matches are scheduled."))) +
    (remaining.length
      ? `<section class="schedule" id="schedule" tabindex="-1"><header class="schedule-head"><div><h2>${t("Match schedule")}</h2><span class="zone">${icon("clock")} ${e(zone)}</span></div>
      <label class="day-filter"><span class="sr">${t("Filter schedule by day")}</span>${icon("calendar")}<select>${options([["", t("All dates")], ...days.map((d) => [d, d])])}</select></label></header>
      <div class="days">${[...groups].map(([d, events]) => `<section class="day" data-date="${e(d)}"><h3>${e(d)}</h3>${[...events.values()].map((rows) => `<div class="event-name">${icon("trophy")} ${e(displayEvent(rows[0]).name)}</div>${rows.map(scheduleCard).join("")}`).join("")}</section>`).join("")}</div></section>`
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
