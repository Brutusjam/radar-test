'use strict';
// Flugradar Erstfeld – Browser-Vorschau des 7-Zoll-Displays (1024×600).
// Zeichnet genau das, was später das ESP32 aus /api/v1/state zeichnen soll.

const $ = (id) => document.getElementById(id);
const W = 1024, H = 600;
const REDUCED = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const CLOCK = new Intl.DateTimeFormat('de-CH', { timeZone: 'Europe/Zurich', hour: '2-digit', minute: '2-digit' });

let CFG = { radar: { center_px: [522, 230], px_per_km: 10, rings_km: [10, 20, 30] }, poll_s: 3, manual_view_s: 120, stale_s: 60, offline_s: 600 };
let MAP = null;
let ST = null;           // letzte Antwort von /state
let offset = 0;          // Serverzeit minus Browserzeit (s)
let lastOk = 0;          // Browserzeit der letzten erfolgreichen Antwort (ms)
let started = Date.now();
let srcSel = '', viewSel = 'auto', nightSel = 'auto';
let manual = null;       // { view, until, id } nach Antippen; view 'selected': Flugzeug id
let hits = [];           // gezeichnete Flugzeuge mit Schild, zum Antippen
let pollNo = 0;
let lastErr = '';
let pollTimer = null;

// ---------- Format ----------
const fmtInt = (n) => Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, "'");
const fmtKm = (n) => (n < 10 ? n.toFixed(1) : Math.round(n).toString()).replace('.', ',');
function fmtDur(min) {
  if (min == null) return '–';
  min = Math.max(0, Math.round(min));
  const h = Math.floor(min / 60), m = min % 60;
  return h ? `ca. ${h} h ${String(m).padStart(2, '0')} min` : `ca. ${m} min`;
}
const TREND = { steigt: 'im Steigflug', sinkt: 'im Sinkflug', reiseflug: 'im Reiseflug' };

// ---------- Farben nach Höhe ----------
const STOPS = [[0, [94, 226, 120]], [3000, [212, 232, 60]], [6000, [255, 208, 40]], [9000, [255, 152, 60]], [12000, [255, 104, 160]]];
function altColor(m) {
  if (m == null) return '#dfe7ed';
  if (m <= 0) m = 0;
  for (let i = 1; i < STOPS.length; i++) {
    if (m <= STOPS[i][0] || i === STOPS.length - 1) {
      const [a0, c0] = STOPS[i - 1], [a1, c1] = STOPS[i];
      const t = Math.max(0, Math.min(1, (m - a0) / (a1 - a0)));
      return `rgb(${c0.map((v, k) => Math.round(v + (c1[k] - v) * t)).join(',')})`;
    }
  }
  return '#ff68a0';
}

// ---------- Projektion ----------
function px(x, y) {
  const [cx, cy] = CFG.radar.center_px, k = CFG.radar.px_per_km;
  return [cx + x * k, cy - y * k];
}

// ---------- Karte: dasselbe fertige Bild, das auch das Display bekommt ----------
function drawMap() {
  const ctx = $('map').getContext('2d');
  ctx.fillStyle = '#344553'; ctx.fillRect(0, 0, W, H);
  if (MAP) ctx.drawImage(MAP, 0, 0, W, H);
}

// ---------- Flugzeuge (jedes Bild neu) ----------
const PLANE = new Path2D('M0 -13C1.6 -13 2.2 -11 2.2 -8L2.2 -3L13 3.4L13 5.8L2.2 2.6L2 8.6L5.6 11.2L5.6 13.2L0 11.8L-5.6 13.2L-5.6 11.2L-2 8.6L-2.2 2.6L-13 5.8L-13 3.4L-2.2 -3L-2.2 -8C-2.2 -11 -1.6 -13 0 -13Z');
const HELI = new Path2D('M-4.6 0A4.6 6.6 0 1 1 4.6 0A4.6 6.6 0 1 1 -4.6 0ZM-1.1 5H1.1V15H-1.1ZM-4 13H4V15.2H-4Z');
const RIM = '#0a141c';     // dunkler Rand um Flugzeuge und Spuren, trennt sie vom Relief
function extrap(c, t) {
  let x = c.x_km, y = c.y_km;
  if (c.gs_kmh && c.trk != null && !c.ground) {
    const dt = Math.max(0, Math.min(25, t - c.t));
    const d = c.gs_kmh / 3600 * dt, a = c.trk * Math.PI / 180;
    x += d * Math.sin(a); y += d * Math.cos(a);
  }
  return [x, y];
}
function overlaps(b, boxes) { return boxes.some((o) => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]); }

