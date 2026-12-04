import { siteUrl, isChinese, locale, t } from "./i18n.js";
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
import { displayEvent, matchLink, matchName } from "./match-ui.js";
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
  return `<svg class="spark" viewBox="0 0 70 22" role="img" aria-label="${e(t("Elo moved from {from} to {to}", { from: points[0].elo, to: points.at(-1).elo }))}"><polyline points="${path}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>`;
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
  const rows = history.data.matches
    .map(match => ({ ...match, eventLabel: displayEvent(match) }))
    .sort((a, b) => new Date(b.start_time) - new Date(a.start_time));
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
      t("Track record"),
      t(
        "Compare published predictions with match results and historical backtests.",
      ),
    ) +
    `<div class="stats">${stat(t("Overall accuracy"), overall, t("{count} graded predictions, including backtest", { count: scored.length }) + (history.mock ? t(" · sample") : ""))}
    ${stat(t("Live accuracy"), live?.n ? live.accuracy : null, (live?.n ? t("{count} pre-match predictions", { count: live.n }) : t("Tracking starts with the next graded S-tier match")) + (metrics.mock ? t(" · sample") : ""))}</div>` +
    `<div class="charts-pair">${panel(t("Accuracy by month"), `<p>${t("Share of graded predictions called correctly each month. Open the data table for monthly sample sizes.")}</p><div id="monthly"></div>`)}${panel(t("Calibration"), `<p>${t("Observed win rate against predicted probability. The diagonal marks perfect calibration.")}</p><div id="calibration"></div>`)}</div>` +
    notice(metrics, t("Performance metrics")) +
    panel(
      t("Prediction history"),
      `<div class="filters">${filter(t("Event"), "event", t("All events"), catalog(rows.map((r) => r.eventLabel)))}
      ${filter(t("Team"), "team", t("All teams"), catalog(rows.flatMap((r) => [r.team1, r.team2])))}
      ${filter(t("Source"), "source", t("All sources"), [
        ["live", t("Live")],
        ["backtest", t("Backtest")],
      ])}
      ${filter(t("Outcome"), "outcome", t("All outcomes"), [
        ["true", t("Correct")],
        ["false", t("Incorrect")],
      ])}</div>
      <div id="results" aria-live="polite"></div>`,
    ) +
    notice(history, t("Prediction history"));
  graph(
    root.querySelector("#monthly"),
    t("Monthly accuracy"),
    "line",
    axis(t("Month"), "month"),
    axis(t("Accuracy"), "accuracy", "percent"),
    metrics.data.accuracy_by_month,
  );
  graph(
    root.querySelector("#calibration"),
    t("Calibration"),
    "scatter",
    axis(t("Predicted"), "predicted", "percent"),
    axis(t("Observed"), "actual", "percent"),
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
        (!filters.event || String(r.eventLabel.id) === filters.event) &&
        (!filters.team ||
          [r.team1.id, r.team2.id].map(String).includes(filters.team)) &&
        (!filters.source || r.source === filters.source) &&
        (!filters.outcome || String(r.correct) === filters.outcome),
    );
    root.querySelector("#results").innerHTML = selected.length
      ? table(
          [
            t("Date / event"),
            t("Match"),
            t("Prediction"),
            t("Winner / score"),
            t("Source"),
            t("Outcome"),
          ],
          selected
            .slice(pageIndex * pageSize, (pageIndex + 1) * pageSize)
            .map((r) => {
              const pick =
                r.p_team1 === 0.5
                  ? t("Even")
                  : (r.p_team1 > 0.5 ? r.team1 : r.team2).name;
              return [
                date(r.start_time, {
                  month: "short",
                  day: "numeric",
                  year: "numeric",
                }) +
                  "<small>" +
                  e(r.eventLabel.name) +
                  "</small>",
                `<a href="${e(matchLink(r))}">${e(matchName(r))}</a>`,
                e(pick) +
                  "<small>" +
                  pct(Math.max(r.p_team1, 1 - r.p_team1)) +
                  "</small>",
                e(r[r.winner]?.name ?? t("Pending")) +
                  "<small>" +
                  e(r.team1.name) +
                  " " +
                  e(r.score) +
                  " " +
                  e(r.team2.name) +
                  "</small>",
                pill(t(r.source)),
                r.correct == null
                  ? t("Pending")
                  : `<span class="outcome ${r.correct ? "good" : "miss"}">${icon(r.correct ? "check" : "close")}${r.correct ? t("Correct") : t("Incorrect")}</span>`,
              ];
            }),
          t("Past match predictions"),
          { mobileCards: true },
        )
      : empty(t("No predictions match these filters."));
    if (selected.length > pageSize) {
      const start = pageIndex * pageSize + 1,
        end = Math.min(selected.length, start + pageSize - 1);
      root
        .querySelector("#results")
        .insertAdjacentHTML(
          "beforeend",
          `<div class="paging"><span>${t("{start}–{end} of {total} predictions", { start, end, total: selected.length })}</span><div><button data-step="-1" ${pageIndex === 0 ? "disabled" : ""}>${t("Previous")}</button><button data-step="1" ${end === selected.length ? "disabled" : ""}>${t("Next")}</button></div></div>`,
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
  const response = await fetch(
    siteUrl(isChinese ? "content/methodology.zh-CN.md" : "content/methodology.md"),
    {
      headers: { Accept: "text/markdown" },
      cache: "no-cache",
    },
  );
  let methodology;
  if (response.ok)
    methodology = DOMPurify.sanitize(marked.parse(await response.text()));
  else if (response.status === 404)
    methodology = `<p>${t("CSMPA compares pre-match predictions against ranking and Elo baselines using a time-based test period. Accuracy measures correct picks. Log loss and Brier score measure the quality of the probabilities, with lower values indicating better predictions.")}</p>`;
  else throw new Error("Could not load the methodology.");
  const current = data.current_model;
  const replay = current?.replay;
  const exactRate = new Intl.NumberFormat(locale, { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const currentModel = replay ? panel(t("Current BO3 / BO5 model"),
    `<p>${t("{from} to before {until} UTC · Historical development replay", { from: e(replay.from), until: e(replay.until) })} · ${e(current.revision)}</p>` +
    table([t("Model"), t("Matches"), t("Accuracy"), t("Log loss"), t("Brier score")],
      [[t("Five-model weighted ensemble"), replay.current.overall],
        [t("Previous production model"), replay.previous.overall],
        [t("VRS challenger"), replay.vrs.overall]].map(([label, row], index) => [
        e(label), e(row.n), index === 0 ? `<strong>${exactRate.format(row.accuracy)}</strong>` : exactRate.format(row.accuracy),
        metric(row.log_loss), metric(row.brier),
      ]), t("BO3 / BO5 historical comparison")) +
    `<p>${t("Correct picks by format · BO3 {bo3} · BO5 {bo5}", {
      bo3: `${Math.round(replay.current.formats[3].accuracy * replay.current.formats[3].n)}/${replay.current.formats[3].n}`,
      bo5: `${Math.round(replay.current.formats[5].accuracy * replay.current.formats[5].n)}/${replay.current.formats[5].n}`,
    })}</p>`) : "";
  const trial = data.prospective;
  const prospective = trial
    ? panel(
        t("Prospective evaluation"),
        `<p>${e(trial.revision)} · ${t("Matches starting on or after {date} UTC", { date: e(trial.from) })}</p>` +
          (trial.n
            ? table(
                [t("Model"), t("Matches"), t("Accuracy"), t("Log loss")],
                [
                  [t("Model"), trial.model],
                  [t("Elo"), trial.elo],
                  [t("Higher HLTV rank"), trial.rank],
                ].map(([label, m]) => [label, e(m.n), rateCell(m.accuracy), metric(m.log_loss)]),
                t("Prospective evaluation"),
              )
            : empty(t("Awaiting the first graded forecast from this model version."))),
      )
    : "";
  const challenger = data.vrs_trial;
  const vrsComparison = challenger ? panel(
    t("VRS pre-match trial"),
    challenger.n
      ? `<p>${t("{count} of {total} paired forecasts used VRS", { count: e(challenger.vrs_covered), total: e(challenger.n) })}</p>` +
        table([t("Model"), t("Matches"), t("Accuracy"), t("Log loss"), t("Brier score")],
          [[t(current ? "Previous production model" : "Published model"), challenger.current], [t("VRS challenger"), challenger.candidate]].map(([label, m]) =>
            [label, e(m.n), rateCell(m.accuracy), metric(m.log_loss), metric(m.brier)]),
          t("VRS pre-match trial"))
      : empty(t("Waiting for the first completed match with both forecasts published before kickoff.")),
  ) : "";
  root.innerHTML =
    heading(
      t("Model"),
      t(
        "Evaluate the prediction model against simple baselines on the same test period.",
      ),
    ) +
    currentModel + prospective +
    vrsComparison +
    panel(
      t(data.evaluation_kind === "development_replay" ? "Historical development replay" : "Benchmark results"),
      `<p>${t("{from} to {to}", { from: e(data.test_period.from ?? "—"), to: e(data.test_period.to ?? "—") })} · ${e(data.benchmark_revision ?? data.model_version)}</p>` +
        (data.models.length
          ? table(
              [
                t("Model"),
                t("Type"),
                t("Matches"),
                t("Accuracy"),
                t("Log loss"),
                t("Brier score"),
              ],
              data.models.map((m) => [
                e(t(m.name)),
                pill(t(m.kind)),
                e(m.n),
                rateCell(m.accuracy),
                metric(m.log_loss),
                metric(m.brier),
              ]),
              t("Model benchmarks"),
            )
          : empty(t("No benchmark results yet."))),
    ) +
    panel(
      t("Map veto accuracy"),
      data.veto
        ? `<p>${t("Share of predicted maps that appeared in the series across {count} evaluated matches.", { count: e(data.veto.n) })}</p>` +
            table(
              [t("Format"), t("Map hit rate"), t("Random baseline")],
              [1, 3, 5].map((n) => [
                "BO" + n,
                rateCell(data.veto["bo" + n + "_map_hit_rate"]),
                pct(data.veto["random_bo" + n]),
              ]),
              t("Map veto accuracy by format"),
            )
        : empty(t("Map veto evaluation is not available yet.")),
    ) +
    panel(
      t("Live results"),
      data.live?.n
        ? table(
            [t("Published picks"), t("Accuracy"), t("Log loss")],
            [
              [
                e(data.live.n),
                rateCell(data.live.accuracy),
                metric(data.live.log_loss),
              ],
            ],
            t("Live prediction metrics"),
          )
        : empty(t("No graded live predictions yet.")),
    ) +
    panel(t("How it works"), '<div class="prose">' + methodology + "</div>") +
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
      t("Team rankings"),
      t("Current Elo ratings, recent map performance and rating history."),
    ) +
    (rows.length
      ? panel(
          t("Elo leaderboard"),
          table(
            [
              t("Rank"),
              t("Team"),
              "Elo",
              t("HLTV rank"),
              t("Elo trend"),
              t("Maps · 90d"),
              t("Map win rate · 90d"),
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
            t("Teams by current Elo"),
          ),
        ) +
        panel(
          t("Elo history"),
          `<div class="team-controls"><label>${t("Team")}<select id="rating-team">${options(rows.map((t) => [t.id, t.name]))}</select></label><label>${t("Compare with")}<select id="compare-team"><option value="">${t("No comparison")}</option></select></label></div><div id="elo"></div><div id="team-lineups"></div>`,
        )
      : empty(t("Team ratings will appear after the next export."))) +
    notice(source);
  if (rows.length) {
    const select = root.querySelector("#rating-team");
    const compare = root.querySelector("#compare-team");
    function update() {
      const team = rows.find((t) => String(t.id) === select.value);
      const previous = compare.value;
      compare.innerHTML = options([
        ["", t("No comparison")],
        ...rows
          .filter((other) => other.id !== team.id)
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
      const selection = other ? [team, other] : [team];
      root.querySelector("#team-lineups").innerHTML =
        `<h3>${t("Player lineups")}</h3><p class="skill-note">${t("Opponent-adjusted K/D form · 1.00 is neutral.")}</p><div class="rosters">` +
        selection.map(lineup).join("") +
        "</div>";
      draw(root.querySelector("#elo"), {
        title: t("{teams} Elo history", {
          teams: selection.map((team) => team.name).join(t(" and ")),
        }),
        chart: "line",
        x: axis(t("Date"), "date"),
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
      t("Match analysis"),
      t("Explore patterns in the historical S-tier match data."),
    ) + (index.mock ? notice(index, t("Chart index")) : "");
  if (!index.data.charts.length)
    root.insertAdjacentHTML(
      "beforeend",
      empty(t("No analysis charts have been published yet.")),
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
        panel(
          index.data.charts[i],
          empty(t("This chart could not be loaded.")),
        ),
      );
      continue;
    }
    const source = result.value,
      spec = source.data;
    root.insertAdjacentHTML(
      "beforeend",
      panel(
        t(spec.title),
        "<p>" +
          e(isChinese && spec.description_zh ? spec.description_zh : t(spec.description)) +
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
