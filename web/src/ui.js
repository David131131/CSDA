import { locale, siteUrl, t } from "./i18n.js";
import calendar from "lucide/icons/calendar-days.svg?raw";
import history from "lucide/icons/history.svg?raw";
import model from "lucide/icons/cpu.svg?raw";
import teams from "lucide/icons/shield.svg?raw";
import analysis from "lucide/icons/chart-no-axes-combined.svg?raw";
import about from "lucide/icons/info.svg?raw";
import clock from "lucide/icons/clock-3.svg?raw";
import trophy from "lucide/icons/trophy.svg?raw";
import external from "lucide/icons/external-link.svg?raw";
import sun from "lucide/icons/sun.svg?raw";
import moon from "lucide/icons/moon.svg?raw";
import menu from "lucide/icons/menu.svg?raw";
import down from "lucide/icons/chevron-down.svg?raw";
import right from "lucide/icons/arrow-right.svg?raw";
import left from "lucide/icons/arrow-left.svg?raw";
import layers from "lucide/icons/layers.svg?raw";

import signal from "lucide/icons/radio.svg?raw";
import github from "lucide/icons/github.svg?raw";
import close from "lucide/icons/x.svg?raw";

import map from "lucide/icons/map.svg?raw";
import players from "lucide/icons/users-round.svg?raw";
import check from "lucide/icons/check.svg?raw";
const icons = {
  map,
  players,
  check,
  signal,
  github,
  close,
  calendar,
  history,
  model,
  teams,
  analysis,
  about,
  clock,
  trophy,
  external,
  sun,
  moon,
  menu,
  down,
  right,
  left,
  layers,
};
export const icon = (key) =>
  '<span class="icon" aria-hidden="true">' + icons[key] + "</span>";
export const escape = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (ch) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        ch
      ],
  );
export const pct = (value) =>
  Number.isFinite(value)
    ? new Intl.NumberFormat(locale, {
        style: "percent",
        maximumFractionDigits: 1,
      }).format(value)
    : "—";
export const date = (value, options) =>
  new Date(value).toLocaleDateString(locale, options);
export const day = (value) =>
  date(value, {
    weekday: "long",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
export const time = (value) =>
  new Date(value).toLocaleTimeString(locale, {
    hour: "numeric",
    minute: "2-digit",
  });
export const empty = (message) =>
  '<p class="empty">' + escape(message) + "</p>";
export const sample = () =>
  `<span class="badge sample">${t("Sample data")}</span>`;
export const pill = (s) => '<span class="badge">' + escape(s) + "</span>";
export const heading = (title, desc) =>
  '<header class="page-head"><div><h1>' +
  escape(title) +
  "</h1><p>" +
  escape(desc) +
  "</p></div></header>";
export const notice = (feed, label = "") =>
  '<div class="source">' +
  (feed.mock ? sample() : "") +
  escape(label) +
  (feed.data.generated_at
    ? " " +
      escape(
        t("Updated {time}", {
          time: new Date(feed.data.generated_at).toLocaleString(locale, {
            dateStyle: "medium",
            timeStyle: "short",
          }),
        }),
      )
    : "") +
  "</div>";

export function table(headers, rows, caption, { mobileCards = false } = {}) {
  return (
    '<div class="scroll"><table' +
    (mobileCards ? ' class="mobile-cards"' : "") +
    '><caption class="sr">' +
    escape(caption) +
    "</caption><thead><tr>" +
    headers.map((h) => '<th scope="col">' + escape(h) + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (row) =>
          "<tr>" +
          row
            .map(
              (c, i) =>
                "<td>" +
                (mobileCards
                  ? '<span class="cell-label" aria-hidden="true">' +
                    escape(headers[i]) +
                    "</span>"
                  : "") +
                c +
                "</td>",
            )
            .join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}

export function options(items) {
  return items
    .map(
      ([value, label]) =>
        '<option value="' + escape(value) + '">' + escape(label) + "</option>",
    )
    .join("");
}

export async function feed(file) {
  // Vite dev serves index.html for missing paths if the request accepts HTML.
  for (const folder of ["data", "mock"]) {
    const r = await fetch(siteUrl(folder + "/" + file + ".json"), {
      headers: { Accept: "application/json" },
      cache: "no-cache",
    });
    if (r.status === 404) continue;
    if (!r.ok)
      throw new Error("Could not load " + file + " (" + r.status + ").");
    return { data: await r.json(), mock: folder === "mock" };
  }
  throw new Error("Missing data file: " + file + ".json");
}
