import { sharedPicks, shareUrl } from "./pick-share.js";
import { pickerSheet } from "./picker-sheet.js";
import { chanceOfFive } from "../pickem/score.js";
import { t as tr } from "./i18n.js";
import { escape as e, pct, icon } from "./ui.js";

const assets = import.meta.glob("./assets/singapore/*.webp", {
  eager: true,
  query: "?url",
  import: "default",
});
const art = (id) => assets["./assets/singapore/" + id + ".webp"];
const groups = [
  { key: "unbeaten", record: "3–0", label: tr("Undefeated"), count: 2 },
  { key: "advance", record: "3–1 / 3–2", label: tr("Advance"), count: 6 },
  { key: "winless", record: "0–3", label: tr("Winless"), count: 2 },
];
const shortNames = {
  "Natus Vincere": "NAVI",
  "Ninjas in Pyjamas": "NIP",
  "100 Thieves": "100T",
  BETBOOM: "BB Team",
  "1win": "The One",
};
const short = (team) => shortNames[team.name] || team.name;
const sticker = (team) =>
  `<img class="sticker" src="${art(team.id)}" alt="" draggable="false">`;
const label = (group, index) =>
  tr("{record} slot {number}", { record: group.record, number: index + 1 });
const groupAt = (index) =>
  index < 2 ? groups[0] : index < 8 ? groups[1] : groups[2];
const draftFormat = "csmpa-pickem";
const draftVersion = 1;
const slotCount = groups.reduce((total, group) => total + group.count, 0);

const start = (group) =>
  groups
    .slice(0, groups.indexOf(group))
    .reduce((total, g) => total + g.count, 0);

// Each edge joins the current record to the record after a win or loss.
function connectRounds(route) {
  const svg = route.querySelector("svg");
  const edges = [
    ["0-0", "1-0", "0-1"],
    ["1-0", "2-0", "1-1"],
    ["0-1", "1-1", "0-2"],
    ["2-0", "unbeaten", "2-1"],
    ["1-1", "2-1", "1-2"],
    ["0-2", "1-2", "winless"],
    ["2-1", "advance", "2-2"],
    ["1-2", "2-2"],
    ["2-2", "advance"],
  ];
  function draw() {
    if (!svg.clientWidth) return;
    const origin = route.getBoundingClientRect();
    const nodes = new Map(
      [...route.querySelectorAll("[data-record]")].map((node) => [
        node.dataset.record,
        node.getBoundingClientRect(),
      ]),
    );
    const paths = [];
    for (const [from, win, loss] of edges) {
      const a = nodes.get(from);
      for (const [target, outcome] of [
        [win, "win"],
        [loss, "loss"],
      ]) {
        if (!target) continue;
        const b = nodes.get(target);
        const y1 = (a.top + a.bottom) / 2 - origin.top;
        const y2 = (b.top + b.bottom) / 2 - origin.top;
        let path;
        if (from === "2-2") {
          const x = a.left + a.width / 2 - origin.left;
          path = `M ${x} ${a.top - origin.top} V ${b.bottom - origin.top}`;
        } else {
          const x1 = a.right - origin.left,
            x2 = b.left - origin.left;
          const mid = (x1 + x2) / 2;
          path = `M ${x1} ${y1} C ${mid} ${y1} ${mid} ${y2} ${x2} ${y2}`;
        }
        paths.push(`<path class="${outcome}" d="${path}"/>`);
      }
    }
    svg.innerHTML = paths.join("");
  }
  const observer = new ResizeObserver(draw);
  for (const element of [route, ...route.querySelectorAll("[data-record]")])
    observer.observe(element);
}

