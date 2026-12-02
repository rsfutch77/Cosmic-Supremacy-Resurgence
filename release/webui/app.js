// The launcher page. Python owns every decision (launcher.Launcher, through
// web_view.WebView); this file draws what it is told through window.ui and
// hands back what the player presses through window.pywebview.api.
"use strict";

const $ = (id) => document.getElementById(id);

// The game's 9-slice sets come from skin.js (buildSkin).

// ── calls to Python ──

function call(name, ...args) {
  const api = window.pywebview && window.pywebview.api;
  if (api && api[name]) return api[name](...args);
  return Promise.resolve(null);
}

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function gbtn(label, onClick, extra) {
  const b = el("button", "gbtn" + (extra ? " " + extra : ""), label);
  b.addEventListener("click", onClick);
  return b;
}

// ── state the page keeps between pushes ──

let columns = [];
let sort = { key: null, desc: false };
let modesDisabled = false;
let newsItem = null;
const controlBtns = {};

function showPage(name) {
  for (const b of document.querySelectorAll("[data-page]")) {
    const here = b.dataset.page === name;
    b.classList.toggle("sel", here);
    if (here) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  }
  for (const p of document.querySelectorAll(".page")) p.classList.toggle("on", p.id === "page-" + name);
}

function drawModes(modes) {
  const box = $("modes");
  box.replaceChildren();
  for (const m of modes) {
    const row = el("div", "row");
    const b = gbtn(m.title, () => call("play", m.id), "wide");
    b.disabled = !m.ready || modesDisabled;
    b.dataset.ready = m.ready ? "1" : "";
    row.append(b, el("div", "blurb", m.blurb));
    if (m.continues) {
      const fresh = gbtn("New Game", () => call("new_game", m.id), "small newgame");
      fresh.disabled = b.disabled;
      row.append(fresh);
    }
    if (m.done) row.append(el("div", "done", "Completed"));
    box.appendChild(row);
  }
}

// The news panel under the modes: a picture, then the title and date over the
// text. Everything is drawn as plain text; the picture is a data URI.
function drawNews() {
  const box = $("news");
  box.replaceChildren();
  show("news", !!newsItem);
  if (!newsItem) return;
  if (newsItem.image && newsItem.image.startsWith("data:image/")) {
    const pic = el("img", "npic");
    pic.src = newsItem.image;
    pic.alt = "";
    box.appendChild(pic);
  }
  const body = el("div", "nbody");
  const head = el("div", "nhead");
  head.append(el("div", "ntitle", newsItem.title || ""), el("div", "ndate", newsItem.date || ""));
  body.append(head, el("div", "ntext", newsItem.text || ""));
  box.appendChild(body);
}

function drawHeadings() {
  const head = $("colhead");
  head.replaceChildren();
  // Each heading is a button, so the keyboard can sort as the mouse does.
  for (const c of columns) {
    const here = c.key === sort.key;
    const cell = el("div", here ? "sorted" : "");
    cell.setAttribute("role", "columnheader");
    cell.setAttribute("aria-sort", here ? (sort.desc ? "descending" : "ascending") : "none");
    const b = el("button", "sortbtn", c.heading + (here ? (sort.desc ? " ▾" : " ▴") : ""));
    b.addEventListener("click", () => call("sort", c.key));
    cell.appendChild(b);
    head.appendChild(cell);
  }
  const acts = el("div");
  acts.setAttribute("role", "columnheader");
  acts.append(el("span", "sr", "Actions"));
  head.appendChild(acts);
}

function drawRows(galaxies) {
  const box = $("grows");
  box.replaceChildren();
  if (!galaxies.rows) {
    box.appendChild(el("div", "note", galaxies.note || ""));
    return;
  }
  galaxies.rows.forEach((row, r) => {
    const line = el("div", "grid grow");
    line.setAttribute("role", "row");
    row.cells.forEach(([text, colour], i) => {
      const cell = el("div", "", text);
      cell.setAttribute("role", "cell");
      cell.style.color = colour;
      cell.id = `cell-${r}-${i}`;
      line.appendChild(cell);
    });
    const act = el("div", "gacts");
    act.setAttribute("role", "cell");
    if (row.action) {
      const b = gbtn(row.action, () => call("row", r), "small");
      b.disabled = row.enabled === false;
      act.appendChild(b);
    }
    if (row.replay) {
      act.appendChild(gbtn("Replay", () => call("replay", r), "small"));
    }
    line.appendChild(act);
    box.appendChild(line);
  });
}

