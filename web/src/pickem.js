import board from "virtual:major-pickem";
import { escape as e, heading, icon, pct, table, options } from "./ui.js";
import "./pickem.css";

const categories = [
  ["unbeaten", "3–0", "Undefeated"],
  ["advance", "3–1 / 3–2", "Advance with a loss"],
  ["winless", "0–3", "Winless"],
];
function selections(slot) {
  return board.teams
    .filter((team) => team.pick === slot)
    .sort((a, b) => b[slot] - a[slot]);
}
function card([slot, record, label]) {
  const rows = selections(slot);
  return `<section class="pick-card pick-${slot}"><header><div><span>${label}</span><h3>${record}</h3></div><small>${rows.length} picks</small></header>
    <ul>${rows.map((team) => `<li><span>${e(team.name)}</span><b>${pct(team[slot])}</b></li>`).join("")}</ul></section>`;
}
export function render(root) {
  const time = new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  });
  const source =
    "https://github.com/" +
    __GITHUB_REPOSITORY__ +
    "/blob/" +
    board.commit +
    "/web/data/upcoming.json";
  root.innerHTML =
    heading(
      "Major Pick’Em",
      "Pre-stage picks for the in-game Swiss challenge.",
    ) +
    `<section class="pick-cover"><div class="pick-cover-inner"><p>${icon("trophy")} ${e(board.stage)} · Swiss · Best of 3</p><h2>${e(board.event)}</h2><div>16 teams <i></i> 8 playoff spots <i></i> 10 picks</div></div>
    <div class="pick-time"><span>Opening round</span><time datetime="${board.firstMatch}">${e(time.format(new Date(board.firstMatch)))}</time></div></section>
    <section class="pick-board"><div class="pick-heading"><div><h2>Recommended picks</h2><p>Each percentage is the chance of hitting that exact slot.</p></div><div class="pick-pass"><b>${pct(board.passChance)}</b><span>chance of 5+ correct</span></div></div>
    <div class="pick-cards">${categories.map(card).join("")}</div></section>
    <section class="panel pick-field"><div class="pick-heading"><div><h2>Compare the field</h2><p>Playoff chance includes all three qualifying records.</p></div>
    <label>Sort by<select id="pick-sort">${options([
      ["qualify", "Playoff chance"],
      ["unbeaten", "Undefeated chance"],
      ["advance", "3–1 / 3–2 chance"],
      ["winless", "Winless chance"],
      ["seed", "Stage seed"],
    ])}</select></label></div><div id="pick-table"></div></section>
    <section class="panel pick-method"><h2>How the picks were made</h2><p>We simulated ${board.runs.toLocaleString("en-US")} full Swiss stages. The eight opening matches use CSMPA’s published series probabilities. For unannounced opponents, we converted the frozen map Elo ratings to best-of-three odds, assuming independent maps. Those ratings stay fixed throughout each run.</p>
    <p>Each round pairs teams with equal records. Opponents’ win–loss records and the initial seeds determine pairing priority, with rematches avoided. The ten distinct picks maximize expected correct slots. We estimated the chance of five or more correct picks on another ${board.checkRuns.toLocaleString("en-US")} simulated stages. Five correct picks complete the stage accuracy challenge; a team finishing 3–0 misses a 3–1 / 3–2 slot.</p>
    <p>This board is a pre-stage snapshot from <time datetime="${board.asOf}">${e(time.format(new Date(board.asOf)))}</time>. Submit picks in the game before the stage starts.</p>
    <div class="pick-sources"><a href="${source}">Frozen CSMPA export</a><a href="https://github.com/ValveSoftware/counter-strike_rules_and_regs/blob/main/major-supplemental-rulebook.md">Valve Swiss rules</a><a href="https://www.pglesports.com/cs2/pgl-major-singapore-2026/">PGL event format</a><a href="https://blast.tv/major/pickems/">Pick’Em slots</a></div></section>`;
  const select = root.querySelector("#pick-sort");
  function update() {
    const field = [...board.teams].sort((a, b) =>
      select.value === "seed"
        ? a.seed - b.seed
        : b[select.value] - a[select.value] || a.seed - b.seed,
    );
    root.querySelector("#pick-table").innerHTML = table(
      ["Team", "Playoff chance", "3–0", "3–1 / 3–2", "0–3", "Opening opponent"],
      field.map((t) => [
        e(t.name) + "<small>Seed " + t.seed + " · Elo " + e(t.elo) + "</small>",
        "<strong>" + pct(t.qualify) + "</strong>",
        ...categories.map(([slot]) =>
          t.pick === slot
            ? '<strong class="selected-odds" title="Recommended slot">' +
              pct(t[slot]) +
              "</strong>"
            : pct(t[slot]),
        ),
        e(t.opponent) + "<small>" + pct(t.opener) + " chance to win</small>",
      ]),
      "Simulated Stage 3 team probabilities",
    );
  }
  select.onchange = update;
  update();
}
