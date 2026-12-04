import { t, viewLink } from "./i18n.js";
import { mapChart, playerChart, resultCharts } from "./match-charts.js";
import { lineup } from "./lineup.js";
import { displayEvent, matchName, probability, stage, tags } from "./match-ui.js";
import { day, empty, escape as e, feed, icon, notice, pct, time } from "./ui.js";
import "./match-detail.css";

function detailHeader(title, description = "") {
  return `<header class="page-head match-detail-head">
    <a class="back-to-schedule" href="${e(viewLink("upcoming"))}">${icon("left")} ${t("Back to schedule")}</a>
    <div><h1>${e(title)}</h1>${description ? `<p>${e(description)}</p>` : ""}</div>
  </header>`;
}

const sections = {
  "map-forecast": ["Map forecast", "map"],
  "player-lineups": ["Player lineups", "players"],
  "prediction-factors": ["Prediction factors", "analysis"],
  "team-ratings": ["Team ratings", "trophy"],
};

function section(id, content) {
  const [title, symbol] = sections[id];
  return `<section id="${id}" class="panel detail-panel" aria-labelledby="${id}-title" tabindex="-1">
    <h2 id="${id}-title">${icon(symbol)}${t(title)}</h2>${content}</section>`;
}

function detailNavigation() {
  return `<nav class="detail-nav" aria-label="${t("Match sections")}">
    ${Object.entries(sections).map(([id, [title, symbol]]) =>
      `<a href="#${id}">${icon(symbol)}${t(title)}</a>`).join("")}
  </nav>`;
}

function factors(match) {
  const factors = match.factors || [];
  const scale = Math.max(0, ...factors.map(f => Number.isFinite(f.weight) ? Math.abs(f.weight) : 0));
  const items = factors.map((item) => {
    const side = ["team1", "team2"].includes(item.favors) ? item.favors : "neutral";
    const direction = side === "neutral"
      ? t("Neutral")
      : t("Favors {team}", { team: match[side].name });
    const value = String(item.value ?? "").replace(
      /([\d.]+%) series win on likely maps$/,
      (_, percent) => t("{percent} series win on likely maps", { percent }),
    );
    const impact = scale && Number.isFinite(item.weight) && side !== "neutral"
      ? `<span class="impact-track" aria-hidden="true"><i style="width:${Math.abs(item.weight) / scale * 50}%"></i></span>` : "";
    return `<li class="factor ${side}"><div><span>${e(t(item.label))}</span><strong>${e(value)}</strong></div>${impact}<small>${e(direction)}</small></li>`;
  });
  return section("prediction-factors",
    items.length ? `${scale ? `<p class="detail-note">${t("Bars compare the strength of each factor in the match model.")}</p>` : ""}<ul class="factor-list">${items.join("")}</ul>` : empty(t("No factors available for this prediction.")));
}

const validChance = (value) => Number.isFinite(value) && value >= 0 && value <= 1;

function comparison(value, leads) {
  return `<span class="comparison-value${leads ? " leads" : ""}">
    ${leads ? `<span class="sr">${t("Leads")} </span>` : ""}${e(value ?? "—")}</span>`;
}

function mapForecast(match) {
  const rows = (match.maps || []).map((map, index) => {
    const picked = validChance(map.p_played) ? map.p_played : null;
    const first = validChance(map.p_team1) ? map.p_team1 : null;
    const second = first === null ? null : 1 - first;
    const rowId = `map-row-${index}`;
    const firstLabel = pct(first);
    const secondLabel = pct(second);
    const distinct = firstLabel !== secondLabel;
    return `<tr><th scope="row" id="${rowId}">${e(map.map)}</th>
      <td><div class="detail-inclusion">${pct(picked)}
        ${picked !== null ? `<span aria-hidden="true"><i style="width:${100 * picked}%"></i></span>` : ""}
      </div></td>
      <td class="team1" headers="${rowId} map-odds map-team1">${comparison(firstLabel, distinct && first > second)}</td>
      <td class="team2" headers="${rowId} map-odds map-team2">${comparison(secondLabel, distinct && second > first)}</td></tr>`;
  });
  return section("map-forecast", rows.length
    ? `${mapChart(match)}
      <details class="duel-data" ${(match.maps || []).some(map => validChance(map.p_team1)) ? "" : "open"}><summary>${t("Map probabilities table")}</summary>
      <table class="detail-table map-forecast-table">
        <caption class="sr">${t("Map forecast")}</caption>
        <colgroup><col><col class="map-play-column"></colgroup><colgroup span="2"></colgroup>
        <thead>
          <tr><th scope="col" rowspan="2">${t("Map")}</th><th scope="col" rowspan="2">${t("Play chance")}</th>
            <th scope="colgroup" colspan="2" id="map-odds">${t("Map win odds")}</th></tr>
          <tr><th scope="col" class="team1" id="map-team1">${e(match.team1.name)}</th>
            <th scope="col" class="team2" id="map-team2">${e(match.team2.name)}</th></tr>
        </thead><tbody>${rows.join("")}</tbody>
      </table></details>`
    : empty(t("Not enough veto history for a forecast.")));
}