function drawAir() {
  const ctx = $('air').getContext('2d');
  ctx.clearRect(0, 0, W, H);
  hits = [];
  if (!ST || isOffline()) return;
  const t = Date.now() / 1000 + offset;
  const nearId = ST.nearest ? ST.nearest.id : null, selId = selected();
  const items = ST.contacts.map((c) => { const [x, y] = extrap(c, t); const [a, b] = px(x, y); return { c, x, y, a, b }; })
    .filter((i) => i.a > -40 && i.a < W + 40 && i.b > -40 && i.b < H + 40);
  hits = items.map((i) => ({ id: i.c.id, a: i.a, b: i.b, box: null }));
  // Flugspur und Kurslinie
  for (const i of items) {
    const col = altColor(i.c.alt_m);
    const pts = i.c.trail.map(([x, y]) => px(x, y)).concat([[i.a, i.b]]);
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    ctx.globalAlpha = 0.45; ctx.lineWidth = 6; ctx.strokeStyle = RIM;
    ctx.beginPath(); pts.forEach((p) => ctx.lineTo(...p)); ctx.stroke();
    ctx.lineWidth = 3; ctx.strokeStyle = col;
    for (let k = 1; k < pts.length; k++) {
      ctx.globalAlpha = 0.25 + 0.7 * (k / (pts.length - 1));
      ctx.beginPath(); ctx.moveTo(...pts[k - 1]); ctx.lineTo(...pts[k]); ctx.stroke();
    }
    if (i.c.gs_kmh && i.c.trk != null && !i.c.ground) {
      const d = i.c.gs_kmh / 60 * CFG.radar.px_per_km, r = i.c.trk * Math.PI / 180;  // 1 Minute voraus
      ctx.globalAlpha = 0.7; ctx.lineWidth = 2; ctx.setLineDash([4, 4]);
      ctx.beginPath(); ctx.moveTo(i.a, i.b); ctx.lineTo(i.a + d * Math.sin(r), i.b - d * Math.cos(r)); ctx.stroke(); ctx.setLineDash([]);
    }
  }
  ctx.globalAlpha = 1;
  // Symbole
  const order = items.slice().sort((p, q) => (p.c.id === nearId) - (q.c.id === nearId) || q.c.dist_km - p.c.dist_km);
  for (const i of order) {
    const near = i.c.id === nearId, col = altColor(i.c.alt_m);
    ctx.save(); ctx.translate(i.a, i.b);
    if (near || i.c.id === selId) { ctx.beginPath(); ctx.arc(0, 0, 28, 0, Math.PI * 2); ctx.fillStyle = 'rgba(255,255,255,.16)'; ctx.fill(); ctx.strokeStyle = '#fff'; ctx.lineWidth = 2; ctx.stroke(); }
    ctx.rotate((i.c.trk || 0) * Math.PI / 180);
    ctx.lineJoin = 'round'; ctx.strokeStyle = RIM; ctx.fillStyle = i.c.ground && !i.c.heli ? '#c4d0d9' : col;
    if (i.c.heli) {
      ctx.scale(1.35, 1.35);
      ctx.beginPath(); ctx.arc(0, 0, 12, 0, Math.PI * 2); ctx.lineWidth = 4; ctx.stroke();
      ctx.setLineDash([4, 3]); ctx.strokeStyle = col; ctx.lineWidth = 1.6; ctx.stroke(); ctx.setLineDash([]);
      ctx.strokeStyle = RIM; ctx.lineWidth = 2; ctx.stroke(HELI); ctx.fill(HELI);
    } else {
      const s = near ? 1.75 : (i.c.ground ? 0.9 : 1.45);
      ctx.scale(s, s);
      ctx.lineWidth = 4; ctx.stroke(PLANE); ctx.fill(PLANE);
    }
    ctx.restore();
  }
  // Beschriftung: nur die nächsten (label vom Server), dafür gross; die übrigen lassen sich antippen
  const boxes = [[0, 0, W, 56], [0, H - 50, W, H], ...items.map((i) => [i.a - 14, i.b - 14, i.a + 14, i.b + 14])];  // Kopf- und Fusszeile und Flugzeuge frei halten
  const lab = items.filter((i) => !i.c.ground && (i.c.label || i.c.id === nearId)).sort((p, q) => (q.c.id === nearId) - (p.c.id === nearId) || p.c.dist_km - q.c.dist_km);
  for (const i of lab) {
    const off = i.c.id === nearId ? 32 : 22;
    const font = '600 20px "IBM Plex Mono", monospace';
    const alt = i.c.alt_m != null ? `${fmtInt(i.c.alt_m)} m` : '';
    ctx.font = font;
    const w = Math.ceil(Math.max(ctx.measureText(i.c.cs).width, ctx.measureText(alt).width)) + 15;   // Streifen links oder rechts, dazu Rand
    const h = alt ? 50 : 28;
    const cand = [[i.a + off, i.b - h / 2, 'left'], [i.a - off, i.b - h / 2, 'right'], [i.a + off, i.b + 8, 'left'], [i.a - off, i.b + 8, 'right'],
      [i.a + off, i.b - 8 - h, 'left'], [i.a - off, i.b - 8 - h, 'right']];
    let chosen = null;
    for (const [x, y, al] of cand) {
      const box = al === 'left' ? [x, y, x + w, y + h] : [x - w, y, x, y + h];
      if (box[0] < 4 || box[2] > W - 4 || box[1] < 4 || box[3] > H - 4) continue;
      if (!overlaps(box, boxes)) { chosen = [x, y, al, box]; break; }
    }
    if (!chosen) {
      const left = i.a + off + w > W - 4, x = left ? i.a - off : i.a + off;
      const y = Math.max(60, Math.min(H - 54 - h, i.b - h / 2));
      chosen = [x, y, left ? 'right' : 'left', left ? [x - w, y, x, y + h] : [x, y, x + w, y + h]];
    }
    const [x, y, al, box] = chosen, left = al === 'left', col = altColor(i.c.alt_m); boxes.push(box);
    hits.find((o) => o.id === i.c.id).box = box;
    ctx.fillStyle = 'rgba(12,26,36,.86)'; ctx.beginPath(); ctx.roundRect(box[0], y, w, h, 5); ctx.fill();
    ctx.fillStyle = col; ctx.fillRect(left ? x : x - 3, y, 3, h);
    const tx = left ? x + 8 : x - 8;
    ctx.textAlign = al; ctx.fillStyle = '#fff'; ctx.fillText(i.c.cs, tx, y + 20.5);
    if (alt) { ctx.fillStyle = col; ctx.fillText(alt, tx, y + 43); }
  }
}

