import * as maplibregl from "https://unpkg.com/maplibre-gl@6.20.0/dist/maplibre-gl.mjs";

// Everything the viewer shows comes from the build's manifests; nothing here is layer-specific.
const params = new URLSearchParams(location.search);
const DEFAULT_STATE = "44";  // the state built by `make build` with no STATE
const STATE = params.get("state") || DEFAULT_STATE;
const BUILD = new URL(`../data/build/${STATE}/`, location.href);
const BASE_OPACITY = 0.85;
const DIMMED = "#bdbdbd";
const SECONDS_PER_STEP = 1.2;

const el = id => document.getElementById(id);
const fmt = new Intl.NumberFormat("en-US");

const state = { manifest: null, t: clamp(Number(params.get("t") || 0)), focus: params.get("focus"), raf: null, shown: null };
window.dotmap = { layer: null, period: null, bit: null, t: state.t };

function clamp(t) { return Math.min(1, Math.max(0, Number.isFinite(t) ? t : 0)); }

// Position on the timeline: the pair of periods around t and how far between them.
function position(t) {
  const n = state.manifest.periods.length;
  if (n === 1) return { i: 0, j: 0, f: 0 };
  const x = t * (n - 1);
  const i = Math.min(n - 2, Math.floor(x));
  return { i, j: i + 1, f: x - i };
}

// Whether a dot exists in period k: its mask bit, read with arithmetic (style expressions have no
// bitwise operators). The bit comes from the manifest, which owns the period-to-bit mapping.
const present = k => ["%", ["floor", ["/", ["get", "m"], 2 ** state.manifest.periods[k].bit]], 2];

function focusIndex() {
  return state.manifest.categories.findIndex(c => c.id === state.focus);
}

function opacityExpr() {
  const { i, j, f } = position(state.t);
  const presence = i === j ? present(i) : ["+", ["*", present(i), 1 - f], ["*", present(j), f]];
  const focus = focusIndex();
  const weight = focus < 0 ? 1 : ["case", ["==", ["get", "c"], focus], 1, 0.45];
  return ["*", BASE_OPACITY, presence, weight];
}

function colorExpr() {
  const focus = focusIndex();
  const pairs = state.manifest.categories.flatMap((c, i) => [i, focus < 0 || focus === i ? c.color : DIMMED]);
  return ["match", ["get", "c"], ...pairs, "#000000"];
}

function periodLabel(p) {
  const span = state.manifest.period_span;
  return span > 1 ? `${Number(p.id) - span + 1}–${p.id}` : p.id;
}

// Runs on every animation frame: only what depends on the time position.
function renderTime() {
  const m = state.manifest;
  map.setPaintProperty("dots", "circle-opacity", opacityExpr());
  const { i, j, f } = position(state.t);
  const shown = m.periods[f < 0.5 ? i : j];
  el("period").textContent = f > 0.02 && f < 0.98 ? `${periodLabel(m.periods[i])} → ${periodLabel(m.periods[j])}` : periodLabel(shown);
  el("time").value = Math.round(state.t * 1000);
  if (shown !== state.shown) {
    state.shown = shown;
    el("time").setAttribute("aria-valuetext", periodLabel(shown));
    for (const [k, li] of [...el("legend").children].entries()) {
      li.querySelector(".count").textContent = fmt.format(shown.by_category[m.categories[k].id] || 0);
    }
  }
  window.dotmap = { layer: m.layer, period: shown.id, bit: shown.bit, t: state.t };
}

// Runs when the highlighted group changes.
function renderStyle() {
  map.setPaintProperty("dots", "circle-color", colorExpr());
  const focus = focusIndex();
  for (const [k, li] of [...el("legend").children].entries()) {
    li.querySelector("button").setAttribute("aria-pressed", String(k === focus));
    li.classList.toggle("dimmed", focus >= 0 && k !== focus);
  }
  el("clear").hidden = focus < 0;
  renderTime();
}

// Called from user actions, never per frame: Safari and Firefox throw after about 100 calls in a short window.
function writeAddress() {
  const q = new URLSearchParams({ layer: state.manifest.layer, t: state.t.toFixed(3) });
  if (state.focus) q.set("focus", state.focus);
  if (STATE !== DEFAULT_STATE) q.set("state", STATE);
  history.replaceState(null, "", `?${q}${location.hash}`);
}

function setFocus(id) {
  state.focus = id;
  renderStyle();
  writeAddress();
}

function buildPanel() {
  const m = state.manifest;
  el("legend").replaceChildren(...m.categories.map(c => {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button";
    b.innerHTML = `<span class="swatch"></span><span class="label"></span><span class="count"></span>`;
    b.querySelector(".swatch").style.background = c.color;
    b.querySelector(".label").textContent = c.label;
    b.addEventListener("click", () => setFocus(state.focus === c.id ? null : c.id));
    li.append(b);
    return li;
  }));
  state.shown = null;  // the new legend has no counts yet
  el("unit-line").textContent = `One dot per ${m.unit}. Select a group to highlight it.`;
  el("notes").replaceChildren(...[
    "Dots are placed at random inside each area, within buildings where the area has room; they are not real locations.",
    "A dot present in two periods stays in the same place; dots that appear or disappear fade in or out.",
    "One recent set of building footprints is used for every period, so earlier dots can sit in buildings built later.",
    "Below full zoom, dense areas show an even sample of dots.",
    ...m.notes,
  ].map(t => Object.assign(document.createElement("li"), { textContent: t })));
  // A single period has no timeline. Otherwise label every period when they fit, else the first,
  // middle and last, each placed where its period sits on the slider.
  const ps = m.periods, n = ps.length;
  for (const id of ["play", "time", "ticks"]) el(id).hidden = n === 1;
  const ticks = n <= 5 ? ps.map((p, k) => [p, k]) : [0, Math.floor((n - 1) / 2), n - 1].map(k => [ps[k], k]);
  el("ticks").replaceChildren(...ticks.map(([p, k]) => {
    const span = Object.assign(document.createElement("span"), { textContent: periodLabel(p) });
    span.style.left = `${(100 * k) / Math.max(1, n - 1)}%`;
    return span;
  }));
}

