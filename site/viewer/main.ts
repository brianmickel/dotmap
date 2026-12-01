// The map viewer. Everything it shows comes from the build's index and manifests (typed by the
// build contract), so nothing here is specific to a layer.

import "@picocss/pico/css/pico.conditional.min.css";
import "maplibre-gl/dist/maplibre-gl.css";
import "./style.css";

import * as maplibregl from "maplibre-gl";
import maplibreWorker from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import type { ExpressionSpecification } from "maplibre-gl";
import type { Manifest, Period } from "../src/contract";
import { parseIndex, parseManifest } from "../src/parse";

const params = new URLSearchParams(location.search);
const DEFAULT_AREA = "us";  // the area the map shows when the address names none (?area=44 for Rhode Island)
const AREA = params.get("area") ?? DEFAULT_AREA;
const BASE_OPACITY = 0.85;
const DIMMED = "#bdbdbd";
const SECONDS_PER_STEP = 1.2;
const BASEMAP = "https://tiles.openfreemap.org/styles/positron";

const fmt = new Intl.NumberFormat("en-US");

function el<T extends HTMLElement>(id: string, type: new () => T): T {
  const node = document.getElementById(id);
  if (!(node instanceof type)) throw new Error(`the page has no ${type.name} #${id}`);
  return node;
}

const ui = {
  error: el("error", HTMLParagraphElement),
  layer: el("layer", HTMLSelectElement),
  legendDetails: el("legend-details", HTMLDetailsElement),
  unitLine: el("unit-line", HTMLElement),
  legend: el("legend", HTMLUListElement),
  clear: el("clear", HTMLButtonElement),
  notes: el("notes", HTMLUListElement),
  timeline: el("timeline-panel", HTMLElement),
  play: el("play", HTMLButtonElement),
  period: el("period", HTMLOutputElement),
  time: el("time", HTMLInputElement),
  ticks: el("ticks", HTMLDivElement),
};

interface ViewState {
  manifest: Manifest | null;
  t: number;              // position on the timeline, 0 (first period) to 1 (last)
  focus: string | null;   // the highlighted category id
  raf: number | null;     // the playback animation frame, while playing
  shown: Period | null;   // the period the legend counts show
}

const state: ViewState = {
  manifest: null, t: clamp(Number(params.get("t") ?? 0)), focus: params.get("focus"), raf: null, shown: null,
};

// Read by the acceptance and frame-rate checks.
declare global {
  interface Window {
    dotmap: { layer: string | null; period: string | null; bit: number | null; t: number };
    map: maplibregl.Map;
  }
}
window.dotmap = { layer: null, period: null, bit: null, t: state.t };

function clamp(t: number): number {
  return Math.min(1, Math.max(0, Number.isFinite(t) ? t : 0));
}

function loaded(): Manifest {
  if (!state.manifest) throw new Error("no layer is loaded");
  return state.manifest;
}

function periodAt(m: Manifest, k: number): Period {
  const p = m.periods[k];
  if (!p) throw new Error(`${m.layer} has no period ${k}`);
  return p;
}

// Position on the timeline: the pair of periods around t and how far between them.
function position(m: Manifest, t: number): { i: number; j: number; f: number } {
  const n = m.periods.length;
  if (n === 1) return { i: 0, j: 0, f: 0 };
  const x = t * (n - 1);
  const i = Math.min(n - 2, Math.floor(x));
  return { i, j: i + 1, f: x - i };
}

// Whether a dot exists in period k: its mask bit, read with arithmetic (style expressions have no
// bitwise operators). The bit comes from the manifest, which owns the period-to-bit mapping.
function present(m: Manifest, k: number): ExpressionSpecification {
  return ["%", ["floor", ["/", ["get", "m"], 2 ** periodAt(m, k).bit]], 2];
}

function focusIndex(m: Manifest): number {
  return m.categories.findIndex(c => c.id === state.focus);
}

function opacityExpr(m: Manifest): ExpressionSpecification {
  const { i, j, f } = position(m, state.t);
  const presence: ExpressionSpecification = i === j
    ? present(m, i)
    : ["+", ["*", present(m, i), 1 - f], ["*", present(m, j), f]];
  const focus = focusIndex(m);
  const weight: ExpressionSpecification | number = focus < 0 ? 1 : ["case", ["==", ["get", "c"], focus], 1, 0.45];
  return ["*", BASE_OPACITY, presence, weight];
}

// Each dot's colour is its category's, looked up by the category index c the tiles carry.
function colorExpr(m: Manifest): ExpressionSpecification {
  const focus = focusIndex(m);
  const colors = m.categories.map((c, i) => (focus < 0 || focus === i ? c.color : DIMMED));
  return ["to-color", ["at", ["get", "c"], ["literal", colors]]];
}

function periodLabel(m: Manifest, p: Period): string {
  return m.period_span > 1 ? `${Number(p.id) - m.period_span + 1}–${p.id}` : p.id;
}

