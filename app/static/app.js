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
let manual = null;       // { view, until } nach Antippen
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
const STOPS = [[0, [76, 175, 80]], [3000, [192, 202, 51]], [6000, [255, 193, 7]], [9000, [255, 138, 30]], [12000, [236, 64, 122]]];
function altColor(m) {
  if (m == null) return '#9aa6b2';
  if (m <= 0) m = 0;
  for (let i = 1; i < STOPS.length; i++) {
    if (m <= STOPS[i][0] || i === STOPS.length - 1) {
      const [a0, c0] = STOPS[i - 1], [a1, c1] = STOPS[i];
      const t = Math.max(0, Math.min(1, (m - a0) / (a1 - a0)));
      return `rgb(${c0.map((v, k) => Math.round(v + (c1[k] - v) * t)).join(',')})`;
    }
  }
  return '#ec407a';
}

// ---------- Projektion ----------
function px(x, y) {
  const [cx, cy] = CFG.radar.center_px, k = CFG.radar.px_per_km;
  return [cx + x * k, cy - y * k];
}

// ---------- Karte (einmal zeichnen) ----------
function halo(ctx, text, x, y, color, font, align = 'left') {
  ctx.font = font; ctx.textAlign = align;
  ctx.lineWidth = 3.5; ctx.lineJoin = 'round'; ctx.strokeStyle = '#11171c';
  ctx.strokeText(text, x, y);
  ctx.fillStyle = color; ctx.fillText(text, x, y);
}
function poly(ctx, pts, close) {
  ctx.beginPath();
  pts.forEach(([x, y], i) => { const [a, b] = px(x, y); i ? ctx.lineTo(a, b) : ctx.moveTo(a, b); });
  if (close) ctx.closePath();
}
function drawMap() {
  const ctx = $('map').getContext('2d');
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = '#161c22'; ctx.fillRect(0, 0, W, H);
  if (!MAP) return;
  if (MAP.border) {
    poly(ctx, MAP.border, true);
    ctx.fillStyle = '#202931'; ctx.fill();
    ctx.setLineDash([7, 5]); ctx.strokeStyle = '#7f8e9c'; ctx.lineWidth = 1.6; ctx.stroke(); ctx.setLineDash([]);
  }
  ctx.letterSpacing = '3px';
  for (const r of MAP.regions) { const [a, b] = px(...r.xy); ctx.font = '600 11px Inter, sans-serif'; ctx.textAlign = 'center'; ctx.fillStyle = '#46525e'; ctx.fillText(r.name, a, b); }
  ctx.letterSpacing = '0px';
  for (const l of MAP.lakes) { poly(ctx, l, true); ctx.fillStyle = '#163a57'; ctx.fill(); ctx.strokeStyle = '#1f4d70'; ctx.lineWidth = 1; ctx.stroke(); }
  for (const r of MAP.rivers) { poly(ctx, r); ctx.strokeStyle = '#24587c'; ctx.lineWidth = 2.2; ctx.stroke(); }
  ctx.globalAlpha = 0.8; for (const r of MAP.roads) { poly(ctx, r); ctx.strokeStyle = '#7a6146'; ctx.lineWidth = 1.4; ctx.stroke(); }
  ctx.globalAlpha = 0.85; for (const r of MAP.highway) { poly(ctx, r); ctx.strokeStyle = '#b88552'; ctx.lineWidth = 2.4; ctx.stroke(); }
  ctx.globalAlpha = 1;
  const [cx, cy] = CFG.radar.center_px, k = CFG.radar.px_per_km;
  ctx.setLineDash([3, 5]);
  for (const r of CFG.radar.rings_km) {
    ctx.beginPath(); ctx.arc(cx, cy, r * k, 0, Math.PI * 2); ctx.strokeStyle = 'rgba(255,255,255,.16)'; ctx.lineWidth = 1; ctx.stroke();
  }
  ctx.setLineDash([]);
  for (const r of CFG.radar.rings_km) {
    ctx.font = '11px Inter, sans-serif'; ctx.textAlign = 'left'; ctx.fillStyle = '#7d8996';
    ctx.fillText(`${r} km`, cx + r * k * 0.7071 + 4, cy - r * k * 0.7071 - 4);
  }
  for (const p of MAP.peaks) {
    const [a, b] = px(...p.xy);
    ctx.beginPath(); ctx.moveTo(a, b - 6); ctx.lineTo(a + 5, b + 3); ctx.lineTo(a - 5, b + 3); ctx.closePath(); ctx.fillStyle = '#6b7783'; ctx.fill();
    halo(ctx, `${p.name} ${p.h}`, a + 8, b + 3, '#76828e', '10.5px Inter, sans-serif');
  }
  for (const p of MAP.passes) {
    const [a, b] = px(...p.xy);
    ctx.save(); ctx.translate(a, b); ctx.rotate(Math.PI / 4); ctx.fillStyle = '#a0805c'; ctx.fillRect(-3, -3, 6, 6); ctx.restore();
    const end = p.anchor === 'end';
    halo(ctx, p.name, end ? a - 8 : a + 11, b + 4, '#9c8468', '10.5px Inter, sans-serif', end ? 'right' : 'left');
  }
  for (const t of MAP.towns) {
    const [a, b] = px(...t.xy);
    ctx.beginPath(); ctx.arc(a, b, 3, 0, Math.PI * 2); ctx.fillStyle = '#d4dbe2'; ctx.fill();
    const end = t.anchor === 'end';
    halo(ctx, t.name, end ? a - 7 : a + 7, b + 4, '#c2cbd4', '12.5px Inter, sans-serif', end ? 'right' : 'left');
  }
  // Haus in Erstfeld
  ctx.beginPath(); ctx.arc(cx, cy, 12, 0, Math.PI * 2); ctx.fillStyle = 'rgba(255,255,255,.08)'; ctx.fill();
  ctx.strokeStyle = 'rgba(255,255,255,.5)'; ctx.lineWidth = 1; ctx.stroke();
  ctx.beginPath(); ctx.moveTo(cx - 7, cy + 6); ctx.lineTo(cx - 7, cy - 1); ctx.lineTo(cx, cy - 8); ctx.lineTo(cx + 7, cy - 1); ctx.lineTo(cx + 7, cy + 6); ctx.closePath();
  ctx.fillStyle = '#fff'; ctx.fill();
  halo(ctx, ST ? ST.site_name : 'Erstfeld', cx + 16, cy - 12, '#ffffff', '600 13px Inter, sans-serif');
}