let loading = 0;
let fitted = Boolean(location.hash);  // an address with a view keeps it; otherwise fit the first layer

async function loadLayer(id) {
  const request = ++loading;
  document.body.removeAttribute("data-idle");
  let manifest;
  try {
    const res = await fetch(new URL(`${id}/manifest.json`, BUILD));
    if (!res.ok) throw new Error(`no manifest for layer ${id} (${res.status})`);
    manifest = await res.json();
  } catch (err) {
    if (request === loading) throw err;
    return;  // the user has moved on to another layer, whose own load reports its own errors
  }
  if (request !== loading) return;  // a later layer change won
  state.manifest = manifest;
  clearError();
  if (state.focus && focusIndex() < 0) state.focus = null;
  if (map.getLayer("dots")) map.removeLayer("dots");
  if (map.getSource("dots")) map.removeSource("dots");
  const archive = new pmtiles.PMTiles(new URL(`${id}/dots.pmtiles`, BUILD).href);
  protocol.add(archive);
  map.addSource("dots", { type: "vector", url: `pmtiles://${archive.source.getKey()}`, attribution: manifest.attribution });
  if (!fitted) {
    fitted = true;
    const h = await archive.getHeader();
    map.fitBounds([[h.minLon, h.minLat], [h.maxLon, h.maxLat]], { animate: false, padding: 20 });
  }
  map.addLayer({
    id: "dots", type: "circle", source: "dots", "source-layer": "dots",
    paint: { "circle-radius": ["interpolate", ["exponential", 2], ["zoom"], 4, 0.3, 8, 0.5, 12, 1, 14, 2, 16, 3.5] },
  });
  el("layer").value = id;
  el("play").disabled = el("time").disabled = false;
  buildPanel();
  renderStyle();
  writeAddress();
  map.once("idle", () => { if (request === loading) document.body.dataset.idle = "1"; });
}

function play() {
  if (state.raf) { stop(); return; }
  if (state.t >= 1) state.t = 0;
  const steps = Math.max(1, state.manifest.periods.length - 1);
  let last = performance.now();
  el("play").textContent = "Pause";
  const step = now => {
    state.t = clamp(state.t + (now - last) / 1000 / (SECONDS_PER_STEP * steps));
    last = now;
    renderTime();
    state.raf = state.t < 1 ? requestAnimationFrame(step) : (stop(), null);
  };
  state.raf = requestAnimationFrame(step);
}

function stop() {
  if (state.raf) cancelAnimationFrame(state.raf);
  state.raf = null;
  el("play").textContent = "Play";
  writeAddress();
}

function showError(err, what = "the map") {
  el("error").textContent = `Could not load ${what}: ${err.message}`;
  el("error").hidden = false;
}

function clearError() {
  el("error").hidden = true;
  el("error").textContent = "";
}

const protocol = new pmtiles.Protocol();
maplibregl.addProtocol("pmtiles", protocol.tile);
const map = new maplibregl.Map({
  container: "map",
  style: "https://tiles.openfreemap.org/styles/positron",
  center: [-71.42, 41.82], zoom: 12, hash: true,
});
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
window.map = map;
// Show load failures that would otherwise leave a blank page or a map without dots: the basemap
// style (before it loads, nothing else can start) and the dot tiles. Later basemap tile errors stay quiet.
map.on("error", e => {
  if (e.sourceId === "dots") showError(e.error, `the dots; run \`make build STATE=${STATE}\``);
  else if (!map.isStyleLoaded()) showError(e.error, "the basemap");
});

el("time").addEventListener("input", e => {
  if (state.raf) stop();
  state.t = clamp(e.target.value / 1000);
  renderTime();
});
el("time").addEventListener("change", writeAddress);
// Arrow keys step one period at a time; dragging still scrubs through the fade.
el("time").addEventListener("keydown", e => {
  const dir = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key];
  const n = state.manifest.periods.length - 1;
  if (!dir || n < 1) return;
  e.preventDefault();
  if (state.raf) stop();
  const x = state.t * n;
  state.t = clamp((dir > 0 ? Math.floor(x + 1e-6) + 1 : Math.ceil(x - 1e-6) - 1) / n);
  renderTime();
  writeAddress();
});
el("play").addEventListener("click", play);
el("clear").addEventListener("click", () => setFocus(null));
el("layer").addEventListener("change", e => {
  if (state.raf) stop();
  loadLayer(e.target.value).catch(err => {
    if (state.manifest) {  // the previous layer is still on screen: say so in the menu
      el("layer").value = state.manifest.layer;
      document.body.dataset.idle = "1";
    }
    showError(err, "that layer");
  });
});

map.on("load", async () => {
  try {
    const res = await fetch(new URL("index.json", BUILD));
    if (!res.ok) throw new Error(`no layer index for state ${STATE}; run \`make build STATE=${STATE}\``);
    const index = await res.json();
    el("layer").replaceChildren(...index.layers.map(l => Object.assign(document.createElement("option"), { value: l.id, textContent: l.title })));
    const wanted = params.get("layer");
    const known = index.layers.some(l => l.id === wanted);
    await loadLayer(known ? wanted : index.layers[0].id);
    if (wanted && !known) showError(new Error(`this build has no layer "${wanted}"; showing ${index.layers[0].title} instead`));
  } catch (err) {
    showError(err);
  }
});