function ratings(match) {
  const fields = [["elo", "Elo"], ["hltv_rank", t("HLTV rank")], ["vrs_rank", t("VRS rank")]];
  const rows = fields.map(([key, label]) => {
    const first = match.team1[key];
    const second = match.team2[key];
    if (first == null && second == null) return "";
    const diff = Number.isFinite(first) && Number.isFinite(second)
      ? (first - second) * (key === "elo" ? 1 : -1)
      : 0;
    return `<tr><th scope="row">${e(label)}</th>
      <td class="team1">${comparison(first, diff > 0)}</td>
      <td class="team2">${comparison(second, diff < 0)}</td></tr>`;
  }).join("");
  return section("team-ratings", rows.length
    ? `<table class="detail-table rating-table">
        <caption class="sr">${t("Pre-match team ratings")}</caption>
        <thead><tr><th scope="col">${t("Rating")}</th>
          <th scope="col" class="team1">${e(match.team1.name)}</th>
          <th scope="col" class="team2">${e(match.team2.name)}</th>
        </tr></thead><tbody>${rows}</tbody>
      </table>`
    : empty(t("Pre-match team ratings are unavailable.")));
}

function matchSummary(match) {
  const finished = match.status === "finished" || match.winner === "team1" || match.winner === "team2";
  const kickoff = e(day(match.start_time)) + " · " + e(time(match.start_time));
  return `<section class="detail-summary" aria-label="${t("Match overview")}">
    <div class="detail-kickoff">
      <div class="detail-meta">${tags(match)}${match.status === "live" ? `<span class="tag">${t("In progress")}</span>` :
      match.status === "pending_result" ? `<span class="tag">${t("Awaiting result")}</span>` : ""}<time datetime="${e(match.start_time)}">${icon("clock")}${kickoff}</time></div>
      <a class="match-link detail-hltv" href="https://www.hltv.org/matches/${encodeURIComponent(match.match_id)}/x" target="_blank" rel="noopener noreferrer">${t("Match on HLTV")} ${icon("external")}</a>
    </div>
    ${finished && match.score
      ? `<div class="detail-result"><strong>${e(match.score)}</strong><span>${t("Final score")}${match[match.winner] ? ` · ${e(t("{team} won", { team: match[match.winner].name }))}` : ""}</span></div>`
      : ""}
    ${!finished || Number.isFinite(match.p_team1) ? probability(match) : ""}
  </section>`;
}

export async function matchDetail(root, id) {
  let source, match, related = [];
  if (/^\d+$/.test(id ?? "")) {
    source = await feed("upcoming");
    match = source.data.matches.find((row) => String(row.match_id) === id);
    if (!match) {
      const scheduled = source.data.schedule?.find((row) => String(row.match_id) === id);
      const archive = await feed("history").catch((error) => {
        if (!scheduled) throw error;
        return null;
      });
      if (archive && (!archive.mock || source.mock)) related = archive.data.matches;
      const archived = related.find((row) => String(row.match_id) === id);
      match = archived ? { ...scheduled, ...archived } : scheduled;
      if (archived) source = archive;
    }
  }
  if (!match) {
    root.innerHTML = detailHeader(t("Match details")) + empty(t("This match is unavailable in the current schedule and track record."));
    return false;
  }
  const title = matchName(match);
  const description = [displayEvent(match).name, stage(match)].filter(Boolean).join(" · ");
  const isUpcoming = !match.winner && (!match.status || match.status === "upcoming");
  const isFinished = match.winner || match.status === "finished";
  if (document.body.dataset.matchId !== id) document.title = title + " · CSMPA";
  root.innerHTML = detailHeader(title, description) + matchSummary(match) +
    (isUpcoming
      ? detailNavigation() + `<div class="detail-grid">
          <div class="detail-column">
            ${mapForecast(match)}
            ${section("player-lineups", `<p class="detail-note">${t("Opponent-adjusted K/D form · 1.00 is neutral.")}</p>
              ${playerChart(match)}
              <div class="rosters">${lineup(match.team1, { inMatch: true })}${lineup(match.team2, { inMatch: true })}</div>`)}
          </div>
          <div class="detail-column">
            ${factors(match)}
            ${ratings(match)}
          </div>
        </div>`
      : isFinished ? resultCharts(match, related) : "") + notice(source, match.model_revision ?? source.data.model_version);
  const fragment = location.hash.slice(1);
  if (isUpcoming && Object.hasOwn(sections, fragment))
    document.getElementById(fragment).scrollIntoView();
  return source.mock;
}