// ---------- Flugzeuge (jedes Bild neu) ----------
const PLANE = new Path2D('M0 -13C1.6 -13 2.2 -11 2.2 -8L2.2 -3L13 3.4L13 5.8L2.2 2.6L2 8.6L5.6 11.2L5.6 13.2L0 11.8L-5.6 13.2L-5.6 11.2L-2 8.6L-2.2 2.6L-13 5.8L-13 3.4L-2.2 -3L-2.2 -8C-2.2 -11 -1.6 -13 0 -13Z');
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
  if (!ST || isOffline()) return;
  const t = Date.now() / 1000 + offset;
  const nearId = ST.nearest ? ST.nearest.id : null;
  const items = ST.contacts.map((c) => { const [x, y] = extrap(c, t); const [a, b] = px(x, y); return { c, x, y, a, b }; })
    .filter((i) => i.a > -40 && i.a < W + 40 && i.b > -40 && i.b < H + 40);
  // Flugspur und Kurslinie
  for (const i of items) {
    const col = altColor(i.c.alt_m);
    const pts = i.c.trail.map(([x, y]) => px(x, y)).concat([[i.a, i.b]]);
    ctx.lineWidth = 2.4; ctx.lineCap = 'round'; ctx.strokeStyle = col;
    for (let k = 1; k < pts.length; k++) {
      ctx.globalAlpha = 0.15 + 0.6 * (k / (pts.length - 1));
      ctx.beginPath(); ctx.moveTo(...pts[k - 1]); ctx.lineTo(...pts[k]); ctx.stroke();
    }
    if (i.c.gs_kmh && i.c.trk != null && !i.c.ground) {
      const d = i.c.gs_kmh / 60 * CFG.radar.px_per_km, r = i.c.trk * Math.PI / 180;  // 1 Minute voraus
      ctx.globalAlpha = 0.35; ctx.lineWidth = 1.2; ctx.setLineDash([4, 4]);
      ctx.beginPath(); ctx.moveTo(i.a, i.b); ctx.lineTo(i.a + d * Math.sin(r), i.b - d * Math.cos(r)); ctx.stroke(); ctx.setLineDash([]);
    }
  }
  ctx.globalAlpha = 1;
  // Symbole
  const order = items.slice().sort((p, q) => (p.c.id === nearId) - (q.c.id === nearId) || q.c.dist_km - p.c.dist_km);
  for (const i of order) {
    const near = i.c.id === nearId, col = altColor(i.c.alt_m);
    ctx.save(); ctx.translate(i.a, i.b);
    if (near) { ctx.beginPath(); ctx.arc(0, 0, 18, 0, Math.PI * 2); ctx.fillStyle = 'rgba(255,255,255,.12)'; ctx.fill(); ctx.strokeStyle = '#fff'; ctx.lineWidth = 2; ctx.stroke(); }
    ctx.rotate((i.c.trk || 0) * Math.PI / 180);
    if (i.c.heli) {
      ctx.beginPath(); ctx.arc(0, 0, 12, 0, Math.PI * 2); ctx.setLineDash([4, 3]); ctx.strokeStyle = col; ctx.lineWidth = 1.5; ctx.stroke(); ctx.setLineDash([]);
      ctx.beginPath(); ctx.ellipse(0, 0, 4.6, 6.6, 0, 0, Math.PI * 2); ctx.fillStyle = col; ctx.fill(); ctx.strokeStyle = '#0b0f13'; ctx.lineWidth = 1; ctx.stroke();
      ctx.fillRect(-1.1, 5, 2.2, 10); ctx.fillRect(-4, 13, 8, 2.2);
    } else {
      const s = near ? 1.35 : (i.c.ground ? 0.75 : 1.05);
      ctx.scale(s, s);
      ctx.fillStyle = i.c.ground ? '#6b7783' : col; ctx.fill(PLANE);
      ctx.strokeStyle = near ? '#fff' : '#0b0f13'; ctx.lineWidth = 1.2 / s; ctx.stroke(PLANE);
    }
    ctx.restore();
  }
  // Beschriftung: nächstes zuerst, dann die 5 nächsten, dann der Rest wenn Platz
  const boxes = [[W / 2 - 520, 0, W / 2 + 520, 56], [0, H - 70, W, H]];  // Kopf- und Fusszeile frei halten
  const lab = items.filter((i) => !i.c.ground).sort((p, q) => (q.c.id === nearId) - (p.c.id === nearId) || q.c.label - p.c.label || p.c.dist_km - q.c.dist_km);
  for (const i of lab) {
    const big = i.c.label, near = i.c.id === nearId;
    const off = near ? 24 : 17;
    ctx.font = `600 ${big ? 15 : 12.5}px "IBM Plex Mono", monospace`;
    const w = Math.max(ctx.measureText(i.c.cs).width, big && i.c.alt_m != null ? ctx.measureText(`${fmtInt(i.c.alt_m)} m`).width : 0);
    const h = big ? 30 : 14;
    const cand = [[i.a + off, i.b - (big ? 12 : 10), 'left'], [i.a - off, i.b - (big ? 12 : 10), 'right'], [i.a + off, i.b + 6, 'left'], [i.a - off, i.b + 6, 'right']];
    let chosen = null;
    for (const [x, y, al] of cand) {
      const box = al === 'left' ? [x, y, x + w, y + h] : [x - w, y, x, y + h];
      if (box[0] < 4 || box[2] > W - 4 || box[1] < 4 || box[3] > H - 4) continue;
      if (!overlaps(box, boxes)) { chosen = [x, y, al, box]; break; }
    }
    if (!chosen) {
      if (!big) continue;
      const left = i.a + off + w > W - 4, x = left ? i.a - off : i.a + off;
      const y = Math.max(60, Math.min(H - 76 - h, i.b - 12));
      chosen = [x, y, left ? 'right' : 'left', left ? [x - w, y, x, y + h] : [x, y, x + w, y + h]];
    }
    const [x, y, al, box] = chosen; boxes.push(box);
    halo(ctx, i.c.cs, x, y + (big ? 12 : 10), '#ffffff', `600 ${big ? 15 : 12.5}px "IBM Plex Mono", monospace`, al);
    if (big && i.c.alt_m != null) halo(ctx, `${fmtInt(i.c.alt_m)} m`, x, y + 27, altColor(i.c.alt_m), '12.5px "IBM Plex Mono", monospace', al);
  }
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
  const n = ST && ST.nearest;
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
  $('d-note').textContent = n.img ? n.img.note : '';
  $('v-alt').textContent = n.alt_m != null ? fmtInt(n.alt_m) : '–';
  $('d-trend').textContent = n.trend === 'steigt' ? 'Höhe · im Steigflug' : n.trend === 'sinkt' ? 'Höhe · im Sinkflug' : 'Höhe';
  $('v-spd').textContent = n.gs_kmh != null ? n.gs_kmh : '–';
  $('v-dist').textContent = fmtKm(n.dist_km);
  $('d-dirt').textContent = n.dir;
  $('d-needle').style.transform = `rotate(${n.bearing}deg)`;
}

