import { isChinese, locale, switchLanguage, t, viewLink } from "./i18n.js";
import "@fontsource/dm-sans/latin-400.css";
import "@fontsource/dm-sans/latin-600.css";
import "@fontsource/barlow-condensed/latin-600.css";
import "@fontsource/barlow-condensed/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "@fontsource/montserrat/latin-800.css";
import "./style.css";
import { icon, heading, empty, sample } from "./ui.js";
import { upcoming } from "./upcoming.js";

document.documentElement.lang = locale === "en-US" ? "en" : locale;
document.querySelector(".skip").textContent = t("Skip to content");

const pages = [
  ["upcoming", t("Schedule")],
  ["pickem", t("Major Pick’Em")],
  ["record", t("Track record")],
  ["teams", t("Team rankings")],
  ["model", t("Model")],
  ["analysis", t("Analysis")],
  ["about", t("About")],
];
const repositoryUrl = "https://github.com/" + __GITHUB_REPOSITORY__;
const names = new Map(pages);
const params = new URLSearchParams(location.search);
const requested = params.get("view") ?? document.body.dataset.view;
const key = requested === "match" || names.has(requested) ? requested : "upcoming";
const pageName = key === "match" ? t("Match details") : names.get(key);
const activeView = key === "match" ? "upcoming" : key;
const main = document.querySelector("#main");
const rail = document.querySelector("#rail");
rail.innerHTML = `<div class="nav-inner"><a class="brand" href="${viewLink("upcoming")}" aria-label="${t("CSMPA home")}"><svg viewBox="0 0 64 64" aria-hidden="true"><defs><mask id="brand-cut"><rect width="64" height="64" fill="#fff"/><path d="M6 48 24 30l10 10 18-18" fill="none" stroke="#000" stroke-width="10"/></mask></defs><g fill="none" stroke="var(--logo-line)" stroke-width="4"><g mask="url(#brand-cut)"><circle cx="29" cy="35" r="19"/><path d="M29 3v14M29 53v11M1 35h13M44 35h13"/></g><path d="M6 48 24 30l10 10 17-17"/></g><path d="M62 12 46 17l11 11z" fill="var(--logo-accent)"/><circle cx="29" cy="35" r="5" fill="var(--logo-accent)"/></svg>CSMPA</a>
  <span class="mobile-location">${pageName}</span><button id="language" type="button" lang="${isChinese ? "en" : "zh-CN"}" aria-label="${isChinese ? "Switch to English" : "切换为中文"}">${isChinese ? "English" : "中文"}</button><button id="nav-toggle" aria-expanded="false" aria-controls="navigation" aria-label="${t("Toggle navigation")}">${icon("menu")}</button>
  <div id="navigation"><nav aria-label="${t("Main navigation")}">${pages.map(([id, label]) => `<a href="${viewLink(id)}" ${id === activeView ? 'aria-current="page"' : ""}>${label}</a>`).join("")}</nav>
  <div class="nav-tools"><a href="${repositoryUrl}" aria-label="${t("Project on GitHub")}" title="${t("Project on GitHub")}">${icon("github")}</a><button id="theme"></button></div></div></div>`;
rail.querySelector("#language").onclick = switchLanguage;
const toggle = rail.querySelector("#nav-toggle");
function menu(open) {
  rail.classList.toggle("expanded", open);
  toggle.setAttribute("aria-expanded", String(open));
  toggle.innerHTML = icon(open ? "close" : "menu");
}
toggle.onclick = () => menu(toggle.getAttribute("aria-expanded") !== "true");
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && rail.classList.contains("expanded")) {
    menu(false);
    toggle.focus();
  }
});
document.addEventListener("click", (event) => {
  if (
    !event.composedPath().includes(rail) &&
    rail.classList.contains("expanded")
  )
    menu(false);
});
const media = matchMedia("(prefers-color-scheme: dark)");
let preference;
try {
  preference =
    localStorage.getItem("csmpa-theme") ?? localStorage.getItem("csda-theme");
} catch {}
const theme = rail.querySelector("#theme");
function setTheme() {
  const value = preference || (media.matches ? "dark" : "light");
  document.documentElement.dataset.theme = value;
  const label = value === "dark" ? t("Light mode") : t("Dark mode");
  theme.innerHTML =
    icon(value === "dark" ? "sun" : "moon") + "<span>" + label + "</span>";
  theme.setAttribute("aria-label", label);
  theme.title = label;
}
setTheme();
media.addEventListener("change", setTheme);
theme.onclick = () => {
  preference =
    document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  try {
    localStorage.setItem("csmpa-theme", preference);
  } catch {}
  setTheme();
};
if (params.has("view") || !document.body.dataset.view) document.title = pageName + " · CSMPA";
main.dataset.view = key;
main.innerHTML = `<div id="page"><p class="empty" role="status">${t("Loading {page}…", { page: pageName })}</p></div>`;
const root = main.querySelector("#page");
async function render() {
  try {
    let mock = false;
    if (key === "upcoming") mock = await upcoming(root);
    else if (key === "match") mock = await (await import("./match-detail.js")).matchDetail(root, params.get("id") ?? document.body.dataset.matchId);
    else if (key === "pickem") await (await import("./pickem.js")).render(root);
    else if (key === "about") {
      root.innerHTML =
        heading(
          t("About CSMPA"),
          t(
            "Counter-Strike Match Prediction & Analysis, an open project by David.",
          ),
        ) +
        `<div class="about-grid"><section class="about-cover"><h2>${t("The S-tier circuit")}</h2><p>${t("Every HLTV Major and international LAN with a prize pool of at least $250,000, starting with CS2 in September 2023.")}</p></section>
        <div class="about-notes"><section class="panel prose"><h2>${t("Data and predictions")}</h2><p>${t("Match schedules, map results, rankings and player statistics come from {hltv}. David’s collection and modelling pipeline exports the data displayed here.", { hltv: '<a href="https://www.hltv.org/">HLTV</a>' })}</p><p>${t("The {record} distinguishes predictions published before a match from historical backtests. Views marked “Sample data” use illustrative fixtures.", { record: `<a href="${viewLink("record")}">${t("track record")}</a>` })}</p></section>
        <section class="panel prose"><h2>${t("Author and source")}</h2><p>${t("Created by David. Explore the code and data contract on {github}.", { github: `<a href="${repositoryUrl}">GitHub</a>` })}</p></section></div></div>`;
    } else mock = await (await import("./research.js"))[key](root);
    root
      .querySelector(".page-head")
      .insertAdjacentHTML(
        "beforeend",
        '<span id="feed-status">' + (mock ? sample() : "") + "</span>",
      );
  } catch (error) {
    root.innerHTML =
      heading(pageName, "") +
      empty(t("This page could not load its data. Please try again.")) +
      `<button class="retry">${t("Retry")}</button>`;
    root.querySelector(".retry").onclick = () => location.reload();
    console.error(error);
  }
}
render();