// ── prompts: one on screen, the rest wait their turn ──

const prompts = [];
let current = null;
// What had focus before a prompt took it, given back when the last one closes.
let focusBefore = null;

function show(id, on) { $(id).hidden = !on; }

function nextPrompt() {
  if (!current && document.activeElement && !$("dlg").contains(document.activeElement)) {
    focusBefore = document.activeElement;
  }
  current = prompts.shift() || null;
  $("scrim").classList.toggle("on", !!current);
  if (!current) {
    if (focusBefore && document.contains(focusBefore)) focusBefore.focus();
    focusBefore = null;
    return;
  }
  const p = current;
  $("dlg").classList.toggle("wide", p.kind === "notice" || !!p.wide);
  $("dlg").classList.toggle("notice", p.kind === "notice");
  $("dlg-title").textContent = p.title || "";
  $("dlg-text").textContent = p.text || "";
  show("dlg-text", !!p.text);
  $("dlg-scroll").textContent = p.body || "";
  $("dlg-scroll").scrollTop = 0;
  show("dlg-scroll", !!p.body);
  $("dlg-error").textContent = p.error || "";
  show("dlg-error", !!p.error);
  $("dlg-note").textContent = p.note || "";
  show("dlg-note", !!p.note);

  // `input` is one field answered as its text, `inputs` several answered as {name: text}.
  const fields = $("dlg-fields");
  fields.replaceChildren();
  const inputs = p.inputs || (p.input ? [p.input] : []);
  show("dlg-fields", inputs.length > 0);
  for (const f of inputs) {
    const box = el("input");
    box.type = f.type || "text";
    box.spellcheck = false;
    box.value = f.value || "";
    box.maxLength = f.maxlength || 200;
    box.dataset.name = f.name || "";
    const row = el("label", "dlg-field");
    row.append(el("span", "", f.label || ""), box);
    fields.appendChild(row);
  }
  show("dlg-x", p.kind !== "busy");

  const refs = $("dlg-refs");
  refs.replaceChildren();
  show("dlg-refs", !!(p.refs && p.refs.length));
  for (const ref of p.refs || []) {
    const box = el("input");
    box.readOnly = true;
    box.value = ref.id;
    const copy = gbtn(p.copy || "Copy", () => {
      navigator.clipboard.writeText(ref.id).then(() => {
        copy.textContent = p.copied || "Copied";
        setTimeout(() => { copy.textContent = p.copy || "Copy"; }, 1500);
      });
    }, "small");
    refs.append(box, el("span", "", ref.when || ""), copy);
  }

  const btns = $("dlg-btns");
  btns.replaceChildren();
  for (const b of p.buttons) btns.appendChild(gbtn(b.label, () => answer(b.value)));
  const first = [...fields.querySelectorAll("input")].find((b) => !b.value) || fields.querySelector("input");
  if (first) { first.focus(); first.select(); }
  else if (btns.lastChild) btns.lastChild.focus();
  else $("dlg").focus();
}

// While a prompt is up, Tab moves only among its own controls.
function trapTab(e) {
  if (!current || e.key !== "Tab") return;
  const items = [...$("dlg").querySelectorAll("button, input")].filter((b) => !b.disabled && b.offsetParent !== null);
  if (!items.length) { e.preventDefault(); return; }
  const at = items.indexOf(document.activeElement);
  const next = e.shiftKey ? (at <= 0 ? items.length - 1 : at - 1) : (at + 1) % items.length;
  e.preventDefault();
  items[next].focus();
}

function typed() {
  const boxes = [...$("dlg-fields").querySelectorAll("input")];
  if (current.inputs) return Object.fromEntries(boxes.map((b) => [b.dataset.name, b.value]));
  return current.input ? boxes[0].value : null;
}

function answer(value) {
  if (!current) return;
  const p = current;
  call("resolve", p.id, value === undefined ? null : value, typed());
  nextPrompt();
}

