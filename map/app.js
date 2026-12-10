// The web map: reads data/scenes.json (written by tools/site.py), opens on the newest scene, and lets the reader move
// through the history by arrows, calendar, chart or table. It checks for a newer scene every 10 minutes. Its language
// is the lang attribute of the page (en or id), its text is in i18n.js.
import * as maplibregl from "https://unpkg.com/maplibre-gl@6.21.0/dist/maplibre-gl.mjs";
import { STR } from "./i18n.js";

const metaTag = (name) => document.querySelector(`meta[name="${name}"]`)?.content || "";
const DATA = metaTag("map-data") || "data/";
const LANG = document.documentElement.lang === "id" ? "id" : "en";
const T = STR[LANG];
const BASEMAP = "https://tiles.openfreemap.org/styles/positron";
// seconds between checks for a newer scene; ?check=N in the URL changes it (for testing)
const CHECK_EVERY_MS = (+new URLSearchParams(location.search).get("check") || 600) * 1000;
const CHART_MAX = 40;  // the chart shows the newest 40 scenes; the calendar and the table reach all of them
const COLOR = { descending: "#257de0", ascending: "#f47230" };
const $ = (id) => document.getElementById(id);

let meta = null, scenes = [], cur = -1, calMonth = null;

const dt = (s) => new Date(s.datetime);
const key = (s) => s.datetime.slice(0, 10);   // the URL names a scene by its date (UTC)
const fmtDate = (d) => d.toLocaleDateString(T.locale, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const fmtDay = (d, tz) => d.toLocaleDateString(T.locale, { day: "numeric", month: "short", timeZone: tz });
const fmtTime = (d, tz) => d.toLocaleTimeString(T.locale, { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: tz })
  .replace(".", ":");
// lower-threshold points by shape score (Chapter 5, section 11): hollow under 0.5, half filled 0.5 to 0.75, filled
// 0.75 and above; grey ring without a score. Filled, half and hollow read on the dark radar and on the light basemap.
const HAS_SHAPE = ["==", ["typeof", ["get", "p_shape"]], "number"];
const fmtNum = (v, k) => Number(v).toLocaleString(T.locale, { minimumFractionDigits: k, maximumFractionDigits: k });
const dir = (s) => T.pass[s.orbit_state] || s.orbit_state;

function translatePage() {
  document.title = T.doc_title;
  document.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = T[el.dataset.i18n]));
  document.querySelectorAll("[data-i18n-label]").forEach((el) => {
    el.setAttribute("aria-label", T[el.dataset.i18nLabel]);
    el.title = T[el.dataset.i18nLabel];
  });
  const home = metaTag("tutorial");
  if (home) {
    const b = $("back");
    b.textContent = "← " + T.back;
    b.href = home;
    b.hidden = false;
  }
  const other = metaTag("other-lang");
  if (other) {
    const a = $("lang");
    a.textContent = T.other_lang;
    a.hidden = false;
    const go = () => (a.href = other + location.hash);  // keep the scene when switching language
    go();
    addEventListener("hashchange", go);
    a.addEventListener("click", go);
  }
}

async function load() {
  const r = await fetch(DATA + "scenes.json", { cache: "no-cache" });
  if (!r.ok) throw new Error(`scenes.json: HTTP ${r.status}`);
  return r.json();
}

// ---- map -------------------------------------------------------------------------------------------------------
const map = new maplibregl.Map({
  container: "map", style: BASEMAP, bounds: [[100.25, 2.35], [101.15, 3.0]], fitBoundsOptions: { padding: 30 },
  attributionControl: { compact: false, customAttribution: "Contains modified Copernicus Sentinel data" },
});
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right");

