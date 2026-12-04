import { cp, mkdir, readFile, readdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { forecast } from "./pickem/swiss.js";
import { boardKey } from "./pickem/identity.js";

const site = new URL(process.env.CSMPA_SITE_URL || "https://csmpa.cn/");
const languages = ["en", "zh-CN"];
const localized = (language, path) => language === "zh-CN" ? "zh/" + path : path;
const escape = (value) => String(value ?? "").replace(/[&<>"']/g, char =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
const teamNames = (match) => [match.team1.name, match.team2.name].map(escape);
const absolute = (path) => new URL(path, site).href;

async function optionalJson(path, fallback) {
  try {
    return JSON.parse(await readFile(path, "utf8"));
  } catch (error) {
    if (error.code === "ENOENT") return fallback;
    throw error;
  }
}

function metadata({ title, description, language, path, alternate, artwork }) {
  return `<title>${escape(title)} · CSMPA</title>
  <meta name="description" content="${escape(description)}">
  <link rel="canonical" href="${escape(absolute(path))}">
  <link rel="alternate" hreflang="${language}" href="${escape(absolute(path))}">
  <link rel="alternate" hreflang="${language === "en" ? "zh-CN" : "en"}" href="${escape(absolute(alternate))}">
  <meta property="og:type" content="website">
  <meta property="og:title" content="${escape(title)} · CSMPA">
  <meta property="og:description" content="${escape(description)}">
  <meta property="og:url" content="${escape(absolute(path))}">
  <meta property="og:image" content="${escape(absolute(artwork))}">
  <meta name="twitter:card" content="summary_large_image">`;
}

function labels(language) {
  return language === "zh-CN" ? {
    home: "CS2 赛程与比赛预测", intro: "查看 S 级赛事的赛程、赛前胜率和已公开的预测记录。",
    pick: "Major Pick’Em 竞猜", pickDesc: "自己选择晋级队伍，查看猜中至少五项的概率，分享完整竞猜。",
    events: "赛事", matches: "比赛", history: "预测记录", language: "English",
  } : {
    home: "CS2 Match Schedule & Predictions", intro: "S-tier schedules, pre-match win probabilities and public prediction results.",
    pick: "Major Pick’Em Simulator", pickDesc: "Build and share a Major Pick’Em lineup with an estimated chance of at least five correct picks.",
    events: "Events", matches: "Matches", history: "Track record", language: "中文",
  };
}

function matchList(matches, root, language) {
  return `<ul>${matches.map((match) => {
    const [first, second] = teamNames(match);
    const date = new Intl.DateTimeFormat(language, {
      dateStyle: "medium", timeStyle: "short", timeZone: "UTC",
    }).format(new Date(match.start_time));
    return `<li><a href="${root}${localized(language, `matches/${match.match_id}/`)}">${first} ${language === "zh-CN" ? "对阵" : "vs"} ${second}</a>
      <time datetime="${escape(match.start_time)}">${escape(date)} UTC</time>${match.score ? ` · ${escape(match.score)}` : ""}</li>`;
  }).join("")}</ul>`;
}

function rosterBoard(stage, useMatrix = false) {
  const { samples, ...board } = forecast(stage, 50000, { useMatrix });
  return { ...board, samples: Buffer.from(samples).toString("base64") };
}

export async function publishPages(dir) {
  const shell = await readFile(resolve(dir, "index.html"), "utf8");
  const schedule = await optionalJson(resolve("data", "upcoming.json"), { matches: [] });
  const history = await optionalJson(resolve("data", "history.json"), { matches: [] });
  const stage = await optionalJson(resolve("pickem", "stage.json"));
  const translations = await optionalJson(resolve("src", "zh-CN.json"));
  const stages = new Map([[boardKey(stage), stage]]);
  for (const file of (await readdir(resolve("pickem", "archives"))).filter(name => name.endsWith(".json"))) {
    const stored = await optionalJson(resolve("pickem", "archives", file));
    if (!stages.has(boardKey(stored))) stages.set(boardKey(stored), stored);
  }
  const rows = new Map();
  const eventRows = new Map((schedule.events ?? []).map(event => [event.id, { ...event, matches: [] }]));
  for (const row of [...history.matches, ...(schedule.schedule ?? []), ...schedule.matches]) {
    if (!Number.isSafeInteger(row.match_id) || !row.team1?.name || !row.team2?.name || !Number.isFinite(Date.parse(row.start_time))) continue;
    rows.set(row.match_id, { ...rows.get(row.match_id), ...row });
  }
  for (const match of rows.values()) {
    const event = match.event;
    if (!Number.isSafeInteger(event?.id) || !event.name) continue;
    if (!eventRows.has(event.id)) eventRows.set(event.id, { ...event, matches: [] });
    eventRows.get(event.id).matches.push(match);
  }
  const dates = row => Date.parse(row.start_time);
  for (const event of eventRows.values()) event.matches.sort((a, b) => dates(b) - dates(a));
  const latest = [...rows.values()].sort((a, b) => dates(b) - dates(a));
  const currentIds = [...new Set([...(schedule.events ?? []).map(event => event.id), ...schedule.matches.map(m => m.event?.id)])]
    .filter(id => eventRows.has(id));
  const important = new Set();
  const pending = [];
  for (const [key, input] of stages) {
    const normal = rosterBoard(input, input.matrix?.mode === "frozen");
    const matrix = input.matrix?.mode === "replay" ? rosterBoard(input, true) : null;
    await mkdir(resolve(dir, "boards"), { recursive: true });
    await writeFile(resolve(dir, "boards", key + ".json"), JSON.stringify({ original: normal, matrix }));
  }

  function writePage(language, target, view, { title, description, body, artwork = "og-schedule.jpg", id = "", board = "", indexed = true }) {
    const path = localized(language, target);
    const root = "../".repeat(path.split("/").filter(Boolean).length) || "./";
    const alternate = localized(language === "en" ? "zh-CN" : "en", target);
    if (indexed) important.add(path);
    const staticView = view === "event";
    const text = labels(language);
    const nav = `<div class="nav-inner"><a class="brand" href="${root}${localized(language, "")}">CSMPA</a><nav>
      <a href="${root}${localized(language, "pickem/")}">${text.pick}</a>
      <a href="${root}?view=record&amp;lang=${language}">${text.history}</a>
      <a href="${root}${alternate}" hreflang="${language === "en" ? "zh-CN" : "en"}">${text.language}</a></nav></div>`;
    let html = shell
      .replace(/<html lang="en">/, `<html lang="${language}">`)
      .replace(/<meta\s+name="description"[^>]*>/, "")
      .replace(/<title>[^<]*<\/title>/, () => metadata({ title, description, language, path, alternate, artwork }))
      .replace(/(["'])\.\/(assets\/)/g, "$1" + root + "$2")
      .replace(/href="\.\/mark\.svg"/, `href="${root}mark.svg"`)
      .replace("<body>", `<body data-root="${root}" data-view="${view}" data-match-id="${id}" data-board="${board}"${path ? ` data-language="${language}"` : ""} data-alternate="${alternate || "."}">`)
      .replace('<header id="rail"></header>', () => `<header id="rail">${nav}</header>`)
      .replace(/<main\b[^>]*>[\s\S]*?<\/main>/, () => `<main id="main" tabindex="-1"><div id="page">${body(root, text)}</div></main>`);
    if (staticView) html = html.replace(/<script[^>]*>[\s\S]*?<\/script>/g, "").replace(/<noscript>[\s\S]*?<\/noscript>/g, "");
    const folder = resolve(dir, path);
    pending.push(mkdir(folder, { recursive: true }).then(() => writeFile(resolve(folder, "index.html"), html)));
  }

  for (const language of languages) {
    const text = labels(language);
    const translate = value => language === "zh-CN" ? translations[value] ?? value : value;
    const eventName = value => {
      const stageName = /^(.*?) (Stage [123])$/.exec(value);
      return stageName ? `${translate(stageName[1])} · ${translate(stageName[2])}` : translate(value);
    };
    const matchHeading = m => `${m.team1.name}${language === "en" ? " vs " : " 对阵 "}${m.team2.name}`;
    writePage(language, "", "upcoming", {
      title: text.home, description: text.intro,
      body: (root) => `<header class="page-head"><div><h1>${text.home}</h1><p>${text.intro}</p></div></header>
        ${currentIds.length ? `<section class="panel"><h2>${text.events}</h2><ul>${currentIds.map(id => `<li><a href="${root}${localized(language, `events/${id}/`)}">${escape(eventName(eventRows.get(id).name))}</a></li>`).join("")}</ul></section>` : ""}
        ${schedule.matches.length ? `<section class="panel"><h2>${text.matches}</h2>${matchList(schedule.matches.filter(m => rows.has(m.match_id)).slice(0, 12), root, language)}</section>` : ""}
        <p><a href="${root}${localized(language, "pickem/")}">${text.pick}</a></p>`,
    });
    for (const [target, input] of [["pickem/", stage], ...[...stages].map(([key, data]) => [`pickem/${key}/`, data])]) {
      writePage(language, target, "pickem", {
        title: `${translate(input.event)} · ${translate(input.stage)} — ${text.pick}`, description: text.pickDesc, artwork: "og-pickem.webp", board: boardKey(input),
        body: () => `<header class="page-head"><div><h1>${escape(translate(input.event))} · ${escape(translate(input.stage))}</h1><p>${text.pickDesc}</p></div></header>`,
      });
    }
    for (const [id, event] of eventRows) {
      const title = `${eventName(event.name)} — ${language === "zh-CN" ? "赛程与比分" : "Schedule & Results"}`;
      const description = `${eventName(event.name)} · ${text.intro}`;
      writePage(language, `events/${id}/`, "event", {
        title, description, indexed: currentIds.includes(id),
        body: root => `<header class="page-head"><div><h1>${escape(eventName(event.name))}</h1><p>${text.intro}</p></div></header>
          <section class="panel prose"><h2>${text.matches}</h2>${matchList(event.matches,root,language)}</section>`,
      });
    }
    const recent = Date.parse(schedule.generated_at || new Date().toISOString()) - 45 * 86400000;
    for (const match of latest) {
      const title = matchHeading(match);
      const name = eventName(match.event?.name || "CS2");
      const description = `${title} · ${name} · ${text.intro}`;
      writePage(language, `matches/${match.match_id}/`, "match", {
        title, description, id: String(match.match_id), indexed: dates(match) >= recent,
        body: root => `<header class="page-head"><div><h1>${escape(title)}</h1><p>${escape(name)}</p></div></header>
          <section class="panel prose">${matchList([match], root, language)}${Number.isFinite(match.p_team1) ? `<p>${escape(match.team1.name)} ${Math.round(match.p_team1 * 100)}% · ${escape(match.team2.name)} ${Math.round((1 - match.p_team1) * 100)}%</p>` : ""}
          ${match.event?.id && eventRows.has(match.event.id) ? `<p><a href="${root}${localized(language, `events/${match.event.id}/`)}">${escape(name)}</a></p>` : ""}</section>`,
      });
    }
  }
  await Promise.all(pending);
  await Promise.all([
    cp(resolve("src/assets/arena-cup.jpg"), resolve(dir, "og-schedule.jpg")),
    cp(resolve("src/assets/singapore/skyline.webp"), resolve(dir, "og-pickem.webp")),
    writeFile(resolve(dir, "robots.txt"), `User-agent: *\nAllow: /\nSitemap: ${absolute("sitemap.xml")}\n`),
    writeFile(resolve(dir, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${[...important].map(path => `  <url><loc>${escape(absolute(path))}</loc></url>`).join("\n")}\n</urlset>\n`),
  ]);
}