// ---------- Kopf- und Fusszeilen, Zustände ----------
function ageS() {
  if (!lastOk) return (Date.now() - started) / 1000;
  return (Date.now() - lastOk) / 1000 + ((ST && ST.data_age_s) || 0);
}
const isOffline = () => ageS() > CFG.offline_s;
const isStale = () => ageS() > CFG.stale_s;

function currentView() {
  if (!ST || isOffline()) return 'radar';
  const has = !!ST.nearest;
  let v = ST.view;
  if (viewSel !== 'auto') v = viewSel;
  else if (manual && Date.now() < manual.until) v = manual.view;
  return v === 'nearest' && has ? 'nearest' : 'radar';
}

function renderChrome() {
  const clock = CLOCK.format(new Date());
  const stale = isStale(), off = isOffline();
  const demo = ST && ST.source === 'demo';
  $('r-dot').className = 'dot' + (stale ? ' stale' : demo ? ' demo' : '');
  $('r-live').textContent = stale && ST && ST.data_clock ? `DATEN VON ${ST.data_clock}` : `${demo ? 'DEMO' : 'LIVE'} · ${clock}`;
  $('d-live').textContent = stale && ST && ST.data_clock ? `Daten von ${ST.data_clock}` : `${demo ? 'Demo' : 'Live'} ${clock}`;
  $('offline').hidden = !off;
  $('off-clock').textContent = clock;
  $('off-s').textContent = ST && ST.data_clock ? `Letzte Daten von ${ST.data_clock}` : '';
  if (ST && ST.site_name) { $('r-site').textContent = ST.site_name.toUpperCase(); $('d-site').textContent = ST.site_name; }
  const info = $('r-info');
  if (!ST) { info.textContent = lastErr || 'Warte auf Daten …'; }
  else {
    const n = ST.nearest;
    let html = `<span class="m">${ST.count} Kontakte</span>`;
    if (n) {
      const rt = n.kind === 'route' ? `${n.from.city} → ${n.to.city} · ` : '';
      const alt = n.alt_m != null ? `${fmtInt(n.alt_m)} m · ` : '';
      html += `<span class="g">·</span><span>nächster:</span><span class="b">${esc(n.flight || n.cs)}</span><span class="s">${esc(rt + alt + fmtKm(n.dist_km) + ' km')}</span>`;
    }
    info.innerHTML = html;
  }
  const night = nightSel === 'auto' ? !!(ST && ST.night) : nightSel === 'on';
  $('dim').style.opacity = night ? 0.72 : 0;
  const v = currentView();
  $('radar').hidden = v !== 'radar'; $('detail').hidden = v !== 'nearest';
  $('status').textContent = ST
    ? `Quelle ${ST.source} · ${ST.count} Kontakte · Daten ${Math.round(ageS())} s alt` + (ST.qnh ? ` · QNH ${ST.qnh}` : '') + (ST.error ? ` · Fehler: ${ST.error}` : '')
    : (lastErr || 'Warte auf Daten …');
}
function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