// Angetipptes Flugzeug: Symbol oder Schild, mit Spielraum für den Finger. Die Fusszeile gehört dem nächsten.
const TAP_PX = 30;
function hitAt(x, y) {
  if (y > H - 50) return null;
  let best = null, min = TAP_PX;
  for (const h of hits) {
    let d = Math.max(0, Math.hypot(x - h.a, y - h.b) - 14);
    if (h.box) d = Math.min(d, Math.hypot(Math.max(h.box[0] - x, 0, x - h.box[2]), Math.max(h.box[1] - y, 0, y - h.box[3])));
    if (d < min) { min = d; best = h.id; }
  }
  return best;
}

// ---------- Fallblatt ----------
const RAND = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';
function flipTo(s, target) {
  clearTimeout(s._t);
  let n = REDUCED ? 0 : 3;
  const step = () => {
    s.classList.remove('flip'); void s.offsetWidth; if (!REDUCED) s.classList.add('flip');
    s.textContent = n > 0 ? RAND[Math.floor(Math.random() * RAND.length)] : target;
    if (n-- > 0) s._t = setTimeout(step, 70);
  };
  step();
}
function setFlaps(el, text) {
  const chars = [...(text || '')];
  while (el.children.length > chars.length) el.lastChild.remove();
  while (el.children.length < chars.length) { const s = document.createElement('span'); s.className = 'flap'; s.dataset.c = ''; el.appendChild(s); }
  chars.forEach((ch, i) => {
    const s = el.children[i], gap = ch === ' ';
    s.classList.toggle('gap', gap);
    const target = gap ? '' : ch.toUpperCase();
    if (s.dataset.c !== target) { s.dataset.c = target; if (gap) s.textContent = ''; else flipTo(s, target); }
  });
  el.setAttribute('aria-label', text || '');
}

