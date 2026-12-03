import { t } from "./i18n.js";
import { escape as e, empty, icon } from "./ui.js";

function playerList(players) {
  return `<ul>${players.map((player, i) =>
    `<li><div><strong>${e(player.nick)}</strong> ${i === 0 ? `<span class="star-pick">${t("Star")}</span>` : ""}</div>
      <div class="player-numbers"><b>${skill(player)}</b><small>${t("{count} maps", { count: e(player.maps ?? "—") })}</small></div></li>`,
  ).join("")}</ul>`;
}

const skill = (player) => Number.isFinite(player.skill) ? player.skill.toFixed(2) : "—";

function playerTable(team, players) {
  return `<table class="detail-table lineup-table">
    <caption class="sr">${e(t("{team} lineup", { team: team.name }))}</caption>
    <thead><tr><th scope="col">${t("Player")}</th><th scope="col">${t("K/D form")}</th><th scope="col">${t("Maps")}</th></tr></thead>
    <tbody>${players.map((player, i) =>
      `<tr><th scope="row"><span class="roster-player">${e(player.nick)}
        ${i === 0 ? `<span class="star-pick">${t("Star")}</span>` : ""}</span></th>
        <td>${skill(player)}</td><td>${e(player.maps ?? "—")}</td></tr>`,
    ).join("")}</tbody></table>`;
}

export function lineup(team, { inMatch = false } = {}) {
  const level = inMatch ? "h3" : "h4";
  const players = team.players || [];
  const source = {reported: "Reported before start", last_match: "Last completed lineup", unknown: "Lineup unknown"}[team.lineup_source];
  const sourceIcon = source && inMatch ? icon(team.lineup_source === "reported" ? "check" : team.lineup_source === "last_match" ? "history" : "about") : "";
  const content = players.length
    ? (inMatch ? playerTable(team, players) : playerList(players))
    : empty(t("Lineup unavailable."));
  return `<section class="roster">
    <${level}>${e(team.name)}</${level}>
    ${source ? `<p class="skill-note">${sourceIcon}${t(source)}</p>` : ""}
    ${content}</section>`;
}
