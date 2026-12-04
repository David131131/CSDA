import { locale, siteUrl, t as tr } from "./i18n.js";
import current from "virtual:major-pickem";
import { boardKey } from "../pickem/identity.js";
import { escape as e, pct, table, options } from "./ui.js";
import "./pickem.css";
import { mountHub } from "./pick-board.js";

const categories = [
  ["unbeaten", "3–0", "Undefeated"],
  ["advance", "3–1 / 3–2", "Advance with a loss"],
  ["winless", "0–3", "Winless"],
];
export async function render(root) {
  const url = new URL(location.href);
  const key = document.body.dataset.board;
  let original = current;
  let archive;
  if (key && key !== boardKey(current)) {
    const response = await fetch(siteUrl(`boards/${encodeURIComponent(key)}.json`));
    if (!response.ok) throw new Error("Pick’Em archive is unavailable.");
    archive = await response.json();
    original = archive.original;
  }
  const isReplay = original.matrixMode === "replay";
  const selected = isReplay && url.searchParams.get("odds") === "matrix";
  const board = selected ? archive?.matrix ?? (await import("virtual:major-pickem-matrix")).default : original;
  if (selected) url.searchParams.delete("odds");
  else url.searchParams.set("odds", "matrix");
  if (!url.hash.startsWith("#picks=")) url.hash = "";
  const switcher = isReplay
    ? `<a class="pick-method-link replay-link" href="${e(url.pathname + url.search + url.hash)}">${tr(selected ? "View original pre-stage odds" : "Try the full-model replay")}</a>`
    : "";
  const time = new Intl.DateTimeFormat(locale, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  });
  const repository = "https://github.com/" + __GITHUB_REPOSITORY__;
  const source = board.usesMatrix
    ? repository + (archive ? "/tree/main/web/pickem/archives" : "/blob/main/web/pickem/stage.json")
    : repository + "/blob/" + board.commit + "/web/data/upcoming.json";
  const method = board.usesMatrix
    ? tr("We simulated {runs} Swiss stages using a frozen set of probabilities for all {pairs} best-of-three matchups. Team strength stays fixed throughout each simulated stage.", {
        runs: board.runs.toLocaleString(locale), pairs: board.matrixMatches,
      })
    : tr("We simulated {runs} full Swiss stages. The eight opening matches use CSMPA’s published series probabilities. For unannounced opponents, we converted the frozen map Elo ratings to best-of-three odds, assuming independent maps. Those ratings stay fixed throughout each run.", { runs: board.runs.toLocaleString(locale) });
  const snapshot = `<time datetime="${e(board.asOf)}">${e(time.format(new Date(board.asOf)))}</time>`;
  const dateNote = selected
    ? tr("This replay was built after kickoff using results recorded by {time}.", { time: snapshot })
    : tr("This board is a pre-stage snapshot from {time}. Submit picks in the game before the stage starts.", { time: snapshot });
  root.innerHTML = `<div id="major-hub"></div>
    <section id="field" tabindex="-1" class="panel pick-field"><div class="pick-heading"><div><h2>${tr("Compare the field")}</h2><p>${tr("Playoff chance includes all three qualifying records.")}</p></div>
    <label>${tr("Sort by")}<select id="pick-sort">${options([
      ["qualify", tr("Playoff chance")],
      ["unbeaten", tr("Undefeated chance")],
      ["advance", tr("3–1 / 3–2 chance")],
      ["winless", tr("Winless chance")],
      ["seed", tr("Stage seed")],
    ])}</select></label></div><div id="pick-table"></div></section>
    <section id="pick-method" tabindex="-1" class="panel pick-method"><h2>${tr("How the picks were made")}</h2><p>${method}</p>
    <p>${tr("Each round pairs teams with equal records. Opponents’ win–loss records and the initial seeds determine pairing priority, with rematches avoided. The ten distinct picks maximize expected correct slots. For every lineup, we estimate the chance of five or more correct picks across the same {runs} simulated stages, separate from the runs used to select the recommendations. Empty slots earn no points. Five correct picks complete the stage accuracy challenge; a team finishing 3–0 misses a 3–1 / 3–2 slot.", { runs: board.checkRuns.toLocaleString(locale) })}</p>
    <p>${dateNote}</p>
    <div class="pick-sources"><a href="${source}">${tr(board.usesMatrix ? "Matchup matrix data" : "Frozen CSMPA export")}</a><a href="https://github.com/ValveSoftware/counter-strike_rules_and_regs/blob/main/major-supplemental-rulebook.md">${tr("Valve Swiss rules")}</a><a href="https://www.pglesports.com/cs2/pgl-major-singapore-2026/">${tr("PGL event format")}</a><a href="https://blast.tv/major/pickems/">${tr("Pick’Em slots")}</a><a href="https://steamcommunity.com/market/search?appid=730&amp;q=Singapore+2026">${tr("Tournament sticker artwork")}</a></div></section>`;
  const hub = root.querySelector("#major-hub");
  mountHub(hub, board, time);
  if (isReplay) {
    hub.querySelector(".board-toolbar").insertAdjacentHTML("beforeend", switcher);
    const replay = hub.querySelector(".replay-link");
    replay.addEventListener("click", () => {
      url.hash = location.hash.startsWith("#picks=") ? location.hash : "";
      replay.href = url.href;
    });
  }
  if (selected) hub.querySelector(".board-toolbar").insertAdjacentHTML("afterend",
    `<p class="matrix-replay-note"><strong>${tr("Full-model replay")}</strong> · ${tr("Reconstructed after kickoff")}</p>`);
  const select = root.querySelector("#pick-sort");
  function update() {
    const field = [...board.teams].sort((a, b) =>
      select.value === "seed"
        ? a.seed - b.seed
        : b[select.value] - a[select.value] || a.seed - b.seed,
    );
    root.querySelector("#pick-table").innerHTML = table(
      [
        tr("Team"),
        tr("Playoff chance"),
        "3–0",
        "3–1 / 3–2",
        "0–3",
        tr("Opening opponent"),
      ],
      field.map((t) => [
        `${e(t.name)}<small>${e(tr("Seed {seed} · Elo {elo}", { seed: t.seed, elo: t.elo }))}</small>`,
        "<strong>" + pct(t.qualify) + "</strong>",
        ...categories.map(([slot]) =>
          t.pick === slot
            ? `<strong class="selected-odds" title="${tr("Model-recommended slot")}">` +
              pct(t[slot]) +
              "</strong>"
            : pct(t[slot]),
        ),
        `${e(t.opponent)}<small>${tr("{percent} chance to win", { percent: pct(t.opener) })}</small>`,
      ]),
      tr("Simulated {stage} team probabilities", { stage: tr(board.stage) }),
    );
  }
  select.onchange = update;
  update();
}