// ---------- Detailansicht ----------
let lastImg;  // undefined, damit der erste Aufruf das Bild immer setzt
function renderDetail() {
  const n = shown();
  if (!n) return;
  const route = n.kind === 'route';
  $('d-route').hidden = !route; $('d-noroute').hidden = route;
  if (route) {
    setFlaps($('f-from'), (n.from.iata || '???').slice(0, 3)); $('c-from').textContent = n.from.city;
    setFlaps($('f-to'), (n.to.iata || '???').slice(0, 3)); $('c-to').textContent = n.to.city;
    $('p-el').textContent = fmtDur(n.elapsed_min); $('p-rem').textContent = fmtDur(n.remaining_min);
    const p = Math.round((n.progress || 0) * 1000) / 10;
    $('p-done').style.width = `${p}%`; $('p-plane').style.left = `calc(${p}% - 11px)`;
    $('p-dep').textContent = `${n.from.iata} ${n.dep_clock}`; $('p-arr').textContent = `${n.to.iata} ca. ${n.arr_clock}`;
  } else {
    $('nr-kind').textContent = n.heli ? 'Helikopter · ohne Route' : (n.route_note || 'Ohne Route');
    $('nr-type').textContent = n.type;
    $('nr-sub').textContent = '';
  }
  const esc2 = (t) => esc(t || '');
  const parts = [];
  if (route && n.flight && n.flight !== n.cs) parts.push(`Flug ${n.flight.replace(/^([A-Z0-9]{2})(\d)/, '$1 $2')}`);
  parts.push(`Rufzeichen ${n.cs}`);
  if (n.reg) parts.push(n.reg);
  if (route) {
    const air = n.airline_short || n.airline;
    $('d-title').innerHTML = air ? `${esc2(air)} · <span class="t">${esc2(n.type)}</span>` : `<span class="t">${esc2(n.type)}</span>`;
  } else {
    $('d-title').innerHTML = n.operator ? `<span class="t">${esc2(n.operator)}</span>` : '';
  }
  $('d-sub').textContent = parts.join(' · ');
  if ($('d-logo').dataset.src !== (n.logo || '')) { $('d-logo').dataset.src = n.logo || ''; if (n.logo) $('d-logo').src = n.logo; }
  $('d-logo').hidden = !n.logo;
  const url = n.img ? n.img.url : null;
  if (url !== lastImg) {
    lastImg = url;
    if (url) { $('d-img').src = url; $('d-img').alt = `Seitenprofil ${n.type}`; }
    $('d-img').hidden = !url; $('d-noimg').hidden = !!url;
    $('d-noimg').textContent = url ? '' : (n.type_icao ? `Für ${n.type} gibt es noch kein Profil.` : 'Typ unbekannt, kein Profil vorhanden.');
  }
  $('v-alt').textContent = n.alt_m != null ? fmtInt(n.alt_m) : '–';
  $('d-trend').textContent = n.trend === 'steigt' ? 'Höhe · im Steigflug' : n.trend === 'sinkt' ? 'Höhe · im Sinkflug' : 'Höhe';
  $('v-spd').textContent = n.gs_kmh != null ? n.gs_kmh : '–';
  $('v-dist').textContent = fmtKm(n.dist_km);
  $('d-dirt').textContent = n.look_dir || n.dir; $('d-up').textContent = n.look_up || '';
  $('d-needle').style.transform = `rotate(${n.bearing}deg)`;
  $('d-first').hidden = !n.first; $('d-first').textContent = n.first || '';
}