export function mountHub(host, board, time) {
  const all = board.teams;
  const teams = new Map(all.map((team) => [team.id, team]));
  const samples = Uint8Array.from(atob(board.samples), (byte) =>
    byte.charCodeAt(0),
  );
  const recommended = groups.flatMap((group) =>
    all
      .filter((t) => t.pick === group.key)
      .sort((a, b) => b[group.key] - a[group.key])
      .map((t) => t.id),
  );
  const key = "csmpa:pickem:" + board.commit + ":" + board.stage;
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const finePointer = matchMedia("(any-pointer: fine)");
  let scoredPicks;
  let picks = recommended.slice(),
    selected = null,
    dialogSlot = null,
    pickerTrigger = null,
    savedLocally = false;
  function validPicks(candidate) {
    if (!Array.isArray(candidate) || candidate.length !== slotCount) return false;
    const placed = candidate.filter((id) => id !== null);
    return (
      placed.every((id) => teams.has(id)) && new Set(placed).size === placed.length
    );
  }

  try {
    const saved = JSON.parse(localStorage.getItem(key));
    if (validPicks(saved)) {
      picks = saved;
      savedLocally = true;
    }
  } catch {}
  const incoming = sharedPicks(location.hash);
  let preview = validPicks(incoming);
  let ownPicks = picks;
  if (preview) picks = incoming;
  const openings = all
    .slice(0, 8)
    .map(
      (t, i) =>
        `<li title="${e(t.name)} ${tr("vs")} ${e(all[i + 8].name)}"><span>${e(short(t))}</span><i>${tr("vs")}</i><span>${e(short(all[i + 8]))}</span></li>`,
    )
    .join("");
  const round = (n, items) =>
    `<section class="route-col round-${n}"><h3>${tr("Round {n}", { n })}</h3><div class="route-stack">${items}</div></section>`;
  const record = (w, l, matches) =>
    `<div class="record-node" data-record="${w}-${l}"><b>${w}–${l}</b><small>${tr("{count} series", { count: matches })}</small></div>`;
  const card = (group) =>
    `<section class="pick-card pick-${group.key}" data-record="${group.key}"><header><b>${group.record}</b><span>${group.label}</span></header><ul>${Array.from({ length: group.count }, (_, i) => `<li><button class="team-slot" data-slot="${start(group) + i}" type="button"></button></li>`).join("")}</ul></section>`;
  host.innerHTML = `<header class="page-head hub-hero"><div class="hub-event"><img class="event-emblem" src="${art("pgl")}" alt=""><div><h2>${e(tr(board.event))}</h2><h1>${tr("Major Pick’Em")}</h1></div></div><div class="hub-actions"><button type="button" class="edit-picks">${icon("layers")} ${tr("Edit picks")}</button><button type="button" class="share-picks">${tr("Share picks")}</button><a href="#field">${tr("Compare teams")}</a><span class="share-status" role="status"></span></div></header>
  <section class="hub" aria-label="${tr("Swiss prediction board")}"><header class="hub-bar"><div class="hub-stage">${icon("trophy")} <strong>${e(tr(board.stage))}</strong><span>${tr("Swiss · Best of 3")}</span></div><span class="board-mode"></span></header>
  <div class="board-toolbar"><div class="board-hint" role="status"></div><div class="hub-time"><span>${tr("Opening round")}</span><time datetime="${board.firstMatch}">${e(time.format(new Date(board.firstMatch)))}</time></div></div>
  <div class="share-preview" hidden><span>${tr("Shared picks preview")}</span><button type="button" class="take-picks">${tr("Use these picks")}</button>
    <button type="button" class="leave-preview">${tr("Back to my picks")}</button></div>
  <div class="pick-summary">
    <div id="pick-result" class="pick-result" role="status" aria-atomic="true" tabindex="-1">
      <strong class="pick-pass"></strong>
      <div><b>${tr("Chance of 5+ correct picks")}</b><span class="pick-reference"></span></div>
    </div>
    <a class="pick-method-link" href="#pick-method">${tr("How it’s calculated")}</a>
  </div>
  <div class="arena-layout"><aside class="team-pool"><h2>${tr("Team pool")}</h2><p>${tr("16 teams")}</p><div class="pool-grid">${all.map((t) => `<button type="button" data-team="${t.id}" draggable="true" title="${e(t.name)}" aria-label="${e(tr("Select {team}", { team: t.name }))}">${sticker(t)}<span>${e(short(t))}</span></button>`).join("")}</div></aside>
  <div class="arena-main"><div class="arena-legend"><h2>${tr("Swiss stage")}</h2><span>${tr("Odds below each team show its chance of that finish.")}</span></div>
  <div class="swiss-route"><svg class="route-lines" aria-hidden="true"></svg>${round(1, `<div class="opener-node" data-record="0-0"><b>0–0</b><ol>${openings}</ol></div>`)}${round(2, record(1, 0, 4) + record(0, 1, 4))}${round(3, record(2, 0, 2) + record(1, 1, 4) + record(0, 2, 2))}
  ${round(4, card(groups[0]) + record(2, 1, 3) + record(1, 2, 3) + card(groups[2]))}
  ${round(5, card(groups[1]) + record(2, 2, 3))}</div>
  <details class="mobile-route"><summary>${tr("Opening round · 8 matches")}</summary><ol>${openings}</ol></details>
  </div></div>
  <footer class="hub-foot">
    <div class="pick-tally"><b class="pick-count"></b><span class="pick-save-status"></span><a class="pick-foot-chance" href="#pick-result"></a></div>
    <div class="draft-actions">
      <button class="export-draft" type="button">${tr("Export draft")}</button>
      <button class="import-draft" type="button">${tr("Import draft")}</button>
      <input class="draft-file" type="file" accept=".json,application/json" hidden>
      <button class="restore" type="button">${tr("Restore model picks")}</button>
    </div>
    <p class="draft-status" role="status" aria-atomic="true"></p>
    <input class="share-url" type="url" readonly hidden aria-label="${tr("Pick’Em share link")}">
  </footer>
  </section>
  <dialog class="sticker-picker" aria-labelledby="picker-title">
    <header class="picker-toolbar">
      <div class="picker-grip" aria-hidden="true"><span></span></div>
      <div class="picker-head"><h2 id="picker-title"></h2><button type="button" data-close aria-label="${tr("Close team picker")}">${icon("close")}</button></div>
      <label class="picker-slot">${tr("Prediction slot")}<select></select></label>
    </header>
    <div class="picker-body"><p class="picker-caption">${tr("Teams ranked by chance of this finish. Choosing a placed team swaps its slot.")}</p><div class="picker-grid"></div></div>
    <footer class="picker-footer"><button class="clear-slot" type="button">${tr("Clear slot")}</button></footer>
  </dialog>`;
  const dialog = host.querySelector("dialog"),
    hint = host.querySelector(".board-hint");
  const showPicker = pickerSheet(dialog);
  const draftFile = host.querySelector(".draft-file");
  const draftStatus = host.querySelector(".draft-status");
  const sharedNotice = host.querySelector(".share-preview");
  const shareStatus = host.querySelector(".share-status");
  const linkField = host.querySelector(".share-url");
  if (incoming !== undefined && !preview) draftStatus.textContent = tr("This Pick’Em link is invalid.");
  function paint() {
    sharedNotice.hidden = !preview;
    const isModel = groups.every((group) => {
      const ids = picks.slice(start(group), start(group) + group.count);
      return ids.every((id) => teams.get(id)?.pick === group.key);
    });
    host.querySelector(".board-mode").textContent = preview
      ? tr("Shared picks")
      : isModel ? tr("Model recommendations") : tr("Your local draft");
    host.querySelector(".restore").disabled = picks.every(
      (id, i) => id === recommended[i],
    );
    host.querySelector(".pick-count").textContent = tr("{count} / 10 picks", {
      count: picks.filter((id) => id !== null).length,
    });
    if (picks !== scoredPicks) {
      const slip = picks.flatMap((id, index) =>
        id === null
          ? []
          : [{ index: teams.get(id).seed - 1, slot: groupAt(index).key }],
      );
      const chance = chanceOfFive(samples, slip);
      const percent = pct(chance);
      host.querySelector(".pick-pass").textContent = percent;
      host.querySelector(".pick-foot-chance").textContent = tr(
        "5+ correct: {percent}",
        { percent },
      );
      host.querySelector(".pick-reference").textContent = isModel
        ? ""
        : tr("Model picks: {percent}", { percent: pct(board.passChance) });
      scoredPicks = picks;
    }
    host.querySelector(".pick-save-status").textContent = preview || isModel
      ? ""
      : savedLocally
        ? tr("Saved on this browser")
        : tr("Draft for this visit");
    host.querySelectorAll("[data-slot]").forEach((btn) => {
      const at = Number(btn.dataset.slot), group = groupAt(at), t = teams.get(picks[at]);
      const id = String(t?.id ?? "");
      if (btn.dataset.slotTeam === id) return;
      btn.dataset.slotTeam = id;
      btn.draggable = Boolean(t);
      btn.setAttribute(
        "aria-label",
        tr("{slot}, {current}. Choose team", {
          slot: label(group, at - start(group)),
          current: t ? t.name + ", " + pct(t[group.key]) : tr("empty"),
        }),
      );
      btn.innerHTML = t
        ? `${sticker(t)}<span class="slot-name">${e(short(t))}</span><b>${pct(t[group.key])}</b>`
        : `<span class="empty-sticker">+</span><span class="slot-name">${tr("Choose team")}</span>`;
    });
    host.querySelectorAll(".pool-grid [data-team]").forEach((btn) => {
      const id = Number(btn.dataset.team);
      btn.setAttribute("aria-pressed", String(id === selected));
      btn.classList.toggle("placed", picks.includes(id));
    });
    hint.textContent =
      selected === null
        ? tr(finePointer.matches
            ? "Tap a slot to change its team, or drag a sticker onto the board."
            : "Tap a slot to change its team, or select a sticker and tap its destination.")
        : tr("{team} selected. Choose a prediction slot.", {
            team: teams.get(selected).name,
          });
  }
  function save() {
    if (!preview) {
      try {
        localStorage.setItem(key, JSON.stringify(picks));
        savedLocally = true;
      } catch {
        savedLocally = false;
      }
    }
    selected = null;
    linkField.hidden = true;
    shareStatus.textContent = "";
    paint();
  }
  function exitPreview() {
    preview = false;
    const url = new URL(location.href);
    url.hash = "";
    history.replaceState(null, "", url);
  }
  window.addEventListener("hashchange", () => {
    const incoming = sharedPicks(location.hash);
    if (validPicks(incoming)) {
      if (!preview) ownPicks = picks;
      preview = true;
      picks = incoming;
      draftStatus.textContent = "";
    } else {
      if (preview) picks = ownPicks;
      preview = false;
      draftStatus.textContent = incoming === undefined ? "" : tr("This Pick’Em link is invalid.");
    }
    selected = null;
    linkField.hidden = true;
    paint();
  });
  async function copyShare() {
    linkField.value = shareUrl(board, picks);
    try {
      await navigator.clipboard.writeText(linkField.value);
      linkField.hidden = true;
      shareStatus.textContent = tr("Pick’Em link copied.");
    } catch {
      linkField.hidden = false;
      linkField.focus();
      linkField.select();
      draftStatus.textContent = tr("Copy the selected link to share your picks.");
    }
  }
  function exportDraft() {
    const draft = {
      format: draftFormat,
      version: draftVersion,
      event: board.event,
      stage: board.stage,
      picks,
    };
    const file = new Blob([JSON.stringify(draft, null, 2) + "\n"], {
      type: "application/json",
    });
    const url = URL.createObjectURL(file);
    const link = document.createElement("a");
    link.href = url;
    link.download = "csmpa-pickem-draft.json";
    host.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    draftStatus.textContent = tr("Draft download started.");
  }

  draftFile.addEventListener("change", async () => {
    const [file] = draftFile.files;
    draftFile.value = "";
    if (!file) return;
    draftStatus.textContent = "";

    let draft;
    try {
      if (file.size <= 16 * 1024) draft = JSON.parse(await file.text());
    } catch {
      // A corrupt or unreadable file is handled like an unsupported format.
    }
    if (draft?.format !== draftFormat || draft.version !== draftVersion) {
      draftStatus.textContent = tr("Choose a CSMPA Pick’Em draft file.");
      return;
    }
    if (draft.event !== board.event || draft.stage !== board.stage) {
      draftStatus.textContent = tr("This draft is for a different event or stage.");
      return;
    }
    if (!validPicks(draft.picks)) {
      draftStatus.textContent = tr("This draft has invalid or duplicate team picks.");
      return;
    }
    const currentDraft = preview ? ownPicks : picks;
    const custom = currentDraft.some((id, i) => id !== recommended[i]);
    const different = currentDraft.some((id, i) => id !== draft.picks[i]);
    if (
      custom && different &&
      !window.confirm(tr("Replace your current picks with this draft?"))
    ) return;
    picks = draft.picks;
    if (preview) exitPreview();
    save();
    draftStatus.textContent = savedLocally
      ? tr("Draft imported and saved on this browser.")
      : tr("Draft imported for this visit.");
  });

  function assign(at, id) {
    if (id !== null && !teams.has(id)) return;
    const prior = id === null ? -1 : picks.indexOf(id);
    const previous = picks;
    const next = picks.slice();
    if (prior >= 0 && prior !== at) next[prior] = picks[at];
    next[at] = id;
    picks = next;
    save();
    if (!reduceMotion.matches) {
      for (const index of new Set([at, prior])) {
        if (index < 0 || previous[index] === picks[index]) continue;
        host.querySelector(`[data-slot="${index}"] :is(.sticker, .empty-sticker)`)?.animate(
          [{ transform: "translateY(4px) scale(0.92)" }, { transform: "none" }],
          { duration: 170, easing: "cubic-bezier(0.2, 0.8, 0.3, 1)" },
        );
      }
    }
  }
  function showChoices(at) {
    dialogSlot = at;
    const group = groupAt(at);
    dialog.querySelector("h2").textContent = tr("Choose a team");
    dialog.querySelector("select").value = String(at);
    dialog.querySelector(".picker-grid").innerHTML = [...all]
      .sort((a, b) => b[group.key] - a[group.key] || a.seed - b.seed)
      .map((t) => {
        const placed = picks.indexOf(t.id);
        const status =
          placed === at
            ? tr("Selected")
            : placed < 0
              ? tr("Available")
              : tr("In {record}", { record: groupAt(placed).record });
        return `<button type="button" data-pick="${t.id}" aria-pressed="${placed === at}">${sticker(t)}<span><strong>${e(short(t))}</strong><small>${status}</small></span><b>${pct(t[group.key])}</b></button>`;
      })
      .join("");
    dialog.querySelector(".clear-slot").disabled = picks[at] === null;
    dialog.querySelector(".picker-body").scrollTop = 0;
  }
  const slotSelect = dialog.querySelector("select");
  slotSelect.innerHTML = groups
    .flatMap((group) =>
      Array.from(
        { length: group.count },
        (_, i) =>
          `<option value="${start(group) + i}">${label(group, i)}</option>`,
      ),
    )
    .join("");
  slotSelect.onchange = () => showChoices(Number(slotSelect.value));
  function openPicker(at, trigger) {
    pickerTrigger = trigger;
    showChoices(at);
    showPicker();
  }
  host.addEventListener("click", (event) => {
    const jump = event.target.closest('a[href^="#"]');
    if (preview && jump && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      const target = document.getElementById(jump.hash.slice(1));
      if (target) {
        event.preventDefault();
        target.focus({ preventScroll: true });
        target.scrollIntoView();
      }
    }
    const btn = event.target.closest("button");
    if (!btn) return;
    if (btn.matches(".edit-picks")) {
      selected = null;
      paint();
      openPicker(Math.max(0, picks.indexOf(null)), btn);
    } else if (btn.hasAttribute("data-close")) dialog.close();
    else if (btn.hasAttribute("data-pick") || btn.matches(".clear-slot")) {
      assign(
        dialogSlot,
        btn.hasAttribute("data-pick") ? Number(btn.dataset.pick) : null,
      );
      dialog.close();
    } else if (btn.matches(".share-picks")) {
      void copyShare();
    } else if (btn.matches(".take-picks")) {
      if (savedLocally && ownPicks.some((id, i) => id !== picks[i])
        && !window.confirm(tr("Replace your current picks with this draft?"))) return;
      exitPreview();
      save();
      host.querySelector(".edit-picks").focus();
    } else if (btn.matches(".leave-preview")) {
      picks = ownPicks.slice();
      exitPreview();
      paint();
      host.querySelector(".edit-picks").focus();
    } else if (btn.matches(".export-draft")) {
      exportDraft();
    } else if (btn.matches(".import-draft")) {
      draftFile.click();
    } else if (btn.matches(".restore")) {
      picks = recommended.slice();
      draftStatus.textContent = "";
      save();
    } else if (btn.hasAttribute("data-team")) {
      const id = Number(btn.dataset.team);
      selected = id === selected ? null : id;
      paint();
    } else if (btn.hasAttribute("data-slot")) {
      const at = Number(btn.dataset.slot);
      if (selected !== null) assign(at, selected);
      else openPicker(at, btn);
    }
  });
  dialog.addEventListener("close", () => {
    pickerTrigger?.focus({ preventScroll: true });
    pickerTrigger = null;
    dialogSlot = null;
  });
  const dragType = "application/x-csmpa-team";
  host.addEventListener("dragstart", (event) => {
    const btn = event.target.closest('[draggable="true"]');
    if (!btn) return;
    const id = btn.dataset.team ?? picks[Number(btn.dataset.slot)];
    event.dataTransfer.setData(dragType, String(id));
    event.dataTransfer.effectAllowed = "move";
  });
  host.addEventListener("dragover", (event) => {
    const slot = event.target.closest("[data-slot]");
    if (!slot || !event.dataTransfer.types.includes(dragType)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    slot.classList.add("drop-target");
  });
  host.addEventListener("dragleave", (event) => {
    const btn = event.target.closest("[data-slot]");
    if (btn && !btn.contains(event.relatedTarget))
      btn.classList.remove("drop-target");
  });
  host.addEventListener("dragend", () =>
    host
      .querySelectorAll(".drop-target")
      .forEach((b) => b.classList.remove("drop-target")),
  );
  host.addEventListener("drop", (event) => {
    const btn = event.target.closest("[data-slot]");
    if (!btn || !event.dataTransfer.types.includes(dragType)) return;
    event.preventDefault();
    btn.classList.remove("drop-target");
    assign(
      Number(btn.dataset.slot),
      Number(event.dataTransfer.getData(dragType)),
    );
  });
  paint();
  connectRounds(host.querySelector(".swiss-route"));
}