// Runs on every animation frame: only what depends on the time position.
function renderTime(): void {
  const m = loaded();
  map.setPaintProperty("dots", "circle-opacity", opacityExpr(m));
  const { i, j, f } = position(m, state.t);
  const shown = periodAt(m, f < 0.5 ? i : j);
  ui.period.textContent = f > 0.02 && f < 0.98
    ? `${periodLabel(m, periodAt(m, i))} → ${periodLabel(m, periodAt(m, j))}`
    : periodLabel(m, shown);
  ui.time.value = String(Math.round(state.t * 1000));
  if (shown !== state.shown) {
    state.shown = shown;
    ui.time.setAttribute("aria-valuetext", periodLabel(m, shown));
    m.categories.forEach((c, k) => {
      const count = ui.legend.children[k]?.querySelector(".count");
      if (count) count.textContent = fmt.format(shown.by_category[c.id] ?? 0);
    });
  }
  window.dotmap = { layer: m.layer, period: shown.id, bit: shown.bit, t: state.t };
}

// Runs when the highlighted group changes.
function renderStyle(): void {
  const m = loaded();
  map.setPaintProperty("dots", "circle-color", colorExpr(m));
  const focus = focusIndex(m);
  [...ui.legend.children].forEach((li, k) => {
    li.querySelector("button")?.setAttribute("aria-pressed", String(k === focus));
    li.classList.toggle("dimmed", focus >= 0 && k !== focus);
  });
  ui.clear.hidden = focus < 0;
  renderTime();
}

// Called from user actions, never per frame: Safari and Firefox throw after about 100 calls in a short window.
function writeAddress(): void {
  const m = loaded();
  const q = new URLSearchParams({ layer: m.layer, t: state.t.toFixed(3) });
  if (state.focus) q.set("focus", state.focus);
  if (AREA !== DEFAULT_AREA) q.set("area", AREA);
  history.replaceState(null, "", `?${q}${location.hash}`);
}

function setFocus(id: string | null): void {
  state.focus = id;
  renderStyle();
  writeAddress();
}

function buildPanel(m: Manifest): void {
  ui.legend.replaceChildren(...m.categories.map(c => {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button";
    const swatch = Object.assign(document.createElement("span"), { className: "swatch" });
    swatch.style.background = c.color;
    b.append(swatch, Object.assign(document.createElement("span"), { className: "label", textContent: c.label }),
             Object.assign(document.createElement("span"), { className: "count" }));
    b.addEventListener("click", () => setFocus(state.focus === c.id ? null : c.id));
    li.append(b);
    return li;
  }));
  state.shown = null;  // the new legend has no counts yet
  ui.unitLine.textContent = `Legend: one dot per ${m.unit}`;
  ui.notes.replaceChildren(...[
    "Dots are placed at random inside each area, within buildings where the area has room; they are not real locations.",
    "A dot present in two periods stays in the same place; dots that appear or disappear fade in or out.",
    "One recent set of building footprints is used for every period, so earlier dots can sit in buildings built later.",
    "Below full zoom, dense areas show an even sample of dots.",
    ...m.notes,
  ].map(t => Object.assign(document.createElement("li"), { textContent: t })));
  // A single period has no timeline. Otherwise label every period when they fit, else the first,
  // middle and last, each placed where its period sits on the slider.
  const n = m.periods.length;
  ui.timeline.hidden = n === 1;
  const ks = n <= 5 ? m.periods.map((_, k) => k) : [0, Math.floor((n - 1) / 2), n - 1];
  ui.ticks.replaceChildren(...ks.map(k => {
    const span = Object.assign(document.createElement("span"), { textContent: periodLabel(m, periodAt(m, k)) });
    span.style.left = `${(100 * k) / Math.max(1, n - 1)}%`;
    return span;
  }));
}

async function getJson(path: string, what: string): Promise<unknown> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`no ${what} (${res.status})`);
  const data: unknown = await res.json();
  return data;
}

let loading = 0;
let fitted = Boolean(location.hash);  // an address with a view keeps it; otherwise fit the first layer

