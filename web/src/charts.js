import { isChinese, locale, t } from "./i18n.js";
import * as Plot from "@observablehq/plot";
import { escape as e, empty, pct, table } from "./ui.js";

const palette = [
  "var(--chart1)",
  "var(--chart2)",
  "#318d9a",
  "#c4783d",
  "#7995d6",
  "#b8486b",
  "#8c8a2e",
];
const display = (v, format) =>
  format === "percent" ? pct(v) : String(v ?? "—");

const observers = new WeakMap();

export function draw(host, spec, { diagonal = false } = {}) {
  observers.get(host)?.disconnect();
  const { chart } = spec;
  const x = { ...spec.x, label: t(spec.x.label) };
  const y = { ...spec.y, label: t(spec.y.label) };
  const points = spec.series.flatMap((s) =>
    s.points
      .filter((p) => p[x.field] != null && p[y.field] != null)
      .map((p) => ({
        x: typeof p[x.field] === "string" ? t(p[x.field]) : p[x.field],
        y: p[y.field],
        group: t(s.name),
        n: p.n,
      })),
  );
  if (!points.length) {
    host.innerHTML = empty(t("No observations available yet."));
    return;
  }
  const isHeat = chart === "heatmap",
    isBar = chart === "bar",
    groups = spec.series.map((s) => t(s.name));
  const title = (p) =>
    p.group +
    "\n" +
    x.label +
    ": " +
    display(p.x, x.format) +
    "\n" +
    y.label +
    ": " +
    display(p.y, y.format) +
    (p.n == null ? "" : "\n" + t("Observations") + ": " + p.n);
  // Keep export labels in the table and space ISO dates by elapsed calendar time.
  const calendar =
    chart === "line" &&
    points.every(
      (p) =>
        typeof p.x === "string" &&
        /^\d{4}-\d{2}(-\d{2})?$/.test(p.x) &&
        Number.isFinite(Date.parse(p.x)),
    );
  if (calendar) {
    for (const p of points) p.when = new Date(p.x);
    points.sort((a, b) => a.when - b.when);
  }
  const options = { x: calendar ? "when" : "x", y: "y", title };
  const marks = [];
  if (diagonal)
    marks.push(
      Plot.line(
        [
          [0, 0],
          [1, 1],
        ],
        { stroke: "currentColor", strokeOpacity: 0.45, strokeDasharray: "4 4" },
      ),
    );
  if (isBar) {
    marks.push(
      Plot.barY(points, {
        ...options,
        fill: "group",
        rx: 3,
        ...(groups.length > 1 ? { fx: "x", x: "group" } : {}),
      }),
      Plot.ruleY([0]),
    );
  } else if (isHeat) {
    // The contract supplies x, y and optional n. Each occupied cell shows
    // observation count when given, otherwise the number of supplied points.
    const cells = new Map();
    for (const p of points) {
      const key = JSON.stringify([p.group, p.x, p.y]);
      const cell = cells.get(key) || { ...p, count: 0 };
      cell.count += p.n ?? 1;
      cells.set(key, cell);
    }
    marks.push(
      Plot.cell([...cells.values()], {
        ...options,
        fill: "count",
        inset: 1,
        ...(groups.length > 1 ? { fy: "group" } : {}),
        title: (p) =>
          p.group +
          "\n" +
          p.x +
          " × " +
          p.y +
          "\n" +
          t("Observations") +
          ": " +
          p.count,
      }),
    );
  } else if (chart === "scatter")
    marks.push(
      Plot.dot(points, {
        ...options,
        fill: "group",
        stroke: "var(--paper)",
        strokeWidth: 1.5,
        r: 6,
      }),
    );
  else if (chart === "line")
    marks.push(
      Plot.line(points, { ...options, stroke: "group", strokeWidth: 2.5 }),
      Plot.dot(points, {
        ...options,
        fill: "group",
        stroke: "var(--paper)",
        strokeWidth: 1.5,
        r: 4.5,
      }),
    );
  else {
    host.innerHTML = empty(t("Unsupported chart type."));
    return;
  }

  const config = {
    width: Math.max(280, host.clientWidth - 4),
    height: 260,
    marginLeft: 58,
    marginBottom: 52,
    marginTop: 32,
    marginRight: 24,
    style: {
      background: "transparent",
      color: "inherit",
      fontFamily: "inherit",
      fontSize: "12px",
    },
    x: {
      label: x.label,
      ticks: 5,
      ...(x.format === "percent" ? { tickFormat: ".0%" } : {}),
      ...(isHeat || isBar ? { type: "band" } : {}),
      ...(diagonal ? { domain: [0, 1] } : {}),
    },
    y: {
      label: y.label,
      grid: !isHeat,
      ticks: 5,
      ...(isHeat ? { type: "band" } : {}),
      ...(y.format === "percent" ? { tickFormat: ".0%" } : {}),
      ...(diagonal ? { domain: [0, 1] } : {}),
    },
    color: isHeat
      ? { scheme: "greens", legend: true, label: t("Observations") }
      : { range: palette, domain: groups, legend: groups.length > 1 },
    marks,
  };
  if (isBar && groups.length > 1) {
    config.fx = { label: x.label };
    config.x = { axis: null };
  }
  if (isBar) {
    const scale = groups.length > 1 ? config.fx : config.x;
    scale.domain = [...new Set(points.map((p) => p.x))];
  }
  if (calendar) config.x.type = "utc";
  const labels = [...new Set(points.map((p) => p.x))];
  function plot(width) {
    config.width = width;
    if (chart === "line" && typeof points[0].x === "string") {
      const count = Math.max(2, Math.floor((width - 75) / 90));
      const stride = Math.max(1, Math.ceil((labels.length - 1) / (count - 1)));
      const shown = labels.filter(
        (_, i) =>
          (i % stride === 0 &&
            (i === 0 || i <= labels.length - 1 - stride / 2)) ||
          i === labels.length - 1,
      );
      if (calendar) {
        config.x.ticks = shown.map((label) => new Date(label));
        config.x.tickFormat = isChinese
          ? (value) =>
              new Intl.DateTimeFormat(locale, {
                month: "numeric",
                ...(labels[0].length === 7
                  ? { year: "2-digit" }
                  : {
                      day: "numeric",
                      ...(labels[0].slice(0, 4) === labels.at(-1).slice(0, 4)
                        ? {}
                        : { year: "2-digit" }),
                    }),
                timeZone: "UTC",
              }).format(value)
          : labels.every((v) => v.length === 7)
            ? "%b %y"
            : labels[0].slice(0, 4) === labels.at(-1).slice(0, 4)
              ? "%b %d"
              : "%b %d, %y";
      } else {
        config.x.domain = labels;
        config.x.ticks = shown;
      }
    }
    if (isBar) {
      // Tilt category labels when they would collide, e.g. map names on a phone.
      const scale = groups.length > 1 ? config.fx : config.x;
      const longest = Math.max(...labels.map((l) => String(l).length));
      const slot =
        (width - config.marginLeft - config.marginRight) / labels.length;
      const tilt = longest * 6.5 > slot - 6;
      scale.tickRotate = tilt ? -35 : 0;
      scale.textAnchor = tilt ? "end" : undefined;
      config.marginBottom = tilt ? Math.min(130, 30 + longest * 5.5) : 52;
      config.height = 208 + config.marginBottom;
    }
    const graph = Plot.plot(config);
    graph.setAttribute("aria-label", t(spec.title));
    return graph;
  }
  const rows = points.map((p) => [
    e(p.group),
    e(display(p.x, x.format)),
    e(display(p.y, y.format)),
    e(p.n ?? "—"),
  ]);
  host.innerHTML =
    `<details class="chart-data"><summary>${t("View chart data")}</summary>` +
    table(
      [t("Series"), x.label, y.label, t("Observations")],
      rows,
      t(spec.title),
    ) +
    "</details>";
  let width = Math.max(200, Math.floor(host.clientWidth));
  let graph = plot(width);
  host.prepend(graph);
  const observer = new ResizeObserver(([entry]) => {
    const next = Math.floor(entry.contentRect.width);
    if (next < 200 || next === width) return;
    width = next;
    const replacement = plot(width);
    graph.replaceWith(replacement);
    graph = replacement;
  });
  observer.observe(host);
  observers.set(host, observer);
}
