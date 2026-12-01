import "@fontsource/dm-sans/latin-400.css";
import "@fontsource/dm-sans/latin-600.css";
import "@fontsource/barlow-condensed/latin-600.css";
import "@fontsource/barlow-condensed/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "./style.css";
import { icon, heading, empty } from "./ui.js";
import { upcoming } from "./upcoming.js";

const pages = [
  ["upcoming", "Upcoming matches", "calendar"],
  ["record", "Track record", "history"],
  ["teams", "Team rankings", "teams"],
  ["model", "Model", "model"],
  ["analysis", "Analysis", "analysis"],
  ["about", "About", "about"],
];
const names = new Map(pages.map(([key, label]) => [key, label]));
const requested = new URLSearchParams(location.search).get("view");
const key = names.has(requested) ? requested : "upcoming";
const main = document.querySelector("#main");
const media = matchMedia("(prefers-color-scheme: dark)");
function savedTheme() {
  try {
    return localStorage.getItem("csda-theme");
  } catch {
    return null;
  }
}
let preference = savedTheme();
function setTheme() {
  const value = preference || (media.matches ? "dark" : "light");
  document.documentElement.dataset.theme = value;
  const button = document.querySelector("#theme");
  button.innerHTML =
    icon(value === "dark" ? "sun" : "moon") +
    "<span>" +
    (value === "dark" ? "Light mode" : "Dark mode") +
    "</span>";
}
const rail = document.querySelector("#rail");
rail.innerHTML = `<div class="brandline"><a class="brand" href="./" aria-label="CSDA home"><i aria-hidden="true"></i>CSDA</a>
  <button id="nav-toggle" aria-expanded="false" aria-controls="navigation" aria-label="Toggle navigation">${icon("menu")}</button></div>
  <div id="navigation"><nav aria-label="Main navigation">
    ${pages.map(([id, label, glyph]) => `<a href="${id === "upcoming" ? "./" : "?view=" + id}" ${id === key ? 'aria-current="page"' : ""}>${icon(glyph)} ${label}</a>`).join("")}
  </nav><div class="rail-foot"><button id="theme"></button><a href="https://github.com/David131131/CSDA">GitHub ${icon("external")}</a></div></div>`;
rail.querySelector("#nav-toggle").onclick = (event) => {
  const open = rail.classList.toggle("expanded");
  event.currentTarget.setAttribute("aria-expanded", String(open));
};
setTheme();
media.addEventListener("change", setTheme);
rail.querySelector("#theme").onclick = () => {
  preference =
    document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  try {
    localStorage.setItem("csda-theme", preference);
  } catch {}
  setTheme();
};
document.title = names.get(key) + " · CSDA";
main.innerHTML = `<div class="topline"><span class="desk"><i></i> Counter-Strike 2</span><span id="feed-status"></span></div>
  <div id="page"><p class="empty" role="status">Loading ${names.get(key).toLowerCase()}…</p></div>`;
const root = main.querySelector("#page");
async function render() {
  try {
    let mock = false;
    if (key === "upcoming") mock = await upcoming(root);
    else if (key === "about") {
      root.innerHTML =
        heading(
          "About CSDA",
          "An open Counter-Strike data analysis project by David.",
        ) +
        `<section class="panel prose"><h2>Project scope</h2><p>CSDA tracks win probabilities for CS2 S-tier matches. Coverage starts in September 2023 and includes every HLTV Major and international LAN with a prize pool of at least $250,000.</p>
        <h2>Data and predictions</h2><p>Match schedules, map results, rankings and player statistics come from <a href="https://www.hltv.org/">HLTV</a>. David’s collection and modelling pipeline exports the data displayed on this static site.</p>
        <p>The <a href="?view=record">track record</a> distinguishes predictions published before a match from historical backtests. Views marked “Sample data” use illustrative fixtures.</p>
        <h2>Author and source</h2><p>Created by David. Explore the code and data contract on <a href="https://github.com/David131131/CSDA">GitHub</a>.</p></section>`;
    } else mock = await (await import("./research.js"))[key](root);
    const status = main.querySelector("#feed-status");
    if (mock)
      status.innerHTML = '<span class="sample badge">Sample data</span>';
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
