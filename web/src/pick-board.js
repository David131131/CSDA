import { escape as e, pct, icon } from "./ui.js";

const assets = import.meta.glob("./assets/singapore/*.webp", {
  eager: true,
  query: "?url",
  import: "default",
});
const art = (id) => assets["./assets/singapore/" + id + ".webp"];
const groups = [
  { key: "unbeaten", record: "3–0", label: "Undefeated", count: 2 },
  { key: "advance", record: "3–1 / 3–2", label: "Advance", count: 6 },
  { key: "winless", record: "0–3", label: "Winless", count: 2 },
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
const label = (group, index) => group.record + " slot " + (index + 1);
const groupAt = (index) =>
  index < 2 ? groups[0] : index < 8 ? groups[1] : groups[2];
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
  const teams = new Map(all.map((t) => [t.id, t]));
  const recommended = groups.flatMap((group) =>
    all
      .filter((t) => t.pick === group.key)
      .sort((a, b) => b[group.key] - a[group.key])
      .map((t) => t.id),
  );
  const key = "csmpa:pickem:" + board.commit + ":" + board.stage;
  let picks = recommended.slice(),
    selected = null,
    dialogSlot = null,
    pickerTrigger = null,
    savedLocally = false;
  try {
    const saved = JSON.parse(localStorage.getItem(key));
    if (
      Array.isArray(saved) &&
      saved.length === 10 &&
      saved.every((id) => id === null || teams.has(id)) &&
      new Set(saved.filter((id) => id !== null)).size ===
        saved.filter((id) => id !== null).length
    ) {
      picks = saved;
      savedLocally = true;
    }
  } catch {}
  const openings = all
    .slice(0, 8)
    .map(
      (t, i) =>
        `<li title="${e(t.name)} vs ${e(all[i + 8].name)}"><span>${e(short(t))}</span><i>vs</i><span>${e(short(all[i + 8]))}</span></li>`,
    )
    .join("");
  const round = (n, items) =>
    `<section class="route-col round-${n}"><h3>Round ${n}</h3><div class="route-stack">${items}</div></section>`;
  const record = (w, l, matches) =>
    `<div class="record-node" data-record="${w}-${l}"><b>${w}–${l}</b><small>${matches} series</small></div>`;
  const card = (group) =>
    `<section class="pick-card pick-${group.key}" data-record="${group.key}"><header><b>${group.record}</b><span>${group.label}</span></header><ul>${Array.from({ length: group.count }, (_, i) => `<li><button class="team-slot" data-slot="${start(group) + i}" type="button"></button></li>`).join("")}</ul></section>`;
  host.innerHTML = `<header class="page-head hub-hero"><div class="hub-event"><img class="event-emblem" src="${art("pgl")}" alt=""><div><h2>${e(board.event)}</h2><h1>Major Pick’Em</h1></div></div><div class="hub-actions"><button type="button" class="edit-picks">${icon("layers")} Edit picks</button><a href="#field">Compare teams</a></div></header>
  <section class="hub" aria-label="Swiss prediction board"><header class="hub-bar"><div class="hub-stage">${icon("trophy")} <strong>${e(board.stage)}</strong><span>Swiss · Best of 3</span></div><span class="board-mode"></span></header>
  <div class="board-toolbar"><div class="board-hint" role="status"></div><div class="hub-time"><span>Opening round</span><time datetime="${board.firstMatch}">${e(time.format(new Date(board.firstMatch)))}</time></div></div>
  <div class="arena-layout"><aside class="team-pool"><h2>Team pool</h2><p>16 teams</p><div class="pool-grid">${all.map((t) => `<button type="button" data-team="${t.id}" draggable="true" title="${e(t.name)}" aria-label="Select ${e(t.name)}">${sticker(t)}<span>${e(short(t))}</span></button>`).join("")}</div></aside>
  <div class="arena-main"><div class="arena-legend"><h2>Swiss stage</h2><span>Odds below each team show its chance of that finish.</span></div>
  <div class="swiss-route"><svg class="route-lines" aria-hidden="true"></svg>${round(1, `<div class="opener-node" data-record="0-0"><b>0–0</b><ol>${openings}</ol></div>`)}${round(2, record(1, 0, 4) + record(0, 1, 4))}${round(3, record(2, 0, 2) + record(1, 1, 4) + record(0, 2, 2))}
  ${round(4, card(groups[0]) + record(2, 1, 3) + record(1, 2, 3) + card(groups[2]))}
  ${round(5, card(groups[1]) + record(2, 2, 3))}</div>
  <details class="mobile-route"><summary>Opening round · 8 matches</summary><ol>${openings}</ol></details>
  </div></div>
  <footer class="hub-foot"><div><b class="pick-count"></b><span class="pick-pass"></span></div><button class="restore" type="button">Restore model picks</button></footer>
  </section>
  <dialog class="sticker-picker" aria-labelledby="picker-title"><div class="picker-head"><h2 id="picker-title"></h2><button type="button" data-close aria-label="Close team picker">${icon("close")}</button></div><label class="picker-slot">Prediction slot<select></select></label><p class="picker-caption">Teams ranked by chance of this finish. Choosing a placed team swaps its slot.</p><div class="picker-grid"></div><button class="clear-slot" type="button">Clear slot</button></dialog>`;
  const dialog = host.querySelector("dialog"),
    hint = host.querySelector(".board-hint");
  function paint() {
    const isModel = groups.every((group) => {
      const ids = picks.slice(start(group), start(group) + group.count);
      return ids.every((id) => teams.get(id)?.pick === group.key);
    });
    host.querySelector(".board-mode").textContent = isModel
      ? "Model recommendations"
      : "Your local draft";
    host.querySelector(".restore").disabled = picks.every(
      (id, i) => id === recommended[i],
    );
    host.querySelector(".pick-count").textContent =
      picks.filter((id) => id !== null).length + " / 10 picks";
    host.querySelector(".pick-pass").textContent = isModel
      ? pct(board.passChance) + " chance of 5+ correct"
      : savedLocally
        ? "Saved on this browser"
        : "Draft for this visit";
    host.querySelectorAll("[data-slot]").forEach((btn) => {
      const at = Number(btn.dataset.slot),
        group = groupAt(at),
        t = teams.get(picks[at]);
      btn.draggable = Boolean(t);
      btn.setAttribute(
        "aria-label",
        label(group, at - start(group)) +
          ", " +
          (t ? t.name + ", " + pct(t[group.key]) : "empty") +
          ". Choose team",
      );
      btn.innerHTML = t
        ? `${sticker(t)}<span class="slot-name">${e(short(t))}</span><b>${pct(t[group.key])}</b>`
        : '<span class="empty-sticker">+</span><span class="slot-name">Choose team</span>';
    });
    host.querySelectorAll(".pool-grid [data-team]").forEach((btn) => {
      const id = Number(btn.dataset.team);
      btn.setAttribute("aria-pressed", String(id === selected));
      btn.classList.toggle("placed", picks.includes(id));
    });
    hint.textContent =
      selected === null
        ? "Tap a slot to change its team, or drag a sticker onto the board."
        : teams.get(selected).name + " selected. Choose a prediction slot.";
  }
  function save() {
    try {
      localStorage.setItem(key, JSON.stringify(picks));
      savedLocally = true;
    } catch {
      savedLocally = false;
    }
    selected = null;
    paint();
  }
  function assign(at, id) {
    if (id !== null && !teams.has(id)) return;
    const prior = id === null ? -1 : picks.indexOf(id);
    if (prior >= 0 && prior !== at) picks[prior] = picks[at];
    picks[at] = id;
    save();
  }
  function showChoices(at) {
    dialogSlot = at;
    const group = groupAt(at);
    dialog.querySelector("h2").textContent = "Choose a team";
    dialog.querySelector("select").value = String(at);
    dialog.querySelector(".picker-grid").innerHTML = [...all]
      .sort((a, b) => b[group.key] - a[group.key] || a.seed - b.seed)
      .map((t) => {
        const placed = picks.indexOf(t.id);
        const status =
          placed === at
            ? "Selected"
            : placed < 0
              ? "Available"
              : "In " + groupAt(placed).record;
        return `<button type="button" data-pick="${t.id}" aria-pressed="${placed === at}">${sticker(t)}<span><strong>${e(short(t))}</strong><small>${status}</small></span><b>${pct(t[group.key])}</b></button>`;
      })
      .join("");
    dialog.querySelector(".clear-slot").disabled = picks[at] === null;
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
    dialog.showModal();
  }
  host.addEventListener("click", (event) => {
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
    } else if (btn.matches(".restore")) {
      picks = recommended.slice();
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
    pickerTrigger?.focus();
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