document.addEventListener("keydown", (e) => {
  trapTab(e);
  if (!current || current.kind === "busy") return;
  if (e.key === "Escape") { e.preventDefault(); answer(current.cancel); }
  if (e.key === "Enter" && current.default !== undefined && current.default !== null) {
    e.preventDefault();
    answer(current.default);
  }
});
$("dlg-x").addEventListener("click", () => answer(current && current.cancel));

// ── what Python calls ──

window.ui = {
  set(s) {
    if (s.product !== undefined) { $("product").textContent = s.product; document.title = s.product; }
    if (s.modesDisabled) modesDisabled = true;
    if (s.modes) drawModes(s.modes);
    if (s.modesDisabled) for (const b of $("modes").querySelectorAll("button")) b.disabled = true;
    if (s.columns) { columns = s.columns; drawHeadings(); }
    if (s.controls) {
      const box = $("control-btns");
      box.replaceChildren();
      for (const c of s.controls) {
        controlBtns[c.key] = gbtn(c.label, () => call("control", c.key));
        box.appendChild(controlBtns[c.key]);
      }
    }
    if (s.page) showPage(s.page);
    if (s.name !== undefined) $("name-btn").textContent = s.name || "set name";
    if (s.account !== undefined) $("account-btn").textContent = s.account || "log in";
    if (s.build !== undefined) $("st-build").textContent = s.build;
    if (s.update !== undefined) { $("st-update").textContent = s.update; show("st-update", !!s.update); }
    if (s.news !== undefined) { newsItem = s.news; drawNews(); }
    if (s.status) {
      $("st-text").textContent = s.status.text;
      $("st-dot").style.background = s.status.colour;
    }
    if (s.capture) {
      $("cap-text").textContent = s.capture.text;
      $("cap-dot").style.background = s.capture.colour;
      show("cap", !!s.capture.text);
    }
    if (s.controlsShown !== undefined) show("controls", s.controlsShown);
    if (s.control) {
      const b = controlBtns[s.control.key];
      if (b) {
        if (s.control.enabled !== undefined) b.disabled = !s.control.enabled;
        if (s.control.text !== undefined) b.textContent = s.control.text;
      }
    }
    if (s.turnLabel !== undefined) $("turn-label").textContent = s.turnLabel;
    if (s.sort) { sort = s.sort; drawHeadings(); }
    if (s.gamesStatus) {
      $("games-status").textContent = s.gamesStatus.text;
      $("games-status").style.color = s.gamesStatus.colour;
      // A screen reader hears only a problem or an empty list, not each refresh.
      $("games-said").textContent = s.gamesStatus.quiet ? "" : s.gamesStatus.text;
    }
    if (s.galaxies) drawRows(s.galaxies);
    if (s.cell) {
      const c = $(`cell-${s.cell.row}-${s.cell.column}`);
      if (c) { c.textContent = s.cell.text; c.style.color = s.cell.colour; }
    }
    if (s.hint !== undefined) { $("games-hint").textContent = s.hint; show("games-hint", !!s.hint); }
    if (s.logRefs) show("log-refs-btn", true);
  },
  log(lines) {
    const box = $("log");
    const stick = box.scrollTop + box.clientHeight >= box.scrollHeight - 4;
    box.textContent += lines.map((l) => l + "\n").join("");
    if (stick) box.scrollTop = box.scrollHeight;
  },
  prompt(p) {
    prompts.push(p);
    if (!current) nextPrompt();
  },
  // Takes down a prompt that has no buttons, once Python is done with it.
  dismiss(id) {
    if (current && current.id === id) { nextPrompt(); return; }
    const queued = prompts.findIndex((p) => p.id === id);
    if (queued >= 0) prompts.splice(queued, 1);
  },
};

// ── wiring ──

for (const b of document.querySelectorAll("[data-page]")) b.addEventListener("click", () => call("page", b.dataset.page));
for (const b of document.querySelectorAll("[data-act]")) b.addEventListener("click", (e) => { e.preventDefault(); call(b.dataset.act); });
for (const b of document.querySelectorAll("[data-site]")) b.addEventListener("click", () => call("open_site", b.dataset.site));

const skinReady = buildSkin().catch((e) => console.error(e));
window.addEventListener("pywebviewready", () => skinReady.then(() => call("ready")));
