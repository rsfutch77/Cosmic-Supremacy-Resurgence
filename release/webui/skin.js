// The game's 9-slice sets, joined into one image each for border-image and
// published as custom properties on the page. Shared by the launcher page and
// the scan window.
"use strict";

const RETRY_MS = [200, 500, 1000, 2000, 4000, 8000];

// A failed fetch is tried again a few times, since one dropped request would
// otherwise leave the skin broken until the launcher restarts.
function loadImage(src, attempt = 0) {
  return new Promise((ok, fail) => {
    const im = new Image();
    im.onload = () => ok(im);
    im.onerror = () => {
      if (attempt >= RETRY_MS.length) return fail(new Error("missing " + src));
      setTimeout(() => loadImage(src, attempt + 1).then(ok, fail), RETRY_MS[attempt]);
    };
    im.src = attempt ? src + (src.includes("?") ? "&" : "?") + "r=" + attempt : src;
  });
}

// The page's own <img> tags get the same retries.
function retryPageImages() {
  for (const el of document.querySelectorAll("img")) {
    const src = el.getAttribute("src");
    if (!src || (el.complete && el.naturalWidth > 0)) continue;
    loadImage(src).then(() => { el.src = src + "?ok=" + Date.now(); }, () => {});
  }
}
window.addEventListener("load", () => setTimeout(retryPageImages, 0));

// rows: [[name, ...], ...] laid edge to edge, left to right and top to bottom.
// A name without an extension is a PNG.
async function joinPieces(rows) {
  const file = (n) => "art/" + (n.includes(".") ? n : n + ".png");
  const ims = await Promise.all(rows.map((r) => Promise.all(r.map((n) => loadImage(file(n))))));
  const w = ims[0].reduce((s, im) => s + im.width, 0);
  const h = ims.reduce((s, r) => s + r[0].height, 0);
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const g = c.getContext("2d");
  let y = 0;
  for (const r of ims) {
    let x = 0;
    for (const im of r) { g.drawImage(im, x, y); x += im.width; }
    y += r[0].height;
  }
  return `url(${c.toDataURL()})`;
}

async function buildSkin() {
  const root = document.documentElement.style;
  const button = (state) => ["UPPER", "MIDDLE", "LOWER"].map(
    (row) => ["LEFT", "MIDDLE", "RIGHT"].map((col) => `BUTTON${col}${row}${state}`));
  for (const [name, state] of [["normal", ""], ["hover", "HIGH"], ["pressed", "SEL"], ["disabled", "DISABLED"]]) {
    root.setProperty(`--btn-${name}`, await joinPieces(button(state)));
  }
  const knob = (state) => ["UPPER", "MIDDLE", "LOWER"].map((row) => [`SCROLLBARVERTKNOB${row}${state}`]);
  for (const [name, state] of [["normal", ""], ["hover", "HIGHLIGHTED"], ["pressed", "SELECTED"]]) {
    root.setProperty(`--knob-${name}`, await joinPieces(knob(state)));
  }
  root.setProperty("--hdr", await joinPieces([["NEWHEADERLEFT.bmp", "NEWHEADERMIDDLE.bmp", "NEWHEADERRIGHT.bmp"]]));
}