// ---------- Tagesseite ----------
let lastList;
function renderToday() {
  const t = ST.today;
  $('t-count').textContent = t.count; $('t-countl').textContent = t.count === 1 ? 'Überflug' : 'Überflüge';
  for (const [id, f] of [['t-far', t.farthest], ['t-max', t.biggest]]) { $(id).textContent = f ? f.title : '–'; $(`${id}s`).textContent = f ? f.sub : ''; }
  const html = t.last.map((p) => `<div class="t-row"><div class="t-time">${esc(p.clock)}</div>`
    + `<div class="t-pic">${p.pic_bin ? `<img src="${esc(p.pic_bin.replace('row.bin', 'row.png'))}" width="280" height="56" alt="">` : ''}</div><div class="t-who"><div class="t-title">${esc(p.title)}</div>`
    + `<div class="t-type${p.first ? ' t-new' : ''}">${esc(p.type)}${p.first ? ' · zum ersten Mal' : ''}</div></div><div class="t-route">${esc(p.route)}</div></div>`).join('')
    || '<div class="t-row t-type">Heute ist noch kein Flugzeug vorbeigekommen.</div>';
  if (html !== lastList) { lastList = html; $('t-list').innerHTML = html; }   // sonst flackern die Bilder
}

// ---------- Kopf- und Fusszeilen, Zustände ----------
function ageS() {
  if (!lastOk) return (Date.now() - started) / 1000;
  return (Date.now() - lastOk) / 1000 + ((ST && ST.data_age_s) || 0);
}
const isOffline = () => ageS() > CFG.offline_s;
const isStale = () => ageS() > CFG.stale_s;

// Kennung des angetippten Flugzeugs, solange die Auswahl gilt
function selected() {
  if (manual && Date.now() >= manual.until) manual = null;
  return manual && manual.view === 'selected' ? manual.id : null;
}

// Flugzeug der Detailansicht, null: Radar
function shown() {
  if (!ST || isOffline()) return null;
  const id = selected();
  if (id) return ST.selected && ST.selected.id === id ? ST.selected : null;   // bis zur Antwort bleibt das Radar
  const v = viewSel !== 'auto' ? viewSel : manual ? manual.view : ST.view;
  return v === 'nearest' ? ST.nearest : null;
}
function currentView() {
  if (shown()) return 'nearest';
  const v = viewSel !== 'auto' ? viewSel : manual ? manual.view : ST && ST.view;
  return v === 'today' && ST && ST.today && !isOffline() ? 'today' : 'radar';
}

function renderChrome() {
  const clock = CLOCK.format(new Date());
  const stale = isStale(), off = isOffline();
  const demo = ST && ST.source === 'demo';
  $('r-dot').className = 'dot' + (stale ? ' stale' : demo ? ' demo' : '');
  $('r-live').textContent = stale && ST && ST.data_clock ? `DATEN VON ${ST.data_clock}` : `${demo ? 'DEMO' : 'LIVE'} · ${clock}`;
  $('d-live').textContent = stale && ST && ST.data_clock ? `Daten von ${ST.data_clock}` : `${demo ? 'Demo' : 'Live'} ${clock}`;
  $('t-live').textContent = $('d-live').textContent;
  $('offline').hidden = !off;
  $('off-clock').textContent = clock;
  $('off-s').textContent = ST && ST.data_clock ? `Letzte Daten von ${ST.data_clock}` : '';
  if (ST && ST.site_name) { $('r-site').textContent = ST.site_name.toUpperCase(); $('d-site').textContent = $('t-site').textContent = ST.site_name; }
  const info = $('r-info');
  if (!ST) { info.textContent = lastErr || 'Warte auf Daten …'; }
  else {
    const n = ST.nearest;
    let html = `<span class="m">${ST.count} Kontakte</span>`;
    if (n) {
      const rt = n.kind === 'route' ? `${n.from.city} → ${n.to.city} · ` : '';
      const alt = n.alt_m != null ? `${fmtInt(n.alt_m)} m · ` : '';
      html += `<span class="g">·</span><span>am nächsten:</span><span class="b">${esc(n.flight || n.cs)}</span><span class="s">${esc(rt + alt + fmtKm(n.dist_km) + ' km')}</span>`;
    }
    info.innerHTML = html;
  }
  const night = nightSel === 'auto' ? !!(ST && ST.night) : nightSel === 'on';
  $('dim').style.opacity = night ? 0.72 : 0;
  const v = currentView();
  $('radar').hidden = v !== 'radar'; $('detail').hidden = v !== 'nearest'; $('today').hidden = v !== 'today';
  if (v === 'today') renderToday();
  $('status').textContent = ST
    ? `Quelle ${ST.source} · ${ST.count} Kontakte · Daten ${Math.round(ageS())} s alt` + (ST.qnh ? ` · QNH ${ST.qnh}` : '') + (ST.error ? ` · Fehler: ${ST.error}` : '')
      + (shown() && shown().img ? ` · Bild: ${shown().img.note}` : '')
    : (lastErr || 'Warte auf Daten …');
}
function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

