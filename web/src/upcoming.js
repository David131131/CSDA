import { localizedPage, t, viewLink } from "./i18n.js";
import { feed, escape as e, icon, heading, notice, empty, day, time, options } from "./ui.js";
import { displayEvent, matchLink, matchName, probability, stage, tags } from "./match-ui.js";
import arena from "./assets/arena-cup.jpg";
import skyline from "./assets/singapore/skyline.webp";
import emblem from "./assets/singapore/pgl.webp";
import "./upcoming.css";

const calendar = new Intl.DateTimeFormat("en-CA", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

function dayKey(value) {
  const parts = Object.fromEntries(calendar.formatToParts(new Date(value)).map(({ type, value }) => [type, value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

function isSingapore(event) {
  return /^PGL Major Singapore 2026(?: Stage [123])?$/i.test(event.name);
}

function title(event) {
  return isSingapore(event) ? t("Singapore Major 2026") : t(event.name);
}

function chooseEvent(events, matches, todayMatches, today) {
  const byId = new Map(events.map((event) => [String(event.id), event]));
  const live = todayMatches.find((match) => match.status === "live");
  const major = todayMatches.find((match) => match.event.is_major);
  const representative = live ?? major ?? todayMatches[0];
  if (representative) {
    return {
      event: byId.get(String(representative.event.id)) ?? representative.event,
      representative,
      label: "Current event",
    };
  }
  const active = events.filter((event) => event.start_date <= today && event.end_date >= today);
  const event = active.find((event) => event.is_major) ?? active[0];
  if (event) return { event, label: "Current event" };
  const next = matches.find((match) => match.status === "upcoming" && dayKey(match.start_time) > today);
  const nextEvent = events.filter((event) => event.start_date > today)
    .sort((a, b) => a.start_date.localeCompare(b.start_date))[0];
  if (next) return { event: next.event, representative: next, label: "Next event" };
  return nextEvent ? { event: nextEvent, label: "Next event" } : null;
}

function eventBanner({ event, representative, label, sample }, todayMatches, matches) {
  const singapore = isSingapore(event);
  const phase = representative ? displayEvent(representative).phase : null;
  const belongs = (match) => singapore ? isSingapore(match.event) : String(match.event.id) === String(event.id);
  const count = todayMatches.filter(belongs).length;
  const future = matches.filter((match) => match.status === "upcoming" && belongs(match)).length;
  const later = future > todayMatches.filter((match) => match.status === "upcoming" && belongs(match)).length;
  return `<section class="event-banner${singapore ? " event-banner--singapore" : ""}" aria-labelledby="featured-event">
    <img class="event-banner-art" src="${singapore ? skyline : arena}" alt="" fetchpriority="high">
    <div class="event-banner-content">
      <div class="event-banner-kicker">${icon("trophy")} ${t(label)}</div>
      <h2 id="featured-event">${e(title(event))}</h2>
      ${phase || count || later ? `<div class="event-banner-meta">
        ${phase ? `<span>${e(phase)}</span>` : ""}
        ${count ? `<span>${e(count === 1 ? t("1 match today") : t("{n} matches today", { n: count }))}</span>` : ""}
        ${later ? `<span>${e(future === 1 ? t("1 upcoming match") : t("{n} upcoming matches", { n: future }))}</span>` : ""}
      </div>` : ""}
      <div class="event-banner-actions">
        <a href="#schedule">${icon("calendar")} ${t("View today’s matches")}</a>
        ${singapore ? `<a href="${e(viewLink("pickem"))}">${t("Open Pick’Em board")} ${icon("right")}</a>` : ""}
        ${!sample && Number.isInteger(event.id) ? `<a href="${e(localizedPage(`events/${event.id}/`))}">${t("Event overview")} ${icon("right")}</a>` : ""}
      </div>
    </div>
    ${singapore ? `<img class="event-banner-emblem" src="${emblem}" alt="" width="100" height="100">` : ""}
  </section>`;
}

function scheduleCard(match) {
  const matchStage = stage(match);
  const result = match.status === "finished";
  const status = { finished: "Completed", live: "In progress", pending_result: "Awaiting result", upcoming: "Scheduled" }[match.status];
  const label = e(t("View details for {match}", { match: matchName(match) }));
  const summary = result
    ? `<div class="fixture-result"><strong>${e((match.score || "—").replace("-", " – "))}</strong><span>${t("Final score")}</span></div>`
    : match.status === "upcoming" || Number.isFinite(match.p_team1)
      ? probability(match, true)
      : '<div class="fixture-result"></div>';
  return `<article class="match fixture">
    <a class="fixture-main" href="${e(matchLink(match))}" aria-label="${label}">
      <div class="kickoff"><time datetime="${e(match.start_time)}">${e(time(match.start_time))}</time>
        <span class="fixture-state fixture-state--${match.status}">${t(status)}</span></div>
      <div class="fixture-opponents">
        <h4><span>${e(match.team1.name)}</span><i>${t("vs")}</i><span>${e(match.team2.name)}</span></h4>
        <div>${tags(match)}${matchStage ? `<span class="fixture-stage">${e(matchStage)}</span>` : ""}</div>
      </div>
      ${summary}
      <span class="fixture-open">${t("Details")} ${icon("right")}</span>
    </a>
  </article>`;
}

async function recentSchedule(source) {
  if (Array.isArray(source.data.schedule)) return source.data.schedule;
  if (source.mock) return [];
  // Older exports include results in the separate track record.
  const history = await feed("history").catch(() => null);
  return history && !history.mock ? history.data.matches.map((row) => ({ ...row, status: "finished" })) : [];
}

export async function upcoming(root) {
  const source = await feed("upcoming");
  const rows = await recentSchedule(source);
  const now = source.mock ? Date.parse(source.data.matches[0]?.start_time ?? source.data.generated_at) : Date.now();
  const today = dayKey(now);
  const byId = new Map(source.data.matches.map((match) => [match.match_id, {
    ...match,
    status: Date.parse(match.start_time) > now || source.mock ? "upcoming" : "pending_result",
  }]));
  for (const match of rows) byId.set(match.match_id, match);
  const matches = [...byId.values()].filter((match) => Number.isFinite(Date.parse(match.start_time)) && dayKey(match.start_time) >= today)
    .sort((a, b) => Date.parse(a.start_time) - Date.parse(b.start_time));

  const groups = new Map([[today, { label: day(now), events: new Map() }]]);
  for (const match of matches) {
    const key = dayKey(match.start_time);
    if (!groups.has(key)) groups.set(key, { label: day(match.start_time), events: new Map() });
    const events = groups.get(key).events;
    const event = displayEvent(match);
    if (!events.has(event.id)) events.set(event.id, { label: event.name, matches: [] });
    events.get(event.id).matches.push(match);
  }
  const hasLater = groups.size > 1;
  const todayMatches = matches.filter((match) => dayKey(match.start_time) === today);
  const highlighted = chooseEvent(source.data.events ?? [], matches, todayMatches, today);
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone.replaceAll("_", " ");
  const dates = [...groups].filter(([key]) => key !== today).map(([key, group]) => [key, group.label]);
  root.innerHTML = heading(t("Schedule"), "") +
    (highlighted ? eventBanner({ ...highlighted, sample: source.mock }, todayMatches, matches) : "") +
    notice(source, source.data.model_version) +
    `<section class="schedule" id="schedule" tabindex="-1" aria-labelledby="schedule-title">
      <header class="schedule-head"><div><h2 id="schedule-title">${t(hasLater ? "Match schedule" : "Today’s matches")}</h2><span class="zone">${icon("clock")} ${e(zone)}</span></div>
        ${hasLater ? `<label class="day-filter"><span class="sr">${t("Filter schedule by day")}</span>${icon("calendar")}
          <select>${options([["", t("All dates")], [today, t("Today")], ...dates])}</select></label>` : ""}
      </header>
      <div class="days">${[...groups].map(([key, group]) => `<section class="day" data-date="${key}">
        <h3>${key === today && hasLater ? e(t("Today")) + " · " : ""}${e(group.label)}</h3>
        ${[...group.events.values()].map(({ label, matches }) => `<div class="event-name">${icon("trophy")} ${e(label)}</div>${matches.map(scheduleCard).join("")}`).join("")
          || empty(t(hasLater || highlighted ? "No S-tier matches are scheduled for today." : "No upcoming S-tier matches are scheduled."))}
      </section>`).join("")}</div>
    </section>`;
  const select = root.querySelector(".day-filter select");
  if (select) select.onchange = () => {
    root.querySelector("#schedule-title").textContent = t(select.value === today ? "Today’s matches" : "Match schedule");
    for (const section of root.querySelectorAll(".day")) {
      section.hidden = Boolean(select.value && select.value !== section.dataset.date);
    }
  };
  const jump = root.querySelector(".event-banner a[href='#schedule']");
  if (jump && select) jump.addEventListener("click", () => {
    select.value = today;
    select.onchange();
  });
  return source.mock;
}
