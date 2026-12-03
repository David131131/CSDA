import { t, viewLink } from "./i18n.js";
import { lineup } from "./lineup.js";
import { matchName, probability, stage, tags } from "./match-ui.js";
import { day, empty, escape as e, feed, icon, notice, pct, table, time } from "./ui.js";
import "./match-detail.css";

function detailHeader(title, description = "") {
  return `<header class="page-head match-detail-head">
    <a class="back-to-schedule" href="${e(viewLink("upcoming"))}">${icon("left")} ${t("Back to schedule")}</a>
    <div><h1>${e(title)}</h1>${description ? `<p>${e(description)}</p>` : ""}</div>
  </header>`;
}

function section(id, title, content) {
  return `<section id="${id}" class="panel detail-panel"><h2>${t(title)}</h2>${content}</section>`;
}

function factors(match) {
  const items = (match.factors || []).map((item) => {
    const side = ["team1", "team2"].includes(item.favors) ? item.favors : "neutral";
    const direction = side === "neutral"
      ? t("Neutral")
      : t("Favors {team}", { team: match[side].name });
    const value = String(item.value ?? "").replace(
      /([\d.]+%) series win on likely maps$/,
      (_, percent) => t("{percent} series win on likely maps", { percent }),
    );
    return `<li class="factor ${side}"><div><span>${e(t(item.label))}</span><strong>${e(value)}</strong></div><small>${e(direction)}</small></li>`;
  });
  return section("prediction-factors", "Prediction factors",
    items.length ? `<ul class="factor-list">${items.join("")}</ul>` : empty(t("No factors available for this prediction.")));
}

function mapForecast(match) {
  const maps = match.maps || [];
  const rows = maps.map((map) => {
    const p = map.p_team1;
    const valid = Number.isFinite(p) && p >= 0 && p <= 1;
    const favorite = !valid ? "—" : p === 0.5 ? t("Even") : (p > 0.5 ? match.team1 : match.team2).name;
    const inclusion = Number.isFinite(map.p_played) ? Math.min(1, Math.max(0, map.p_played)) : 0;
    return `<li><strong>${e(map.map)}</strong><div class="map-chance"><span>${pct(map.p_played)}</span>
      <i aria-hidden="true"><b style="width:${100 * inclusion}%"></b></i></div>
      <span>${e(favorite)}${valid ? " " + pct(Math.max(p, 1 - p)) : ""}</span></li>`;
  });
  return section("map-forecast", "Map forecast", rows.length ? `<div class="map-head">
    <span>${t("Map")}</span><span>${t("In series")}</span><span>${t("Map favorite")}</span></div>
    <ul class="map-list">${rows.join("")}</ul>` : empty(t("Not enough veto history for a forecast.")));
}

function ratings(match) {
  const fields = [["elo", "Elo"], ["hltv_rank", t("HLTV rank")], ["vrs_rank", t("VRS rank")]];
  const rows = fields.filter(([key]) => match.team1[key] != null || match.team2[key] != null)
    .map(([key, label]) => [e(label), e(match.team1[key] ?? "—"), e(match.team2[key] ?? "—")]);
  return section("team-ratings", "Team ratings",
    rows.length ? table([t("Rating"), match.team1.name, match.team2.name], rows, t("Pre-match team ratings"))
      : empty(t("Pre-match team ratings are unavailable.")));
}

function matchSummary(match) {
  const finished = match.winner === "team1" || match.winner === "team2";
  const kickoff = e(day(match.start_time)) + " · " + e(time(match.start_time));
  return `<section class="detail-summary" aria-label="${t("Match overview")}">
    <div class="detail-summary-content">
      <div class="detail-meta">${tags(match)}<time datetime="${e(match.start_time)}">${kickoff}</time></div>
      ${finished
        ? `<div class="detail-result"><strong>${e(match.score)}</strong><span>${t("Final score")} · ${e(t("{team} won", { team: match[match.winner].name }))}</span></div>`
        : ""}
      ${probability(match)}
    </div>
    <a class="match-link detail-hltv" href="https://www.hltv.org/matches/${encodeURIComponent(match.match_id)}/x" target="_blank" rel="noopener noreferrer">${t("Match on HLTV")} ${icon("external")}</a>
  </section>`;
}

export async function matchDetail(root, id) {
  let source, match;
  if (/^\d+$/.test(id ?? "")) {
    source = await feed("upcoming");
    match = source.data.matches.find((row) => String(row.match_id) === id);
    if (!match) {
      source = await feed("history");
      match = source.data.matches.find((row) => String(row.match_id) === id);
    }
  }
  if (!match) {
    root.innerHTML = detailHeader(t("Match details")) + empty(t("This match is unavailable in the current schedule and track record."));
    return false;
  }
  const title = matchName(match);
  const description = [t(match.event.name), stage(match)].filter(Boolean).join(" · ");
  const isUpcoming = !match.winner;
  document.title = title + " · CSMPA";
  root.innerHTML = detailHeader(title, description) + matchSummary(match) +
    (isUpcoming
      ? `<div class="detail-grid">
          ${mapForecast(match)}
          ${factors(match)}
          ${section("player-lineups", "Player lineups", `<p class="skill-note">${t("Opponent-adjusted K/D form · 1.00 is neutral.")}</p>
            <div class="rosters">${lineup(match.team1, { inMatch: true })}${lineup(match.team2, { inMatch: true })}</div>`)}
          ${ratings(match)}
        </div>`
      : "") + notice(source, source.data.model_version);
  return source.mock;
}
