import { t } from "./i18n.js";
import { date, escape as e, pct } from "./ui.js";

const validChance = (p) => Number.isFinite(p) && p >= 0 && p <= 1;

function legend(match) {
  return `<div class="duel-legend">${["team1", "team2"].map((side) =>
    `<span class="${side}"><i aria-hidden="true"></i>${e(match[side].name)}</span>`
  ).join("")}</div>`;
}

export function mapChart(match) {
  const maps = (match.maps || []).filter(map => validChance(map.p_team1));
  if (!maps.length) return "";
  return `<figure class="duel-chart" aria-label="${t("Map win odds")}">
    <figcaption>${t("Map win odds")}</figcaption>${legend(match)}
    <ul class="duel-rows">${maps.map(({map, p_team1: p}) =>
      `<li class="map-duel"><strong>${e(map)}</strong>
        <span class="duel-number team1"><span class="sr">${e(match.team1.name)} </span>${pct(p)}</span>
        <span class="duel-split" aria-hidden="true"><i style="width:${p * 100}%"></i></span>
        <span class="duel-number team2"><span class="sr">${e(match.team2.name)} </span>${pct(1-p)}</span></li>`
    ).join("")}</ul>
    <p class="duel-footnote">${t("The center line marks even odds on a neutral pick.")}</p></figure>`;
}

export function playerChart(match) {
  const players = ["team1", "team2"].flatMap(side => (match[side].players || [])
    .filter(p => Number.isFinite(p.skill) && p.skill >= 0 && p.maps !== 0)
    .map(p => ({ ...p, side }))).sort((a, b) => b.skill - a.skill);
  if (!players.length) return "";
  const distance = Math.max(0.1, ...players.map(p => Math.abs(p.skill - 1)));
  const extent = Math.ceil(distance * 10 - 1e-9) / 10;
  const min = Math.max(0, 1 - extent);
  const max = 1 + extent;
  const position = value => (value - min) / (max - min) * 100;
  const neutral = position(1);
  return `<figure class="duel-chart" aria-label="${t("Player form comparison")}" style="--neutral:${neutral}%">
    <figcaption>${t("Player form comparison")}</figcaption>${legend(match)}
    <div class="form-axis" aria-hidden="true"><div class="form-scale"><span>${min.toFixed(2)}</span><b style="left:${neutral}%">1.00</b><span>${max.toFixed(2)}</span></div></div>
    <ol class="duel-rows">${players.map(p => {
      const point = position(p.skill);
      return `<li class="form-row ${p.side}"><strong>${e(p.nick)}<span class="sr"> · ${e(match[p.side].name)}</span></strong>
        <span class="form-track" aria-hidden="true"><i style="left:${Math.min(point, neutral)}%;width:${Math.abs(point-neutral)}%"></i><b style="left:${point}%"></b></span>
        <span class="duel-number">${p.skill.toFixed(2)}</span></li>`;
    }).join("")}</ol></figure>`;
}

export function resultCharts(match, history) {
  const score = /^(\d+)\s*[-–:]\s*(\d+)$/.exec(match.score);
  const ids = [match.team1.id, match.team2.id];
  const meetings = ids.every(id => id != null) ? history.filter(row =>
    Date.parse(row.start_time) < Date.parse(match.start_time) &&
    ["team1", "team2"].includes(row.winner) &&
    ids.includes(row.team1.id) && ids.includes(row.team2.id)
  ).sort((a, b) => Date.parse(b.start_time) - Date.parse(a.start_time)).slice(0, 5) : [];
  if (!score && !meetings.length) return "";
  return `<section class="panel result-charts"><h2>${t("Match comparison")}</h2>
    ${score ? `<figure class="duel-chart"><figcaption>${t("Maps won")}</figcaption>
      ${["team1", "team2"].map((side, i) => {
        const count = Number(score[i+1]);
        const total = Number(score[1]) + Number(score[2]);
        return `<div class="score-row ${side}"><strong>${e(match[side].name)}</strong><span class="score-track" aria-hidden="true"><i style="width:${total ? count/total*100 : 0}%"></i></span><b>${count}</b></div>`;
      }).join("")}</figure>` : ""}
    ${meetings.length ? `<figure class="duel-chart"><figcaption>${t("Previous meetings in the archive")}</figcaption>
      <ul class="duel-rows">${meetings.map(row => `<li class="meeting-row"><time>${e(date(row.start_time,{year:"numeric",month:"short",day:"numeric"}))}</time>
        <strong>${e(t("{team} won", { team:row[row.winner].name }))}</strong>
        <span>${e(row.team1.name)} ${e(row.score)} ${e(row.team2.name)}</span></li>`).join("")}</ul></figure>` : ""}</section>`;
}
