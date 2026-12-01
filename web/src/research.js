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
} from "./ui.js";
import { draw } from "./charts.js";
import { marked } from "marked";
import DOMPurify from "dompurify";

const panel = (title, body) =>
  `<section class="panel"><h2>${e(title)}</h2>${body}</section>`;
const stat = (label, value, detail) =>
  `<div class="stat"><span>${e(label)}</span><strong>${e(value)}</strong><small>${e(detail)}</small></div>`;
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
    `<div class="stats">${stat("Overall accuracy", pct(overall), scored.length + " graded predictions" + (history.mock ? " · sample" : ""))}
    ${stat("Live accuracy", pct(live?.n ? live.accuracy : null), (live?.n ?? 0) + " pre-match predictions" + (metrics.mock ? " · sample" : ""))}</div>` +
    `<div class="charts-pair">${panel("Accuracy by month", '<div id="monthly"></div>')}${panel("Calibration", '<p>Observed win rate against predicted probability. The diagonal marks perfect calibration.</p><div id="calibration"></div>')}</div>` +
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
  function update() {
    const selected = rows.filter(
      (r) =>
        (!val("event") || String(r.event.id) === val("event")) &&
        (!val("team") ||
          [r.team1.id, r.team2.id].map(String).includes(val("team"))) &&
        (!val("source") || r.source === val("source")) &&
        (!val("outcome") || String(r.correct) === val("outcome")),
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
          selected.map((r) => {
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
              e(
                r.correct == null
                  ? "Pending"
                  : r.correct
                    ? "Correct"
                    : "Incorrect",
              ),
            ];
          }),
          "Past match predictions",
        )
      : empty("No predictions match these filters.");
  }
  root
    .querySelectorAll("select")
    .forEach((select) => (select.onchange = update));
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
      "<p>CSDA compares pre-match predictions against ranking and Elo baselines using a time-based test period. Accuracy measures correct picks. Log loss and Brier score measure the quality of the probabilities, with lower values indicating better predictions.</p>";
  else throw new Error("Could not load the methodology.");
  root.innerHTML =
    heading(
      "Model",
      "Evaluate the prediction model against simple baselines on the same test period.",
    ) +
    panel(
      "Benchmark results",
      `<p>${e(data.test_period.from)} to ${e(data.test_period.to)} · ${e(data.model_version)}</p>` +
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
                pct(m.accuracy),
                metric(m.log_loss),
                metric(m.brier),
              ]),
              "Model benchmarks",
            )
          : empty("No benchmark results yet.")),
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
              "Maps · 90d",
              "Map win rate · 90d",
            ],
            rows.map((t, i) => [
              String(i + 1),
              e(t.name),
              e(t.elo ?? "—"),
              e(t.hltv_rank ?? "—"),
              e(t.maps_played_90d ?? "—"),
              pct(t.map_winrate_90d),
            ]),
            "Teams by current Elo",
          ),
        ) +
        panel(
          "Elo history",
          `<label class="single">Team<select id="rating-team">${options(rows.map((t) => [t.id, t.name]))}</select></label><div id="elo"></div>`,
        )
      : empty("Team ratings will appear after the next export.")) +
    notice(source);
  if (rows.length) {
    const select = root.querySelector("#rating-team");
    function update() {
      const t = rows.find((t) => String(t.id) === select.value);
      graph(
        root.querySelector("#elo"),
        t.name + " Elo history",
        "line",
        axis("Date", "date"),
        axis("Elo", "elo"),
        t.elo_history,
      );
    }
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