// ---------- Daten holen ----------
async function poll() {
  const no = ++pollNo, id = selected(), q = new URLSearchParams();
  if (srcSel) q.set('source', srcSel);
  if (id) q.set('sel', id);
  try {
    const r = await fetch(`/api/v1/state?${q}`, { cache: 'no-store' });
    if (r.status === 401) { lastErr = 'Zugang nur mit Schlüssel (Link mit ?key=… öffnen)'; }
    else if (!r.ok) { lastErr = `Server antwortet mit ${r.status}`; }
    else {
      const s = await r.json();
      if (no !== pollNo) return;               // inzwischen läuft eine neuere Abfrage
      offset = s.now - Date.now() / 1000;
      ST = s; lastOk = Date.now(); lastErr = '';
      if (id && id === selected() && !s.selected) manual = null;   // Flugzeug ist weg: zurück zur Automatik
      if (currentView() === 'nearest') renderDetail();
    }
  } catch (e) { lastErr = 'Keine Verbindung zum Server'; }
  if (no !== pollNo) return;
  renderChrome();
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, CFG.poll_s * 1000);
}

function frame() {
  if (!$('radar').hidden) drawAir();
  requestAnimationFrame(frame);
}

// ---------- Bedienung ----------
$('screen').addEventListener('click', (e) => {
  const r = $('screen').getBoundingClientRect(), radar = currentView() === 'radar';
  const x = (e.clientX - r.left) / r.width * W, y = (e.clientY - r.top) / r.height * H;
  const title = radar && x < 260 && y < 60 && ST && ST.today;      // Schild «RADAR» öffnet die Tagesseite
  const id = radar && !title ? hitAt(x, y) : null;
  if (viewSel !== 'auto') document.querySelector('[data-view="auto"]').click();     // Antippen geht vor
  manual = { view: title ? 'today' : id ? 'selected' : radar ? 'nearest' : 'radar', id, until: Date.now() + CFG.manual_view_s * 1000 };
  if (id) poll();
  renderDetail();
  renderChrome();
});
function group(attr, set) {
  document.querySelectorAll(`[data-${attr}]`).forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll(`[data-${attr}]`).forEach((o) => o.classList.toggle('on', o === b));
    set(b.dataset[attr]);
    if (currentView() === 'nearest') renderDetail();
    renderChrome();
  }));
}
group('view', (v) => { viewSel = v; manual = null; });
group('night', (v) => { nightSel = v; });
group('src', (v) => { srcSel = v; ST = null; lastOk = 0; started = Date.now(); lastImg = undefined; $('json').href = `/api/v1/state${v ? `?source=${v}` : ''}`; clearTimeout(pollTimer); poll(); });

function fit() {
  const s = Math.min(1, (window.innerWidth - 24) / (W + 22));
  $('screen').style.transform = `scale(${s})`;
  $('stage').style.height = `${600 * s + 40}px`;
}
window.addEventListener('resize', fit);

(async function init() {
  fit();
  try { const r = await fetch('/api/v1/config'); if (r.ok) CFG = { ...CFG, ...(await r.json()) }; } catch (e) { /* Standardwerte */ }
  const img = new Image();
  img.onload = () => { MAP = img; drawMap(); };   // ohne Karte bleibt der Hintergrund dunkel
  img.src = '/api/v1/bitmap/map.png';
  if (document.fonts) await document.fonts.ready;
  drawMap();
  poll();
  setInterval(renderChrome, 1000);
  requestAnimationFrame(frame);
})();
