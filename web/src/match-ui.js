import { t, viewLink } from "./i18n.js";
import { escape as e, empty, pct } from "./ui.js";

export const matchName = (match) => `${match.team1.name} ${t("vs")} ${match.team2.name}`;
export const matchLink = (match) => viewLink("match", { id: match.match_id });

export function stage(match) {
  const name = (match.stage || "").split("*").at(-1).trim();
  const swiss = /^Swiss round (\d+)(?: \(teams with a (\d+)[-–](\d+) record\))?$/i.exec(name);
  if (!swiss) return t(name);
  const round = t("Swiss round {n}", { n: swiss[1] });
  return swiss[2] === undefined
    ? round
    : t("{round} (teams with a {record} record)", { round, record: `${swiss[2]}–${swiss[3]}` });
}

export function tags(match) {
  const format = match.best_of ? '<span class="tag">BO' + e(match.best_of) + "</span>" : "";
  const location = typeof match.lan === "boolean" ? '<span class="tag">' + t(match.lan ? "LAN" : "Online") + "</span>" : "";
  return format + location;
}

export function probability(match, compact = false) {
  const p = match.p_team1;
  if (!Number.isFinite(p) || p < 0 || p > 1)
    return empty(t("Win probability pending."));
  const label = t(match.winner ? "Pre-match win probability" : "Win probability");
  const name = (team) => compact ? "" : `<small>${e(team.name)}</small>`;
  return `<div class="probability"><div class="prob"><b>${pct(p)} ${name(match.team1)}</b><span>${label}</span><b>${name(match.team2)} ${pct(1 - p)}</b></div>
    <div class="meter" aria-hidden="true"><i style="width:${p * 100}%"></i></div></div>`;
}