// ---------- Daten holen ----------
async function poll() {
  try {
    const r = await fetch(`/api/v1/state${srcSel ? `?source=${srcSel}` : ''}`, { cache: 'no-store' });
    if (r.status === 401) { lastErr = 'Zugang nur mit Schlüssel (Link mit ?key=… öffnen)'; }
    else if (!r.ok) { lastErr = `Server antwortet mit ${r.status}`; }
    else {
      const s = await r.json();
      offset = s.now - Date.now() / 1000;
      const siteChanged = !ST || ST.site_name !== s.site_name;
      ST = s; lastOk = Date.now(); lastErr = '';
      if (siteChanged) drawMap();
      if (currentView() === 'nearest') renderDetail();
    }
  } catch (e) { lastErr = 'Keine Verbindung zum Server'; }
  renderChrome();
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, CFG.poll_s * 1000);
}

function frame() {
  if (!$('radar').hidden) drawAir();
  requestAnimationFrame(frame);
}

// ---------- Bedienung ----------
$('screen').addEventListener('click', () => {
  if (viewSel !== 'auto') return;
  const v = currentView() === 'radar' ? 'nearest' : 'radar';
  manual = { view: v, until: Date.now() + CFG.manual_view_s * 1000 };
  if (v === 'nearest') renderDetail();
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
  try { const r = await fetch('/static/map_uri.json'); if (r.ok) MAP = await r.json(); } catch (e) { /* ohne Karte */ }
  if (document.fonts) await document.fonts.ready;
  drawMap();
  poll();
  setInterval(renderChrome, 1000);
  requestAnimationFrame(frame);
})();
