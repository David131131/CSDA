import {
  feed,
  escape as e,
  heading,
  notice,
  empty,
  table,
  options,
  pct,
  date,
  pill,
  icon,
} from "./ui.js";
import { lineup } from "./lineup.js";
import { draw } from "./charts.js";
import { marked } from "marked";
import DOMPurify from "dompurify";

const panel = (title, body) =>
  `<section class="panel"><h2>${e(title)}</h2>${body}</section>`;
function stat(label, value, detail) {
  const ring = Number.isFinite(value)
    ? `<svg class="stat-ring" viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="16"/><circle cx="20" cy="20" r="16" pathLength="100" stroke-dasharray="${value * 100} 100"/></svg>`
    : "";
  return `<div class="stat"><span>${e(label)}</span><strong>${pct(value)}</strong><small>${e(detail)}</small>${ring}</div>`;
}
function rateCell(value) {
  if (!Number.isFinite(value)) return "—";
  return `<span class="score-cell">${pct(value)}<i aria-hidden="true"><b style="width:${Math.max(0, Math.min(1, value)) * 100}%"></b></i></span>`;
}
function trend(history) {
  const points = (history || [])
    .filter((p) => Number.isFinite(p.elo))
    .slice()
    .sort((a, b) => a.date.localeCompare(b.date));
  if (points.length < 2) return "—";
  const min = Math.min(...points.map((p) => p.elo)),
    max = Math.max(...points.map((p) => p.elo));
  const path = points
    .map((p, i) =>
      [
        2 + (66 * i) / (points.length - 1),
        max === min ? 11 : 20 - (18 * (p.elo - min)) / (max - min),
      ].join(","),
    )
    .join(" ");
  return `<svg class="spark" viewBox="0 0 70 22" role="img" aria-label="Elo moved from ${e(points[0].elo)} to ${e(points.at(-1).elo)}"><polyline points="${path}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>`;
}
const metric = (v) => (Number.isFinite(v) ? v.toFixed(3) : "—");
const axis = (label, field, format) => ({ label, field, format });
function graph(host, title, chart, x, y, points, settings) {
  draw(
    host,
    { title, chart, x, y, series: [{ name: title, points }] },
    settings,
  );
}