function addLayers() {
  const [w, s, e, n] = meta.box;
  const firstSymbol = map.getStyle().layers.find((l) => l.type === "symbol")?.id;
  map.addSource("box", { type: "geojson", data: { type: "Feature", geometry: { type: "Polygon",
    coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } } });
  map.addLayer({ id: "box", type: "line", source: "box", paint: { "line-color": "#191919", "line-width": 1.5, "line-dasharray": [3, 2] } });
  map.addSource("pts", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  map.addLayer({ id: "pts", type: "circle", source: "pts", filter: ["==", ["get", "recurring"], 0], paint: {
    "circle-color": "#00b894", "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 3.5, 12, 6],
    "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.5 } });
  map.addLayer({ id: "rec", type: "circle", source: "pts", filter: ["==", ["get", "recurring"], 1], paint: {
    "circle-color": "#ffffff", "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 4.5, 12, 7.5],
    "circle-stroke-color": "#6a4ce2", "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 8, 2.5, 12, 3.5] } });
  map.addSource("low", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  map.addLayer({ id: "low", type: "circle", source: "low", layout: { visibility: $("show-low").checked ? "visible" : "none" },
    paint: { "circle-color": ["case", HAS_SHAPE, "#e0218a", "#9a9a9a"],
      "circle-opacity": ["case", HAS_SHAPE, ["step", ["get", "p_shape"], 0, 0.5, 0.4, 0.75, 1], 0],
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 2.5, 12, 4.5],
      "circle-stroke-color": ["case", HAS_SHAPE, ["step", ["get", "p_shape"], "#e0218a", 0.75, "#ffffff"], "#9a9a9a"],
      "circle-stroke-width": ["case", HAS_SHAPE, ["step", ["get", "p_shape"], 1.5, 0.75, 1], 1.5] } }, "pts");
  map.on("click", "low", (e) => popupLow(e.features[0], e.lngLat));
  map.on("mouseenter", "low", () => (map.getCanvas().style.cursor = "pointer"));
  map.on("mouseleave", "low", () => (map.getCanvas().style.cursor = ""));
  for (const id of ["pts", "rec"]) {
    map.on("click", id, (e) => popup(e.features[0], e.lngLat));
    map.on("mouseenter", id, () => (map.getCanvas().style.cursor = "pointer"));
    map.on("mouseleave", id, () => (map.getCanvas().style.cursor = ""));
  }
  map._firstSymbol = firstSymbol;
}

function setImage(s) {
  if (map.getLayer("img")) map.removeLayer("img");
  if (map.getSource("img")) map.removeSource("img");
  if (!s.image) return;
  map.addSource("img", { type: "image", url: DATA + s.image.url, coordinates: s.image.coordinates });
  map.addLayer({ id: "img", type: "raster", source: "img", layout: { visibility: $("show-image").checked ? "visible" : "none" },
    paint: { "raster-opacity": $("opacity").value / 100, "raster-fade-duration": 0 } }, map._firstSymbol);
}

async function setPoints(s) {
  let fc = { type: "FeatureCollection", features: [] };
  if (s.status === "processed") {
    const r = await fetch(`${DATA}points/${s.scene}.geojson`);
    if (r.ok) fc = await r.json();
  }
  if (scenes[cur] === s) map.getSource("pts").setData(fc);
  let low = { type: "FeatureCollection", features: [] };
  if (s.low_new !== null && s.low_new !== undefined) {
    const r = await fetch(`${DATA}points_low/${s.scene}.geojson`);
    if (r.ok) low = await r.json();
  }
  if (scenes[cur] === s) map.getSource("low").setData(low);
}

function popupLow(f, lngLat) {
  const p = f.properties;
  const [lon, lat] = f.geometry.coordinates;
  new maplibregl.Popup({ closeButton: true, maxWidth: "280px" }).setLngLat(lngLat).setHTML(
    `<b>${T.pop_low_title(p.id)}</b><table>
     <tr><td>${T.pop_pos}</td><td>${fmtNum(lat, 4)} ${T.north}, ${fmtNum(lon, 4)} ${T.east}</td></tr>
     <tr><td>${T.pop_len}</td><td>${fmtNum(p.length_m, 0)} m</td></tr>
     <tr><td>${T.pop_z}</td><td>${fmtNum(p.max_z, 1)}</td></tr>
     <tr><td>${T.pop_shape}</td><td>${typeof p.p_shape === "number" ? fmtNum(p.p_shape, 2) : T.pop_shape_none}</td></tr></table><p class="small">${T.pop_low_note}</p>`
  ).addTo(map);
}

function popup(f, lngLat) {
  const p = f.properties, s = scenes[cur];
  const [lon, lat] = f.geometry.coordinates;
  const seen = s.window > 0 ? T.pop_seen(p.recur_scenes, s.window + 1, dir(s), s.need) : T.pop_none(dir(s));
  new maplibregl.Popup({ closeButton: true, maxWidth: "280px" }).setLngLat(lngLat).setHTML(
    `<b>${T.pop_title(p.id, p.recurring)}</b><table>
     <tr><td>${T.pop_pos}</td><td>${fmtNum(lat, 4)} ${T.north}, ${fmtNum(lon, 4)} ${T.east}</td></tr>
     <tr><td>${T.pop_vv}</td><td>${fmtNum(p.peak_vv_db, 1)} dB</td></tr><tr><td>${T.pop_vh}</td><td>${fmtNum(p.peak_vh_db, 1)} dB</td></tr>
     <tr><td>${T.pop_z}</td><td>${fmtNum(p.max_z, 1)}</td></tr><tr><td>${T.pop_within(meta.rule.radius_m)}</td><td>${seen}</td></tr></table>`
  ).addTo(map);
}

// ---- selection -------------------------------------------------------------------------------------------------
function select(i, { push = true } = {}) {
  if (i < 0 || i >= scenes.length) return;
  cur = i;
  const s = scenes[i], d = dt(s);
  $("date").textContent = fmtDate(d);
  // the date shown is the UTC date; a descending pass (about 23:03 UTC) is already the next day in WIB, so say which
  const wibDay = fmtDay(d, "Asia/Jakarta") !== fmtDay(d, "UTC") ? ` (${fmtDay(d, "Asia/Jakarta")})` : "";
  $("time").textContent = `${fmtTime(d, "UTC")} UTC, ${fmtTime(d, "Asia/Jakarta")} WIB${wibDay}`;
  $("facts").innerHTML = `
    <div><b>${s.points}</b><span>${T.f_points}</span></div>
    <div><b>${s.recurring}</b><span>${T.f_recurring}</span></div>
    <div><b><i class="sw ${s.orbit_state === "ascending" ? "asc" : "desc"}"></i> ${dir(s)}</b><span>${T.f_pass(s.relative_orbit)}</span></div>
    <div><b>${i + 1} / ${scenes.length}</b><span>${T.f_index}</span></div>`;
  const notes = [];
  if (s.status !== "processed") notes.push(T.not_processed(s.status));
  if (!s.image && s.status === "processed") notes.push(T.no_image);
  if (s.status === "processed" && s.window < (meta.rule.min_scenes - 1)) notes.push(T.few(s.window, dir(s)));
  $("note").hidden = !notes.length;
  $("note").textContent = notes.join(" ");
  $("prev").disabled = i === 0;
  $("next").disabled = i === scenes.length - 1;
  $("newest").hidden = i === scenes.length - 1;
  $("low-label").textContent = s.low_new === null || s.low_new === undefined ? T.low_layer_none : T.low_layer_n(s.low_new);
  if (map.getSource("pts")) { setImage(s); setPoints(s); }
  calMonth = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1));
  drawCalendar(); drawChart(); markTable();
  if (push) history.replaceState(null, "", "#" + key(s));
}

function fromHash() {
  const k = location.hash.slice(1);
  const i = scenes.findIndex((s) => key(s) === k || s.scene === k);
  return i >= 0 ? i : scenes.length - 1;
}

// ---- calendar --------------------------------------------------------------------------------------------------
function drawCalendar() {
  const y = calMonth.getUTCFullYear(), m = calMonth.getUTCMonth();
  $("cal-title").textContent = calMonth.toLocaleDateString(T.locale, { month: "long", year: "numeric", timeZone: "UTC" });
  const byDay = new Map();
  scenes.forEach((s, i) => { const k = key(s); byDay.set(k, [...(byDay.get(k) || []), i]); });
  const cells = T.dow.map((d) => `<div class="dow">${d}</div>`);
  const lead = (new Date(Date.UTC(y, m, 1)).getUTCDay() + 6) % 7;
  for (let k = 0; k < lead; k++) cells.push("<div></div>");
  const days = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  for (let d = 1; d <= days; d++) {
    const k = `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    const hits = byDay.get(k);
    if (!hits) { cells.push(`<div class="day">${d}</div>`); continue; }
    const sel = hits.includes(cur) ? " sel" : "";
    const label = hits.map((i) => T.cal_label(dir(scenes[i]), scenes[i].points)).join("; ");
    cells.push(`<button type="button" class="day${sel}" data-i="${hits[0]}" aria-label="${k}: ${label}" title="${label}">${d}
      <span class="marks">${hits.map((i) => `<i style="background:${COLOR[scenes[i].orbit_state]}"></i>`).join("")}</span></button>`);
  }
  $("cal").innerHTML = cells.join("");
  $("cal").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => select(+b.dataset.i)));
  const first = dt(scenes[0]), last = dt(scenes[scenes.length - 1]);
  $("cal-prev").disabled = y * 12 + m <= first.getUTCFullYear() * 12 + first.getUTCMonth();
  $("cal-next").disabled = y * 12 + m >= last.getUTCFullYear() * 12 + last.getUTCMonth();
}
function moveMonth(step) {
  calMonth = new Date(Date.UTC(calMonth.getUTCFullYear(), calMonth.getUTCMonth() + step, 1));
  drawCalendar();
}

// ---- chart: points per scene, one column per scene, colored by pass direction -----------------------------------
function niceMax(v) {
  const step = v <= 50 ? 10 : v <= 100 ? 25 : v <= 250 ? 50 : 100;
  return Math.max(step, Math.ceil(v / step) * step);
}
function drawChart() {
  const first = Math.max(0, scenes.length - CHART_MAX), shown = scenes.slice(first);
  const W = 300, H = 120, L = 28, B = 18, TOP = 6, plotW = W - L - 4, plotH = H - B - TOP;
  const max = niceMax(Math.max(...shown.map((s) => s.points), 1));
  const band = plotW / shown.length, bw = Math.min(24, Math.max(3, band - 2));
  const y = (v) => TOP + plotH - (v / max) * plotH;
  const ticks = [0, max / 2, max];
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${T.chart_label(shown.length)}">
    <g class="grid">${ticks.map((t) => `<line x1="${L}" x2="${W - 4}" y1="${y(t)}" y2="${y(t)}"/><text x="${L - 4}" y="${y(t) + 3}" text-anchor="end">${t}</text>`).join("")}</g>`;
  shown.forEach((s, j) => {
    const i = first + j, x = L + j * band + (band - bw) / 2, top = y(s.points), h = TOP + plotH - top;
    const r = Math.min(4, bw / 2, h);
    const path = h > 0
      ? `M${x},${TOP + plotH} V${top + r} Q${x},${top} ${x + r},${top} H${x + bw - r} Q${x + bw},${top} ${x + bw},${top + r} V${TOP + plotH} Z`
      : "";
    svg += `<g class="bar" tabindex="0" data-i="${i}" role="button" aria-label="${T.bar_label(fmtDate(dt(s)), dir(s), s.points, s.recurring)}">
      <rect class="hit" x="${L + j * band}" y="${TOP}" width="${band}" height="${plotH}" fill="transparent"/>
      <path d="${path}" fill="${COLOR[s.orbit_state]}" opacity="${i === cur ? 1 : 0.55}"/>
      ${i === cur ? `<path d="M${x + bw / 2 - 4},${H - 2} l4,-6 l4,6 Z" fill="#191919"/>` : ""}</g>`;
  });
  const d0 = dt(shown[0]), d1 = dt(shown[shown.length - 1]);
  svg += `<text x="${L}" y="${H - 9}">${fmtDate(d0)}</text><text x="${W - 4}" y="${H - 9}" text-anchor="end">${fmtDate(d1)}</text></svg>`;
  $("chart").innerHTML = svg;
  $("chart").querySelectorAll(".bar").forEach((g) => {
    const i = +g.dataset.i, s = scenes[i];
    g.addEventListener("click", () => select(i));
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(i); } });
    g.addEventListener("mousemove", (e) => tip(e.clientX, e.clientY, s));
    g.addEventListener("mouseleave", () => ($("tip").hidden = true));
  });
}
function tip(x, y, s) {
  const t = $("tip");
  t.innerHTML = `<b>${fmtDate(dt(s))}</b> ${dir(s)}<br>${T.tip(s.points, s.recurring)}`;
  t.hidden = false;
  t.style.left = `${x + 12}px`;
  t.style.top = `${y - 36}px`;
}

// ---- table view ------------------------------------------------------------------------------------------------
function drawTable() {
  $("table").tBodies[0].innerHTML = scenes.map((s, i) => `<tr data-i="${i}"><td>${key(s)}</td><td>${dir(s)}</td>
    <td>${s.points}</td><td>${s.recurring}</td><td>${s.image ? T.yes : T.no}</td></tr>`).reverse().join("");
  $("table").querySelectorAll("tbody tr").forEach((tr) => tr.addEventListener("click", () => select(+tr.dataset.i)));
}
function markTable() {
  $("table").querySelectorAll("tbody tr").forEach((tr) => tr.classList.toggle("sel", +tr.dataset.i === cur));
}

// ---- newer data ------------------------------------------------------------------------------------------------
async function checkForNew() {
  try {
    const m = await load();
    const newest = m.scenes[m.scenes.length - 1];
    if (newest.scene === scenes[scenes.length - 1].scene && m.scenes.length === scenes.length) return;
    const curScene = scenes[cur].scene;
    meta = m; scenes = m.scenes;
    cur = scenes.findIndex((s) => s.scene === curScene);
    describe(); drawTable(); select(cur, { push: false });
    $("update-text").textContent = T.new_scene(fmtDate(dt(newest)), newest.points);
    $("update").hidden = false;
  } catch (e) { /* offline or not yet published: try again later */ }
}

// ---- start -----------------------------------------------------------------------------------------------------
function describe() {
  const r = meta.rule;
  $("rule").textContent = T.rule(r);
  const g = new Date(meta.generated);
  $("built").textContent = T.built(fmtDate(g), fmtTime(g, "UTC"), fmtDate(dt(scenes[scenes.length - 1])));
  $("years").textContent = [...new Set(scenes.map((s) => dt(s).getUTCFullYear()))].join(", ");
}

async function start() {
  translatePage();
  meta = await load();
  scenes = meta.scenes;
  describe(); drawTable();
  select(fromHash(), { push: false });
  const ready = () => { addLayers(); setImage(scenes[cur]); setPoints(scenes[cur]); };
  map.loaded() ? ready() : map.once("load", ready);
  $("prev").onclick = () => select(cur - 1);
  $("next").onclick = () => select(cur + 1);
  $("newest").onclick = () => select(scenes.length - 1);
  $("cal-prev").onclick = () => moveMonth(-1);
  $("cal-next").onclick = () => moveMonth(1);
  $("update-go").onclick = () => { $("update").hidden = true; select(scenes.length - 1); };
  $("show-image").onchange = (e) => map.getLayer("img") && map.setLayoutProperty("img", "visibility", e.target.checked ? "visible" : "none");
  $("opacity").oninput = (e) => map.getLayer("img") && map.setPaintProperty("img", "raster-opacity", e.target.value / 100);
  $("show-low").onchange = (e) => map.getLayer("low") && map.setLayoutProperty("low", "visibility", e.target.checked ? "visible" : "none");
  $("show-points").onchange = (e) => ["pts", "rec"].forEach((id) => map.getLayer(id) && map.setLayoutProperty(id, "visibility", e.target.checked ? "visible" : "none"));
  addEventListener("hashchange", () => select(fromHash(), { push: false }));
  addEventListener("keydown", (e) => {
    if (e.target.closest("input, textarea, select")) return;
    if (e.key === "ArrowLeft") select(cur - 1);
    if (e.key === "ArrowRight") select(cur + 1);
  });
  setInterval(checkForNew, CHECK_EVERY_MS);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) checkForNew(); });
}

start().catch((e) => {
  $("date").textContent = T.no_data;
  $("time").textContent = String(e.message || e);
});
