import "@fontsource/dm-sans/latin-400.css";
import "@fontsource/dm-sans/latin-600.css";
import "@fontsource/barlow-condensed/latin-600.css";
import "@fontsource/barlow-condensed/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "./style.css";
import { icon, heading, empty, sample } from "./ui.js";
import { upcoming } from "./upcoming.js";

const pages = [
  ["upcoming", "Upcoming matches"],
  ["pickem", "Major Pick’Em"],
  ["record", "Track record"],
  ["teams", "Team rankings"],
  ["model", "Model"],
  ["analysis", "Analysis"],
  ["about", "About"],
];
const repositoryUrl = "https://github.com/" + __GITHUB_REPOSITORY__;
const names = new Map(pages);
const requested = new URLSearchParams(location.search).get("view");
const key = names.has(requested) ? requested : "upcoming";
const main = document.querySelector("#main");
const rail = document.querySelector("#rail");
rail.innerHTML = `<div class="nav-inner"><a class="brand" href="./" aria-label="CSMPA home"><i aria-hidden="true"></i>CSMPA</a>
  <span class="mobile-location">${names.get(key)}</span><button id="nav-toggle" aria-expanded="false" aria-controls="navigation" aria-label="Toggle navigation">${icon("menu")}</button>
  <div id="navigation"><nav aria-label="Main navigation">${pages.map(([id, label]) => `<a href="${id === "upcoming" ? "./" : "?view=" + id}" ${id === key ? 'aria-current="page"' : ""}>${label}</a>`).join("")}</nav>
  <div class="nav-tools"><a href="${repositoryUrl}" aria-label="Project on GitHub" title="Project on GitHub">${icon("github")}</a><button id="theme"></button></div></div></div>`;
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
  const label = value === "dark" ? "Light mode" : "Dark mode";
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
document.title = names.get(key) + " · CSMPA";
main.dataset.view = key;
main.innerHTML = `<div id="page"><p class="empty" role="status">Loading ${names.get(key).toLowerCase()}…</p></div>`;
const root = main.querySelector("#page");
async function render() {
  try {
    let mock = false;
    if (key === "upcoming") mock = await upcoming(root);
    else if (key === "pickem") (await import("./pickem.js")).render(root);
    else if (key === "about") {
      root.innerHTML =
        heading(
          "About CSMPA",
          "Counter-Strike Match Prediction & Analysis, an open project by David.",
        ) +
        `<div class="about-grid"><section class="about-cover"><h2>The S-tier circuit</h2><p>Every HLTV Major and international LAN with a prize pool of at least $250,000, starting with CS2 in September 2023.</p></section>
        <div class="about-notes"><section class="panel prose"><h2>Data and predictions</h2><p>Match schedules, map results, rankings and player statistics come from <a href="https://www.hltv.org/">HLTV</a>. David’s collection and modelling pipeline exports the data displayed here.</p><p>The <a href="?view=record">track record</a> distinguishes predictions published before a match from historical backtests. Views marked “Sample data” use illustrative fixtures.</p></section>
        <section class="panel prose"><h2>Author and source</h2><p>Created by David. Explore the code and data contract on <a href="${repositoryUrl}">GitHub</a>.</p></section></div></div>`;
    } else mock = await (await import("./research.js"))[key](root);
    root
      .querySelector(".page-head")
      .insertAdjacentHTML(
        "beforeend",
        '<span id="feed-status">' + (mock ? sample() : "") + "</span>",
      );
  } catch (error) {
    root.innerHTML =
      heading(names.get(key), "") +
      empty("This page could not load its data. Please try again.") +
      '<button class="retry">Retry</button>';
    root.querySelector(".retry").onclick = () => location.reload();
    console.error(error);
  }
}
render();