export async function record(root) {
  const [history, metrics] = await Promise.all([
    feed("history"),
    feed("metrics"),
  ]);
  const rows = [...history.data.matches].sort(
    (a, b) => new Date(b.start_time) - new Date(a.start_time),
  );
  const scored = rows.filter((r) => typeof r.correct === "boolean");
  const overall = scored.length
    ? scored.filter((r) => r.correct).length / scored.length
    : null;
  const live = metrics.data.live;
  const catalog = (list) =>
    [...new Map(list.map((t) => [t.id, t.name])).entries()].sort((a, b) =>
      String(a[1]).localeCompare(String(b[1])),
    );
  const filter = (label, id, initial, items) =>
    `<label>${label}<select id="${id}">${options([["", initial], ...items])}</select></label>`;
  root.innerHTML =
    heading(
      "Track record",
      "Compare published predictions with match results and historical backtests.",
    ) +
    `<div class="stats">${stat("Overall accuracy", overall, scored.length + " graded predictions, including backtest" + (history.mock ? " · sample" : ""))}
    ${stat("Live accuracy", live?.n ? live.accuracy : null, (live?.n ? live.n + " pre-match predictions" : "Tracking starts with the next graded S-tier match") + (metrics.mock ? " · sample" : ""))}</div>` +
    `<div class="charts-pair">${panel("Accuracy by month", '<p>Share of graded predictions called correctly each month. Open the data table for monthly sample sizes.</p><div id="monthly"></div>')}${panel("Calibration", '<p>Observed win rate against predicted probability. The diagonal marks perfect calibration.</p><div id="calibration"></div>')}</div>` +
    notice(metrics, "Performance metrics") +
    panel(
      "Prediction history",
      `<div class="filters">${filter("Event", "event", "All events", catalog(rows.map((r) => r.event)))}
      ${filter("Team", "team", "All teams", catalog(rows.flatMap((r) => [r.team1, r.team2])))}
      ${filter("Source", "source", "All sources", [
        ["live", "Live"],
        ["backtest", "Backtest"],
      ])}
      ${filter("Outcome", "outcome", "All outcomes", [
        ["true", "Correct"],
        ["false", "Incorrect"],
      ])}</div>
      <div id="results" aria-live="polite"></div>`,
    ) +
    notice(history, "Prediction history");
  graph(
    root.querySelector("#monthly"),
    "Monthly accuracy",
    "line",
    axis("Month", "month"),
    axis("Accuracy", "accuracy", "percent"),
    metrics.data.accuracy_by_month,
  );
  graph(
    root.querySelector("#calibration"),
    "Calibration",
    "scatter",
    axis("Predicted", "predicted", "percent"),
    axis("Observed", "actual", "percent"),
    metrics.data.calibration,
    { diagonal: true },
  );
  const val = (id) => root.querySelector("#" + id).value;
  const pageSize = 12;
  let pageIndex = 0;
  function update() {
    const filters = Object.fromEntries(
      ["event", "team", "source", "outcome"].map((id) => [id, val(id)]),
    );
    const selected = rows.filter(
      (r) =>
        (!filters.event || String(r.event.id) === filters.event) &&
        (!filters.team ||
          [r.team1.id, r.team2.id].map(String).includes(filters.team)) &&
        (!filters.source || r.source === filters.source) &&
        (!filters.outcome || String(r.correct) === filters.outcome),
    );
    root.querySelector("#results").innerHTML = selected.length
      ? table(
          [
            "Date / event",
            "Match",
            "Prediction",
            "Winner / score",
            "Source",
            "Outcome",
          ],
          selected
            .slice(pageIndex * pageSize, (pageIndex + 1) * pageSize)
            .map((r) => {
              const pick =
                r.p_team1 === 0.5
                  ? "Even"
                  : (r.p_team1 > 0.5 ? r.team1 : r.team2).name;
              return [
                date(r.start_time, {
                  month: "short",
                  day: "numeric",
                  year: "numeric",
                }) +
                  "<small>" +
                  e(r.event.name) +
                  "</small>",
                e(r.team1.name) + " vs " + e(r.team2.name),
                e(pick) +
                  "<small>" +
                  pct(Math.max(r.p_team1, 1 - r.p_team1)) +
                  "</small>",
                e(r[r.winner]?.name ?? "Pending") +
                  "<small>" +
                  e(r.team1.name) +
                  " " +
                  e(r.score) +
                  " " +
                  e(r.team2.name) +
                  "</small>",
                pill(r.source),
                r.correct == null
                  ? "Pending"
                  : `<span class="outcome ${r.correct ? "good" : "miss"}">${icon(r.correct ? "check" : "close")}${r.correct ? "Correct" : "Incorrect"}</span>`,
              ];
            }),
          "Past match predictions",
          { mobileCards: true },
        )
      : empty("No predictions match these filters.");
    if (selected.length > pageSize) {
      const start = pageIndex * pageSize + 1,
        end = Math.min(selected.length, start + pageSize - 1);
      root
        .querySelector("#results")
        .insertAdjacentHTML(
          "beforeend",
          `<div class="paging"><span>${start}–${end} of ${selected.length} predictions</span><div><button data-step="-1" ${pageIndex === 0 ? "disabled" : ""}>Previous</button><button data-step="1" ${end === selected.length ? "disabled" : ""}>Next</button></div></div>`,
        );
    }
  }
  root.querySelector("#results").onclick = (event) => {
    const button = event.target.closest("button[data-step]");
    if (button) {
      pageIndex += Number(button.dataset.step);
      update();
      root.querySelector(".paging button:not(:disabled)")?.focus();
    }
  };
  root.querySelectorAll(".filters select").forEach(
    (select) =>
      (select.onchange = () => {
        pageIndex = 0;
        update();
      }),
  );
  update();
  return history.mock || metrics.mock;
}

export async function model(root) {
  const source = await feed("metrics");
  const data = source.data;
  const response = await fetch("./content/methodology.md", {
    headers: { Accept: "text/markdown" },
    cache: "no-cache",
  });
  let methodology;
  if (response.ok)
    methodology = DOMPurify.sanitize(marked.parse(await response.text()));
  else if (response.status === 404)
    methodology =
      "<p>CSMPA compares pre-match predictions against ranking and Elo baselines using a time-based test period. Accuracy measures correct picks. Log loss and Brier score measure the quality of the probabilities, with lower values indicating better predictions.</p>";
  else throw new Error("Could not load the methodology.");
  root.innerHTML =
    heading(
      "Model",
      "Evaluate the prediction model against simple baselines on the same test period.",
    ) +
    panel(
      "Benchmark results",
      `<p>${e(data.test_period.from ?? "—")} to ${e(data.test_period.to ?? "—")} · ${e(data.model_version)}</p>` +
        (data.models.length
          ? table(
              [
                "Model",
                "Type",
                "Matches",
                "Accuracy",
                "Log loss",
                "Brier score",
              ],
              data.models.map((m) => [
                e(m.name),
                pill(m.kind),
                e(m.n),
                rateCell(m.accuracy),
                metric(m.log_loss),
                metric(m.brier),
              ]),
              "Model benchmarks",
            )
          : empty("No benchmark results yet.")),
    ) +
    panel(
      "Map veto accuracy",
      data.veto
        ? `<p>Share of predicted maps that appeared in the series across ${e(data.veto.n)} evaluated matches.</p>` +
            table(
              ["Format", "Map hit rate", "Random baseline"],
              [1, 3, 5].map((n) => [
                "BO" + n,
                rateCell(data.veto["bo" + n + "_map_hit_rate"]),
                pct(data.veto["random_bo" + n]),
              ]),
              "Map veto accuracy by format",
            )
        : empty("Map veto evaluation is not available yet."),
    ) +
    panel(
      "Live results",
      data.live?.n
        ? table(
            ["Published picks", "Accuracy", "Log loss"],
            [
              [
                e(data.live.n),
                rateCell(data.live.accuracy),
                metric(data.live.log_loss),
              ],
            ],
            "Live prediction metrics",
          )
        : empty("No graded live predictions yet."),
    ) +
    panel("How it works", '<div class="prose">' + methodology + "</div>") +
    notice(source);
  return source.mock;
}

