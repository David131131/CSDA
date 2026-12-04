import { t, viewLink } from "./i18n.js";
import { escape as e, empty, pct } from "./ui.js";

export const matchName = (match) => `${match.team1.name} ${t("vs")} ${match.team2.name}`;
export const matchLink = (match) => viewLink("match", { id: match.match_id });

// HLTV event 8302 contains both Stage 3 and the playoffs. PGL publishes
// the phase boundaries in Singapore time, regardless of the viewer's timezone.
const singaporePhases = [
  ["Stage 3", Date.parse("2026-12-02T00:00:00+08:00"), Date.parse("2026-12-07T00:00:00+08:00")],
  ["Playoffs", Date.parse("2026-12-10T00:00:00+08:00"), Date.parse("2026-12-14T00:00:00+08:00")],
];

export function displayEvent(match) {
  const { id, name } = match.event;
  const explicit = /^(.*?)\s+Stage ([123])$/i.exec(name);
  let phase = explicit ? `Stage ${explicit[2]}` : null;
  if (!phase && String(id) === "8302") {
    const start = Date.parse(match.start_time);
    phase = singaporePhases.find(([, from, until]) => start >= from && start < until)?.[0];
  }
  const title = t(explicit ? explicit[1] : name);
  return phase
    ? { id: `${id}:${phase}`, name: `${title} · ${t(phase)}`, phase: t(phase) }
    : { id, name: title };
}

export function stage(match) {
  const name = (match.stage || "").split("*").at(-1).trim();
  const swiss = /^Swiss round (\d+)(?: \(teams with a (\d+)[-–](\d+) record\))?(?:\.\s+(.+))?$/i.exec(name);
  if (!swiss) return t(name);
  let round = t("Swiss round {n}", { n: swiss[1] });
  if (swiss[2] !== undefined) round = t("{round} (teams with a {record} record)", { round, record: `${swiss[2]}–${swiss[3]}` });
  return swiss[4] ? t("{round}. {note}", { round, note: t(swiss[4]) }) : round;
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
  const label = t(match.winner || (match.status && match.status !== "upcoming") ? "Pre-match win probability" : "Win probability");
  const name = (team) => compact ? "" : `<small>${e(team.name)}</small>`;
  return `<div class="probability"><div class="prob"><b>${pct(p)} ${name(match.team1)}</b><span>${label}</span><b>${name(match.team2)} ${pct(1 - p)}</b></div>
    <div class="meter" aria-hidden="true"><i style="width:${p * 100}%"></i></div></div>`;
}
