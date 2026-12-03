import { t } from "./i18n.js";
import { escape as e, empty } from "./ui.js";

export function lineup(team, { inMatch = false } = {}) {
  const level = inMatch ? "h3" : "h4";
  const rows = (team.players || [])
    .map(
      (p, i) =>
        `<li><div><strong>${e(p.nick)}</strong> ${i === 0 ? `<span class="star-pick">${t("Star")}</span>` : ""}</div><div class="player-numbers"><b>${Number.isFinite(p.skill) ? p.skill.toFixed(2) : "—"}</b><small>${t("{count} maps", { count: e(p.maps ?? "—") })}</small></div></li>`,
    )
    .join("");
  const source = {reported: "Reported before start", last_match: "Last completed lineup", unknown: "Lineup unknown"}[team.lineup_source];
  return `<section class="roster"><${level}>${e(team.name)}</${level}>${source ? `<p class="skill-note">${t(source)}</p>` : ""}${rows ? "<ul>" + rows + "</ul>" : empty(t("Lineup unavailable."))}</section>`;
}
