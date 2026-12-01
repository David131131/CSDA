import * as Plot from "@observablehq/plot";
import { escape as e, empty, pct, table } from "./ui.js";

const palette = [
  "var(--chart1)",
  "var(--chart2)",
  "#318d9a",
  "#c4783d",
  "#7995d6",
];
const display = (v, format) =>
  format === "percent" ? pct(v) : String(v ?? "—");

export function draw(host, spec, { diagonal = false } = {}) {
  const { x, y, chart } = spec;
  const points = spec.series.flatMap((s) =>
    s.points
      .filter((p) => p[x.field] != null && p[y.field] != null)
      .map((p) => ({ x: p[x.field], y: p[y.field], group: s.name, n: p.n })),
  );
  if (!points.length) {
    host.innerHTML = empty("No observations available yet.");
    return;
  }
  const isHeat = chart === "heatmap",
    isBar = chart === "bar",
    groups = spec.series.map((s) => s.name);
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
    (p.n == null ? "" : "\nObservations: " + p.n);
  const options = { x: "x", y: "y", title };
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
          p.group + "\n" + p.x + " × " + p.y + "\nObservations: " + p.count,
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
    host.innerHTML = empty("Unsupported chart type.");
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
      ? { scheme: "greens", legend: true, label: "Observations" }
      : { range: palette, domain: groups, legend: groups.length > 1 },
    marks,
  };
  if (isBar && groups.length > 1) {
    config.fx = { label: x.label };
    config.x = { axis: null };
  }
  // Dates stay literal calendar dates. Thin categorical ticks on narrow screens.
  if (chart === "line" && typeof points[0].x === "string") {
    const labels = [...new Set(points.map((p) => p.x))].sort();
    config.x.domain = labels;
    config.x.ticks = labels.filter(
      (_, i) =>
        i %
          Math.ceil(
            labels.length / Math.max(2, Math.floor(host.clientWidth / 90)),
          ) ===
        0,
    );
  }
  const graph = Plot.plot(config);
  graph.setAttribute("aria-label", spec.title);
  const rows = points.map((p) => [
    e(p.group),
    e(display(p.x, x.format)),
    e(display(p.y, y.format)),
    e(p.n ?? "—"),
  ]);
  host.innerHTML =
    '<details class="chart-data"><summary>View chart data</summary>' +
    table(["Series", x.label, y.label, "Observations"], rows, spec.title) +
    "</details>";
  host.prepend(graph);
}
