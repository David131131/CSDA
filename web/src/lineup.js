import { escape as e, empty } from "./ui.js";

export function lineup(team) {
  const rows = (team.players || [])
    .map(
      (p, i) =>
        `<li><div><strong>${e(p.nick)}</strong> ${i === 0 ? '<span class="star-pick">Star</span>' : ""}</div><div class="player-numbers"><b>${Number.isFinite(p.skill) ? p.skill.toFixed(2) : "—"}</b><small>${e(p.maps ?? "—")} maps</small></div></li>`,
    )
    .join("");
  return `<section class="roster"><h4>${e(team.name)}</h4>${rows ? "<ul>" + rows + "</ul>" : empty("Lineup unavailable.")}</section>`;
}