export async function teams(root) {
  const source = await feed("teams"),
    rows = [...source.data.teams].sort(
      (a, b) => (b.elo ?? -Infinity) - (a.elo ?? -Infinity),
    );
  root.innerHTML =
    heading(
      "Team rankings",
      "Current Elo ratings, recent map performance and rating history.",
    ) +
    (rows.length
      ? panel(
          "Elo leaderboard",
          table(
            [
              "Rank",
              "Team",
              "Elo",
              "HLTV rank",
              "Elo trend",
              "Maps · 90d",
              "Map win rate · 90d",
            ],
            rows.map((t, i) => [
              String(i + 1),
              `<button class="team-choice" data-team="${e(t.id)}" aria-controls="elo">${e(t.name)}</button>`,
              e(t.elo ?? "—"),
              e(t.hltv_rank ?? "—"),
              trend(t.elo_history),
              e(t.maps_played_90d ?? "—"),
              rateCell(t.map_winrate_90d),
            ]),
            "Teams by current Elo",
          ),
        ) +
        panel(
          "Elo history",
          `<div class="team-controls"><label>Team<select id="rating-team">${options(rows.map((t) => [t.id, t.name]))}</select></label><label>Compare with<select id="compare-team"><option value="">No comparison</option></select></label></div><div id="elo"></div><div id="team-lineups"></div>`,
        )
      : empty("Team ratings will appear after the next export.")) +
    notice(source);
  if (rows.length) {
    const select = root.querySelector("#rating-team");
    const compare = root.querySelector("#compare-team");
    function update() {
      const t = rows.find((t) => String(t.id) === select.value);
      const previous = compare.value;
      compare.innerHTML = options([
        ["", "No comparison"],
        ...rows
          .filter((other) => other.id !== t.id)
          .map((other) => [other.id, other.name]),
      ]);
      compare.value = previous === select.value ? "" : previous;
      const other = rows.find((team) => String(team.id) === compare.value);

      root
        .querySelectorAll(".team-choice")
        .forEach((b) =>
          b.setAttribute(
            "aria-pressed",
            String(b.dataset.team === select.value),
          ),
        );
      const selection = other ? [t, other] : [t];
      root.querySelector("#team-lineups").innerHTML =
        '<h3>Player lineups</h3><p class="skill-note">Opponent-adjusted player rating · 1.00 is average.</p><div class="rosters">' +
        selection.map(lineup).join("") +
        "</div>";
      draw(root.querySelector("#elo"), {
        title:
          selection.map((team) => team.name).join(" and ") + " Elo history",
        chart: "line",
        x: axis("Date", "date"),
        y: axis("Elo", "elo"),
        series: selection.map((team) => ({
          name: team.name,
          points: team.elo_history || [],
        })),
      });
    }
    root.querySelector(".scroll").onclick = (event) => {
      const button = event.target.closest("button[data-team]");
      if (!button) return;
      select.value = button.dataset.team;
      update();
      select.focus();
      select.scrollIntoView({ block: "center" });
    };
    compare.onchange = update;
    select.onchange = update;
    update();
  }
  return source.mock;
}

export async function analysis(root) {
  const index = await feed("eda/index");
  root.innerHTML =
    heading(
      "Match analysis",
      "Explore patterns in the historical S-tier match data.",
    ) + (index.mock ? notice(index, "Chart index") : "");
  if (!index.data.charts.length)
    root.insertAdjacentHTML(
      "beforeend",
      empty("No analysis charts have been published yet."),
    );
  const feeds = await Promise.allSettled(
    index.data.charts.map((id) => {
      if (typeof id !== "string" || !/^[-\w]+$/.test(id))
        throw new Error("Invalid chart ID.");
      return feed("eda/" + id);
    }),
  );
  for (const [i, result] of feeds.entries()) {
    if (result.status === "rejected") {
      root.insertAdjacentHTML(
        "beforeend",
        panel(index.data.charts[i], empty("This chart could not be loaded.")),
      );
      continue;
    }
    const source = result.value,
      spec = source.data;
    root.insertAdjacentHTML(
      "beforeend",
      panel(
        spec.title,
        "<p>" +
          e(spec.description) +
          '</p><div class="plot"></div>' +
          notice(source),
      ),
    );
    draw(root.lastElementChild.querySelector(".plot"), spec);
  }
  return (
    index.mock || feeds.some((f) => f.status === "fulfilled" && f.value.mock)
  );
}