async function loadLayer(id: string): Promise<void> {
  const request = ++loading;
  document.body.removeAttribute("data-idle");
  let m: Manifest;
  try {
    m = parseManifest(await getJson(`/data/build/${AREA}/${id}/manifest.json`, `manifest for layer ${id}`));
  } catch (err) {
    if (request === loading) throw err;
    return;  // the user has moved on to another layer, whose own load reports its own errors
  }
  if (request !== loading) return;  // a later layer change won
  state.manifest = m;
  clearError();
  if (state.focus && focusIndex(m) < 0) state.focus = null;
  if (map.getLayer("dots")) map.removeLayer("dots");
  if (map.getSource("dots")) map.removeSource("dots");
  const [west, south, east, north] = m.tiles.bounds;
  map.addSource("dots", {
    type: "vector",
    tiles: [`${location.origin}/tiles/${AREA}/${m.layer}/${m.tiles.archive}/{z}/{x}/{y}.mvt`],
    minzoom: m.tiles.minzoom, maxzoom: m.tiles.maxzoom, bounds: [west, south, east, north],
    attribution: m.attribution,
  });
  if (!fitted) {
    fitted = true;
    const [hw, hs, he, hn] = m.home;
    map.fitBounds([[hw, hs], [he, hn]], { animate: false, padding: 40 });
  }
  map.addLayer({
    id: "dots", type: "circle", source: "dots", "source-layer": "dots",
    // Below full zoom each tile keeps a capped sample of dots, so dots stay about a pixel wide at low
    // zooms (else a whole-country view looks empty) and grow once every dot is drawn.
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 2, 0.9, 6, 1, 10, 1.1, 12, 1.3, 14, 2, 16, 3.5] },
  });
  ui.layer.value = id;
  ui.play.disabled = ui.time.disabled = false;
  buildPanel(m);
  renderStyle();
  writeAddress();
  map.once("idle", () => { if (request === loading) document.body.dataset["idle"] = "1"; });
}

function play(): void {
  if (state.raf !== null) { stop(); return; }
  if (state.t >= 1) state.t = 0;
  const steps = Math.max(1, loaded().periods.length - 1);
  let last = performance.now();
  ui.play.textContent = "Pause";
  const step = (now: number): void => {
    state.t = clamp(state.t + (now - last) / 1000 / (SECONDS_PER_STEP * steps));
    last = now;
    renderTime();
    if (state.t < 1) state.raf = requestAnimationFrame(step);
    else stop();
  };
  state.raf = requestAnimationFrame(step);
}

function stop(): void {
  if (state.raf !== null) cancelAnimationFrame(state.raf);
  state.raf = null;
  ui.play.textContent = "Play";
  writeAddress();
}

function showError(err: unknown, what = "the map"): void {
  ui.error.textContent = `Could not load ${what}: ${err instanceof Error ? err.message : String(err)}`;
  ui.error.hidden = false;
}

function clearError(): void {
  ui.error.hidden = true;
  ui.error.textContent = "";
}

// MapLibre runs tile parsing in a worker from its own file, which Vite bundles and names.
maplibregl.setWorkerUrl(maplibreWorker);

const map = new maplibregl.Map({
  container: "map",
  style: BASEMAP,
  center: [-71.42, 41.82], zoom: 12, hash: true,
  attributionControl: { compact: true },
});
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
window.map = map;
// Show load failures that would otherwise leave a blank page or a map without dots: the basemap
// style (before it loads, nothing else can start) and the dot tiles. Later basemap tile errors stay quiet.
map.on("error", e => {
  if ("sourceId" in e && e.sourceId === "dots") showError(e.error, "the dots");
  else if (!map.isStyleLoaded()) showError(e.error, "the basemap");
});

// On a phone the legend starts folded, so the map is visible.
if (matchMedia("(max-width: 640px)").matches) ui.legendDetails.open = false;

ui.time.addEventListener("input", () => {
  if (state.raf !== null) stop();
  state.t = clamp(Number(ui.time.value) / 1000);
  renderTime();
});
ui.time.addEventListener("change", writeAddress);
// Arrow keys step one period at a time; dragging still scrubs through the fade.
ui.time.addEventListener("keydown", e => {
  const dir = arrowStep(e.key);
  const n = loaded().periods.length - 1;
  if (dir === 0 || n < 1) return;
  e.preventDefault();
  if (state.raf !== null) stop();
  const x = state.t * n;
  state.t = clamp((dir > 0 ? Math.floor(x + 1e-6) + 1 : Math.ceil(x - 1e-6) - 1) / n);
  renderTime();
  writeAddress();
});
function arrowStep(key: string): -1 | 0 | 1 {
  switch (key) {
    case "ArrowRight": case "ArrowUp": return 1;
    case "ArrowLeft": case "ArrowDown": return -1;
    default: return 0;
  }
}

ui.play.addEventListener("click", play);
ui.clear.addEventListener("click", () => setFocus(null));
ui.layer.addEventListener("change", () => {
  if (state.raf !== null) stop();
  loadLayer(ui.layer.value).catch((err: unknown) => {
    if (state.manifest) {  // the previous layer is still on screen: say so in the menu
      ui.layer.value = state.manifest.layer;
      document.body.dataset["idle"] = "1";
    }
    showError(err, "that layer");
  });
});

map.on("load", async () => {
  try {
    const index = parseIndex(await getJson(`/data/build/${AREA}/index.json`, `layer index for area ${AREA}`));
    ui.layer.replaceChildren(...index.layers.map(l =>
      Object.assign(document.createElement("option"), { value: l.id, textContent: l.title })));
    const wanted = params.get("layer");
    const known = index.layers.some(l => l.id === wanted);
    const first = index.layers[0];
    await loadLayer(known && wanted ? wanted : first.id);
    if (wanted && !known) showError(new Error(`this build has no layer "${wanted}"; showing ${first.title} instead`));
  } catch (err) {
    showError(err);
  }
});
