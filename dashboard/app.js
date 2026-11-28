'use strict';
/* ALLURE — application du dashboard. Vanilla JS, aucune dépendance obligatoire (Leaflet est optionnel). */

// ============================================================================ helpers
const $ = id => document.getElementById(id);
const el = (tag, attrs = {}, children = []) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v; else if (k === 'html') e.innerHTML = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v);
  }
  for (const c of [].concat(children)) if (c != null) e.append(c);
  return e;
};
const NS = 'http://www.w3.org/2000/svg';
const svg = (tag, attrs = {}) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) if (v != null) e.setAttribute(k, v); return e; };
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const num = x => (x == null || x === '' || !Number.isFinite(Number(x))) ? null : Number(x);
const sum = xs => xs.reduce((a, b) => a + (b || 0), 0);
const mean = xs => { const a = xs.filter(x => Number.isFinite(x)); return a.length ? sum(a) / a.length : null; };
const median = xs => { const a = xs.filter(Number.isFinite).sort((x, y) => x - y); if (!a.length) return null; const m = a.length >> 1; return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2; };
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const quantile = (xs, q) => { const a = xs.filter(Number.isFinite).sort((x, y) => x - y); if (!a.length) return null; const p = (a.length - 1) * q, lo = Math.floor(p), hi = Math.ceil(p); return a[lo] + (a[hi] - a[lo]) * (p - lo); };
const DAY = 864e5;
const fr = (x, d = 0) => x == null ? '—' : Number(x).toLocaleString('fr-FR', { minimumFractionDigits: d, maximumFractionDigits: d });
const fmtKm = (m, d = 1) => m == null ? '—' : fr(m / 1000, d);
const fmtDur = s => { if (s == null) return '—'; s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), ss = s % 60; if (h) return `${h} h ${String(m).padStart(2, '0')}`; if (m) return `${m} min ${String(ss).padStart(2, '0')}`; return `${ss} s`; };
const fmtClock = s => { if (s == null) return '—'; s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), ss = s % 60; return h ? `${h}:${String(m).padStart(2, '0')}:${String(ss).padStart(2, '0')}` : `${m}:${String(ss).padStart(2, '0')}`; };
const fmtPace = (s, unit = false) => { if (s == null || !Number.isFinite(s) || s <= 0) return '—'; let m = Math.floor(s / 60), ss = Math.round(s % 60); if (ss === 60) { m++; ss = 0; } return `${m}:${String(ss).padStart(2, '0')}${unit ? ' /km' : ''}`; };
const fmtDate = (x, opts = { weekday: 'short', day: 'numeric', month: 'short' }) => { if (!x) return 'date inconnue'; const d = x instanceof Date ? x : new Date(x); return isNaN(d) ? 'date inconnue' : new Intl.DateTimeFormat('fr-FR', opts).format(d); };
const signed = (x, d = 0, unit = '') => x == null ? '—' : (x > 0 ? '+' : x < 0 ? '−' : '±') + fr(Math.abs(x), d) + unit;
const cap = s => s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
const dayKey = d => { const x = new Date(d); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`; };
const startOfDay = d => { const x = new Date(d); x.setHours(0, 0, 0, 0); return x; };
const monday = d => { const x = startOfDay(d); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; };
const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const monthKey = d => { const x = new Date(d); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}`; };
const cssVar = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const TYPE_LABEL = { running: 'Course', run: 'Course', trail_running: 'Trail', trail: 'Trail', treadmill_running: 'Tapis', treadmill: 'Tapis', walking: 'Marche', hiking: 'Rando', cycling: 'Vélo', biking: 'Vélo', swimming: 'Natation', unknown: 'Inconnu', generic: 'Activité' };
const typeLabel = t => TYPE_LABEL[t] || cap(String(t || 'activité').replace(/_/g, ' '));
const typeColor = t => t?.includes('trail') ? 'var(--s-load)' : t?.includes('treadmill') ? 'var(--s-cad)' : 'var(--s-pace)';
const ZONE_NAMES = ['Récupération', 'Endurance', 'Tempo', 'Seuil', 'Intense'];
const EFFORT_ORDER = ['400 m', '1 km', '1 mile', '2 km', '3 km', '5 km', '10 km', '15 km', 'Semi-marathon', 'Marathon'];

// ============================================================================ données
const ACT = (DB.activities || []).filter(a => a && a.date_debut).map(a => ({ ...a, _d: new Date(a.date_debut) })).sort((a, b) => a._d - b._d);
ACT.forEach((a, i) => { a._i = i; });
const RUNS = ACT.filter(a => a.course);
const NOW = new Date();
const runTitle = a => {
  if (a.nom && !/^(course|running|run)$/i.test(a.nom)) return a.nom;
  const h = a._d.getHours();
  const slot = h < 5 ? 'de nuit' : h < 12 ? 'du matin' : h < 14 ? 'du midi' : h < 18 ? "de l'après-midi" : 'du soir';
  return `${typeLabel(a.type)} ${slot}`;
};

// ---------------------------------------------------------------------------- état utilisateur
// Profil, programme et ressentis sont enregistrés sur le serveur (state/user/*.json, via /api/state) : mêmes
// valeurs sur tous les appareils, lisibles par l'agent. Le navigateur n'en garde qu'une copie de secours.
const SERVER = location.protocol !== 'file:';
// Profil ALLURE affiché (un dashboard par personne). Le profil par défaut garde les anciennes clés locales.
const PROFILE = DB.profil || { id: '', nom: '', defaut: true, autres: [] };
const PQ = PROFILE.id ? `?p=${encodeURIComponent(PROFILE.id)}` : '';
const LS_NS = PROFILE.defaut ? 'allure' : `allure.${PROFILE.id}`;
const LS_USER = { profil: `${LS_NS}.settings.v1`, programme: `${LS_NS}.program.v1`, annotations: `${LS_NS}.annotations.v1`, demande: `${LS_NS}.coachrequest.v1` };
const lsGet = k => { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (e) { return null; } };
const lsSet = (k, v) => { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* stockage indisponible */ } };
const isObj = o => !!o && typeof o === 'object' && !Array.isArray(o);
// `proposition` (semaine suivante écrite par Hermes) est en lecture seule : jamais renvoyée au serveur ni gardée en local.
const U = { profil: null, programme: null, annotations: null, demande: null, proposition: null };
for (const k of Object.keys(U)) { const emb = (DB.utilisateur || {})[k]; U[k] = isObj(emb) ? emb : null; }
async function pushUser(key, quiet = false) {
  lsSet(LS_USER[key], U[key]);
  if (!SERVER) return false;
  try {
    const r = await fetch(`/api/state/${key}${PQ}`, { method: 'PUT', credentials: 'same-origin', cache: 'no-store', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(U[key] || {}) });
    if (!r.ok) throw new Error(String(r.status));
    return true;
  } catch (e) { if (!quiet) toast('Enregistré dans ce navigateur seulement : le serveur n’a pas répondu.'); return false; }
}
// Au chargement : le serveur fait foi ; ce qui n'existait que dans ce navigateur (anciens réglages) y est envoyé une fois.
async function syncUser() {
  let remote = null;
  if (SERVER) { try { const r = await fetch(`/api/state${PQ}`, { credentials: 'same-origin', cache: 'no-store' }); if (r.ok) remote = await r.json(); } catch (e) { /* hors ligne */ } }
  let changed = false;
  for (const k of Object.keys(U)) {
    if (k === 'proposition') { if (remote) { const v = isObj(remote[k]) ? remote[k] : null; if (JSON.stringify(v) !== JSON.stringify(U[k])) { U[k] = v; changed = true; } } continue; }
    const local = lsGet(LS_USER[k]);
    if (remote && isObj(remote[k]) && Object.keys(remote[k]).length) { if (JSON.stringify(remote[k]) !== JSON.stringify(U[k])) { U[k] = remote[k]; changed = true; } lsSet(LS_USER[k], U[k]); }
    else if (!(isObj(U[k]) && Object.keys(U[k]).length) && isObj(local) && Object.keys(local).length) { U[k] = local; changed = true; if (remote) pushUser(k, true); }
  }
  if (changed) { S = loadSettings(); PROGRAM = loadProgram(); applyMode(); recompute(); renderCurrent(); }
  if (remote && autoMatchProgram()) renderCurrent();
}
const DEFAULTS = { prenom: null, annee_naissance: null, poids_kg: null, fc_max: null, fc_repos: null, fc_seuil: null, methode_zones: 'fc_max', objectif_km_semaine: null, objectif_course: null, chaussures: [] };
let S = loadSettings();
function loadSettings() { return { ...DEFAULTS, ...(DB.athlete || {}), ...(U.profil || {}) }; }
function saveSettings(patch) { U.profil = { ...(U.profil || {}), ...patch }; S = loadSettings(); pushUser('profil'); applyMode(); recompute(); renderCurrent(); }

// ressenti / type de séance par sortie
const SEANCES = { facile: 'Footing facile', longue: 'Sortie longue', fractionne: 'Fractionné', tempo: 'Tempo / seuil', recup: 'Récupération', course: 'Compétition', autre: 'Autre' };
const RPE_LABEL = ['', 'très facile', 'très facile', 'facile', 'facile', 'modéré', 'modéré', 'difficile', 'difficile', 'très difficile', 'maximal'];
const noteOf = a => (U.annotations?.sorties || {})[a.id] || a.ressenti || null;
function saveNote(a, patch) {
  const all = { ...(U.annotations?.sorties || {}) }; const cur = { ...(all[a.id] || a.ressenti || {}), ...patch, maj: new Date().toISOString() };
  for (const k of Object.keys(cur)) if (cur[k] == null || cur[k] === '') delete cur[k];
  if (Object.keys(cur).length > 1) all[a.id] = cur; else delete all[a.id];
  U.annotations = { version: 1, sorties: all }; return pushUser('annotations');
}

// paramètres cardiaques (avec estimation explicite quand l'utilisateur n'a rien renseigné)
let HR = {};
function hrParams() {
  const out = { max: num(S.fc_max), rest: num(S.fc_repos), lthr: num(S.fc_seuil), maxEst: false, restEst: false, method: S.methode_zones || 'fc_max' };
  if (!out.max) {
    const observed = RUNS.map(a => num(a.fc_max_bpm)).filter(x => x && x > 120);
    const age = num(S.annee_naissance) ? NOW.getFullYear() - num(S.annee_naissance) : null;
    const byAge = age ? Math.round(208 - 0.7 * age) : null; const byObs = observed.length >= 3 ? Math.round(Math.max(...observed)) : null;
    if (byAge && (!byObs || byAge >= byObs)) { out.max = byAge; out.maxEst = 'âge'; }
    else if (byObs) { out.max = byObs; out.maxEst = 'observé'; }
  }
  if (!out.rest) { out.rest = 60; out.restEst = true; }
  out.bounds = null;
  if (out.method === 'seuil' && out.lthr) out.bounds = [0.85, 0.90, 0.95, 1.00].map(f => out.lthr * f);
  else if (out.method === 'karvonen' && out.max && out.rest) out.bounds = [0.60, 0.70, 0.80, 0.90].map(f => out.rest + (out.max - out.rest) * f);
  else if (out.max) { out.bounds = [0.60, 0.70, 0.80, 0.90].map(f => out.max * f); if (out.method !== 'fc_max') out.methodFallback = true; }
  return out;
}
const zoneOf = bpm => HR.bounds ? HR.bounds.filter(b => bpm >= b).length : null;
function zonesOf(a) {
  if (!HR.bounds) return null;
  if (a.fc_histogramme) { const z = [0, 0, 0, 0, 0]; for (const [b, s] of a.fc_histogramme) z[zoneOf(b)] += s; return z; }
  return a.temps_zones_fc_secondes || null;
}
function trimp(a) {
  if (a.fc_histogramme && HR.max && HR.rest && HR.max > HR.rest) {
    let L = 0;
    for (const [b, s] of a.fc_histogramme) { const r = clamp((b - HR.rest) / (HR.max - HR.rest), 0, 1.05); L += s / 60 * r * 0.64 * Math.exp(1.92 * r); }
    return { v: L, est: false };
  }
  const min = (a.duree_secondes || 0) / 60;
  return { v: min * 1.6, est: true };
}
function recompute() {
  HR = hrParams();
  for (const a of ACT) { a._zones = zonesOf(a); const t = trimp(a); a._load = t.v; a._loadEst = t.est; }
}

// ---------------------------------------------------------------------------- records
let PR = {};  // nom -> {t, pace, run}
function computePR() {
  PR = {};
  for (const a of RUNS) for (const e of (a.meilleurs_efforts || [])) {
    if (!PR[e.nom] || e.duree_secondes < PR[e.nom].t) PR[e.nom] = { t: e.duree_secondes, pace: e.allure_sec_km, run: a, d: e.distance_metres };
  }
  for (const a of RUNS) a._prs = (a.meilleurs_efforts || []).filter(e => PR[e.nom] && PR[e.nom].run === a).map(e => e.nom);
}

// ============================================================================ état & navigation
let PROGRAM = loadProgram();
let selectedProgramWeek = null;
function loadProgram() { const p = U.programme; return p && (p.version === 1 || p.version === 2) && Array.isArray(p.sessions) ? p : null; }
function saveProgram(p) { U.programme = p; PROGRAM = loadProgram(); pushUser('programme'); return true; }
const state = { period: 28, type: 'run', sort: 'date', search: '', view: 'accueil', runId: null };
let currentMap = null;
function parseHash() {
  const h = location.hash.replace(/^#/, '') || 'accueil';
  const [view, id] = h.split('/');
  return { view: ['accueil', 'progression', 'sorties', 'programme', 'sortie', 'records', 'sante', 'reglages'].includes(view) ? view : 'accueil', id };
}
function navigate() {
  const { view, id } = parseHash();
  state.view = view; state.runId = id || state.runId;
  document.querySelectorAll('.view').forEach(v => { v.hidden = v.id !== `view-${view}`; });
  document.querySelectorAll('[data-view]').forEach(a => a.classList.toggle('on', a.dataset.view === ({ sortie: 'sorties', records: 'progression', sante: 'progression' }[view] || view)));
  if (currentMap) { try { currentMap.remove(); } catch (e) { /* noop */ } currentMap = null; }
  renderCurrent();
  window.scrollTo({ top: 0, behavior: 'instant' in window ? 'instant' : 'auto' });
}
function renderCurrent() {
  hideTip();
  ({ accueil: renderHome, progression: renderProgress, sorties: renderRuns, programme: renderProgramme, sortie: renderDetail, records: renderRecords, sante: renderSante, reglages: renderSettings })[state.view]();
  renderSubnav();
}
window.addEventListener('hashchange', navigate);
let resizeTimer; window.addEventListener('resize', () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => { if (currentMap) return; renderCurrent(); }, 180); });

// ---------------------------------------------------------------------------- périodes
const periodDays = () => state.period === 'all' ? null : Number(state.period);
function periodStart(offset = 0) { const d = periodDays(); if (!d) return null; return addDays(startOfDay(NOW), -d * (offset + 1) + 1); }
function inRange(a, from, to) { return (!from || a._d >= from) && (!to || a._d < to); }
function runsInPeriod(offset = 0) {
  const d = periodDays();
  if (!d) return offset ? [] : RUNS;
  const from = periodStart(offset), to = offset ? periodStart(offset - 1) : addDays(startOfDay(NOW), 1);
  return RUNS.filter(a => inRange(a, from, to));
}
function periodLabel() { return { 7: 'les 7 derniers jours', 28: 'les 4 dernières semaines', 84: 'les 12 dernières semaines', 365: 'les 12 derniers mois', all: 'tout ton historique' }[state.period]; }
function weeklySeries(nWeeks) {
  const end = monday(NOW); const weeks = [];
  for (let i = nWeeks - 1; i >= 0; i--) weeks.push(addDays(end, -7 * i));
  return weeks.map(w => { const to = addDays(w, 7); const runs = RUNS.filter(a => a._d >= w && a._d < to); return { w, runs, km: sum(runs.map(a => a.distance_metres)) / 1000, dur: sum(runs.map(a => a.duree_secondes)), load: sum(runs.map(a => a._load)), zones: runs.reduce((z, a) => a._zones ? z.map((v, i) => v + a._zones[i]) : z, [0, 0, 0, 0, 0]) }; });
}

// ============================================================================ vue simple / détaillée
// Par défaut on ne montre que l'essentiel ; les panneaux marqués .adv n'apparaissent qu'en vue détaillée.
const isDetail = () => S.mode === 'detail';
function applyMode() {
  document.body.dataset.mode = isDetail() ? 'detail' : 'simple';
  const b = $('modeBtn'); if (b) { b.title = isDetail() ? 'Tous les indicateurs sont affichés (charge, efficacité, cadence…).' : 'Seul l’essentiel est affiché. Activer pour voir tous les indicateurs.'; b.classList.toggle('on', isDetail()); b.setAttribute('aria-checked', String(isDetail())); }
}
function renderSubnav() {
  const items = [['progression', 'Tendances'], ['records', 'Records'], ['sante', 'Récupération']];
  document.querySelectorAll('.subnav').forEach(n => { n.innerHTML = items.map(([v, l]) => `<a href="#${v}" class="${state.view === v ? 'on' : ''}">${l}</a>`).join(''); });
}
const HELP = {
  zones: 'Les zones cardiaques découpent l’effort en 5 niveaux d’après ta fréquence cardiaque. <b>Z1–Z2</b> : facile, tu peux parler. <b>Z3</b> : soutenu. <b>Z4–Z5</b> : dur, quelques mots seulement. Pour progresser, la plupart du temps devrait se passer en Z1–Z2.',
  derive: 'De combien ta fréquence cardiaque monte entre la première et la seconde moitié de la sortie, à allure égale. <b>Sous 5 %</b>, l’effort était bien dosé. Au-dessus : départ trop rapide, chaleur ou déshydratation.',
  gap: 'L’allure que tu aurais eue sur du plat : les montées coûtent, les descentes aident. Utile pour comparer une sortie vallonnée à une sortie plate.',
  charge: 'Un score qui combine la durée et l’intensité cardiaque de la sortie. Il sert à comparer les séances entre elles et à suivre ta fatigue.',
  forme: '<b>Condition</b> : ce que tu as accumulé sur 6 semaines. <b>Fatigue</b> : la charge des 7 derniers jours. <b>Fraîcheur</b> = condition − fatigue : négative après une grosse semaine, positive quand tu es reposé.',
  ef: 'Les mètres parcourus par minute pour chaque battement de cœur. Si la courbe monte au fil des semaines, tu vas plus vite pour le même effort : tu progresses.',
  cadence: 'Le nombre de pas par minute. En courant, elle se situe en général entre 155 et 180 ; des pas courts et fréquents limitent les chocs.',
  rpe: 'Ton ressenti, de 1 (très facile, tu pourrais chanter) à 10 (effort maximal). Une sortie facile se situe vers 3–4.',
  riegel: 'Une estimation de ton temps sur une autre distance à partir d’un effort récent. Plus la distance visée est longue par rapport à tes sorties, plus elle est optimiste.',
  fcnuit: 'Ta fréquence cardiaque moyenne pendant le sommeil. Elle baisse quand l’endurance s’améliore ; une hausse de plusieurs battements sur quelques nuits signale souvent de la fatigue.',
};
const help = k => `<button type="button" class="help" data-help="${k}" aria-label="Explication">?</button>`;
document.addEventListener('click', e => {
  const b = e.target.closest('.help');
  if (!b) { if (!e.target.closest('.hit,.cell')) hideTip(); return; }
  e.preventDefault(); e.stopPropagation(); const r = b.getBoundingClientRect();
  showTip(`<div class="helptext">${HELP[b.dataset.help] || ''}</div>`, r.left + r.width / 2, r.top);
}, true);
// Lecture en une phrase de l'intensité d'une sortie, d'après le temps passé dans chaque zone.
function runVerdict(a) {
  const z = a._zones; const tot = z ? sum(z) : 0; if (!tot) return null;
  const easy = (z[0] + z[1]) / tot, hard = (z[3] + z[4]) / tot;
  if (easy >= 0.7) return { k: 'easy', label: 'Facile', text: 'Sortie facile : c’est ce type de séance qui construit l’endurance.' };
  if (hard >= 0.4) return { k: 'hard', label: 'Intense', text: 'Sortie intense : prévois un jour facile ou de repos ensuite.' };
  return { k: 'mid', label: 'Soutenue', text: 'Sortie soutenue : ni vraiment facile, ni vraiment dure. Garde la plupart de tes sorties plus tranquilles.' };
}
const verdictPill = a => { const v = runVerdict(a); return v ? `<span class="pill v-${v.k}">${v.label}</span>` : ''; };

// ============================================================================ tooltip
const tip = $('tip');
function showTip(html, x, y) { tip.innerHTML = html; tip.hidden = false; const r = tip.getBoundingClientRect(); let tx = clamp(x, r.width / 2 + 6, innerWidth - r.width / 2 - 6); let ty = y; tip.style.transform = y - r.height - 14 < 4 ? 'translate(-50%, 14px)' : 'translate(-50%, calc(-100% - 12px))'; tip.style.left = tx + 'px'; tip.style.top = ty + 'px'; }
function hideTip() { tip.hidden = true; }
// au doigt, le tooltip reste affiché après le tap et se ferme au tap suivant hors graphique
document.addEventListener('pointerdown', e => { if (e.pointerType === 'touch' && !e.target.closest('.hit,.cell')) { hideTip(); document.querySelectorAll('.hit').forEach(h => h._leave && h._leave()); } }, { passive: true });
function toast(msg, ms = 5000) { const t = $('toast'); t.textContent = msg; t.hidden = false; clearTimeout(toast.timer); toast.timer = setTimeout(() => { t.hidden = true; }, ms); }

// ============================================================================ moteur de graphiques SVG
function chart(container, { h = 230, pad = { t: 14, r: 12, b: 28, l: 44 } } = {}) {
  container.innerHTML = '';
  const w = Math.max(280, container.clientWidth || 600);
  const s = svg('svg', { viewBox: `0 0 ${w} ${h}`, width: w, height: h });
  container.appendChild(s);
  const iw = w - pad.l - pad.r, ih = h - pad.t - pad.b;
  const c = { svg: s, w, h, pad, iw, ih, x0: pad.l, y0: pad.t };
  c.g = svg('g'); s.appendChild(c.g);
  return c;
}
function empty(container, msg) { container.innerHTML = `<div class="empty">${esc(msg)}</div>`; }
function niceStep(range, n) { const raw = range / Math.max(1, n); const p = Math.pow(10, Math.floor(Math.log10(raw))); const m = raw / p; return (m >= 5 ? 10 : m >= 2 ? 5 : m >= 1 ? 2 : 1) * p; }
function ticks(min, max, n = 4) { if (max <= min) max = min + 1; const st = niceStep(max - min, n); const out = []; for (let v = Math.ceil(min / st) * st; v <= max + 1e-9; v += st) out.push(+v.toFixed(6)); return out; }
function yGrid(c, scale, vals, fmt) {
  const g = svg('g', { class: 'grid' }); c.g.appendChild(g);
  for (const v of vals) { const y = scale(v); g.appendChild(svg('line', { x1: c.x0, x2: c.x0 + c.iw, y1: y, y2: y })); const t = svg('text', { x: c.x0 - 7, y: y + 3.5, 'text-anchor': 'end' }); t.textContent = fmt(v); g.appendChild(t); }
}
function xText(c, x, label, anchor = 'middle', dy = 0) { const t = svg('text', { x, y: c.h - c.pad.b + 16 + dy, 'text-anchor': anchor }); t.textContent = label; c.g.appendChild(t); return t; }
function linePath(pts) { return pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(''); }
function areaPath(pts, y0) { if (!pts.length) return ''; return linePath(pts) + `L${pts[pts.length - 1][0].toFixed(1)},${y0}L${pts[0][0].toFixed(1)},${y0}Z`; }
function hover(c, onMove, onLeave) {
  const r = svg('rect', { class: 'hit', x: c.x0, y: c.y0, width: c.iw, height: c.ih }); c.svg.appendChild(r);
  const pos = e => { const b = c.svg.getBoundingClientRect(); return { fx: clamp((e.clientX - b.left) * (c.w / b.width) - c.x0, 0, c.iw) / c.iw, cx: e.clientX, cy: e.clientY, b }; };
  r.addEventListener('pointermove', e => onMove(pos(e)));
  r.addEventListener('pointerdown', e => onMove(pos(e)));
  r.addEventListener('pointerleave', e => { if (e.pointerType !== 'mouse' || navigator.maxTouchPoints > 0 || matchMedia('(any-pointer: coarse)').matches) return; hideTip(); onLeave && onLeave(); });
  r._leave = onLeave;
  return r;
}
function legend(container, items) { container.innerHTML = items.map(([color, label, line]) => `<span><i class="${line ? 'line' : ''}" style="background:${color}"></i>${esc(label)}</span>`).join(''); }
const seriesColor = k => cssVar(`--s-${k}`);

// ---------------------------------------------------------------------------- graphique à barres (semaines)
function barChart(container, data, { fmt = v => fr(v, 1), unit = '', avgLine = null, tipFn, color = '--s-pace', labels, h = 230 } = {}) {
  if (!data.length) return empty(container, 'Pas encore de données.');
  const c = chart(container, { h });
  const max = Math.max(...data.map(d => d.v), avgLine ? Math.max(...avgLine.filter(Number.isFinite)) : 0, 1);
  const tk = ticks(0, max * 1.08, 4); let top = tk[tk.length - 1];
  if (top < max) { top += tk[1] - tk[0]; tk.push(top); }
  const y = v => c.y0 + c.ih - v / top * c.ih;
  yGrid(c, y, tk, v => fmt(v));
  const bw = Math.min(24, c.iw / data.length * 0.62), slot = c.iw / data.length;
  const fill = cssVar(color);
  data.forEach((d, i) => {
    const x = c.x0 + slot * (i + 0.5) - bw / 2, yy = y(d.v), hh = c.y0 + c.ih - yy;
    if (d.v > 0) c.g.appendChild(svg('path', { class: 'bar', fill, d: roundTop(x, yy, bw, hh, 4), opacity: d.dim ? 0.45 : 1 }));
    const every = Math.max(1, Math.ceil(data.length / Math.max(2, Math.floor(c.iw / 58))));
    if (labels ? labels(i, data.length) : (data.length - 1 - i) % every === 0) xText(c, x + bw / 2, d.label);
  });
  if (avgLine) { const pts = avgLine.map((v, i) => Number.isFinite(v) ? [c.x0 + slot * (i + 0.5), y(v)] : null).filter(Boolean); c.g.appendChild(svg('path', { class: 'line', d: linePath(pts), stroke: cssVar('--s-form') })); }
  hover(c, p => { const i = clamp(Math.floor(p.fx * data.length), 0, data.length - 1); const d = data[i]; showTip(tipFn ? tipFn(d, i) : `<b>${esc(d.label)}</b><div>${fmt(d.v)}${unit}</div>`, p.b.left + (c.x0 + slot * (i + 0.5)) * p.b.width / c.w, p.b.top + y(d.v) * p.b.height / c.h); });
}
function roundTop(x, y, w, h, r) { r = Math.min(r, h, w / 2); return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`; }

// ---------------------------------------------------------------------------- lignes multiples (x = temps)
function lineChart(container, series, { yFmt = v => fr(v), invert = false, yMin, yMax, tipFn, h = 230, xLabels = [], dots = true, area = false, pad } = {}) {
  const all = series.flatMap(s => s.pts);
  if (!all.length) return empty(container, 'Pas encore de données.');
  const c = chart(container, { h, pad });
  const xs = all.map(p => p.x), lo = Math.min(...xs), hi = Math.max(...xs);
  const ys = all.map(p => p.y).filter(Number.isFinite);
  let ymin = yMin ?? Math.min(...ys), ymax = yMax ?? Math.max(...ys);
  if (ymin === ymax) { ymin -= 1; ymax += 1; }
  const padY = (ymax - ymin) * 0.08; ymin = yMin ?? ymin - padY; ymax = yMax ?? ymax + padY;
  const tk = ticks(ymin, ymax, 4); ymin = Math.min(ymin, tk[0]); ymax = Math.max(ymax, tk[tk.length - 1]);
  const x = v => c.x0 + (hi > lo ? (v - lo) / (hi - lo) : 0.5) * c.iw;
  const y = v => invert ? c.y0 + (v - ymin) / (ymax - ymin) * c.ih : c.y0 + c.ih - (v - ymin) / (ymax - ymin) * c.ih;
  yGrid(c, y, tk, yFmt);
  for (const lb of xLabels) xText(c, x(lb.x), lb.text, lb.anchor || 'middle');
  for (const s of series) {
    const pts = s.pts.filter(p => Number.isFinite(p.y)).map(p => [x(p.x), y(p.y)]);
    if (area && pts.length > 1) c.g.appendChild(svg('path', { class: 'area', fill: s.color, d: areaPath(pts, c.y0 + c.ih) }));
    if (pts.length > 1 && !s.noLine) c.g.appendChild(svg('path', { class: 'line', stroke: s.color, d: linePath(pts), 'stroke-dasharray': s.dash || null }));
    if (dots && (s.dots !== false)) for (const [i, p] of pts.entries()) c.g.appendChild(svg('circle', { class: 'dot', cx: p[0], cy: p[1], r: s.r ? s.r(s.pts[i]) : 4, fill: s.color }));
  }
  const mark = svg('line', { class: 'cross', y1: c.y0, y2: c.y0 + c.ih, visibility: 'hidden' }); c.g.appendChild(mark);
  hover(c, p => {
    const tx = lo + p.fx * (hi - lo);
    let best = null;
    for (const s of series) for (const pt of s.pts) if (Number.isFinite(pt.y)) { const d = Math.abs(pt.x - tx); if (!best || d < best.d) best = { d, pt, s }; }
    if (!best) return;
    mark.setAttribute('x1', x(best.pt.x)); mark.setAttribute('x2', x(best.pt.x)); mark.setAttribute('visibility', 'visible');
    const html = tipFn ? tipFn(best.pt, best.s, tx) : `<b>${esc(best.s.label)}</b><div>${yFmt(best.pt.y)}</div>`;
    showTip(html, p.b.left + x(best.pt.x) * p.b.width / c.w, p.b.top + y(best.pt.y) * p.b.height / c.h);
  }, () => mark.setAttribute('visibility', 'hidden'));
  return c;
}

// ---------------------------------------------------------------------------- barres empilées (zones par semaine)
function stackedChart(container, weeks, colors, names) {
  if (!weeks.some(w => sum(w.zones) > 0)) return empty(container, 'Pas de fréquence cardiaque sur la période, ou zones non configurées (voir Réglages).');
  const c = chart(container);
  const max = Math.max(...weeks.map(w => sum(w.zones))) / 3600;
  const tk = ticks(0, max * 1.08, 4); let top = tk[tk.length - 1];
  if (top < max) { top += tk[1] - tk[0]; tk.push(top); }
  const y = v => c.y0 + c.ih - v / top * c.ih;
  yGrid(c, y, tk, v => fr(v, 1) + ' h');
  const slot = c.iw / weeks.length, bw = Math.min(24, slot * 0.62);
  weeks.forEach((w, i) => {
    let acc = 0; const x = c.x0 + slot * (i + 0.5) - bw / 2;
    w.zones.forEach((sec, z) => { const hh = sec / 3600 / top * c.ih; if (hh > 0.5) { c.g.appendChild(svg('rect', { x, y: y(acc + sec / 3600), width: bw, height: Math.max(0, hh - 2), fill: colors[z], rx: 2 })); } acc += sec / 3600; });
    const every = Math.max(1, Math.ceil(weeks.length / Math.max(2, Math.floor(c.iw / 58))));
    if ((weeks.length - 1 - i) % every === 0) xText(c, x + bw / 2, w.label);
  });
  hover(c, p => { const i = clamp(Math.floor(p.fx * weeks.length), 0, weeks.length - 1); const w = weeks[i]; const tot = sum(w.zones); showTip(`<b>Semaine du ${esc(w.label)}</b>${w.zones.map((s, z) => `<div class="row"><span><i class="sw" style="background:${colors[z]}"></i>Z${z + 1} ${names[z]}</span><span>${fmtDur(s)} · ${tot ? Math.round(s / tot * 100) : 0} %</span></div>`).join('')}`, p.b.left + (c.x0 + slot * (i + 0.5)) * p.b.width / c.w, p.b.top + y(tot / 3600) * p.b.height / c.h); });
}

// ---------------------------------------------------------------------------- calendrier (heatmap)
function calendarChart(container, nWeeks) {
  const end = monday(NOW); const start = addDays(end, -7 * (nWeeks - 1));
  const byDay = {};
  for (const a of RUNS) { const k = dayKey(a._d); (byDay[k] = byDay[k] || { km: 0, runs: [] }); byDay[k].km += (a.distance_metres || 0) / 1000; byDay[k].runs.push(a); }
  const vals = Object.values(byDay).map(d => d.km);
  const steps = [quantile(vals, 0.2), quantile(vals, 0.4), quantile(vals, 0.6), quantile(vals, 0.8)];
  const cell = Math.max(9, Math.min(16, Math.floor(((container.clientWidth || 600) - 30) / nWeeks) - 3)), gap = 3;
  const w = 30 + nWeeks * (cell + gap), h = 7 * (cell + gap) + 22;
  container.innerHTML = '';
  const s = svg('svg', { viewBox: `0 0 ${w} ${h}`, width: '100%', style: `max-width:${w}px;display:block` }); container.appendChild(s);
  ['L', 'M', 'M', 'J', 'V', 'S', 'D'].forEach((d, i) => { const t = svg('text', { x: 10, y: 18 + i * (cell + gap) + cell * 0.8 - 2, 'text-anchor': 'middle' }); t.textContent = d; s.appendChild(t); });
  let lastMonth = -1;
  for (let wi = 0; wi < nWeeks; wi++) {
    const wk = addDays(start, wi * 7);
    if (wk.getMonth() !== lastMonth && (wi === 0 || wk.getDate() <= 7)) { lastMonth = wk.getMonth(); const t = svg('text', { x: 30 + wi * (cell + gap), y: 10 }); t.textContent = fmtDate(wk, { month: 'short' }); s.appendChild(t); }
    for (let di = 0; di < 7; di++) {
      const day = addDays(wk, di); if (day > NOW && dayKey(day) !== dayKey(NOW)) continue;
      const k = dayKey(day); const d = byDay[k]; let lvl = 0;
      if (d) lvl = 1 + steps.filter(st => d.km > st).length;
      const r = svg('rect', { class: 'cell', x: 30 + wi * (cell + gap), y: 18 + di * (cell + gap), width: cell, height: cell, fill: cssVar(`--h${lvl}`), 'data-k': k });
      r.addEventListener('pointerenter', e => { const b = r.getBoundingClientRect(); showTip(d ? `<b>${esc(fmtDate(day, { weekday: 'long', day: 'numeric', month: 'long' }))}</b>${d.runs.map(a => `<div>${esc(runTitle(a))} · ${fmtKm(a.distance_metres)} km · ${fmtPace(a.allure_moyenne_sec_km, true)}</div>`).join('')}` : `<b>${esc(fmtDate(day, { weekday: 'long', day: 'numeric', month: 'long' }))}</b><div class="k">repos</div>`, b.left + b.width / 2, b.top); });
      r.addEventListener('pointerleave', e => { if (e.pointerType !== 'touch') hideTip(); });
      if (d) r.addEventListener('click', () => { location.hash = `sortie/${d.runs[d.runs.length - 1].id}`; });
      s.appendChild(r);
    }
  }
}

// ---------------------------------------------------------------------------- tracé de parcours (vignette SVG)
function routeSvg(a, w, h, { stroke = 'var(--s-pace)', width = 2.2, colored = false, markers = false } = {}) {
  const f = a.flux; if (!f || !f.lat) return null;
  const lat = f.lat, lon = f.lon; const pts = []; const cos = Math.cos((a.bbox ? (a.bbox[0] + a.bbox[2]) / 2 : lat[0]) * Math.PI / 180);
  for (let i = 0; i < lat.length; i++) if (lat[i] != null && lon[i] != null) pts.push([lon[i] * cos, -lat[i], i]);
  if (pts.length < 2) return null;
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]); const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const pad = 6, sc = Math.min((w - 2 * pad) / Math.max(1e-9, maxx - minx), (h - 2 * pad) / Math.max(1e-9, maxy - miny));
  const ox = (w - (maxx - minx) * sc) / 2, oy = (h - (maxy - miny) * sc) / 2;
  const P = pts.map(p => [ox + (p[0] - minx) * sc, oy + (p[1] - miny) * sc, p[2]]);
  const s = svg('svg', { viewBox: `0 0 ${w} ${h}` });
  if (colored && f.allure) {
    const ramp = paceRamp(f.allure);
    for (let i = 1; i < P.length; i++) s.appendChild(svg('path', { class: 'path', d: `M${P[i - 1][0]},${P[i - 1][1]}L${P[i][0]},${P[i][1]}`, stroke: ramp(f.allure[P[i][2]]), 'stroke-width': width }));
  } else s.appendChild(svg('path', { class: 'path', d: linePath(P), stroke, 'stroke-width': width }));
  if (markers) { s.appendChild(svg('circle', { cx: P[0][0], cy: P[0][1], r: 5, fill: cssVar('--good'), stroke: 'white', 'stroke-width': 2 })); s.appendChild(svg('circle', { cx: P[P.length - 1][0], cy: P[P.length - 1][1], r: 5, fill: cssVar('--bad'), stroke: 'white', 'stroke-width': 2 })); }
  s._P = P;
  return s;
}
const PACE_RAMP = ['#b7d3f6', '#86b6ef', '#3987e5', '#1c5cab', '#0d366b'];
function paceRamp(allure) { const v = allure.filter(Number.isFinite); const q = [quantile(v, 0.8), quantile(v, 0.6), quantile(v, 0.4), quantile(v, 0.2)]; return p => !Number.isFinite(p) ? PACE_RAMP[2] : PACE_RAMP[q.filter(t => p < t).length]; }
function thumb(a, size = 110) { const box = el('div', { class: 'thumb' }); const s = routeSvg(a, size, size); if (s) box.append(s); else box.append(el('div', { class: 'nogps' }, a.type?.includes('treadmill') ? 'Tapis' : 'Sans GPS')); return box; }

// ============================================================================ VUE : ACCUEIL
function renderHome() {
  const name = S.prenom ? `, ${S.prenom}` : '';
  const h = NOW.getHours();
  $('homeTitle').textContent = `${h < 5 ? 'Bonne nuit' : h < 18 ? 'Bonjour' : 'Bonsoir'}${name}.`;
  $('homeEyebrow').textContent = cap(fmtDate(NOW, { weekday: 'long', day: 'numeric', month: 'long' }));
  renderNextCard(); renderFeelCard(); renderFormTile(); renderRecoTile(); renderProgCard();
  $('homeLead').textContent = RUNS.length ? `${RUNS.length} sortie${RUNS.length > 1 ? 's' : ''} de course dans ton carnet, depuis le ${fmtDate(RUNS[0]._d, { day: 'numeric', month: 'long', year: 'numeric' })}.` : PROFILE.source === 'import' ? 'Exporte une sortie depuis Strava (fichier GPX ou « original ») et envoie-la à ton assistant sur Discord : elle apparaîtra ici.' : 'Tes sorties apparaîtront ici dès la première synchronisation.';
  document.querySelectorAll('#periodRow button').forEach(b => b.classList.toggle('on', String(b.dataset.period) === String(state.period)));
  renderWeekCard(); renderLastCard(); renderGoalCard(); renderKpis(); renderWeekly(); renderLoad(); renderCalendar(); renderCoach();
}
// ---------------------------------------------------------------------------- programme : outils communs
const P_TYPES = { ...SEANCES, renfo: 'Renforcement', marche: 'Marche active' };
const sessionType = s => P_TYPES[s.type] ? s.type : /longue/i.test(s.title || '') ? 'longue' : 'facile';
const sessionState = s => s.status === 'done' ? 'done' : s.status === 'skipped' ? 'skipped' : s.date === dayKey(NOW) ? 'today' : s.date < dayKey(NOW) ? 'missed' : 'upcoming';
const STATE_LABEL = { done: 'Réalisée', skipped: 'Passée volontairement', today: 'Prévue aujourd’hui', missed: 'Manquée', upcoming: 'À venir' };
function sessionTarget(s) {
  const c = s.cible || {}; const bits = [];
  if (c.zone) bits.push(esc(c.zone));
  if (c.fc_min && c.fc_max) bits.push(`${fr(c.fc_min)}–${fr(c.fc_max)} bpm`);
  if (c.allure_min_sec_km && c.allure_max_sec_km) bits.push(`${fmtPace(c.allure_min_sec_km)}–${fmtPace(c.allure_max_sec_km)} /km`);
  if (c.rpe) bits.push(`effort ${fr(c.rpe)}/10`);
  if (c.texte) bits.push(esc(c.texte));
  if (!bits.length && ['facile', 'longue', 'recup'].includes(sessionType(s))) { if (HR.bounds) bits.push(`Z2 : ${Math.round(HR.bounds[0])}–${Math.round(HR.bounds[1])} bpm`); bits.push('tu dois pouvoir parler'); }
  return bits.join(' · ');
}
const sessionSize = s => `${fr(s.minutes)} min${s.minutes_course != null && s.minutes_course !== s.minutes && !['renfo', 'marche'].includes(s.type) ? ` dont ${fr(s.minutes_course)} de course` : ''}${s.distance_km ? ` · ${fr(s.distance_km, 1)} km` : ''}`;
// Une sortie enregistrée le jour d'une séance prévue la valide automatiquement (uniquement une fois le serveur lu).
function autoMatchProgram() {
  if (!PROGRAM) return false; const today = dayKey(NOW); let changed = false;
  const used = new Set(PROGRAM.sessions.map(s => s.activityId).filter(Boolean));
  for (const s of PROGRAM.sessions) {
    if (s.status !== 'planned' || s.date > today || ['renfo', 'marche'].includes(s.type)) continue;
    const run = RUNS.find(a => dayKey(a._d) === s.date && !used.has(a.id));
    if (run) { s.status = 'done'; s.activityId = run.id; used.add(run.id); changed = true; }
  }
  if (changed) saveProgram(PROGRAM);
  return changed;
}
// ---------------------------------------------------------------------------- accueil : la prochaine étape
function renderNextCard() {
  const box = $('nextCard'); const today = dayKey(NOW);
  const ranToday = RUNS.filter(a => dayKey(a._d) === today).pop();
  const last = RUNS[RUNS.length - 1]; const since = last ? Math.floor((startOfDay(NOW) - startOfDay(last._d)) / DAY) : null;
  if (!PROGRAM) {
    const txt = !last ? (PROFILE.source === 'import' ? 'Envoie ta première sortie à ton assistant pour commencer.' : 'Tes sorties apparaîtront ici après la première synchronisation.') : since === 0 ? 'Sortie faite aujourd’hui. Demain : repos ou marche.' : since >= 4 ? `${since} jours sans courir : une sortie facile de 20 à 30 minutes relancerait la machine.` : since === 1 ? 'Tu as couru hier : aujourd’hui, repos ou footing très léger.' : 'Pas de séance prévue.';
    box.innerHTML = `<div class="nexthead"><span class="eyebrow">Ta prochaine étape</span></div><h2>${esc(txt)}</h2><p>Tu n’as pas encore de programme. Hermes peut t’en construire un à partir de tes données et de ton objectif.</p><div class="nextbtns"><a class="btn primary" href="#programme">Créer mon programme</a></div>${weekStripHtml()}`;
    box.className = 'card hero'; return;
  }
  const sessions = PROGRAM.sessions.slice().sort((a, b) => a.date.localeCompare(b.date));
  const todays = sessions.filter(s => s.date === today && s.status === 'planned');
  const next = sessions.find(s => s.date > today && s.status === 'planned');
  const wk = dayKey(monday(NOW)), wkEnd = dayKey(addDays(monday(NOW), 6));
  const week = sessions.filter(s => s.date >= wk && s.date <= wkEnd && s.status !== 'skipped'); const weekDone = week.filter(s => s.status === 'done').length;
  const prog = week.length ? `<span class="nextweek">${weekDone}/${week.length} séance${week.length > 1 ? 's' : ''} cette semaine</span>` : '';
  const when = s => { const d = Math.round((startOfDay(localDay(s.date)) - startOfDay(NOW)) / DAY); return d === 1 ? 'demain' : cap(fmtDate(localDay(s.date), { weekday: 'long', day: 'numeric', month: 'long' })); };
  const block = (s, lead) => `<div class="nexthead"><span class="eyebrow">${lead}</span>${prog}</div><h2><i class="dot t-${sessionType(s)}"></i>${esc(s.title)} <small>${sessionSize(s)}</small></h2>${sessionTarget(s) ? `<p class="ptarget">🎯 ${sessionTarget(s)}</p>` : ''}${s.notes ? `<p>${esc(s.notes)}</p>` : ''}<div class="nextbtns"><a class="btn primary" href="#programme">Voir la séance</a></div>`;
  let cls = 'card hero';
  if (todays.length) { box.innerHTML = block(todays[0], 'Aujourd’hui'); cls += ' is-today'; }
  else if (ranToday) { const v = runVerdict(ranToday); box.innerHTML = `<div class="nexthead"><span class="eyebrow">Aujourd’hui</span>${prog}</div><h2>C’est fait : ${fmtKm(ranToday.distance_metres)} km en ${fmtDur(ranToday.duree_secondes)}.</h2><p>${v ? v.text + ' ' : ''}${next ? `Prochaine séance : <b>${esc(next.title)}</b>, ${when(next).toLowerCase()} (${sessionSize(next)}).` : 'Plus de séance prévue au programme.'}</p><div class="nextbtns"><a class="btn" href="#sortie/${esc(ranToday.id)}">Voir la sortie</a><a class="btn" href="#programme">Programme</a></div>`; cls += ' is-done'; }
  else if (next) { box.innerHTML = block(next, `Repos aujourd’hui · prochaine séance ${when(next)}`); }
  else if (PROGRAM.mode === 'hebdomadaire') { const pr = pendingProposal(); box.innerHTML = `<div class="nexthead"><span class="eyebrow">Ta prochaine étape</span></div><h2>${pr ? 'La semaine suivante t’attend' : 'Semaine terminée'}</h2><p>${pr ? `Hermes propose : <b>${esc(pr.decision)}</b> — ${esc(pr.semaine?.theme || '')}. Relis-la puis applique-la.` : 'Remplis ton bilan : Hermes prépare la semaine suivante à partir de tes données et de ton ressenti.'}</p><div class="nextbtns"><a class="btn primary" href="#programme">${pr ? 'Voir la proposition' : 'Faire mon bilan'}</a></div>`; }
  else { box.innerHTML = `<div class="nexthead"><span class="eyebrow">Ta prochaine étape</span></div><h2>Programme terminé 🎉</h2><p>Demande à Hermes le bilan et la suite.</p><div class="nextbtns"><a class="btn primary" href="#programme">Voir le programme</a></div>`; }
  box.className = cls;
  box.insertAdjacentHTML('beforeend', weekStripHtml());
}
// ---------------------------------------------------------------------------- accueil : la semaine en 7 pastilles
function weekStripHtml() {
  const mon = monday(NOW), today = dayKey(NOW);
  const sessions = PROGRAM ? PROGRAM.sessions : [];
  const cells = [];
  for (let i = 0; i < 7; i++) {
    const d = addDays(mon, i), k = dayKey(d);
    const ss = sessions.filter(s => s.date === k && s.status !== 'skipped');
    const runs = RUNS.filter(a => dayKey(a._d) === k);
    const km = sum(runs.map(a => a.distance_metres)) / 1000;
    let pip = 'rest', label = '', href = '#programme', style = '', title = 'Repos';
    const main = ss.find(s => !['renfo', 'marche'].includes(s.type)) || ss[0];
    if (runs.length) { pip = main && main.status === 'done' ? 'done' : 'run'; label = `${fr(km, 1)} km`; href = `#sortie/${runs[runs.length - 1].id}`; title = `${runs.length} sortie${runs.length > 1 ? 's' : ''} · ${fr(km, 1)} km`; }
    else if (main) {
      const st = sessionState(main);
      pip = st === 'done' ? 'done' : st === 'missed' ? 'missed' : 'planned';
      style = ` style="--c:var(--t-${sessionType(main)})"`; label = main.type === 'renfo' ? 'Renfo' : `${fr(main.minutes)} min`; title = `${main.title} · ${STATE_LABEL[st]}`;
    } else if (sessions.some(s => s.date === k && s.status === 'skipped')) { pip = 'skipped'; title = 'Séance passée'; }
    cells.push(`<a class="wkd${k === today ? ' today' : ''}" href="${href}" title="${esc(title)}"><span>${esc(fmtDate(d, { weekday: 'narrow' }))}</span><b>${d.getDate()}</b><span class="pip ${pip}"${style}>${pip === 'run' ? Math.round(km) : ''}</span><small>${esc(label || ' ')}</small></a>`);
  }
  return `<div class="wkstrip" aria-label="Cette semaine">${cells.join('')}</div>`;
}
// ---------------------------------------------------------------------------- accueil : forme du moment
function sparkSvg(vals, color, { zero = false } = {}) {
  const v = vals.filter(Number.isFinite); if (v.length < 2) return '';
  const w = 300, h = 46, lo = Math.min(...v, zero ? 0 : Infinity), hi = Math.max(...v, zero ? 0 : -Infinity), sp = hi - lo || 1;
  const pts = vals.map((x, i) => [i / (vals.length - 1) * w, h - 4 - ((x - lo) / sp) * (h - 8)]);
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('');
  const z = zero ? `<line x1="0" x2="${w}" y1="${(h - 4 - ((0 - lo) / sp) * (h - 8)).toFixed(1)}" y2="${(h - 4 - ((0 - lo) / sp) * (h - 8)).toFixed(1)}" stroke="var(--line-2)" stroke-dasharray="3 3"/>` : '';
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${z}<path class="a" fill="${color}" d="${line}L${w},${h}L0,${h}Z"/><path class="l" stroke="${color}" d="${line}" vector-effect="non-scaling-stroke"/></svg>`;
}
function renderFormTile() {
  const box = $('formTile');
  if (!RUNS.length) { box.innerHTML = '<div class="tilehead"><h2>Forme</h2></div><p class="muted">Ta forme s’affichera après quelques sorties.</p>'; return; }
  const data = dailyLoad(90); const last = data[data.length - 1];
  const acute = sum(data.slice(-7).map(p => p.L)), chronic = sum(data.slice(-28).map(p => p.L)) / 4; const acwr = chronic ? acute / chronic : null;
  const t = last.tsb;
  const [state, advice] = t > 15 ? ['Reposé', 'Tu as de la marge : bon moment pour une séance un peu plus longue.'] : t > -10 ? ['Équilibré', 'Charge et récupération s’équilibrent : continue comme ça.'] : t > -25 ? ['Fatigué', 'La fatigue récente dépasse ta condition : garde les prochaines sorties faciles.'] : ['Très fatigué', 'Grosse charge récente : privilégie repos et récupération.'];
  const pos = clamp((t + 40) / 70, 0, 1) * 100;
  box.innerHTML = `<div class="tilehead"><h2>Forme du moment${help('forme')}</h2><a href="#accueil" data-adv-link class="adv">Voir la courbe</a></div>
    <div class="state">${state}<small>${advice}</small></div>
    <div><div class="gauge"><i style="left:${pos}%"></i></div><div class="gaugelbl"><span>Fatigué</span><span>Frais</span></div></div>
    <div class="adv">${sparkSvg(data.slice(-42).map(p => p.tsb), cssVar('--s-form'), { zero: true })}</div>
    <div class="minirow adv"><div><label>Condition</label><b>${fr(last.ctl)}</b><small>42 jours</small></div><div><label>Fatigue</label><b>${fr(last.atl)}</b><small>7 jours</small></div><div title="Charge des 7 derniers jours / moyenne hebdo sur 28 jours"><label>Ratio 7/28</label><b>${acwr == null ? '—' : fr(acwr, 2)}</b><small>${acwr == null ? '' : acwr < 0.8 ? 'en retrait' : acwr <= 1.3 ? 'prudent' : acwr <= 1.5 ? 'hausse rapide' : 'trop rapide'}</small></div></div>`;
  const lk = box.querySelector('[data-adv-link]'); if (lk) lk.onclick = e => { e.preventDefault(); if (!isDetail()) saveSettings({ mode: 'detail' }); setTimeout(() => $('loadChart')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 60); };
}
// ---------------------------------------------------------------------------- accueil : « comment c'était ? » (effort perçu en un tap)
function renderFeelCard() {
  const box = $('feelCard'); const a = RUNS[RUNS.length - 1];
  const days = a ? Math.floor((startOfDay(NOW) - startOfDay(a._d)) / DAY) : 99;
  if (!a || days > 3 || noteOf(a)?.rpe) { box.hidden = true; return; }
  const when = days === 0 ? 'd’aujourd’hui' : days === 1 ? 'd’hier' : `de ${fmtDate(a._d, { weekday: 'long' })}`;
  box.hidden = false;
  box.innerHTML = `<div class="feelhead"><div><div class="eyebrow">Ton ressenti</div><h2>Comment c’était, ta sortie ${when} ?</h2><p>${fmtKm(a.distance_metres)} km en ${fmtDur(a.duree_secondes)}. Note l’effort de 1 (très facile, tu pourrais chanter) à 10 (à fond) : Hermes s’en sert pour adapter ta semaine.</p></div></div>
    <div class="rpebar" role="group" aria-label="Effort perçu de 1 à 10">${[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(v => `<button type="button" data-rpe="${v}" style="--c:${v <= 3 ? 'var(--good)' : v <= 6 ? 'var(--warn)' : 'var(--bad)'}" title="${v}/10 · ${RPE_LABEL[v]}">${v}</button>`).join('')}</div>
    <div class="rpelbl"><span>facile</span><span>modéré</span><span>dur</span></div>
    <a class="feelmore" href="#sortie/${esc(a.id)}">Ajouter une note ou le type de séance →</a>`;
  box.querySelectorAll('[data-rpe]').forEach(b => b.onclick = async () => {
    const v = Number(b.dataset.rpe); box.querySelectorAll('[data-rpe]').forEach(x => { x.disabled = true; x.classList.toggle('on', x === b); });
    const ok = await saveNote(a, { rpe: v });
    toast(ok ? `Noté : ${v}/10, ${RPE_LABEL[v]}. Merci !` : 'Gardé dans ce navigateur : le serveur n’a pas répondu.');
    setTimeout(() => { box.hidden = true; }, 900);
  });
}
// ---------------------------------------------------------------------------- accueil : progression du débutant (paliers + avant / maintenant)
function paliers() {
  const L = [['Première sortie', 'dist', 1], ['20 min de course', 'dur', 1200], ['5 km', 'dist', 5000], ['30 min sans marcher', 'nonstop', 1800], ['45 min de course', 'dur', 2700], ['8 km', 'dist', 8000], ['10 km', 'dist', 10000], ['1 h de course', 'dur', 3600], ['45 min sans marcher', 'nonstop', 2700], ['15 km', 'dist', 15000]];
  const g = S.objectif_course; if (g?.distance_metres > 10000 && !L.some(p => p[1] === 'dist' && p[2] === g.distance_metres)) L.push([`${fr(g.distance_metres / 1000, g.distance_metres % 1000 ? 1 : 0)} km : ton objectif`, 'dist', g.distance_metres]);
  const val = (a, k) => k === 'dist' ? a.distance_metres || 0 : k === 'dur' ? a.duree_secondes || 0 : (a.marche_secondes != null && a.marche_secondes < 60 ? a.duree_secondes || 0 : 0);
  return L.map(([label, kind, target]) => { const hit = RUNS.find(a => val(a, kind) >= target); const best = Math.max(0, ...RUNS.map(a => val(a, kind))); return { label, kind, target, hit, best }; });
}
function renderProgCard() {
  const box = $('progCard'); if (RUNS.length < 2) { box.hidden = true; return; } box.hidden = false;
  const P = paliers(); const next = P.find(p => !p.hit); const done = P.filter(p => p.hit);
  const fmtV = (k, v) => k === 'dist' ? `${fmtKm(v)} km` : fmtDur(v);
  const pct = next ? clamp(next.best / next.target, 0, 1) : 1;
  const nextHtml = next ? `<div class="nextpal"><label>Prochain palier</label><b>${esc(next.label)}</b><div class="palbar"><i style="width:${Math.round(pct * 100)}%"></i></div><small>${next.best ? `Ton meilleur : ${fmtV(next.kind, next.best)} · ${Math.round(pct * 100)} % du chemin` : 'Pas encore tenté'}${next.kind === 'nonstop' ? '. Marcher reste une bonne stratégie : ce palier viendra tout seul.' : '. Allonge de 10 % à la fois, pas plus.'}</small></div>` : '<div class="nextpal"><label>Paliers</label><b>Tous franchis 🎉</b></div>';
  const badges = P.map(p => `<li class="${p.hit ? 'ok' : ''}${p === next ? ' next' : ''}" title="${esc(p.hit ? `Franchi le ${fmtDate(p.hit._d, { day: 'numeric', month: 'long' })}` : 'À venir')}"><i>${p.hit ? '✓' : p === next ? '→' : ''}</i><span>${esc(p.label)}</span>${p.hit ? `<small>${esc(fmtDate(p.hit._d, { day: 'numeric', month: 'short' }))}</small>` : ''}</li>`).join('');
  // à tes débuts / maintenant : 4 premières vs 4 dernières sorties
  let cmp = '';
  if (RUNS.length >= 6) {
    const A = RUNS.slice(0, 4), B = RUNS.slice(-4);
    const runShare = l => { const k = l.filter(a => a.marche_secondes != null && a.duree_secondes); const t = sum(k.map(a => a.duree_secondes)); return k.length >= 2 && t ? 1 - sum(k.map(a => a.marche_secondes)) / t : null; };
    const perWeek = (from) => RUNS.filter(a => a._d >= from && a._d < addDays(from, 28)).length / 4;
    const rows = [
      ['Durée moyenne', mean(A.map(a => a.duree_secondes)), mean(B.map(a => a.duree_secondes)), fmtDur, 1],
      ['Plus longue sortie', Math.max(...A.map(a => a.distance_metres || 0)), Math.max(...B.map(a => a.distance_metres || 0)), v => `${fmtKm(v)} km`, 1],
      ['Temps passé à courir', runShare(A), runShare(B), v => `${fr(v * 100)} %`, 1],
      ['Sorties par semaine', perWeek(startOfDay(RUNS[0]._d)), perWeek(addDays(startOfDay(NOW), -27)), v => fr(v, 1), 1],
      ['Allure moyenne', mean(A.map(a => a.allure_moyenne_sec_km)), mean(B.map(a => a.allure_moyenne_sec_km)), v => `${fmtPace(v)} /km`, 0],
    ].filter(r => r[1] != null && r[2] != null);
    cmp = `<div class="then"><label>À tes débuts → maintenant</label><ul>${rows.map(([l, x, y, f, better]) => `<li><span>${l}</span><em>${f(x)}</em><i>→</i><b class="${better && y > x * 1.02 ? 'up' : ''}">${f(y)}</b></li>`).join('')}</ul><small>Tes 4 premières sorties comparées aux 4 dernières. L’allure n’est pas un but en soi : courir lentement fait progresser.</small></div>`;
  }
  box.innerHTML = `<div class="tilehead"><h2>Ta progression</h2><span>${done.length}/${P.length} paliers</span></div><div class="proggrid"><div>${nextHtml}<ul class="badges">${badges}</ul></div>${cmp}</div>`;
}
// ---------------------------------------------------------------------------- accueil : récupération
function renderRecoTile() {
  const box = $('recoTile'); const days = healthDays(7);
  const nights = []; for (let i = 6; i >= 0; i--) { const k = dayKey(addDays(startOfDay(NOW), -i)); const v = HEALTH[k]; nights.push({ k, d: addDays(startOfDay(NOW), -i), s: v?.sommeil?.sommeil_secondes ?? null }); }
  const got = nights.filter(n => Number.isFinite(n.s));
  const rhrAll = healthDays(28).map(d => d.v.fc_repos_nuit_bpm).filter(Number.isFinite);
  if (!got.length && !rhrAll.length) { box.innerHTML = '<div class="tilehead"><h2>Récupération</h2></div><p class="muted">Porte ta montre la nuit : sommeil et FC de repos apparaîtront ici.</p>'; return; }
  const avg = got.length ? mean(got.map(n => n.s)) : null; const lastN = got[got.length - 1];
  const maxS = Math.max(9 * 3600, ...got.map(n => n.s));
  const recent = rhrAll.length >= 4 ? mean(rhrAll.slice(-3)) : null, base = rhrAll.length >= 6 ? mean(rhrAll.slice(0, -3)) : null; const diff = recent != null && base != null ? recent - base : null;
  box.innerHTML = `<div class="tilehead"><h2>Récupération</h2><a href="#sante">Détails</a></div>
    <div class="bigline"><b>${lastN ? fmtHM(lastN.s) : '—'}</b><span>${lastN ? `dernière nuit · moyenne 7 j ${fmtHM(avg)}` : 'pas de nuit récente'}</span></div>
    <div class="nights">${nights.map(n => `<i class="${Number.isFinite(n.s) && n.s < 6.5 * 3600 ? 'low' : ''}" style="height:${Number.isFinite(n.s) ? Math.max(4, n.s / maxS * 100) : 4}%;${Number.isFinite(n.s) ? '' : 'opacity:.25'}" title="${esc(fmtDate(n.d, { weekday: 'long', day: 'numeric' }))} : ${Number.isFinite(n.s) ? fmtHM(n.s) : 'pas de donnée'}"></i>`).join('')}</div>
    <div class="nightlbl">${nights.map(n => `<span>${esc(fmtDate(n.d, { weekday: 'narrow' }))}</span>`).join('')}</div>
    <div class="minirow" style="grid-template-columns:repeat(2,minmax(0,1fr))"><div><label>FC nuit (3 j)</label><b>${recent != null ? fr(recent) : '—'}</b><small>${diff == null ? 'bpm' : `${signed(diff, 1)} bpm vs avant`}</small></div><div><label>Nuits &lt; 6 h 30</label><b>${got.filter(n => n.s < 6.5 * 3600).length}</b><small>sur ${got.length} enregistrée${got.length > 1 ? 's' : ''}</small></div></div>`;
}
function renderWeekCard() {
  const wk = monday(NOW), runs = RUNS.filter(a => a._d >= wk);
  const km = sum(runs.map(a => a.distance_metres)) / 1000, goal = num(S.objectif_km_semaine);
  const prev = weeklySeries(5).slice(0, 4); const prevAvg = mean(prev.map(w => w.km));
  const pct = goal ? clamp(km / goal, 0, 1) : 0; const R = 56, C = 2 * Math.PI * R;
  const lastWeek = prev[3];
  $('weekCard').innerHTML = `
    <div class="weektitle"><h2>Cette semaine</h2><span>depuis lundi ${fmtDate(wk, { day: 'numeric', month: 'short' })}</span></div>
    <div class="ring"><svg viewBox="0 0 132 132"><circle class="track" cx="66" cy="66" r="${R}"/><circle class="fill" cx="66" cy="66" r="${R}" stroke-dasharray="${C}" stroke-dashoffset="${C * (1 - (goal ? pct : (km > 0 ? 1 : 0)))}"/></svg>
      <div class="center"><b>${fr(km, 1)}</b><small>${goal ? `/ ${fr(goal, 0)} km` : 'km'}</small></div></div>
    <div class="weekstats">
      <div class="ws"><label>Sorties</label><b>${runs.length}</b><small>${lastWeek ? `${lastWeek.runs.length} la semaine passée` : ''}</small></div>
      <div class="ws"><label>Temps</label><b>${fmtDur(sum(runs.map(a => a.duree_secondes)))}</b><small>${lastWeek ? fmtDur(lastWeek.dur) + ' la semaine passée' : ''}</small></div>
      <div class="ws"><label>vs 4 sem.</label><b class="${prevAvg ? (km >= prevAvg ? 'good' : '') : ''}">${prevAvg ? signed((km - prevAvg) / prevAvg * 100, 0, ' %') : '—'}</b><small>${prevAvg ? `moyenne ${fr(prevAvg, 1)} km` : 'pas assez d’historique'}</small></div>
    </div>`;
}
function renderLastCard() {
  const a = RUNS[RUNS.length - 1]; const box = $('lastCard');
  if (!a) { box.innerHTML = '<h2>Dernière sortie</h2><p class="muted">Aucune sortie de course reconnue pour l’instant.</p>'; return; }
  const days = Math.floor((startOfDay(NOW) - startOfDay(a._d)) / DAY);
  box.innerHTML = '';
  box.append(el('div', { html: `<h2>Dernière sortie</h2><div class="when">${esc(runTitle(a))} · ${esc(fmtDate(a._d, { weekday: 'long', day: 'numeric', month: 'long' }))}${days === 0 ? ' · aujourd’hui' : days === 1 ? ' · hier' : days < 0 ? '' : ` · il y a ${days} j`}</div>
    <div class="big">${fmtKm(a.distance_metres)}<small>km</small></div>
    <div class="row"><div><b>${fmtDur(a.duree_secondes)}</b> <span>durée</span></div><div><b>${fmtPace(a.allure_moyenne_sec_km)}</b> <span>/km</span></div>${a.fc_moyenne_bpm ? `<div><b>${Math.round(a.fc_moyenne_bpm)}</b> <span>bpm</span></div>` : ''}${a.denivele_positif_metres != null ? `<div><b>${fr(a.denivele_positif_metres)}</b> <span>m D+</span></div>` : ''}</div>
    ${runVerdict(a) ? `<div class="verdict v-${runVerdict(a).k}">${verdictPill(a)}<span>${runVerdict(a).text}</span></div>` : ''}
    ${a._prs?.length ? `<div class="row">${a._prs.map(n => `<span class="pill pr">★ Record ${esc(n)}</span>`).join(' ')}</div>` : ''}` }), thumb(a));
  box.onclick = () => { location.hash = `sortie/${a.id}`; };
}
// meilleur effort récent (≥ 3 km) ramené à 10 km : base des prédictions de Riegel
function riegelRef() {
  let ref = null;
  for (const a of RUNS.filter(a => (NOW - a._d) < 120 * DAY)) for (const e of (a.meilleurs_efforts || [])) if (e.distance_metres >= 3000) { const eq = e.duree_secondes * Math.pow(10000 / e.distance_metres, 1.06); if (!ref || eq < ref.eq) ref = { ...e, eq, run: a }; }
  return ref;
}
const parseClock = s => { const p = String(s || '').trim().split(':').map(Number); if (!p.length || p.some(x => !Number.isFinite(x) || x < 0)) return null; return p.length === 3 ? p[0] * 3600 + p[1] * 60 + p[2] : p.length === 2 ? p[0] * 60 + p[1] : null; };
function renderGoalCard() {
  const box = $('goalCard'); const g = S.objectif_course;
  if (!g || !g.date || !g.distance_metres) { box.innerHTML = `<div class="goalempty"><span>🎯 Pas encore d’objectif de course.</span><a class="btn" href="#reglages">Fixer un objectif</a></div>`; return; }
  const date = localDay(g.date); const days = Math.round((startOfDay(date) - startOfDay(NOW)) / DAY);
  const target = num(g.temps_vise_secondes); const km = g.distance_metres / 1000; const kmTxt = fr(km, km % 1 ? 1 : 0);
  const ref = riegelRef(); const pred = ref ? ref.duree_secondes * Math.pow(g.distance_metres / ref.distance_metres, 1.06) : null;
  const longest = Math.max(0, ...RUNS.filter(a => (NOW - a._d) < 42 * DAY).map(a => a.distance_metres || 0));
  const avgKm = mean(weeklySeries(4).map(w => w.km));
  const gap = pred && target ? pred - target : null; const dateTxt = fmtDate(date, { day: 'numeric', month: 'long', year: 'numeric' });
  const cells = [
    ['Échéance', days > 0 ? `J−${days}` : days === 0 ? 'Aujourd’hui' : 'Passée', days > 0 ? `${Math.floor(days / 7)} semaine${days >= 14 ? 's' : ''} · ${dateTxt}` : dateTxt],
    ['Objectif', target ? fmtClock(target) : `${kmTxt} km`, target ? `${fmtPace(target / km, true)} sur ${kmTxt} km` : 'terminer la distance'],
    ['Prédiction actuelle', pred ? fmtClock(pred) : '—', pred ? (gap != null ? (gap <= 0 ? `${fmtClock(-gap)} d’avance sur l’objectif` : `${fmtClock(gap)} à gagner`) : `${fmtPace(pred / km, true)} (Riegel)`) : 'il faut un effort récent de 3 km'],
    ['Sortie la plus longue', longest ? `${fmtKm(longest)} km` : '—', `${Math.round(clamp(longest / g.distance_metres, 0, 9.99) * 100)} % de la distance · 6 dernières semaines`],
    ['Volume moyen', `${fr(avgKm || 0, 1)} km`, 'par semaine sur 4 semaines'],
  ];
  box.innerHTML = `<div class="goalhead"><div><div class="eyebrow">Objectif de course</div><h2>${esc(g.nom || `${kmTxt} km`)}</h2></div><a class="btn" href="#reglages">Modifier</a></div><div class="pred">${cells.map(([l, v, sub]) => `<div><label>${l}</label><b>${v}</b><small>${esc(sub)}</small></div>`).join('')}</div>${pred ? `<p class="program-muted">Prédiction : formule de Riegel à partir de ton ${esc(ref.nom)} en ${fmtClock(ref.duree_secondes)} du ${fmtDate(ref.run._d, { day: 'numeric', month: 'short' })}. Elle suppose un entraînement adapté à la distance : plus la course est longue par rapport à tes sorties, plus elle est optimiste.</p>` : ''}`;
}
function renderGoalForm() {
  const f = $('goalForm'); const g = S.objectif_course || {};
  const presets = [[5000, '5 km'], [10000, '10 km'], [21097.5, 'Semi-marathon'], [42195, 'Marathon']];
  const isPreset = presets.some(([d]) => d === g.distance_metres);
  f.innerHTML = `<div class="f"><label for="g_nom">Nom de la course</label><input id="g_nom" name="nom" maxlength="80" value="${esc(g.nom || '')}" placeholder="10 km de…"><small>Optionnel.</small></div>
    <div class="f"><label for="g_date">Date</label><input id="g_date" name="date" type="date" value="${esc(g.date || '')}" required><small>Sert au compte à rebours.</small></div>
    <div class="f"><label for="g_dist">Distance</label><select id="g_dist" name="dist">${presets.map(([d, n]) => `<option value="${d}"${d === g.distance_metres ? ' selected' : ''}>${n}</option>`).join('')}<option value="autre"${g.distance_metres && !isPreset ? ' selected' : ''}>Autre (km ci-contre)</option></select><small>&nbsp;</small></div>
    <div class="f"><label for="g_km">Distance libre (km)</label><input id="g_km" name="km" type="number" min="1" max="200" step="0.1" value="${g.distance_metres && !isPreset ? g.distance_metres / 1000 : ''}"><small>Seulement si « Autre ».</small></div>
    <div class="f"><label for="g_temps">Temps visé</label><input id="g_temps" name="temps" value="${g.temps_vise_secondes ? fmtClock(g.temps_vise_secondes) : ''}" placeholder="55:00 ou 1:59:00"><small>Optionnel : mm:ss ou h:mm:ss.</small></div>
    <div class="fbtns"><button class="btn primary" type="submit">Enregistrer l’objectif</button>${g.date ? '<button class="btn danger" type="button" id="goalDelete">Supprimer</button>' : ''}</div>`;
  f.onsubmit = e => {
    e.preventDefault(); const fd = new FormData(f); const date = fd.get('date');
    const dist = fd.get('dist') === 'autre' ? Number(fd.get('km')) * 1000 : Number(fd.get('dist'));
    if (!validDayKey(date)) return toast('Indique la date de la course.');
    if (!Number.isFinite(dist) || dist < 1000) return toast('Indique la distance.');
    const temps = String(fd.get('temps') || '').trim(); const t = temps ? parseClock(temps) : null;
    if (temps && !t) return toast('Temps visé illisible : écris 55:00 ou 1:59:00.');
    saveSettings({ objectif_course: { nom: String(fd.get('nom') || '').trim().slice(0, 80) || null, date, distance_metres: dist, temps_vise_secondes: t } }); toast('Objectif enregistré.');
  };
  if ($('goalDelete')) $('goalDelete').onclick = () => { saveSettings({ objectif_course: null }); toast('Objectif supprimé.'); };
}
function renderKpis() {
  const cur = runsInPeriod(0), prev = runsInPeriod(1); const all = state.period === 'all';
  const agg = list => { const dist = sum(list.map(a => a.distance_metres)), dur = sum(list.map(a => a.duree_secondes)); const hrRuns = list.filter(a => a.fc_moyenne_bpm); return { n: list.length, dist, dur, pace: dist && dur ? dur / (dist / 1000) : null, elev: list.some(a => a.denivele_positif_metres != null) ? sum(list.map(a => a.denivele_positif_metres)) : null, hr: hrRuns.length ? sum(hrRuns.map(a => a.fc_moyenne_bpm * a.duree_secondes)) / sum(hrRuns.map(a => a.duree_secondes)) : null, cad: mean(list.map(a => num(a.cadence_moyenne_pas_min))) }; };
  const A = agg(cur), B = agg(prev);
  const delta = (a, b, fmt, lowerIsBetter = false, suffix = '') => { if (all || b == null || a == null || !prev.length) return `<div class="delta neutral">${all ? 'sur tout l’historique' : 'période précédente sans sortie'}</div>`; const d = a - b; const txt = fmt(Math.abs(d)); const zero = d === 0 || /^[0:,.\s]*$/.test(txt) || txt === '0 s'; const cls = zero ? 'neutral' : (d > 0) !== lowerIsBetter ? 'up' : 'down'; return `<div class="delta ${cls}">${zero ? '= stable' : `${d > 0 ? '▲' : '▼'} ${txt}${suffix}`} <span class="muted">vs période préc.</span></div>`; };
  const tiles = [
    ['Sorties', `${A.n}`, '', delta(A.n, B.n, v => fr(v))],
    ['Distance', fmtKm(A.dist), 'km', delta(A.dist, B.dist, v => fmtKm(v), false, ' km')],
    ['Temps de course', fmtDur(A.dur), '', delta(A.dur, B.dur, v => fmtDur(v))],
    ['Allure moyenne', fmtPace(A.pace), '/km', delta(A.pace, B.pace, v => fmtPace(v), true, ' /km').replace(/delta (up|down)/, 'delta neutral')],
    ['Dénivelé positif', A.elev == null ? '—' : fr(A.elev), A.elev == null ? '' : 'm', delta(A.elev, B.elev, v => fr(v), false, ' m')],
    ['FC moyenne', A.hr ? fr(A.hr) : '—', A.hr ? 'bpm' : '', A.hr ? delta(A.hr, B.hr, v => fr(v), true, ' bpm') : '<div class="delta neutral">pas de cardio sur la période</div>'],
  ];
  $('kpis').innerHTML = tiles.map(([l, v, u, d], i) => `<div class="card kpi${i >= 4 ? ' adv' : ''}"><label>${l}</label><b>${v}${u ? `<small>${u}</small>` : ''}</b>${d}</div>`).join('');
}
function renderWeekly() {
  const d = periodDays(); const n = d ? clamp(Math.ceil(d / 7), 12, 52) : clamp(Math.ceil((NOW - (RUNS[0]?._d || NOW)) / (7 * DAY)) + 1, 12, 52);
  const weeks = weeklySeries(n);
  const avg = weeks.map((w, i) => i >= 3 ? mean(weeks.slice(i - 3, i + 1).map(x => x.km)) : null);
  legend($('weeklyLegend'), [[cssVar('--s-pace'), 'km / semaine'], [cssVar('--s-form'), 'moyenne 4 sem.', true]]);
  barChart($('weeklyChart'), weeks.map((w, i) => ({ v: w.km, label: fmtDate(w.w, { day: 'numeric', month: 'short' }), w, dim: i === weeks.length - 1 && false })), { avgLine: avg, unit: ' km', tipFn: w => `<b>Semaine du ${esc(w.label)}</b><div>${fr(w.v, 1)} km · ${w.w.runs.length} sortie${w.w.runs.length > 1 ? 's' : ''} · ${fmtDur(w.w.dur)}</div>${w.w.runs.map(a => `<div class="k">${esc(fmtDate(a._d, { weekday: 'short' }))} ${fmtKm(a.distance_metres)} km · ${fmtPace(a.allure_moyenne_sec_km)}</div>`).join('')}` });
}
function dailyLoad(days) {
  const start = addDays(startOfDay(NOW), -days + 1); const arr = [];
  const byDay = {}; for (const a of RUNS) { const k = dayKey(a._d); byDay[k] = (byDay[k] || 0) + a._load; }
  // on démarre le modèle au premier jour d'historique pour que CTL/ATL soient déjà "chauds"
  const first = RUNS.length ? startOfDay(RUNS[0]._d) : start;
  let ctl = 0, atl = 0; const kc = 1 - Math.exp(-1 / 42), ka = 1 - Math.exp(-1 / 7);
  for (let d = new Date(Math.min(first, start)); d <= NOW; d = addDays(d, 1)) {
    const L = byDay[dayKey(d)] || 0; const tsb = ctl - atl; ctl += (L - ctl) * kc; atl += (L - atl) * ka;
    if (d >= start) arr.push({ d, L, ctl, atl, tsb });
  }
  return arr;
}
function renderLoad() {
  const d = periodDays(); const days = d ? clamp(d, 90, 365) : clamp(Math.ceil((NOW - (RUNS[0]?._d || NOW)) / DAY) + 1, 90, 365);
  const data = dailyLoad(days); const est = RUNS.some(a => a._loadEst);
  $('loadHint').textContent = `Charge estimée${est ? ' (sans FC sur certaines sorties : durée seule)' : ''} : condition (42 j), fatigue (7 j), fraîcheur = condition − fatigue. FC max ${HR.max ? HR.max + (HR.maxEst ? ' estimée' : '') : 'inconnue'}.`;
  legend($('loadLegend'), [[cssVar('--s-load'), 'Condition', true], [cssVar('--s-gap'), 'Fatigue', true], [cssVar('--s-pace'), 'Fraîcheur', true]]);
  if (!RUNS.length) return empty($('loadChart'), 'Pas encore de données.');
  const lbl = []; let lastM = -1; for (const p of data) if (p.d.getMonth() !== lastM && p.d.getDate() <= 7) { lastM = p.d.getMonth(); lbl.push({ x: +p.d, text: fmtDate(p.d, { month: 'short' }) }); }
  if (lbl.length > 8) lbl.splice(0, lbl.length, ...lbl.filter((_, i) => i % 2 === 0));
  const serie = (k, color) => ({ label: k, color, pts: data.map(p => ({ x: +p.d, y: p[k], p })), dots: false });
  lineChart($('loadChart'), [serie('ctl', cssVar('--s-load')), serie('atl', cssVar('--s-gap')), serie('tsb', cssVar('--s-pace'))], { yFmt: v => fr(v), xLabels: lbl, tipFn: (pt) => `<b>${esc(fmtDate(pt.p.d, { weekday: 'short', day: 'numeric', month: 'short' }))}</b><div class="row"><span>Condition</span><span>${fr(pt.p.ctl)}</span></div><div class="row"><span>Fatigue</span><span>${fr(pt.p.atl)}</span></div><div class="row"><span>Fraîcheur</span><span>${signed(pt.p.tsb)}</span></div>${pt.p.L ? `<div class="k">charge du jour ${fr(pt.p.L)}</div>` : ''}` });
  const last = data[data.length - 1];
  const acute = sum(data.slice(-7).map(p => p.L)), chronic = sum(data.slice(-28).map(p => p.L)) / 4; const acwr = chronic ? acute / chronic : null;
  const tsbTag = last.tsb > 15 ? 'reposé' : last.tsb > -10 ? 'équilibré' : last.tsb > -25 ? 'fatigué' : 'très fatigué';
  $('loadNow').innerHTML = `<div>Condition <b>${fr(last.ctl)}</b></div><div>Fatigue <b>${fr(last.atl)}</b></div><div>Fraîcheur <b>${signed(last.tsb)}</b><span class="tag">${tsbTag}</span></div><div title="Charge des 7 derniers jours rapportée à la moyenne hebdo des 28 derniers jours">Ratio aigu/chronique <b>${acwr == null ? '—' : fr(acwr, 2)}</b>${acwr != null ? `<span class="tag">${acwr < 0.8 ? 'en retrait' : acwr <= 1.3 ? 'zone prudente' : acwr <= 1.5 ? 'hausse rapide' : 'hausse très rapide'}</span>` : ''}</div>`;
}
function renderCalendar() {
  const d = periodDays(); const n = Math.min(52, Math.max(26, d ? Math.ceil(d / 7) : 52));
  const container = $('calendarChart'); const fit = Math.floor(((container.clientWidth || 600) - 30) / 12);
  calendarChart(container, Math.min(n, Math.max(16, fit)));
  // séries
  const weeks = weeklySeries(104); let cur = 0, best = 0, run = 0;
  for (const w of weeks) { run = w.runs.length ? run + 1 : 0; best = Math.max(best, run); }
  for (let i = weeks.length - 1; i >= 0; i--) { if (weeks[i].runs.length) cur++; else if (i === weeks.length - 1) continue; else break; }
  const last = RUNS[RUNS.length - 1]; const since = last ? Math.floor((startOfDay(NOW) - startOfDay(last._d)) / DAY) : null;
  const active = new Set(RUNS.map(a => dayKey(a._d))).size;
  $('streaks').innerHTML = `<div><b>${cur}</b> semaine${cur > 1 ? 's' : ''} d’affilée avec au moins une sortie</div><div>record <b>${best}</b></div><div><b>${active}</b> jours de course au total</div>${since != null ? `<div>dernière sortie <b>${since === 0 ? 'aujourd’hui' : since < 0 ? 'à venir' : `il y a ${since} j`}</b></div>` : ''}`;
  // distribution des distances sur la période
  const list = runsInPeriod(0).filter(a => a.distance_metres); const box = $('distChart');
  if (list.length < 2) { box.innerHTML = ''; return; }
  const maxKm = Math.ceil(Math.max(...list.map(a => a.distance_metres)) / 1000); const step = maxKm > 24 ? 5 : maxKm > 12 ? 2 : 1;
  const buckets = []; for (let k = 0; k < maxKm; k += step) buckets.push({ from: k, to: k + step, n: 0 });
  for (const a of list) { const b = buckets[Math.min(buckets.length - 1, Math.floor(a.distance_metres / 1000 / step))]; b.n++; }
  barChart(box, buckets.map(b => ({ v: b.n, label: step === 1 ? `${b.from}–${b.to} km` : `${b.from}–${b.to}`, b })), { fmt: v => fr(v), tipFn: d => `<b>${d.b.from}–${d.b.to} km</b><div>${d.v} sortie${d.v > 1 ? 's' : ''}</div>`, color: '--s-load', h: 150 });
}
function renderCoach() {
  const facts = []; const add = (icon, html, cls = '') => facts.push({ icon, html, cls });
  const weeks = weeklySeries(5); const thisW = weeks[4], prev4 = weeks.slice(0, 4).filter(w => w.runs.length); const prevAvg = prev4.length ? mean(prev4.map(w => w.km)) : null;
  const lastFull = weeks[3];
  if (prevAvg && lastFull.runs.length) { const pct = (lastFull.km - mean(weeks.slice(0, 3).map(w => w.km))) / Math.max(1, mean(weeks.slice(0, 3).map(w => w.km))) * 100; if (Number.isFinite(pct)) add(pct > 15 ? '⚠️' : '📈', `Semaine passée : <b>${fr(lastFull.km, 1)} km</b>, soit ${signed(pct, 0, ' %')} par rapport aux trois semaines précédentes.${pct > 15 ? ' C’est au-dessus de la hausse de ~10 % par semaine souvent conseillée aux débutants : surveille les sensations.' : pct < -30 ? ' Semaine allégée.' : ' Progression mesurée.'}`, pct > 15 ? 'warn' : ''); }
  const cur = runsInPeriod(0);
  if (cur.length) {
    const z = cur.reduce((acc, a) => a._zones ? acc.map((v, i) => v + a._zones[i]) : acc, [0, 0, 0, 0, 0]); const tot = sum(z);
    if (tot > 0) { const easy = (z[0] + z[1]) / tot * 100; add(easy >= 70 ? '✅' : '🫀', `Sur ${periodLabel()}, <b>${fr(easy)} %</b> de ton temps de course est en zones 1–2 (facile).${easy >= 70 ? ' Bonne base : l’endurance se construit surtout à basse intensité.' : ' Beaucoup de coureurs progressent mieux avec ~80 % de temps facile : essaie de ralentir les sorties « tranquilles ».'}`, easy >= 70 ? 'good' : ''); }
    const longest = cur.slice().sort((a, b) => b.distance_metres - a.distance_metres)[0];
    if (longest && weeks[3].km > 0) { const share = longest.distance_metres / 1000 / Math.max(weeks[3].km, weeks[4].km) * 100; add('🏃', `Sortie la plus longue de la période : <b>${fmtKm(longest.distance_metres)} km</b> le ${fmtDate(longest._d, { day: 'numeric', month: 'long' })}${share > 50 ? ' — elle pèse plus de la moitié de ta semaine, un volume plus réparti réduit le risque de blessure.' : '.'}`); }
    const cadRuns = cur.filter(a => a.cadence_moyenne_pas_min), pr = runsInPeriod(1).filter(a => a.cadence_moyenne_pas_min);
    if (cadRuns.length) { const c = mean(cadRuns.map(a => a.cadence_moyenne_pas_min)), p = pr.length ? mean(pr.map(a => a.cadence_moyenne_pas_min)) : null; add('👟', `Cadence moyenne <b>${fr(c)} pas/min</b>${p ? ` (${signed(c - p, 0)} vs période précédente)` : ''}.${c < 160 ? ' Des pas un peu plus courts et plus fréquents (vers 165–175) réduisent souvent les chocs.' : c >= 170 ? ' Cadence déjà élevée, rien à changer.' : ''}`); }
    const efs = cur.filter(a => a.facteur_efficacite), efp = runsInPeriod(1).filter(a => a.facteur_efficacite);
    if (efs.length >= 3 && efp.length >= 3 && state.period !== 'all') { const e1 = mean(efs.map(a => a.facteur_efficacite)), e0 = mean(efp.map(a => a.facteur_efficacite)); const pct = (e1 - e0) / e0 * 100; add(pct > 1 ? '💚' : '🔁', pct > 1 ? `Pour un même effort cardiaque, tu avances <b>${fr(pct, 1)} % plus vite</b> que sur la période précédente : tu progresses.` : pct < -3 ? `Pour un même effort cardiaque, tu avances <b>${fr(-pct, 1)} % moins vite</b> que sur la période précédente : fatigue, chaleur ou sorties plus dures peuvent l’expliquer.` : `Ton efficacité (vitesse pour un même effort cardiaque) est stable par rapport à la période précédente.`, pct > 1 ? 'good' : ''); }
    const drifts = cur.map(a => a.derive_cardiaque_pct).filter(Number.isFinite);
    if (drifts.length >= 2) { const m = mean(drifts); add('📉', `Dérive cardiaque moyenne <b>${fr(m, 1)} %</b> sur les sorties longues.${m < 5 ? ' Sous 5 % : ton allure facile est bien calibrée.' : ' Au-dessus de 5 % : hydratation, chaleur ou allure un peu trop rapide en début de sortie.'}`); }
  } else add('🗓️', `Aucune sortie sur ${periodLabel()}. Élargis la période ou lance une synchronisation.`);
  // sortie longue : saut par rapport au maximum des six semaines précédentes
  const lastRun = RUNS[RUNS.length - 1];
  if (lastRun && (NOW - lastRun._d) < 14 * DAY) { const before = RUNS.filter(a => a._d < lastRun._d && (lastRun._d - a._d) < 42 * DAY); const prevMax = Math.max(0, ...before.map(a => a.distance_metres || 0)); if (prevMax > 0 && lastRun.distance_metres > prevMax * 1.3) add('⚠️', `Ta dernière sortie (<b>${fmtKm(lastRun.distance_metres)} km</b>) dépasse de ${Math.round((lastRun.distance_metres / prevMax - 1) * 100)} % ta plus longue des six semaines précédentes (${fmtKm(prevMax)} km). Allonger de 10 à 15 % à la fois laisse aux tendons le temps de suivre.`, 'warn'); }
  const walked = cur.filter(a => a.marche_secondes >= 60 && a.duree_secondes);
  if (walked.length) add('🚶', `<b>${walked.length}</b> sortie${walked.length > 1 ? 's' : ''} sur ${cur.length} avec des passages marchés (${fmtDur(sum(walked.map(a => a.marche_secondes)))} au total). Alterner course et marche est une bonne façon d’allonger sans monter en intensité.`);
  // récupération : sommeil et FC de repos nocturne
  const hd = healthDays(28); const nights7 = hd.slice(-7).map(d => d.v.sommeil?.sommeil_secondes).filter(Number.isFinite);
  if (nights7.length >= 3) { const m = mean(nights7) / 3600; add(m >= 7 ? '😴' : '🛌', `Sommeil moyen <b>${fmtHM(m * 3600)}</b> sur tes ${nights7.length} dernières nuits enregistrées.${m < 6.5 ? ' C’est court : la récupération (et la progression) se fait surtout en dormant.' : ''}`, m < 6 ? 'warn' : ''); }
  const rhr = hd.map(d => d.v.fc_repos_nuit_bpm).filter(Number.isFinite);
  if (rhr.length >= 10) { const recent = mean(rhr.slice(-3)), base = mean(rhr.slice(0, -3)); const diff = recent - base; add(diff >= 4 ? '⚠️' : '🫀', `FC de repos nocturne <b>${fr(recent)} bpm</b> sur les 3 dernières nuits (${signed(diff, 1, ' bpm')} vs tes nuits précédentes).${diff >= 4 ? ' Une hausse durable signale souvent fatigue, stress ou début de maladie : lève le pied.' : diff <= -2 ? ' En baisse : bon signe d’adaptation.' : ''}`, diff >= 4 ? 'warn' : ''); }
  const last = RUNS[RUNS.length - 1]; if (last) { const since = Math.floor((startOfDay(NOW) - startOfDay(last._d)) / DAY); if (since >= 5) add('⏳', `${since} jours sans courir. Reprendre en douceur : la condition baisse lentement, mais les tendons aiment la régularité.`); }
  // l'essentiel d'abord : alertes, puis bonnes nouvelles, puis le reste ; trois lignes visibles, le reste replié
  const rank = f => f.cls === 'warn' ? 0 : f.cls === 'good' ? 1 : 2; const ordered = facts.map((f, i) => ({ f, i })).sort((a, b) => rank(a.f) - rank(b.f) || a.i - b.i).map(x => x.f);
  const li = f => `<li class="${f.cls}"><i>${f.icon}</i><div>${f.html}</div></li>`;
  $('coachFacts').innerHTML = ordered.slice(0, 3).map(li).join('') || '<li><i>🙂</i><div>Rien à signaler.</div></li>';
  const more = $('moreFacts'); more.hidden = ordered.length <= 3; more.open = false;
  more.innerHTML = ordered.length > 3 ? `<summary>${ordered.length - 3} autre${ordered.length - 3 > 1 ? 's' : ''} observation${ordered.length - 3 > 1 ? 's' : ''}</summary><ul class="facts">${ordered.slice(3).map(li).join('')}</ul>` : '';
}

// ============================================================================ VUE : PROGRESSION
function renderProgress() {
  const row = $('periodRow2'); row.innerHTML = $('periodRow').innerHTML; row.querySelectorAll('button').forEach(b => { b.classList.toggle('on', String(b.dataset.period) === String(state.period)); b.addEventListener('click', () => setPeriod(b.dataset.period)); });
  const cur = runsInPeriod(0);
  const xl = monthLabels(cur);
  // allure par sortie
  legend($('paceLegend'), [[cssVar('--s-pace'), 'Course'], [cssVar('--s-load'), 'Trail'], [cssVar('--s-cad'), 'Tapis'], [cssVar('--ink-2'), 'médiane mensuelle', true]]);
  const withPace = cur.filter(a => a.allure_moyenne_sec_km);
  if (!withPace.length) empty($('paceChart'), 'Pas de sortie avec allure sur la période.');
  else {
    const byType = {}; for (const a of withPace) (byType[a.type?.includes('trail') ? 'trail' : a.type?.includes('treadmill') ? 'tapis' : 'course'] = byType[a.type?.includes('trail') ? 'trail' : a.type?.includes('treadmill') ? 'tapis' : 'course'] || []).push(a);
    const colors = { course: cssVar('--s-pace'), trail: cssVar('--s-load'), tapis: cssVar('--s-cad') };
    const series = Object.entries(byType).map(([k, list]) => ({ label: k, color: colors[k], noLine: true, r: p => clamp(3 + (p.a.distance_metres || 0) / 2500, 3.5, 9), pts: list.map(a => ({ x: +a._d, y: a.allure_moyenne_sec_km, a })) }));
    const months = {}; for (const a of withPace) (months[monthKey(a._d)] = months[monthKey(a._d)] || []).push(a.allure_moyenne_sec_km);
    const med = Object.entries(months).sort().map(([k, v]) => ({ x: +new Date(k + '-15'), y: median(v) }));
    if (med.length >= 2) series.push({ label: 'médiane', color: cssVar('--ink-2'), dots: false, dash: '4 4', pts: med });
    lineChart($('paceChart'), series, { invert: true, yFmt: v => fmtPace(v), xLabels: xl, tipFn: (pt, s) => pt.a ? runTip(pt.a) : `<b>Médiane ${esc(fmtDate(new Date(pt.x), { month: 'long', year: 'numeric' }))}</b><div>${fmtPace(pt.y, true)}</div>` });
  }
  // efficacité aérobie
  const ef = cur.filter(a => a.facteur_efficacite && !a.type?.includes('trail'));
  if (ef.length < 2) empty($('efChart'), 'Il faut des sorties avec fréquence cardiaque pour mesurer l’efficacité aérobie.');
  else lineChart($('efChart'), [{ label: 'EF', color: cssVar('--s-hr'), pts: ef.map(a => ({ x: +a._d, y: a.facteur_efficacite, a })), dots: true, r: () => 4 }, trendSeries(ef.map(a => ({ x: +a._d, y: a.facteur_efficacite })))].filter(Boolean), { yFmt: v => fr(v, 2), xLabels: xl, tipFn: pt => pt.a ? runTip(pt.a) + `<div class="row"><span>Efficacité</span><span>${fr(pt.a.facteur_efficacite, 2)}</span></div>` : `<div>tendance ${fr(pt.y, 2)}</div>` });
  // zones par semaine
  const d = periodDays(); const nW = d ? clamp(Math.ceil(d / 7), 8, 26) : clamp(Math.ceil((NOW - (RUNS[0]?._d || NOW)) / (7 * DAY)) + 1, 8, 26);
  const zc = [1, 2, 3, 4, 5].map(i => cssVar(`--z${i}`));
  legend($('zonesLegend'), zc.map((c, i) => [c, `Z${i + 1}`]));
  $('zonesHint').textContent = HR.bounds ? `Par semaine. Zones calculées sur ${HR.method === 'seuil' ? 'la FC seuil' : HR.method === 'karvonen' ? 'la réserve cardiaque' : 'la FC max'} ${HR.method === 'seuil' ? HR.lthr : HR.max}${HR.maxEst ? ' (estimée)' : ''}. Les sorties faciles (Z1–Z2) devraient dominer.` : 'Renseigne ta FC max (ou ton année de naissance) dans Réglages pour activer les zones.';
  stackedChart($('zonesChart'), weeklySeries(nW).map(w => ({ ...w, label: fmtDate(w.w, { day: 'numeric', month: 'short' }) })), zc, ZONE_NAMES);
  // cadence
  const cad = cur.filter(a => a.cadence_moyenne_pas_min);
  if (cad.length < 2) empty($('cadenceChart'), 'Pas de cadence dans tes fichiers sur la période.');
  else lineChart($('cadenceChart'), [{ label: 'Cadence', color: cssVar('--s-cad'), pts: cad.map(a => ({ x: +a._d, y: a.cadence_moyenne_pas_min, a })), r: () => 4 }, trendSeries(cad.map(a => ({ x: +a._d, y: a.cadence_moyenne_pas_min })))].filter(Boolean), { yFmt: v => fr(v), xLabels: xl, tipFn: pt => pt.a ? runTip(pt.a) + `<div class="row"><span>Cadence</span><span>${fr(pt.a.cadence_moyenne_pas_min)} pas/min</span></div>` : `<div>tendance ${fr(pt.y)}</div>` });
  renderMonthTable(); renderHabits(cur);
}
function renderSante() { renderHealth(); }
// ---------------------------------------------------------------------------- santé (Health Sync : sommeil, FC, pas, VO2max)
const HEALTH = DB.sante || {};
const fmtHM = s => { if (s == null) return '—'; const m = Math.round(s / 60); return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')}`; };
function healthDays(n) { const out = []; for (let i = n - 1; i >= 0; i--) { const d = addDays(startOfDay(NOW), -i); const v = HEALTH[dayKey(d)]; if (v) out.push({ d, k: dayKey(d), v }); } return out; }
function renderHealth() {
  const d = periodDays(); const n = d ? clamp(d, 28, 365) : 365; const days = healthDays(n);
  const runDays = new Set(RUNS.map(a => dayKey(a._d)));
  const lbl = list => { const out = []; let lm = -1; for (const p of list) if (p.d.getMonth() !== lm) { lm = p.d.getMonth(); out.push({ x: +p.d, text: fmtDate(p.d, { month: 'short' }), anchor: 'start' }); } return out; };
  // FC de repos nocturne
  const rhr = days.filter(p => Number.isFinite(p.v.fc_repos_nuit_bpm));
  if (rhr.length < 3) empty($('rhrChart'), 'Pas encore assez de nuits avec fréquence cardiaque (montre portée la nuit).');
  else lineChart($('rhrChart'), [{ label: 'FC nocturne', color: cssVar('--s-hr'), pts: rhr.map(p => ({ x: +p.d, y: p.v.fc_repos_nuit_bpm, p })), r: p => runDays.has(p.p.k) ? 5 : 3 }, trendSeries(rhr.map(p => ({ x: +p.d, y: p.v.fc_repos_nuit_bpm })))].filter(Boolean), { yFmt: v => fr(v), xLabels: lbl(rhr), tipFn: pt => pt.p ? `<b>${esc(fmtDate(pt.p.d, { weekday: 'short', day: 'numeric', month: 'short' }))}</b><div class="row"><span>FC moyenne pendant le sommeil</span><span>${fr(pt.p.v.fc_repos_nuit_bpm, 1)} bpm</span></div>${pt.p.v.fc_basse_10min_bpm ? `<div class="row"><span>Plus bas sur 10 min</span><span>${fr(pt.p.v.fc_basse_10min_bpm, 1)} bpm</span></div>` : ''}${runDays.has(pt.p.k) ? '<div class="k">jour de course</div>' : ''}` : `<div>tendance ${fr(pt.y, 1)} bpm</div>` });
  // sommeil
  const nights = days.filter(p => p.v.sommeil);
  if (nights.length < 2) empty($('sleepChart'), 'Pas encore de nuits enregistrées.');
  else { const avg = nights.map((p, i) => i >= 6 ? mean(nights.slice(i - 6, i + 1).map(x => x.v.sommeil.sommeil_secondes / 3600)) : null); legend($('sleepLegend'), [[cssVar('--s-alt'), 'heures de sommeil'], [cssVar('--s-form'), 'moyenne 7 nuits', true]]); barChart($('sleepChart'), nights.map(p => ({ v: p.v.sommeil.sommeil_secondes / 3600, label: fmtDate(p.d, { day: 'numeric', month: 'short' }), p })), { avgLine: avg, color: '--s-alt', fmt: v => fr(v, 1), tipFn: x => { const sl = x.p.v.sommeil; return `<b>Nuit du ${esc(fmtDate(addDays(x.p.d, -1), { weekday: 'short', day: 'numeric' }))} au ${esc(fmtDate(x.p.d, { weekday: 'short', day: 'numeric', month: 'short' }))}</b><div class="row"><span>Sommeil</span><span>${fmtHM(sl.sommeil_secondes)}</span></div><div class="row"><span>Coucher → lever</span><span>${esc(sl.debut.slice(11))} → ${esc(sl.fin.slice(11))}</span></div><div class="row"><span>Profond</span><span>${fmtHM(sl.profond_secondes)}</span></div><div class="row"><span>Paradoxal</span><span>${fmtHM(sl.paradoxal_secondes)}</span></div><div class="row"><span>Éveils</span><span>${fmtHM(sl.eveil_secondes)}</span></div>${runDays.has(x.p.k) ? '<div class="k">suivie d’une sortie</div>' : ''}`; } }); }
  // pas
  const steps = days.filter(p => Number.isFinite(p.v.pas));
  if (steps.length < 2) empty($('stepsChart'), 'Pas encore de données de pas.');
  else barChart($('stepsChart'), steps.map(p => ({ v: p.v.pas, label: fmtDate(p.d, { day: 'numeric', month: 'short' }), p })), { color: '--s-cad', fmt: v => fr(v), tipFn: x => `<b>${esc(fmtDate(x.p.d, { weekday: 'long', day: 'numeric', month: 'long' }))}</b><div>${fr(x.v)} pas${x.p.v.calories_totales_kcal ? ` · ${fr(x.p.v.calories_totales_kcal)} kcal` : ''}</div>${runDays.has(x.p.k) ? '<div class="k">jour de course</div>' : ''}` });
  // synthèse
  const all = Object.keys(HEALTH).sort().map(k => ({ k, v: HEALTH[k] })); const lastOf = key => all.filter(x => x.v[key] != null).pop();
  const vo = lastOf('vo2max_montre'), sp = lastOf('spo2_pct'), w = lastOf('poids_kg');
  const n7 = days.slice(-7), s7 = n7.map(p => p.v.sommeil?.sommeil_secondes).filter(Number.isFinite), r7 = n7.map(p => p.v.fc_repos_nuit_bpm).filter(Number.isFinite), p7 = n7.map(p => p.v.pas).filter(Number.isFinite);
  const cells = [
    ['Sommeil (7 j)', s7.length ? fmtHM(mean(s7)) : '—', s7.length ? `${s7.length} nuit${s7.length > 1 ? 's' : ''} enregistrée${s7.length > 1 ? 's' : ''}` : 'aucune nuit'],
    ['FC nocturne (7 j)', r7.length ? `${fr(mean(r7))} bpm` : '—', S.fc_repos ? `repos déclaré ${fr(S.fc_repos)} bpm` : ''],
    ['Pas (7 j)', p7.length ? fr(mean(p7)) : '—', 'par jour en moyenne'],
    ['VO₂max montre', vo ? fr(vo.v.vo2max_montre, 1) : '—', vo ? `le ${fmtDate(localDay(vo.k), { day: 'numeric', month: 'short' })}` : 'pas encore mesurée'],
    sp ? ['SpO₂', `${fr(sp.v.spo2_pct)} %`, `le ${fmtDate(localDay(sp.k), { day: 'numeric', month: 'short' })}`] : null,
    w ? ['Poids', `${fr(w.v.poids_kg, 1)} kg`, `le ${fmtDate(localDay(w.k), { day: 'numeric', month: 'short' })}`] : null,
  ].filter(Boolean);
  $('healthSummary').innerHTML = `<div class="pred">${cells.map(([l, v, sub]) => `<div><label>${l}</label><b>${v}</b><small>${esc(sub)}</small></div>`).join('')}</div><p class="program-muted">Sommeil synchronisé via Garmin MCP ; la FC nocturne et les autres mesures de santé peuvent provenir des exports Health Sync. La FC nocturne est une moyenne pendant le sommeil ; une nuit est rattachée au jour du réveil.</p>`;
}
function trendSeries(pts) {
  if (pts.length < 4) return null; const n = pts.length; const mx = mean(pts.map(p => p.x)), my = mean(pts.map(p => p.y));
  let sxy = 0, sxx = 0; for (const p of pts) { sxy += (p.x - mx) * (p.y - my); sxx += (p.x - mx) ** 2; } if (!sxx) return null;
  const b = sxy / sxx, a = my - b * mx; const xs = pts.map(p => p.x);
  return { label: 'tendance', color: cssVar('--faint'), dots: false, dash: '4 4', pts: [{ x: Math.min(...xs), y: a + b * Math.min(...xs) }, { x: Math.max(...xs), y: a + b * Math.max(...xs) }] };
}
function monthLabels(list) { const out = []; const seen = new Set(); for (const a of list) { const k = monthKey(a._d); if (!seen.has(k)) { seen.add(k); out.push({ x: +a._d, text: fmtDate(a._d, { month: 'short' }), anchor: 'start' }); } } return out.length > 9 ? out.filter((_, i) => i % 2 === 0) : out; }
function runTip(a) { return `<b>${esc(runTitle(a))}</b><div class="k">${esc(fmtDate(a._d, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }))}</div><div class="row"><span>Distance</span><span>${fmtKm(a.distance_metres)} km</span></div><div class="row"><span>Allure</span><span>${fmtPace(a.allure_moyenne_sec_km, true)}</span></div>${a.fc_moyenne_bpm ? `<div class="row"><span>FC</span><span>${Math.round(a.fc_moyenne_bpm)} bpm</span></div>` : ''}`; }
function renderMonthTable() {
  const months = {}; for (const a of RUNS) (months[monthKey(a._d)] = months[monthKey(a._d)] || []).push(a);
  const keys = Object.keys(months).sort().reverse().slice(0, 12);
  if (!keys.length) return empty($('monthTable'), 'Pas encore de données.');
  const maxKm = Math.max(...keys.map(k => sum(months[k].map(a => a.distance_metres))));
  $('monthTable').innerHTML = `<table><thead><tr><th>Mois</th><th class="r">Sorties</th><th>Distance</th><th class="r">Temps</th><th class="r">Allure</th><th class="r">D+</th><th class="r">Max</th></tr></thead><tbody>${keys.map(k => { const l = months[k]; const dist = sum(l.map(a => a.distance_metres)), dur = sum(l.map(a => a.duree_secondes)); const longest = Math.max(...l.map(a => a.distance_metres || 0)); return `<tr><td>${esc(cap(fmtDate(new Date(k + '-15'), { month: 'long', year: 'numeric' })))}</td><td class="r">${l.length}</td><td><div class="barcell"><i style="width:${Math.max(4, dist / maxKm * 56)}px"></i>${fmtKm(dist)} km</div></td><td class="r">${fmtDur(dur)}</td><td class="r">${fmtPace(dist && dur ? dur / (dist / 1000) : null)}</td><td class="r">${l.some(a => a.denivele_positif_metres != null) ? fr(sum(l.map(a => a.denivele_positif_metres))) + ' m' : '—'}</td><td class="r">${fmtKm(longest)} km</td></tr>`; }).join('')}</tbody></table>`;
}
function renderHabits(list) {
  const container = $('habitsChart'); if (!list.length) return empty(container, 'Pas de sortie sur la période.');
  const slots = ['Nuit', 'Matin', 'Midi', 'Après-midi', 'Soir']; const slotOf = h => h < 5 ? 0 : h < 12 ? 1 : h < 14 ? 2 : h < 18 ? 3 : 4;
  const grid = Array.from({ length: 7 }, () => [0, 0, 0, 0, 0]);
  for (const a of list) grid[(a._d.getDay() + 6) % 7][slotOf(a._d.getHours())]++;
  const max = Math.max(1, ...grid.flat());
  const w = Math.max(280, container.clientWidth || 500), cw = (w - 90) / 5, ch = 26;
  container.innerHTML = ''; const s = svg('svg', { viewBox: `0 0 ${w} ${7 * (ch + 3) + 24}`, width: w });
  slots.forEach((l, j) => { const t = svg('text', { x: 90 + cw * (j + 0.5), y: 12, 'text-anchor': 'middle' }); t.textContent = l; s.appendChild(t); });
  ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche'].forEach((d, i) => {
    const t = svg('text', { x: 80, y: 24 + i * (ch + 3) + ch / 2 + 4, 'text-anchor': 'end' }); t.textContent = d; s.appendChild(t);
    grid[i].forEach((v, j) => { const lvl = v === 0 ? 0 : Math.ceil(v / max * 5); const r = svg('rect', { class: 'cell', x: 90 + cw * j + 2, y: 24 + i * (ch + 3), width: cw - 4, height: ch, fill: cssVar(`--h${lvl}`) }); r.addEventListener('pointerenter', () => { const b = r.getBoundingClientRect(); showTip(`<b>${d} ${slots[j].toLowerCase()}</b><div>${v} sortie${v > 1 ? 's' : ''}</div>`, b.left + b.width / 2, b.top); }); r.addEventListener('pointerleave', e => { if (e.pointerType !== 'touch') hideTip(); }); s.appendChild(r); if (v) { const tx = svg('text', { x: 90 + cw * (j + 0.5), y: 24 + i * (ch + 3) + ch / 2 + 4, 'text-anchor': 'middle', class: 'label', fill: lvl >= 4 ? (isDark() ? '#0b0b0b' : '#ffffff') : 'var(--ink)' }); tx.textContent = v; s.appendChild(tx); } });
  });
  container.appendChild(s);
}

// ============================================================================ VUE : SORTIES (liste)
function renderRuns() {
  document.querySelectorAll('#typeRow button').forEach(b => b.classList.toggle('on', b.dataset.type === state.type));
  const base = state.type === 'run' ? RUNS : ACT;
  const q = state.search.trim().toLowerCase();
  let list = base.filter(a => !q || [runTitle(a), typeLabel(a.type), fmtDate(a._d, { day: 'numeric', month: 'long', year: 'numeric' }), fmtKm(a.distance_metres) + ' km', ...(a._prs || [])].join(' ').toLowerCase().includes(q));
  list = list.slice().sort((a, b) => state.sort === 'distance' ? (b.distance_metres || 0) - (a.distance_metres || 0) : state.sort === 'pace' ? (a.allure_moyenne_sec_km || 1e9) - (b.allure_moyenne_sec_km || 1e9) : state.sort === 'elev' ? (b.denivele_positif_metres || 0) - (a.denivele_positif_metres || 0) : b._d - a._d);
  $('runsLead').textContent = `${list.length} activité${list.length > 1 ? 's' : ''}${state.type === 'run' ? ' de course' : ''}${q ? ` pour « ${state.search} »` : ''}.`;
  const box = $('runList'); box.innerHTML = '';
  if (!list.length) { box.innerHTML = '<div class="card panel muted">Aucune activité ne correspond.</div>'; return; }
  let lastMonth = null;
  for (const a of list) {
    if (state.sort === 'date') { const mk = monthKey(a._d); if (mk !== lastMonth) { lastMonth = mk; box.append(el('div', { class: 'monthsep' }, cap(fmtDate(a._d, { month: 'long', year: 'numeric' })))); } }
    const card = el('article', { class: 'card run', tabindex: '0', role: 'link' });
    card.append(thumb(a, 62), el('div', { html: `<h3>${esc(runTitle(a))}${a._prs?.length ? a._prs.slice(0, 2).map(n => `<span class="pill pr">★ ${esc(n)}</span>`).join('') : ''}${!a.course ? `<span class="pill type">${esc(typeLabel(a.type))}</span>` : ''}${verdictPill(a)}${noteOf(a)?.type_seance ? `<span class="pill type">${esc(SEANCES[noteOf(a).type_seance] || noteOf(a).type_seance)}</span>` : ''}${noteOf(a)?.rpe ? `<span class="pill type">effort ${noteOf(a).rpe}/10</span>` : ''}</h3><div class="meta">${esc(fmtDate(a._d, { weekday: 'long', day: 'numeric', month: 'long' }))} à ${esc(fmtDate(a._d, { hour: '2-digit', minute: '2-digit' }))}${a.appareil ? ` · ${esc(a.appareil)}` : ''}</div>
      <div class="stats"><div><b>${fmtKm(a.distance_metres)} km</b><span>distance</span></div><div><b>${fmtDur(a.duree_secondes)}</b><span>durée</span></div><div><b>${fmtPace(a.allure_moyenne_sec_km)}</b><span>/km</span></div>${a.fc_moyenne_bpm ? `<div><b>${Math.round(a.fc_moyenne_bpm)}</b><span>bpm</span></div>` : ''}${a.denivele_positif_metres != null ? `<div><b>${fr(a.denivele_positif_metres)} m</b><span>D+</span></div>` : ''}${a.cadence_moyenne_pas_min ? `<div><b>${fr(a.cadence_moyenne_pas_min)}</b><span>pas/min</span></div>` : ''}</div>` }), el('div', { class: 'chev' }, '›'));
    const go = () => { location.hash = `sortie/${a.id}`; };
    card.addEventListener('click', go); card.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
    box.append(card);
  }
}

// ============================================================================ VUE : DÉTAIL D'UNE SORTIE
function renderDetail() {
  const a = ACT.find(x => x.id === state.runId) || RUNS[RUNS.length - 1];
  const box = $('detail'); if (!a) { box.innerHTML = '<div class="card panel muted">Aucune activité.</div>'; return; }
  state.runId = a.id;
  const siblings = a.course ? RUNS : ACT; const idx = siblings.indexOf(a);
  $('prevRun').disabled = idx <= 0; $('nextRun').disabled = idx >= siblings.length - 1;
  $('prevRun').onclick = () => { location.hash = `sortie/${siblings[idx - 1].id}`; }; $('nextRun').onclick = () => { location.hash = `sortie/${siblings[idx + 1].id}`; };
  box.innerHTML = '';
  const load = a._load;
  // en-tête
  box.append(el('div', { class: 'dhead', html: `<div class="eyebrow">${esc(typeLabel(a.type))}${a.type_brut && a.type_brut !== a.type ? ` <span class="muted">(${esc(a.type_brut)})</span>` : ''}</div><h1>${esc(runTitle(a))}</h1><div class="sub"><span>${esc(cap(fmtDate(a._d, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })))} à ${esc(fmtDate(a._d, { hour: '2-digit', minute: '2-digit' }))}</span>${a.appareil ? `<span>· ${esc(a.appareil)}</span>` : ''}<span>· ${esc((a.formats_associes || [a.format_source]).join(', ').toUpperCase())}</span>${(a._prs || []).map(n => `<span class="pill pr">★ Record ${esc(n)}</span>`).join('')}</div>` }));
  // stats
  const stats = [
    ['Distance', fmtKm(a.distance_metres, 2), 'km', a.gps ? 'GPS' : a.type?.includes('treadmill') ? 'tapis' : 'sans GPS'],
    ['Durée', fmtDur(a.duree_secondes), '', a.duree_ecoulee_secondes && Math.abs(a.duree_ecoulee_secondes - a.duree_secondes) > 30 ? `${fmtDur(a.duree_ecoulee_secondes)} écoulée` : a.duree_mouvement_secondes && Math.abs(a.duree_mouvement_secondes - a.duree_secondes) > 30 ? `${fmtDur(a.duree_mouvement_secondes)} en mouvement` : 'chrono de la montre'],
    ['Allure', fmtPace(a.allure_moyenne_sec_km), '/km', a.allure_mouvement_sec_km && Math.abs(a.allure_mouvement_sec_km - a.allure_moyenne_sec_km) > 3 ? `${fmtPace(a.allure_mouvement_sec_km)} en mouvement` : a.vitesse_max_m_s ? `max ${fmtPace(1000 / a.vitesse_max_m_s)} /km` : ''],
    a.allure_ajustee_sec_km ? ['Allure ajustée', fmtPace(a.allure_ajustee_sec_km), '/km', `pente prise en compte (${signed(a.allure_ajustee_sec_km - a.allure_moyenne_sec_km, 0, ' s')})`] : null,
    a.fc_moyenne_bpm ? ['Fréq. cardiaque', fr(a.fc_moyenne_bpm), 'bpm', `max ${fr(a.fc_max_bpm)}${HR.max ? ` · ${Math.round(a.fc_moyenne_bpm / HR.max * 100)} % FC max` : ''}`] : null,
    a.cadence_moyenne_pas_min ? ['Cadence', fr(a.cadence_moyenne_pas_min), 'pas/min', a.longueur_foulee_m ? `foulée ${fr(a.longueur_foulee_m, 2)} m` : a.cadence_doublee ? 'convertie depuis foulées/min' : ''] : null,
    a.denivele_positif_metres != null ? ['Dénivelé', `${fr(a.denivele_positif_metres)}`, 'm D+', `${fr(a.denivele_negatif_metres)} m D− · ${a.denivele_source === 'fichier' ? 'montre' : 'calculé'}${a.altitude_min_m != null ? ` · ${fr(a.altitude_min_m)}–${fr(a.altitude_max_m)} m` : ''}`] : null,
    a.calories_kcal ? ['Calories', fr(a.calories_kcal), 'kcal', 'selon la montre'] : null,
    load ? ['Charge', fr(load), '', a._loadEst ? 'estimée sans FC' : 'TRIMP (FC)'] : null,
    a.derive_cardiaque_pct != null ? ['Dérive cardiaque', fr(a.derive_cardiaque_pct, 1), '%', a.derive_cardiaque_pct < 5 ? 'effort bien tenu' : 'FC qui monte à allure égale'] : null,
    a.temperature_moyenne_c != null ? ['Température', fr(a.temperature_moyenne_c), '°C', 'capteur montre'] : null,
    a.meteo ? ['Météo', fr(a.meteo.temperature_c), '°C', [wmoLabel(a.meteo.code_wmo), a.meteo.ressenti_c != null ? `ressenti ${fr(a.meteo.ressenti_c)} °C` : '', a.meteo.vent_kmh != null ? `vent ${fr(a.meteo.vent_kmh)} km/h` : '', a.meteo.precipitations_mm ? `${fr(a.meteo.precipitations_mm, 1)} mm` : ''].filter(Boolean).join(' · ')] : null,
    a.marche_secondes >= 30 ? ['Marche', fmtDur(a.marche_secondes), '', `${a.marche_segments} passage${a.marche_segments > 1 ? 's' : ''} · ${Math.round(a.marche_secondes / Math.max(1, a.duree_secondes) * 100)} % du temps`] : null,
    a.puissance_moyenne_w ? ['Puissance', fr(a.puissance_moyenne_w), 'W', 'moyenne'] : null,
  ].filter(Boolean);
  const v = a.course ? runVerdict(a) : null;
  if (v) box.append(el('div', { class: `card verdictbar v-${v.k}`, html: `${verdictPill(a)}<span>${v.text}</span>${help('zones')}` }));
  const ADV = new Set(['Allure ajustée', 'Calories', 'Charge', 'Dérive cardiaque', 'Cadence', 'Puissance', 'Température']);
  const TIP = { 'Allure ajustée': 'gap', Charge: 'charge', 'Dérive cardiaque': 'derive', Cadence: 'cadence' };
  box.append(el('div', { class: 'dstats', html: stats.map(([l, v, u, s]) => `<div class="card dstat${ADV.has(l) ? ' adv' : ''}"><label>${l}${TIP[l] ? help(TIP[l]) : ''}</label><b>${v}${u ? `<small>${u}</small>` : ''}</b>${s ? `<div class="sub">${esc(s)}</div>` : ''}</div>`).join('') }));
  // carte + flux
  const mapCard = el('div', { class: 'card mapcard' });
  const mapDiv = el('div', { class: 'map', id: 'map' });
  if (a.gps && a.flux?.lat) { mapCard.append(mapDiv); box.append(mapCard); }
  const streamsCard = el('div', { class: 'card streams', id: 'streams' }); box.append(streamsCard);
  const marker = { set: null };
  renderStreams(streamsCard, a, marker);
  if (a.gps && a.flux?.lat) withLeaflet(ok => { if (!document.body.contains(mapDiv)) return; ok ? renderLeaflet(mapDiv, mapCard, a, marker) : renderSvgMap(mapDiv, mapCard, a, marker); });
  // splits / tours + zones + analyses
  const grid = el('div', { class: 'grid two' }); box.append(grid);
  const splitsCard = el('div', { class: 'card panel' }); grid.append(splitsCard); renderSplits(splitsCard, a);
  const right = el('div', { style: 'display:grid;gap:14px;align-content:start' }); grid.append(right);
  if (a.course) { const noteCard = el('div', { class: 'card panel notecard' }); right.append(noteCard); renderNote(noteCard, a); }
  const zonesCard = el('div', { class: 'card panel' }); right.append(zonesCard); renderRunZones(zonesCard, a);
  const insightCard = el('div', { class: 'card panel' }); right.append(insightCard); renderInsights(insightCard, a);
}
const WMO = [[0, 'ciel dégagé'], [1, 'peu nuageux'], [2, 'partiellement nuageux'], [3, 'couvert'], [45, 'brouillard'], [48, 'brouillard givrant'], [51, 'bruine légère'], [53, 'bruine'], [55, 'bruine forte'], [61, 'pluie faible'], [63, 'pluie'], [65, 'pluie forte'], [66, 'pluie verglaçante'], [67, 'pluie verglaçante'], [71, 'neige faible'], [73, 'neige'], [75, 'neige forte'], [77, 'grésil'], [80, 'averses'], [81, 'averses'], [82, 'fortes averses'], [85, 'averses de neige'], [86, 'averses de neige'], [95, 'orage'], [96, 'orage et grêle'], [99, 'orage et grêle']];
const wmoLabel = c => { const m = WMO.find(x => x[0] === c); return m ? m[1] : ''; };
function renderNote(card, a) {
  const n = noteOf(a) || {};
  card.innerHTML = `<div class="panelhead"><div><h2>Séance &amp; ressenti</h2><p>Ce que la montre ne sait pas : le type de séance, l’effort perçu, tes sensations.</p></div></div>`;
  const f = el('form', { class: 'form noteform', html: `<div class="f"><label for="n_type">Type de séance</label><select id="n_type" name="type_seance"><option value="">Non précisé</option>${Object.entries(SEANCES).map(([k, v]) => `<option value="${k}"${n.type_seance === k ? ' selected' : ''}>${v}</option>`).join('')}</select></div>
    <div class="f"><label for="n_rpe">Effort perçu${help('rpe')} <span id="n_rpe_txt" class="muted">${n.rpe ? `${n.rpe}/10 · ${RPE_LABEL[n.rpe]}` : 'non noté'}</span></label><input id="n_rpe" name="rpe" type="range" min="0" max="10" step="1" value="${n.rpe || 0}"></div>
    <div class="f full"><label for="n_note">Note</label><textarea id="n_note" name="note" maxlength="1000" rows="2" placeholder="Jambes lourdes, belle lumière, point de côté au 3ᵉ km…">${esc(n.note || '')}</textarea></div>
    <div class="fbtns"><button class="btn primary" type="submit">Enregistrer</button></div>` });
  card.append(f);
  const rpe = f.querySelector('[name=rpe]'), kind = f.querySelector('[name=type_seance]'), note = f.querySelector('[name=note]');
  rpe.addEventListener('input', () => { const v = Number(rpe.value); $('n_rpe_txt').textContent = v ? `${v}/10 · ${RPE_LABEL[v]}` : 'non noté'; });
  f.onsubmit = async e => { e.preventDefault(); const ok = await saveNote(a, { type_seance: kind.value || null, rpe: Number(rpe.value) || null, note: note.value.trim().slice(0, 1000) || null }); toast(ok ? 'Ressenti enregistré.' : SERVER ? 'Ressenti gardé dans ce navigateur seulement.' : 'Ressenti enregistré dans ce navigateur.'); };
}
function withLeaflet(cb) {
  if (window.L) return cb(true);
  const s = $('leafletjs'); if (!s || window.__noLeaflet) return cb(false);
  let done = false; const fin = ok => { if (!done) { done = true; cb(ok); } };
  s.addEventListener('load', () => fin(!!window.L), { once: true }); s.addEventListener('error', () => fin(false), { once: true });
  setTimeout(() => fin(!!window.L), 4000);
}
function isDark() { const t = document.documentElement.dataset.theme; return t === 'dark' || (t !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches); }
function renderLeaflet(div, card, a, marker) {
  try {
    const f = a.flux; const pts = []; for (let i = 0; i < f.lat.length; i++) if (f.lat[i] != null) pts.push([f.lat[i], f.lon[i], i]);
    const map = L.map(div, { zoomControl: true, attributionControl: true, scrollWheelZoom: false }); currentMap = map;
    const dark = isDark();
    div.classList.toggle('darkmap', dark);
    const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© OpenStreetMap' }).addTo(map);
    let tileErrors = 0, tileLoads = 0, svgFallback = false;
    tiles.on('tileload', () => { tileLoads++; });
    tiles.on('tileerror', () => {
      if (++tileErrors >= 3 && tileLoads === 0 && !svgFallback) {
        svgFallback = true; map.remove(); if (currentMap === map) currentMap = null;
        div.innerHTML = ''; card.querySelectorAll('.mapnote').forEach(n => n.remove());
        renderSvgMap(div, card, a, marker);
      }
    });
    const ramp = f.allure ? paceRamp(f.allure) : () => PACE_RAMP[2];
    L.polyline(pts.map(p => [p[0], p[1]]), { color: dark ? '#0b0f0d' : '#ffffff', weight: 8, opacity: .55 }).addTo(map);
    for (let i = 1; i < pts.length; i++) L.polyline([[pts[i - 1][0], pts[i - 1][1]], [pts[i][0], pts[i][1]]], { color: ramp(f.allure ? f.allure[pts[i][2]] : null), weight: 4, opacity: 1, lineCap: 'round' }).addTo(map);
    const dot = (p, color) => L.circleMarker([p[0], p[1]], { radius: 6, color: '#fff', weight: 2, fillColor: color, fillOpacity: 1 }).addTo(map);
    dot(pts[0], cssVar('--good')); dot(pts[pts.length - 1], cssVar('--bad'));
    // bornes kilométriques
    if (f.d) { let next = 1000; for (const p of pts) { if (f.d[p[2]] >= next) { L.marker([p[0], p[1]], { icon: L.divIcon({ className: '', html: `<div style="background:#111;color:#fff;border-radius:50%;width:18px;height:18px;font:700 10px/18px system-ui;text-align:center;border:2px solid #fff">${Math.round(next / 1000)}</div>`, iconSize: [18, 18], iconAnchor: [9, 9] }) }).addTo(map); next += 1000; } } }
    const cursor = L.circleMarker([pts[0][0], pts[0][1]], { radius: 7, color: '#fff', weight: 2, fillColor: '#111', fillOpacity: 1 }).addTo(map);
    marker.set = i => { if (f.lat[i] != null) cursor.setLatLng([f.lat[i], f.lon[i]]); };
    map.fitBounds(L.latLngBounds(pts.map(p => [p[0], p[1]])), { padding: [24, 24] });
    card.append(el('div', { class: 'mapnote', html: `Tracé coloré par allure : <span style="color:${PACE_RAMP[0]}">●</span> lent → <span style="color:${PACE_RAMP[4]}">●</span> rapide` }));
    setTimeout(() => map.invalidateSize(), 50);
  } catch (e) { console.warn('Leaflet indisponible', e); renderSvgMap(div, card, a, marker); }
}
function renderSvgMap(div, card, a, marker) {
  div.classList.add('svgmap'); const w = Math.max(300, div.clientWidth || 600), h = div.clientHeight || 360;
  const s = routeSvg(a, w, h, { colored: true, width: 3, markers: true }); if (!s) { div.innerHTML = '<div class="empty">Pas de tracé GPS.</div>'; return; }
  const cur = svg('circle', { r: 6, fill: '#111', stroke: '#fff', 'stroke-width': 2, visibility: 'hidden' }); s.appendChild(cur);
  marker.set = i => { const p = s._P.find(x => x[2] === i); if (p) { cur.setAttribute('cx', p[0]); cur.setAttribute('cy', p[1]); cur.setAttribute('visibility', 'visible'); } };
  div.append(s); card.append(el('div', { class: 'mapnote' }, 'Fond de carte indisponible hors ligne : tracé seul, coloré par allure.'));
}
function renderStreams(card, a, marker) {
  const f = a.flux; if (!f || !f.s || f.n < 3) { card.innerHTML = '<div class="empty">Pas de données détaillées dans ce fichier (seulement le résumé).</div>'; return; }
  const useDist = f.d && f.d[f.d.length - 1] > 200; const X = useDist ? f.d : f.s;
  const rows = [
    f.allure ? { key: 'allure', label: 'Allure', unit: '/km', color: cssVar('--s-pace'), fmt: v => fmtPace(v), invert: true, data: f.allure.map(v => v != null && v < 1500 ? v : null) } : null,
    f.fc ? { key: 'fc', label: 'Fréq. card.', unit: 'bpm', color: cssVar('--s-hr'), fmt: v => fr(v), data: f.fc } : null,
    f.alt ? { key: 'alt', label: 'Altitude', unit: 'm', color: cssVar('--s-alt'), fmt: v => fr(v), data: f.alt, area: true } : null,
    f.cad ? { key: 'cad', label: 'Cadence', unit: 'pas/min', color: cssVar('--s-cad'), fmt: v => fr(v), data: f.cad.map(v => v && v > 100 ? v : null) } : null,
  ].filter(r => r && r.data.some(v => v != null));
  card.innerHTML = '';
  const W = Math.max(260, (card.clientWidth || 700) - (innerWidth < 820 ? 70 : 86) - 46);
  const charts = [];
  rows.forEach((r, ri) => {
    const row = el('div', { class: 'srow' }); const lab = el('div', { class: 'slabel', html: `<i style="background:${r.color}"></i>${r.label}<b data-v>${r.fmt(r.key === 'allure' ? a.allure_moyenne_sec_km : mean(r.data))}<small style="font-weight:600;color:var(--muted);font-size:10px;letter-spacing:0"> ${r.unit}</small></b>` });
    const holder = el('div', { class: 'chart' }); row.append(lab, holder); card.append(row);
    const h = r.key === 'allure' ? 110 : 80; const c = chart(holder, { h, pad: { t: 8, r: 8, b: ri === rows.length - 1 ? 22 : 6, l: 40 } });
    const vals = r.data.filter(Number.isFinite); let lo = quantile(vals, 0.01), hi = quantile(vals, 0.99); if (r.key === 'allure') { lo = quantile(vals, 0.02); hi = quantile(vals, 0.97); }
    if (hi - lo < 1e-6) { lo -= 1; hi += 1; } const padv = (hi - lo) * 0.1; lo -= padv; hi += padv;
    const y = v => r.invert ? c.y0 + (clamp(v, lo, hi) - lo) / (hi - lo) * c.ih : c.y0 + c.ih - (clamp(v, lo, hi) - lo) / (hi - lo) * c.ih;
    const x = i => c.x0 + (X[i] - X[0]) / Math.max(1, X[X.length - 1] - X[0]) * c.iw;
    const tk = r.key === 'allure' ? (() => { const st = hi - lo > 150 ? 60 : hi - lo > 60 ? 30 : 15; const out = []; for (let v = Math.ceil(lo / st) * st; v < hi; v += st) out.push(v); return out.length > 4 ? out.filter((_, i) => i % 2 === 0) : out; })() : ticks(lo, hi, 2).filter(t => t > lo && t < hi).slice(0, 3);
    yGrid(c, y, tk, r.fmt);
    const pts = []; let seg = [];
    r.data.forEach((v, i) => { if (v == null) { if (seg.length > 1) pts.push(seg); seg = []; } else seg.push([x(i), y(v)]); }); if (seg.length > 1) pts.push(seg);
    for (const p of pts) { if (r.area) c.g.appendChild(svg('path', { class: 'area', fill: r.color, d: areaPath(p, c.y0 + c.ih) })); c.g.appendChild(svg('path', { class: 'line', stroke: r.color, d: linePath(p) })); }
    if (ri === rows.length - 1) { const span = X[X.length - 1] - X[0]; const st = useDist ? niceStep(span, Math.max(3, Math.floor(c.iw / 80))) : niceStep(span / 60, Math.max(3, Math.floor(c.iw / 80))) * 60; for (let v = 0; v <= span; v += st) xText(c, c.x0 + v / span * c.iw, useDist ? `${fr(v / 1000, st < 1000 ? 1 : 0)} km` : fmtClock(v), v === 0 ? 'start' : 'middle'); }
    const cross = svg('line', { class: 'cross', y1: c.y0, y2: c.y0 + c.ih, visibility: 'hidden' }); c.g.appendChild(cross);
    const dotm = svg('circle', { class: 'dot', r: 4, fill: r.color, visibility: 'hidden' }); c.g.appendChild(dotm);
    charts.push({ r, c, x, y, cross, dotm, lab });
  });
  const moveAll = (i, e) => {
    for (const ch of charts) { const v = ch.r.data[i]; ch.cross.setAttribute('x1', ch.x(i)); ch.cross.setAttribute('x2', ch.x(i)); ch.cross.setAttribute('visibility', 'visible'); if (v != null) { ch.dotm.setAttribute('cx', ch.x(i)); ch.dotm.setAttribute('cy', ch.y(v)); ch.dotm.setAttribute('visibility', 'visible'); } else ch.dotm.setAttribute('visibility', 'hidden'); ch.lab.querySelector('[data-v]').firstChild.nodeValue = v == null ? '—' : ch.r.fmt(v); }
    marker.set && marker.set(i);
    const head = useDist ? `${fr(X[i] / 1000, 2)} km · ${fmtClock(f.s[i])}` : fmtClock(X[i]);
    showTip(`<b>${head}</b>${charts.map(ch => ch.r.data[i] == null ? '' : `<div class="row"><span><i class="sw" style="background:${ch.r.color}"></i>${ch.r.label}</span><span>${ch.r.fmt(ch.r.data[i])} ${ch.r.unit}</span></div>`).join('')}${f.pente && f.pente[i] != null ? `<div class="row"><span>Pente</span><span>${signed(f.pente[i], 1, ' %')}</span></div>` : ''}`, e.cx, e.cy - 10);
  };
  const leaveAll = () => { for (const ch of charts) { ch.cross.setAttribute('visibility', 'hidden'); ch.dotm.setAttribute('visibility', 'hidden'); ch.lab.querySelector('[data-v]').firstChild.nodeValue = ch.r.fmt(ch.r.key === 'allure' ? a.allure_moyenne_sec_km : mean(ch.r.data)); } };
  for (const ch of charts) hover(ch.c, p => { const target = X[0] + p.fx * (X[X.length - 1] - X[0]); let i = 0; while (i < X.length - 1 && X[i + 1] <= target) i++; moveAll(i, p); }, leaveAll);
}
function renderSplits(card, a) {
  const splits = a.splits_km || [], laps = a.tours || [];
  const head = el('div', { class: 'panelhead', html: `<div><h2>Kilomètres</h2><p>Temps de passage, allure (barre = vitesse relative), FC et dénivelé de chaque kilomètre.</p></div>` });
  card.append(head);
  const tabs = el('div', { class: 'segtabs' }); const body = el('div', { class: 'tablewrap' }); card.append(body);
  const showSplits = () => {
    if (!splits.length) { body.innerHTML = '<div class="empty">Pas de splits exploitables dans ce fichier.</div>'; return; }
    const fastest = Math.min(...splits.filter(s => !s.partiel && s.allure_sec_km).map(s => s.allure_sec_km)); const slowest = Math.max(...splits.filter(s => s.allure_sec_km).map(s => s.allure_sec_km));
    const hasGap = splits.some(s => s.allure_ajustee_sec_km != null), hasHr = splits.some(s => s.fc_moyenne_bpm != null), hasCad = splits.some(s => s.cadence_pas_min != null), hasEl = splits.some(s => s.d_plus_m != null);
    body.innerHTML = `<table><thead><tr><th>km</th><th class="r">Temps</th><th>Allure</th>${hasGap ? '<th class="r opt" title="Allure ajustée à la pente">Ajustée</th>' : ''}${hasHr ? '<th class="r">FC</th>' : ''}${hasCad ? '<th class="r opt">Cad.</th>' : ''}${hasEl ? '<th class="r opt">D+ / D−</th>' : ''}</tr></thead><tbody>${splits.map(s => { const w = s.allure_sec_km ? clamp(100 - (s.allure_sec_km - fastest) / Math.max(1, slowest - fastest) * 70, 25, 100) : 0; return `<tr${s.allure_sec_km === fastest ? ' style="font-weight:700"' : ''}><td>${s.partiel ? `${fr(s.distance_metres / 1000, 2)}` : s.km}</td><td class="r">${fmtClock(s.duree_secondes)}</td><td><div class="barcell"><i style="width:${w * 0.9}px;background:${s.allure_sec_km === fastest ? 'var(--accent)' : 'var(--s-pace)'}"></i>${fmtPace(s.allure_sec_km)}</div></td>${hasGap ? `<td class="r muted opt">${fmtPace(s.allure_ajustee_sec_km)}</td>` : ''}${hasHr ? `<td class="r">${s.fc_moyenne_bpm != null ? fr(s.fc_moyenne_bpm) : '—'}</td>` : ''}${hasCad ? `<td class="r opt">${s.cadence_pas_min != null ? fr(s.cadence_pas_min) : '—'}</td>` : ''}${hasEl ? `<td class="r muted opt">${s.d_plus_m != null ? `+${fr(s.d_plus_m)} / −${fr(s.d_moins_m)}` : '—'}</td>` : ''}</tr>`; }).join('')}</tbody></table>`;
  };
  const showLaps = () => {
    body.innerHTML = `<table><thead><tr><th>Tour</th><th class="r">Distance</th><th class="r">Temps</th><th class="r">Allure</th><th class="r">FC moy / max</th><th class="r">Cad.</th></tr></thead><tbody>${laps.map(l => `<tr><td>${l.index}${l.declencheur && l.declencheur !== 'distance' ? ` <span class="muted">(${esc(l.declencheur === 'manual' ? 'manuel' : l.declencheur)})</span>` : ''}</td><td class="r">${fmtKm(l.distance_metres, 2)} km</td><td class="r">${fmtClock(l.duree_secondes)}</td><td class="r">${fmtPace(l.allure_sec_km)}</td><td class="r">${l.fc_moyenne_bpm != null ? `${fr(l.fc_moyenne_bpm)} / ${fr(l.fc_max_bpm)}` : '—'}</td><td class="r">${l.cadence_pas_min != null ? fr(l.cadence_pas_min) : '—'}</td></tr>`).join('')}</tbody></table>`;
  };
  if (laps.length) { tabs.append(el('button', { class: 'on', onclick: e => { tabs.querySelectorAll('button').forEach(b => b.classList.remove('on')); e.target.classList.add('on'); showSplits(); } }, 'Kilomètres'), el('button', { onclick: e => { tabs.querySelectorAll('button').forEach(b => b.classList.remove('on')); e.target.classList.add('on'); showLaps(); } }, `Tours de la montre (${laps.length})`)); head.append(tabs); }
  showSplits();
  // meilleurs efforts de la sortie
  if (a.meilleurs_efforts?.length) card.append(el('div', { class: 'adv', html: `<div class="panelhead" style="margin-top:18px"><div><h2>Meilleurs efforts de la sortie</h2><p>Segment continu le plus rapide trouvé pour chaque distance.</p></div></div><div class="tablewrap"><table><thead><tr><th>Distance</th><th class="r">Temps</th><th class="r">Allure</th><th class="r">Départ</th><th></th></tr></thead><tbody>${a.meilleurs_efforts.map(e => { const pr = PR[e.nom]; const isPr = pr && pr.run === a; const diff = pr && !isPr ? e.duree_secondes - pr.t : null; return `<tr><td>${esc(e.nom)}</td><td class="r">${fmtClock(e.duree_secondes)}</td><td class="r">${fmtPace(e.allure_sec_km)}</td><td class="r muted">km ${fr(e.debut_metres / 1000, 1)}</td><td class="r">${isPr ? '<span class="pill pr">★ Record</span>' : diff != null ? `<span class="muted">${signed(diff, 0, ' s')} vs record</span>` : ''}</td></tr>`; }).join('')}</tbody></table></div>` }));
}
function renderRunZones(card, a) {
  const z = a._zones; const tot = z ? sum(z) : 0;
  card.innerHTML = `<div class="panelhead"><div><h2>Zones cardiaques${help('zones')}</h2><p>${HR.bounds ? `Répartition du temps selon ${HR.method === 'seuil' ? 'ta FC seuil' : HR.method === 'karvonen' ? 'ta réserve cardiaque' : 'ta FC max'} (${HR.method === 'seuil' ? HR.lthr : HR.max}${HR.maxEst ? ', estimée' : ''}).` : 'Configure ta FC max dans Réglages pour voir les zones.'}</p></div></div>`;
  if (!z || !tot) { card.append(el('div', { class: 'empty', style: 'min-height:80px' }, a.fc_moyenne_bpm ? 'Zones indisponibles pour cette sortie.' : 'Pas de fréquence cardiaque dans ce fichier.')); return; }
  const bars = el('div', { class: 'zonebars' });
  z.forEach((sec, i) => bars.append(el('div', { class: 'zonebar', html: `<span class="nm">Z${i + 1}</span><span class="track"><i style="width:${sec / tot * 100}%;background:var(--z${i + 1})"></i></span><span class="num">${fmtDur(sec)}</span><span class="pct">${Math.round(sec / tot * 100)} %</span>` })));
  card.append(bars);
  if (HR.bounds) card.append(el('p', { class: 'muted', style: 'font-size:11px;margin:10px 0 0' }, `Z1 < ${Math.round(HR.bounds[0])} · Z2 ${Math.round(HR.bounds[0])}–${Math.round(HR.bounds[1])} · Z3 ${Math.round(HR.bounds[1])}–${Math.round(HR.bounds[2])} · Z4 ${Math.round(HR.bounds[2])}–${Math.round(HR.bounds[3])} · Z5 ≥ ${Math.round(HR.bounds[3])} bpm`));
}
function renderInsights(card, a) {
  const items = [];
  const full = (a.splits_km || []).filter(s => !s.partiel);
  if (a.split_negatif != null && full.length >= 3) { const h = Math.floor(full.length / 2); const p1 = mean(full.slice(0, h).map(s => s.allure_sec_km)), p2 = mean(full.slice(-h).map(s => s.allure_sec_km)); items.push(`${a.split_negatif ? '✅ <b>Split négatif</b> : seconde moitié plus rapide' : '↘️ <b>Split positif</b> : seconde moitié plus lente'} (${fmtPace(p1)} → ${fmtPace(p2)} /km).`); }
  if (a.variabilite_allure_pct != null) items.push(`${a.variabilite_allure_pct < 4 ? '📏' : '〰️'} Régularité : l’allure varie de <b>${fr(a.variabilite_allure_pct, 1)} %</b> d’un kilomètre à l’autre${a.variabilite_allure_pct < 4 ? ' — très régulier.' : a.variabilite_allure_pct > 10 ? ' — séance en fractionné, ou terrain varié.' : '.'}`);
  if (a.derive_cardiaque_pct != null) items.push(`🫀 Dérive cardiaque <b>${fr(a.derive_cardiaque_pct, 1)} %</b> entre les deux moitiés${a.derive_cardiaque_pct < 5 ? ' : l’effort était soutenable.' : ' : la FC a grimpé à allure égale (chaleur, déshydratation ou allure un peu ambitieuse).'}`);
  // comparaison avec sorties similaires
  const sim = RUNS.filter(b => b !== a && b.course && a.course && !!b.type?.includes('trail') === !!a.type?.includes('trail') && b.distance_metres && a.distance_metres && Math.abs(b.distance_metres - a.distance_metres) <= a.distance_metres * 0.15);
  if (sim.length >= 2 && a.allure_moyenne_sec_km) {
    const sp = mean(sim.map(b => b.allure_moyenne_sec_km)), sh = mean(sim.map(b => b.fc_moyenne_bpm)); const dp = a.allure_moyenne_sec_km - sp;
    const rank = sim.filter(b => b.allure_moyenne_sec_km < a.allure_moyenne_sec_km).length + 1;
    items.push(`⚖️ Par rapport à tes <b>${sim.length}</b> sorties similaires (${fmtKm(a.distance_metres * 0.85, 0)}–${fmtKm(a.distance_metres * 1.15, 0)} km) : allure <b>${signed(dp, 0, ' s/km')}</b>${a.fc_moyenne_bpm && sh ? `, FC ${signed(a.fc_moyenne_bpm - sh, 0, ' bpm')}` : ''}. ${rank === 1 ? 'C’est ta plus rapide sur cette distance !' : `${rank}ᵉ plus rapide sur ${sim.length + 1}.`}`);
  }
  if (a.longueur_foulee_m && a.cadence_moyenne_pas_min) items.push(`👟 Foulée moyenne <b>${fr(a.longueur_foulee_m, 2)} m</b> à ${fr(a.cadence_moyenne_pas_min)} pas/min.`);
  if (a.facteur_efficacite) { const prevEf = RUNS.filter(b => b._d < a._d && b.facteur_efficacite).slice(-5); if (prevEf.length >= 3) { const m = mean(prevEf.map(b => b.facteur_efficacite)); items.push(`💚 Efficacité aérobie <b>${fr(a.facteur_efficacite, 2)}</b> (${signed((a.facteur_efficacite - m) / m * 100, 0, ' %')} vs tes 5 sorties précédentes).`); } }
  if (a.marche_secondes >= 60) items.push(`🚶 <b>${fmtDur(a.marche_secondes)}</b> de marche en ${a.marche_segments} passage${a.marche_segments > 1 ? 's' : ''} (cadence sous 140 pas/min et allure lente). Hors marche, tu as couru ${fmtDur(a.duree_secondes - a.marche_secondes)}.`);
  const ctx = a.contexte || {}; const night = ctx.sommeil_nuit_precedente;
  if (night) { const nights = Object.values(HEALTH).map(v => v.sommeil?.sommeil_secondes).filter(Number.isFinite); const avg = nights.length >= 5 ? mean(nights) : null; items.push(`😴 Nuit précédente : <b>${fmtHM(night.sommeil_secondes)}</b> de sommeil (${esc(night.debut.slice(11))} → ${esc(night.fin.slice(11))})${avg ? `, ${signed((night.sommeil_secondes - avg) / 60, 0, ' min')} par rapport à ta moyenne` : ''}.`); }
  if (ctx.fc_repos_nuit_bpm) items.push(`🌙 FC nocturne avant la sortie : <b>${fr(ctx.fc_repos_nuit_bpm)} bpm</b>.`);
  if (a.meteo) items.push(`🌤️ Météo : <b>${fr(a.meteo.temperature_c)} °C</b>${wmoLabel(a.meteo.code_wmo) ? `, ${wmoLabel(a.meteo.code_wmo)}` : ''}${a.meteo.humidite_pct != null ? `, humidité ${fr(a.meteo.humidite_pct)} %` : ''}${a.meteo.vent_kmh != null ? `, vent ${fr(a.meteo.vent_kmh)} km/h` : ''}${a.meteo.temperature_c >= 22 ? ' — au-delà de ~20 °C, la FC monte et l’allure baisse à effort égal.' : '.'}${a.meteo.position_approx ? ' (position approximative)' : ''}`);
  if (a.notes_parseur?.length) items.push(`ℹ️ ${esc(a.notes_parseur.join(' · '))}`);
  card.innerHTML = `<div class="panelhead"><div><h2>Analyse</h2><p>Ce que cette sortie raconte.</p></div></div>`;
  card.append(el('div', { class: 'insights', html: items.map(i => `<div>${i}</div>`).join('') || '<div class="muted">Pas assez de données détaillées pour analyser cette sortie.</div>' }));
  if (sim.length) { card.append(el('div', { class: 'panelhead', style: 'margin-top:16px', html: '<div><h2>Sorties similaires</h2></div>' })); const box = el('div', { class: 'similar' }); sim.slice().sort((x, y) => y._d - x._d).slice(0, 6).forEach(b => box.append(el('div', { onclick: () => { location.hash = `sortie/${b.id}`; }, html: `<span>${esc(fmtDate(b._d, { day: 'numeric', month: 'short', year: '2-digit' }))} · ${fmtKm(b.distance_metres)} km</span><span><b>${fmtPace(b.allure_moyenne_sec_km)}</b> /km${b.fc_moyenne_bpm ? ` <span class="d">· ${Math.round(b.fc_moyenne_bpm)} bpm</span>` : ''}</span>` }))); card.append(box); }
}

// ============================================================================ VUE : RECORDS
function renderRecords() {
  const rows = EFFORT_ORDER.filter(n => PR[n]);
  $('prTable').innerHTML = rows.length ? `<table><thead><tr><th>Distance</th><th class="r">Temps</th><th class="r">Allure</th><th>Date</th></tr></thead><tbody>${rows.map(n => { const p = PR[n]; return `<tr class="link" data-id="${esc(p.run.id)}"><td><b>${esc(n)}</b></td><td class="r"><b>${fmtClock(p.t)}</b></td><td class="r">${fmtPace(p.pace, true)}</td><td>${esc(fmtDate(p.run._d, { day: 'numeric', month: 'short', year: 'numeric' }))} <span class="muted">· ${esc(runTitle(p.run))}</span></td></tr>`; }).join('')}</tbody></table>` : '<div class="empty">Aucun record pour le moment : il faut des sorties avec distance détaillée.</div>';
  $('prTable').querySelectorAll('tr.link').forEach(tr => tr.addEventListener('click', () => { location.hash = `sortie/${tr.dataset.id}`; }));
  // prédictions (Riegel) depuis le meilleur effort récent >= 3 km
  const recent = RUNS.filter(a => (NOW - a._d) < 120 * DAY);
  let ref = null;
  for (const a of recent) for (const e of (a.meilleurs_efforts || [])) if (e.distance_metres >= 3000) { const eq = e.duree_secondes * Math.pow(10000 / e.distance_metres, 1.06); if (!ref || eq < ref.eq) ref = { ...e, eq, run: a }; }
  const box = $('predictions');
  if (!ref) { $('predHint').textContent = 'Il faut au moins un effort continu de 3 km dans les 4 derniers mois.'; box.innerHTML = '<div class="empty">Pas encore de référence récente.</div>'; }
  else {
    $('predHint').textContent = `Formule de Riegel à partir de ton meilleur effort récent : ${ref.nom} en ${fmtClock(ref.duree_secondes)} (${fmtDate(ref.run._d, { day: 'numeric', month: 'short' })}). Indicatif : moins fiable à mesure qu'on s'éloigne de la distance de référence.`;
    // en vue simple, pas de prédiction loin de ce que tu cours vraiment (Riegel devient irréaliste)
    const longest = Math.max(0, ...RUNS.filter(a => (NOW - a._d) < 56 * DAY).map(a => a.distance_metres || 0));
    const targets = [[5000, '5 km'], [10000, '10 km'], [21097.5, 'Semi'], [42195, 'Marathon']].filter(([d]) => isDetail() || d <= Math.max(10000, longest * 2));
    box.innerHTML = `<div class="pred">${targets.map(([d, n]) => { const t = ref.duree_secondes * Math.pow(d / ref.distance_metres, 1.06); return `<div><label>${n}</label><b>${fmtClock(t)}</b><small>${fmtPace(t / (d / 1000), true)}</small></div>`; }).join('')}</div>`;
    // VO2max (Daniels & Gilbert)
    let vo2 = null;
    for (const a of recent) for (const e of (a.meilleurs_efforts || [])) if (e.distance_metres >= 1500) { const t = e.duree_secondes / 60, v = e.distance_metres / t; const vo = -4.60 + 0.182258 * v + 0.000104 * v * v; const pct = 0.8 + 0.1894393 * Math.exp(-0.012778 * t) + 0.2989558 * Math.exp(-0.1932605 * t); const est = vo / pct; if (Number.isFinite(est) && (!vo2 || est > vo2.v)) vo2 = { v: est, e, a }; }
    if (vo2) box.append(el('div', { class: 'vo2', html: `<b>${fr(vo2.v, 1)}</b><p><b>VO₂max estimée</b> (ml/kg/min, formule de Daniels &amp; Gilbert) d'après ton ${esc(vo2.e.nom)} en ${fmtClock(vo2.e.duree_secondes)}. Un repère de condition aérobie, pas une mesure de laboratoire.</p>` }));
  }
  // évolution du 5 km
  const pts = RUNS.map(a => { const e = (a.meilleurs_efforts || []).find(x => x.nom === '5 km'); return e ? { x: +a._d, y: e.duree_secondes, a, e } : null; }).filter(Boolean);
  if (pts.length < 2) empty($('pr5kChart'), 'Il faut au moins deux sorties de 5 km ou plus.');
  else { let best = Infinity; const rec = pts.map(p => { best = Math.min(best, p.y); return { x: p.x, y: best }; }); legend($('pr5kLegend'), [[cssVar('--s-pace'), 'meilleur 5 km de la sortie'], [cssVar('--accent'), 'record en cours', true]]); lineChart($('pr5kChart'), [{ label: '5 km', color: cssVar('--s-pace'), pts, r: () => 4, noLine: true }, { label: 'record', color: cssVar('--accent'), pts: rec, dots: false }], { invert: true, yFmt: v => fmtClock(v), xLabels: monthLabels(pts.map(p => p.a)), tipFn: pt => pt.a ? `<b>${esc(fmtDate(pt.a._d, { day: 'numeric', month: 'short', year: 'numeric' }))}</b><div>Meilleur 5 km : ${fmtClock(pt.y)} (${fmtPace(pt.e.allure_sec_km, true)})</div><div class="k">${esc(runTitle(pt.a))} · ${fmtKm(pt.a.distance_metres)} km</div>` : `<b>Record</b><div>${fmtClock(pt.y)}</div>` }); }
  // jalons
  const ms = [];
  const longest = RUNS.slice().sort((a, b) => b.distance_metres - a.distance_metres)[0];
  if (longest) ms.push(['🏁', 'Sortie la plus longue', fmtDate(longest._d, { day: 'numeric', month: 'long', year: 'numeric' }), `${fmtKm(longest.distance_metres)} km`, longest]);
  const climb = RUNS.filter(a => a.denivele_positif_metres).sort((a, b) => b.denivele_positif_metres - a.denivele_positif_metres)[0];
  if (climb) ms.push(['⛰️', 'Plus de dénivelé', fmtDate(climb._d, { day: 'numeric', month: 'long', year: 'numeric' }), `${fr(climb.denivele_positif_metres)} m D+`, climb]);
  const weeks = weeklySeries(104).filter(w => w.runs.length).sort((a, b) => b.km - a.km)[0];
  if (weeks) ms.push(['📅', 'Plus grosse semaine', `semaine du ${fmtDate(weeks.w, { day: 'numeric', month: 'long' })}`, `${fr(weeks.km, 1)} km`, weeks.runs[0]]);
  const fastest = RUNS.filter(a => a.distance_metres >= 3000).sort((a, b) => a.allure_moyenne_sec_km - b.allure_moyenne_sec_km)[0];
  if (fastest) ms.push(['⚡', 'Allure moyenne la plus rapide (≥ 3 km)', fmtDate(fastest._d, { day: 'numeric', month: 'long', year: 'numeric' }), `${fmtPace(fastest.allure_sec_km || fastest.allure_moyenne_sec_km)} /km`, fastest]);
  const total = sum(RUNS.map(a => a.distance_metres)) / 1000;
  const first = RUNS[0]; if (first) ms.push(['🌱', 'Première sortie', fmtDate(first._d, { day: 'numeric', month: 'long', year: 'numeric' }), `${fmtKm(first.distance_metres)} km`, first]);
  ms.push(['🧮', 'Total parcouru', `${RUNS.length} sorties · ${fmtDur(sum(RUNS.map(a => a.duree_secondes)))}`, `${fr(total, 0)} km`, null]);
  $('milestones').innerHTML = `<ul class="milestones">${ms.map(([i, t, s, v, a]) => `<li ${a ? `data-id="${esc(a.id)}"` : 'style="cursor:default"'}><i>${i}</i><div><b>${esc(t)}</b><span>${esc(s)}</span></div><em>${v}</em></li>`).join('')}</ul>`;
  $('milestones').querySelectorAll('li[data-id]').forEach(li => li.addEventListener('click', () => { location.hash = `sortie/${li.dataset.id}`; }));
}

// ============================================================================ VUE : RÉGLAGES
const PROGRAM_WEEK_MINUTES = [[20, 0, 30], [20, 0, 35], [20, 15, 30], [20, 20, 35], [25, 20, 40], [25, 25, 45], [30, 25, 50], [25, 20, 40]];
const PROGRAM_NOTES = 'Allure facile, tu dois pouvoir parler. Si besoin, alterne course et marche ; arrête en cas de douleur.';
const localDay = s => { const [y, m, d] = String(s).split('-').map(Number); return new Date(y, m - 1, d, 12); };
function nextPlanMonday() { return addDays(monday(NOW), 7); }
function validDayKey(s) { return /^\d{4}-\d{2}-\d{2}$/.test(String(s)) && dayKey(localDay(s)) === s; }
function makeProgram(startDate, dayA, dayB, weekendDay) {
  const sessions = [];
  PROGRAM_WEEK_MINUTES.forEach((durations, wi) => durations.forEach((minutes, slot) => {
    if (!minutes) return;
    const jsDay = [dayA, dayB, weekendDay][slot];
    const offset = (jsDay + 6) % 7;
    const date = dayKey(addDays(localDay(startDate), wi * 7 + offset));
    sessions.push({ id: `p-${Date.now().toString(36)}-${wi}-${slot}-${Math.random().toString(36).slice(2, 7)}`, date, minutes,
      type: slot === 2 ? 'longue' : 'facile', title: slot === 2 ? 'Sortie longue facile' : 'Footing facile', notes: PROGRAM_NOTES, status: 'planned', activityId: null });
  }));
  return { version: 2, titre: 'Plan de démarrage — 8 semaines', objectif: 'Installer la régularité : deux puis trois sorties faciles par semaine.', auteur: 'manuel', createdAt: new Date().toISOString(), startDate, sessions };
}
function programCandidates(s) {
  const target = startOfDay(localDay(s.date));
  const used = new Set((PROGRAM?.sessions || []).filter(x => x.id !== s.id && x.activityId).map(x => x.activityId));
  return RUNS.filter(a => !used.has(a.id) && Math.abs(Math.round((startOfDay(a._d) - target) / DAY)) <= 1);
}
async function importProgramBackup(input) {
  const file = input.files[0]; if (!file) return;
  try {
    if (file.size > 1_000_000) throw new Error('Fichier trop volumineux.');
    const raw = JSON.parse(await file.text()), src = raw?.program;
    if (raw?.schema !== 'allure-programme' || raw.version !== 1 || !src || !Array.isArray(src.sessions) || src.sessions.length > 300 || !validDayKey(src.startDate)) throw new Error('Format de sauvegarde ALLURE invalide.');
    const sessions = src.sessions.map((s, i) => {
      const minutes = Number(s.minutes); if (!validDayKey(s.date) || !Number.isFinite(minutes) || minutes < 5 || minutes > 300 || !['planned', 'done', 'skipped'].includes(s.status)) throw new Error(`Séance ${i + 1} invalide.`);
      const activityId = RUNS.some(a => a.id === s.activityId) ? s.activityId : null;
      return { ...s, id: String(s.id || `import-${Date.now()}-${i}`).slice(0, 80), date: s.date, minutes, title: String(s.title || 'Footing facile').slice(0, 80), notes: String(s.notes || '').slice(0, 800), status: s.status, activityId };
    });
    if (saveProgram({ ...src, version: 2, createdAt: src.createdAt || new Date().toISOString(), startDate: src.startDate, sessions })) { toast('Programme importé.'); renderProgramme(); }
  } catch (err) { toast(err.message || 'Import impossible.'); }
  input.value = '';
}
function hermesCard(hasPlan) {
  const prompts = hasPlan ? [
    'Prépare ma semaine suivante dans ALLURE à partir de mon bilan et du cadre du programme.',
    'Fais le bilan de ma semaine par rapport à mon programme ALLURE et dis-moi quoi ajuster.',
    'Adapte mon programme ALLURE : cette semaine je ne peux courir que … (précise tes jours).',
    'Mon objectif a changé : … Reconstruis mon programme ALLURE à partir d’aujourd’hui.',
  ] : [
    'Crée-moi un programme de course personnalisé dans ALLURE. Regarde mes données, pose-moi tes questions, puis propose un plan.',
    'Je veux préparer une course de … km le … . Construis-moi un programme ALLURE adapté à mon niveau.',
  ];
  const card = el('div', { class: 'card panel hermescard', html: `<div class="panelhead"><div><h2>${hasPlan ? 'Ajuster avec Hermes' : 'Construire ton programme avec Hermes'}</h2><p>Hermes lit tes sorties, ton sommeil et ton objectif, te pose quelques questions, puis écrit le plan ici. Écris-lui sur Discord, par exemple :</p></div></div><div class="prompts">${prompts.map(t => `<div class="prompt"><span>${esc(t)}</span><button class="btn" type="button" data-copy="${esc(t)}">Copier</button></div>`).join('')}</div><p class="program-muted">Le plan apparaît ici dès qu’Hermes l’a enregistré (recharge la page). Il te le présente d’abord : rien n’est modifié sans ton accord.</p>` });
  card.querySelectorAll('[data-copy]').forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText(b.dataset.copy); toast('Copié : colle-le dans ta conversation avec Hermes.'); } catch (e) { toast('Copie impossible : sélectionne le texte à la main.'); } });
  return card;
}
function quickStartCard() {
  const setup = el('details', { class: 'card panel ptools' });
  const weekdays = [[1, 'Lundi'], [2, 'Mardi'], [3, 'Mercredi'], [4, 'Jeudi'], [5, 'Vendredi']];
  const dayOpts = (values, selected) => values.map(([v, label]) => `<option value="${v}"${v === selected ? ' selected' : ''}>${label}</option>`).join('');
  setup.innerHTML = `<summary>Sans Hermes : plan de démarrage de 8 semaines</summary><p class="program-muted">Un plan générique : deux footings faciles par semaine, puis trois ; dernière semaine allégée. Pas de fractionné.</p>`;
  const form = el('form', { class: 'form program-create', html: `<div class="f"><label for="planStart">Début (lundi)</label><input id="planStart" name="start" type="date" value="${dayKey(nextPlanMonday())}" required></div><div class="f"><label for="planDayA">Premier footing en semaine</label><select id="planDayA" name="dayA">${dayOpts(weekdays, 2)}</select></div><div class="f"><label for="planDayB">Deuxième footing en semaine</label><select id="planDayB" name="dayB">${dayOpts(weekdays, 4)}</select></div><div class="f"><label for="planWeekend">Sortie du week-end</label><select id="planWeekend" name="weekend">${dayOpts([[6, 'Samedi'], [0, 'Dimanche']], 0)}</select></div><div class="fbtns"><button class="btn" type="submit">Créer ce plan</button><button class="btn" type="button" id="programImportButton">Importer une sauvegarde</button><input id="programImportFile" type="file" accept="application/json,.json" hidden></div>` });
  form.onsubmit = e => {
    e.preventDefault(); const fd = new FormData(form); const start = fd.get('start'), a = Number(fd.get('dayA')), b = Number(fd.get('dayB')), w = Number(fd.get('weekend'));
    if (!validDayKey(start) || localDay(start).getDay() !== 1) return toast('Choisis un lundi valide pour le début.');
    if (a === b) return toast('Choisis deux jours différents en semaine.');
    saveProgram(makeProgram(start, a, b, w)); toast('Programme créé.'); renderProgramme();
  };
  setup.append(form);
  form.querySelector('#programImportButton').onclick = () => form.querySelector('#programImportFile').click();
  form.querySelector('#programImportFile').onchange = e => importProgramBackup(e.currentTarget);
  return setup;
}
// ---------------------------------------------------------------------------- programme hebdomadaire : bilan, proposition, cadre
const PE_LABELS = { niveau: 'Niveau', semaine: 'Semaine', bilan_precedent: 'Bilan précédent', problemes: 'Problèmes éventuels', priorite: 'Priorité suivante' };
const pendingProposal = () => { const p = U.proposition; return isObj(p) && p.statut === 'proposee' && Array.isArray(p.sessions) ? p : null; };
function pointEtapeHtml(pe) { return isObj(pe) ? `<ul class="pstage">${Object.entries(PE_LABELS).filter(([k]) => pe[k]).map(([k, l]) => `<li><b>${l} :</b> ${esc(pe[k])}</li>`).join('')}</ul>` : ''; }
function proposalTable(sessions) {
  const rows = sessions.slice().sort((a, b) => a.date.localeCompare(b.date)).map(s => `<tr><td>${esc(cap(fmtDate(localDay(s.date), { weekday: 'long', day: 'numeric' })))}</td><td><i class="dot t-${sessionType(s)}"></i>${esc(s.title)}</td><td>${sessionSize(s)}</td><td>${Array.isArray(s.etapes) && s.etapes.length ? s.etapes.map(x => `${esc(x.label)}${x.minutes ? ` ${fr(x.minutes)} min` : ''}`).join(' + ') : '—'}</td><td>${sessionTarget(s) || '—'}</td><td>${esc(s.pourquoi || '')}</td></tr>`).join('');
  return `<div class="ptablewrap"><table class="ptable"><thead><tr><th>Jour</th><th>Séance</th><th>Durée</th><th>Structure</th><th>Cible</th><th>Objectif</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}
async function acceptProposal(btn, prop) {
  btn.disabled = true; btn.textContent = 'Application…';
  try {
    const r = await fetch(`/api/programme/accepter${PQ}`, { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: prop.id }) });
    const data = await r.json().catch(() => ({})); if (!r.ok || !data.ok) throw new Error(data.error || 'Application impossible.');
    toast('Semaine ajoutée au programme.'); await syncUser(); renderCurrent();
  } catch (e) { toast(e.message || 'Application impossible.'); btn.disabled = false; btn.textContent = 'Appliquer au programme'; }
}
function cadreCard(c) {
  const list = xs => Array.isArray(xs) && xs.length ? `<ul>${xs.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '';
  const sec = (t, body) => body ? `<h3 class="psub">${t}</h3>${body}` : '';
  const o = c.objectifs || {};
  const objectifs = list([o.principal && `Principal : ${o.principal}`, o.secondaire && `Secondaire : ${o.secondaire}`, o.long_terme && `Plus tard : ${o.long_terme}`, o.course_cible && `Course cible : ${o.course_cible}`].filter(Boolean));
  const phases = Array.isArray(c.phases) ? `<ol>${c.phases.map(p => `<li><b>${esc(p.nom)}</b> — ${esc(p.contenu)}</li>`).join('')}</ol>` : '';
  const r = c.renforcement || {};
  const d = el('details', { class: 'card panel cadre' });
  d.innerHTML = `<summary><b>Le cadre du programme</b><small>règles suivies par Hermes${c.maj ? ` · ${esc(fmtDate(localDay(c.maj), { day: 'numeric', month: 'long', year: 'numeric' }))}` : ''}</small></summary>
    ${sec('Objectifs', objectifs)}${sec('Profil', list(c.profil))}${sec('Règles', list(c.regles))}${sec('Phases indicatives', phases)}
    ${sec('Renforcement', `${r.consigne ? `<p>${esc(r.consigne)}</p>` : ''}${list(r.exercices)}`)}${sec('Sécurité', c.securite ? `<p>${esc(c.securite)}</p>` : '')}
    ${sec('Bilan hebdomadaire', `${list(c.bilan?.collecte)}${c.bilan?.decision ? `<p>${esc(c.bilan.decision)}</p>` : ''}`)}`;
  return d;
}
function renderGarminPushCard(host, sessions, today) {
  const eligible = sessions.filter(s => (s.status || 'planned') === 'planned' && validDayKey(s.date) && s.date >= today);
  const card = el('section', { class: 'card panel garmin-push-card', 'aria-label': 'Envoi du programme vers Garmin' });
  card.innerHTML = `<div><div class="eyebrow">Compte Garmin · ${esc(PROFILE.nom || PROFILE.id || 'profil courant')}</div><h2>Envoyer sur la montre</h2><p>Programme les séances ALLURE enregistrées, prévues aujourd’hui ou plus tard. Les séances passées, réalisées ou manquées ne sont pas envoyées. La montre les recevra après synchronisation Garmin Connect.</p><p class="garmin-push-status" aria-live="polite">${eligible.length ? `${eligible.length} séance${eligible.length === 1 ? '' : 's'} prête${eligible.length === 1 ? '' : 's'} à envoyer.` : 'Aucune séance à venir à envoyer.'}</p></div><button class="btn primary" type="button" data-garmin-push${!SERVER || !eligible.length ? ' disabled' : ''}>Envoyer sur la montre</button>`;
  host.append(card);
  const button = card.querySelector('[data-garmin-push]'), status = card.querySelector('.garmin-push-status');
  const showJob = job => {
    if (!job || job.state === 'idle') return;
    if (job.state === 'running') { button.disabled = true; button.textContent = 'Envoi en cours…'; status.textContent = 'Envoi en cours via le MCP du profil sélectionné…'; return; }
    button.disabled = !eligible.length || !SERVER; button.textContent = 'Envoyer sur la montre';
    const r = job.result || {};
    if (job.state === 'ok') status.textContent = `${r.sent || 0} séance${r.sent === 1 ? '' : 's'} envoyée${r.sent === 1 ? '' : 's'} · ${r.already || 0} déjà programmée${r.already === 1 ? '' : 's'}${r.blocked ? ` · ${r.blocked} à vérifier` : ''}${r.failed ? ` · ${r.failed} échec(s)` : ''}.`;
    else status.textContent = `${r.sent ? `${r.sent} séance(s) envoyée(s), puis ` : ''}Échec de l’envoi Garmin${r.blocked ? ` · ${r.blocked} séance(s) à vérifier` : ''}. ${job.error || 'Consulte le compte Garmin et réessaie.'}`;
  };
  const getStatus = async () => {
    const response = await fetch(`/api/programme/garmin-push/status${PQ}`, { credentials: 'same-origin', cache: 'no-store' });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || 'État Garmin indisponible.');
    return data.job;
  };
  const follow = async () => {
    const started = Date.now();
    while (Date.now() - started < 5 * 60 * 1000) {
      const job = await getStatus(); showJob(job);
      if (job.state !== 'running') return;
      await new Promise(resolve => setTimeout(resolve, 1800));
    }
    button.disabled = !eligible.length; button.textContent = 'Vérifier l’envoi';
    status.textContent = 'L’envoi prend plus longtemps que prévu ; vérifie son état avant de relancer.';
  };
  button.addEventListener('click', async () => {
    if (!confirm(`Envoyer ${eligible.length} séance${eligible.length === 1 ? '' : 's'} future(s) sur le compte Garmin de ${PROFILE.nom || PROFILE.id} ?`)) return;
    button.disabled = true; button.textContent = 'Démarrage…'; status.textContent = 'Démarrage du worker Garmin…';
    try {
      const response = await fetch(`/api/programme/garmin-push${PQ}`, { method: 'POST', credentials: 'same-origin', cache: 'no-store' });
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !data.ok) throw new Error(data.error || `Lancement impossible (HTTP ${response.status}).`);
      await follow();
    } catch (error) {
      button.disabled = !eligible.length; button.textContent = 'Envoyer sur la montre';
      status.textContent = error.message || 'Impossible de contacter le worker Garmin.';
    }
  });
  if (SERVER) getStatus().then(job => { showJob(job); if (job.state === 'running') follow().catch(error => { status.textContent = error.message; }); }).catch(() => {});
}
// ---------------------------------------------------------------------------- plan : détail d'une séance (déplié)
const isRunSession = s => !['renfo', 'marche'].includes(s.type);
const STATE_SHORT = { done: 'Faite', skipped: 'Passée', today: 'Aujourd’hui', missed: 'Manquée', upcoming: 'À venir' };
// Structure de la séance dessinée : marche en gris, course en couleur, largeur proportionnelle aux minutes.
function stepBar(s) {
  const st = (Array.isArray(s.etapes) ? s.etapes : []).filter(x => num(x.minutes) > 0); if (st.length < 2) return '';
  return `<div class="stepbar" aria-hidden="true">${st.map(x => { const walk = /marche|retour au calme|récup/i.test(x.label || ''); return `<span class="${walk ? 'walk' : 'run'}" style="flex:${num(x.minutes)};--c:var(--t-${sessionType(s)})"><b>${fr(x.minutes)} min</b><small>${esc(walk ? 'marche' : (x.label || 'course').replace(/^course\s*/i, 'course ').trim())}</small></span>`; }).join('')}</div>`;
}
function sessionBody(s) {
  const run = s.activityId ? RUNS.find(a => a.id === s.activityId) : null; const target = sessionTarget(s);
  const assoc = `<option value="">Pas de sortie associée</option>` + programCandidates(s).map(a => `<option value="${esc(a.id)}"${a.id === s.activityId ? ' selected' : ''}>${esc(fmtDate(a._d, { weekday: 'short', day: 'numeric', month: 'short' }))} · ${fmtKm(a.distance_metres)} km · ${fmtDur(a.duree_secondes)}</option>`).join('');
  const main = s.status === 'done'
    ? `<button class="btn" type="button" data-action="toggle" data-id="${esc(s.id)}">Annuler « faite »</button>`
    : s.status === 'skipped' ? `<button class="btn" type="button" data-action="unskip" data-id="${esc(s.id)}">Remettre au programme</button>`
    : s.date > dayKey(NOW) ? `<span class="program-muted">${isRunSession(s) ? 'Ta sortie la validera toute seule.' : 'À cocher le jour J.'}</span><button class="btn" type="button" data-action="skip" data-id="${esc(s.id)}">Passer</button>`
    : `<button class="btn primary" type="button" data-action="toggle" data-id="${esc(s.id)}">✓ ${isRunSession(s) ? 'C’est fait' : 'Séance faite'}</button><button class="btn" type="button" data-action="skip" data-id="${esc(s.id)}">Passer</button>`;
  return `${stepBar(s)}${target ? `<p class="ptarget">${target}</p>` : ''}
    ${Array.isArray(s.etapes) && s.etapes.length ? `<ol class="psteps">${s.etapes.map(x => `<li><b>${esc(x.label)}</b>${x.minutes ? ` <span>${fr(x.minutes)} min</span>` : ''}${x.detail ? ` — ${esc(x.detail)}` : ''}</li>`).join('')}</ol>` : ''}
    ${s.notes ? `<p class="pnote">${esc(s.notes)}</p>` : ''}${s.pourquoi ? `<p class="pwhy"><b>Pourquoi :</b> ${esc(s.pourquoi)}</p>` : ''}
    ${run ? `<a class="prun" href="#sortie/${esc(run.id)}">✓ ${fmtKm(run.distance_metres)} km en ${fmtDur(run.duree_secondes)} · ${fmtPace(run.allure_moyenne_sec_km, true)} ${verdictPill(run)} <span>Voir la sortie →</span></a>` : ''}
    <div class="pactions">${main}</div>
    <details class="pedit"><summary>Modifier la séance</summary><form class="form program-edit" data-id="${esc(s.id)}"><div class="f"><label>Date</label><input name="date" type="date" value="${esc(s.date)}" required></div><div class="f"><label>Durée (min)</label><input name="minutes" type="number" min="5" max="300" step="5" value="${s.minutes}" required></div><div class="f"><label>Séance</label><input name="title" maxlength="80" value="${esc(s.title)}" required></div><div class="f"><label>Sortie associée</label><select name="activityId">${assoc}</select></div><div class="f full"><label>Consigne</label><textarea name="notes" maxlength="800" rows="2">${esc(s.notes || '')}</textarea></div><div class="fbtns"><button class="btn primary" type="submit">Enregistrer</button><button class="btn danger" type="button" data-action="delete" data-id="${esc(s.id)}">Retirer la séance</button></div></form></details>`;
}
const whenTxt = s => { const d = Math.round((startOfDay(localDay(s.date)) - startOfDay(NOW)) / DAY); return d === 0 ? 'aujourd’hui' : d === 1 ? 'demain' : fmtDate(localDay(s.date), { weekday: 'long', day: 'numeric', month: 'long' }); };

// ---------------------------------------------------------------------------- plan : où en est la semaine (séances → bilan → Hermes → appliquer)
function flowState(sorted, today) {
  const wk = dayKey(monday(NOW)), nextWk = dayKey(addDays(monday(NOW), 7));
  const week = sorted.filter(s => s.date >= wk && s.date < nextWk && s.status !== 'skipped');
  const done = week.filter(s => s.status === 'done').length;
  const left = week.filter(s => s.status === 'planned' && s.date >= today).length;
  const dem = isObj(U.demande) && U.demande.semaine === wk ? U.demande : null;
  const prop = isObj(U.proposition) ? U.proposition : null; const propNext = prop && prop.semaine?.debut === nextWk ? prop : null;
  const nextReady = sorted.some(s => s.date >= nextWk) || propNext?.statut === 'appliquee';
  const endOfWeek = NOW.getDay() === 0 || NOW.getDay() >= 5;
  if (propNext?.statut === 'proposee') return { step: 3, week, done, title: 'Hermes a préparé ta semaine prochaine', text: `Décision : ${propNext.decision || '—'}. Relis-la, puis applique-la d’un clic.`, cta: ['Voir la proposition', 'coachProp'] };
  if (nextReady) return { step: 4, week, done, title: 'Semaine prochaine prête ✓', text: left ? `Il te reste ${left} séance${left > 1 ? 's' : ''} cette semaine.` : 'Tout est en place. Profite de ta récupération.' };
  if (dem && (!prop || prop.demandeId !== dem.id)) return { step: 2, week, done, wait: true, title: 'Hermes prépare ta semaine…', text: `Bilan envoyé ${fmtDate(dem.creeLe, { weekday: 'long', hour: '2-digit', minute: '2-digit' })}. Il te prévient sur Discord, en général en quelques minutes.`, cta: ['Actualiser', 'reload'] };
  if (!left || endOfWeek) return { step: 1, week, done, title: 'C’est l’heure du bilan', text: 'Deux minutes pour dire à Hermes comment s’est passée ta semaine : il prépare la suivante.', cta: ['Faire mon bilan', 'bilan'] };
  return { step: 0, week, done, title: `${left} séance${left > 1 ? 's' : ''} à faire cette semaine`, text: 'Le bilan s’ouvre en fin de semaine (vendredi), ou dès que toutes tes séances sont passées.' };
}
function flowCard(f) {
  const steps = ['Séances', 'Bilan', 'Hermes propose', 'Appliquer'];
  const card = el('section', { class: `card flowcard${f.wait ? ' is-wait' : ''}`, 'aria-label': 'Où en est ta semaine' });
  card.innerHTML = `<ol class="flow">${steps.map((l, i) => `<li class="${i < f.step ? 'ok' : i === f.step ? 'now' : ''}"><i>${i < f.step ? '✓' : i + 1}</i><span>${l}</span></li>`).join('')}</ol>
    <div class="flowmain"><div><h2>${esc(f.title)}</h2><p>${esc(f.text)}</p>${f.week.length ? `<div class="flowcount"><div class="program-progress"><i style="width:${Math.round(f.done / f.week.length * 100)}%"></i></div><span>${f.done}/${f.week.length} séance${f.week.length > 1 ? 's' : ''} faite${f.done > 1 ? 's' : ''} cette semaine</span></div>` : ''}</div>${f.cta ? `<button class="btn primary" type="button" data-flow="${f.cta[1]}">${esc(f.cta[0])}</button>` : ''}</div>`;
  const b = card.querySelector('[data-flow]');
  if (b) b.onclick = async () => {
    const t = b.dataset.flow;
    if (t === 'reload') { b.disabled = true; await syncUser(); renderProgramme(); return; }
    const target = $(t); if (!target) return; if (target.tagName === 'DETAILS') target.open = true;
    target.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };
  return card;
}

// ---------------------------------------------------------------------------- plan : la séance à faire maintenant
function focusCard(sorted, today) {
  const todays = sorted.filter(s => s.date === today && s.status === 'planned');
  const doneToday = sorted.filter(s => s.date === today && s.status === 'done');
  const next = sorted.find(s => s.date > today && s.status === 'planned');
  const s = todays[0] || next; if (!s) return null;
  const isToday = s.date === today;
  const card = el('section', { class: `card focuscard${isToday ? ' is-today' : ''}` });
  const lead = isToday ? 'À faire aujourd’hui' : `${doneToday.length ? 'Séance du jour faite ✓ · ' : 'Repos aujourd’hui · '}prochaine séance ${whenTxt(s)}`;
  card.innerHTML = `<div class="eyebrow">${esc(cap(lead))}</div><h2><i class="dot t-${sessionType(s)}"></i>${esc(s.title)}</h2><div class="focusmeta">${sessionSize(s)} · ${esc(P_TYPES[sessionType(s)])}</div>${sessionBody(s)}${todays.length > 1 ? `<p class="program-muted">Aussi aujourd’hui : ${todays.slice(1).map(x => esc(x.title)).join(', ')} (voir la semaine ci-dessous).</p>` : ''}`;
  return card;
}

// ---------------------------------------------------------------------------- plan : la semaine en liste dépliable
function weekList(sorted, today) {
  const thisKey = dayKey(monday(NOW)); const weekKey = s => dayKey(monday(localDay(s.date)));
  const known = new Set([thisKey]);
  for (const w of PROGRAM.semaines || []) if (validDayKey(w.debut)) known.add(dayKey(monday(localDay(w.debut))));
  for (const s of sorted) if (validDayKey(s.date)) known.add(weekKey(s));
  const keys = [...known].sort(); if (!keys.includes(selectedProgramWeek)) selectedProgramWeek = thisKey;
  const idx = keys.indexOf(selectedProgramWeek), start = localDay(selectedProgramWeek);
  const ss = sorted.filter(s => weekKey(s) === selectedProgramWeek); const theme = (PROGRAM.semaines || []).find(w => w.debut === selectedProgramWeek) || {};
  const card = el('section', { class: 'card panel weeklist', 'aria-label': 'Séances de la semaine' });
  const rel = selectedProgramWeek === thisKey ? 'Cette semaine' : selectedProgramWeek > thisKey ? 'Semaine prochaine' : 'Semaine passée';
  let rows = '';
  for (let i = 0; i < 7; i++) {
    const d = addDays(start, i), k = dayKey(d), daySs = ss.filter(s => s.date === k);
    const linked = new Set(daySs.map(s => s.activityId).filter(Boolean)); const extra = RUNS.filter(a => dayKey(a._d) === k && !linked.has(a.id));
    const lbl = `<span class="dlbl"><small>${esc(fmtDate(d, { weekday: 'short' }).replace('.', ''))}</small><b>${d.getDate()}</b></span>`;
    const isT = k === today ? ' is-today' : '';
    if (!daySs.length && !extra.length) { rows += `<div class="dayrow rest${isT}">${lbl}<span class="dmain"><small>Repos</small></span></div>`; continue; }
    daySs.forEach((s, j) => { const st = sessionState(s); rows += `<details class="dayrow st-${st}${isT}"${k === today && st !== 'done' ? ' open' : ''}><summary>${j ? '<span class="dlbl"></span>' : lbl}<span class="dmain"><i class="dot t-${sessionType(s)}"></i><b>${esc(s.title)}</b><small>${sessionSize(s)}</small></span><span class="pstate">${STATE_SHORT[st]}</span></summary><div class="dbody">${sessionBody(s)}</div></details>`; });
    extra.forEach((a, j) => { rows += `<a class="dayrow extra${isT}" href="#sortie/${esc(a.id)}">${daySs.length || j ? '<span class="dlbl"></span>' : lbl}<span class="dmain"><i class="dot t-autre"></i><b>Sortie hors programme</b><small>${fmtKm(a.distance_metres)} km · ${fmtDur(a.duree_secondes)}</small></span><span class="pstate">Faite</span></a>`; });
  }
  card.innerHTML = `<div class="weekhead"><button class="iconnav" type="button" data-week-nav="prev" aria-label="Semaine précédente"${idx <= 0 ? ' disabled' : ''}>‹</button><div><div class="eyebrow">${rel}</div><h2>${esc(fmtDate(start, { day: 'numeric', month: 'short' }))} – ${esc(fmtDate(addDays(start, 6), { day: 'numeric', month: 'short' }))}${theme.theme ? ` · ${esc(theme.theme)}` : ''}</h2></div><button class="iconnav" type="button" data-week-nav="next" aria-label="Semaine suivante"${idx >= keys.length - 1 ? ' disabled' : ''}>›</button></div>
    ${theme.note ? `<details class="presume weeknote"><summary>Consigne de la semaine</summary><p>${esc(theme.note)}</p></details>` : ''}
    <div class="days">${rows}</div>${PROGRAM.mode === 'hebdomadaire' && !ss.length ? '<p class="week-empty">Pas encore de séance pour cette semaine : elle arrive après ton bilan.</p>' : ''}`;
  card.querySelectorAll('[data-week-nav]').forEach(b => b.onclick = () => { const n = idx + (b.dataset.weekNav === 'next' ? 1 : -1); if (n >= 0 && n < keys.length) { selectedProgramWeek = keys[n]; renderProgramme(); } });
  return card;
}

// ---------------------------------------------------------------------------- plan : proposition d'Hermes
function proposalCard(prop) {
  const box = el('div', { class: 'card panel coachcard', id: 'coachProp' }); const wd = localDay(prop.semaine.debut);
  box.innerHTML = `<div class="panelhead"><div><span class="eyebrow">Proposition d’Hermes · ${esc(fmtDate(prop.creeLe, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }))}</span><h2>Semaine du ${esc(fmtDate(wd, { day: 'numeric', month: 'long' }))}${prop.semaine.theme ? ` · ${esc(prop.semaine.theme)}` : ''}</h2></div><span class="pdecision d-${esc((prop.decision || '').normalize('NFD').replace(/[^A-Za-z]/g, '').toLowerCase())}">${esc(prop.decision)}</span></div>
    <p><b>Pourquoi :</b> ${esc(prop.justification)}</p>${prop.semaine.note ? `<p class="program-muted">${esc(prop.semaine.note)}</p>` : ''}
    ${proposalTable(prop.sessions)}
    <div class="fbtns applybar"><button class="btn primary" type="button" data-accept>✓ Appliquer cette semaine</button><span class="program-muted">Pour changer quelque chose : réponds à Hermes sur Discord.</span></div>
    <details class="presume"><summary>Bilan de la semaine écoulée</summary><p>${esc(prop.bilan)}</p></details>
    <details class="presume"><summary>Point d’étape</summary>${pointEtapeHtml(prop.point_etape)}</details>
    ${(prop.avertissements || []).length ? `<p class="program-muted">⚠️ ${prop.avertissements.map(esc).join(' · ')}</p>` : ''}`;
  box.querySelector('[data-accept]').onclick = e => acceptProposal(e.currentTarget, prop);
  return box;
}

// ---------------------------------------------------------------------------- plan : bilan de la semaine (touches, pré-rempli)
function bilanCard(flow) {
  const wk = dayKey(monday(NOW)); const dem = isObj(U.demande) && U.demande.id ? U.demande : null;
  const last = (PROGRAM.bilans || []).slice(-1)[0];
  // Pré-remplissage : ce que la montre et le plan savent déjà. Le bilan déjà envoyé cette semaine fait foi.
  const pre = {}; const hints = {};
  const weekRuns = RUNS.filter(a => a._d >= monday(NOW)); const rpes = weekRuns.map(a => num(noteOf(a)?.rpe)).filter(Boolean);
  if (rpes.length) { pre.rpe = Math.round(mean(rpes)); hints.rpe = `moyenne de tes ${rpes.length} sortie${rpes.length > 1 ? 's' : ''} notée${rpes.length > 1 ? 's' : ''}`; }
  const nights = healthDays(7).map(d => d.v.sommeil?.sommeil_secondes).filter(Number.isFinite);
  if (nights.length >= 3) { pre.sommeil_h = Math.round(mean(nights) / 1800) / 2; hints.sommeil_h = `d’après ta montre (${nights.length} nuits)`; }
  const wkSessions = PROGRAM.sessions.filter(s => s.date >= wk && s.date < dayKey(addDays(monday(NOW), 7)));
  const renfoDone = wkSessions.filter(s => s.type === 'renfo' && s.status === 'done').length;
  if (wkSessions.some(s => s.type === 'renfo')) { pre.renfo = Math.min(2, renfoDone); hints.renfo = 'd’après ton plan'; }
  const missed = wkSessions.filter(s => sessionState(s) === 'missed');
  pre.manquees = missed.length ? missed.map(s => `${fmtDate(localDay(s.date), { weekday: 'long' })} : ${s.title}`).join(', ') : 'aucune';
  const sent = dem && dem.semaine === wk; const b = sent ? (dem.bilan || {}) : pre; if (sent) for (const k of Object.keys(hints)) delete hints[k];
  const chips = (name, vals, labels) => `<div class="chips" data-name="${name}">${vals.map((v, i) => `<button type="button" data-v="${v}" class="${String(b[name] ?? '') === String(v) ? 'on' : ''}">${labels ? labels[i] : v}</button>`).join('')}</div><input type="hidden" name="${name}" value="${esc(b[name] ?? '')}">`;
  const scale = (name, label, lo, hi) => `<div class="q"><label>${label}</label>${chips(name, Array.from({ length: hi - lo + 1 }, (_, i) => lo + i))}<div class="scalelbl"><span>${name === 'douleur' ? 'aucune' : 'faible'}</span><span>${name === 'rpe' ? 'à fond' : 'forte'}</span></div>${hints[name] ? `<small class="prefill">Pré-rempli ${hints[name]}</small>` : ''}</div>`;
  const d = el('details', { class: 'card panel bilancard', id: 'bilan' }); if (flow && (flow.step === 1 || flow.step === 2)) d.open = true;
  d.innerHTML = `<summary><div><div class="eyebrow">Bilan de la semaine</div><h2>${sent ? 'Bilan envoyé ✓' : 'Raconte ta semaine à Hermes'}</h2><p>${sent ? 'Tu peux le corriger et le renvoyer si besoin.' : 'Il lit déjà tes sorties ; dis-lui ce que la montre ne sait pas. Ce qui est pré-rempli peut être changé.'}</p></div></summary>
    <form class="bilanform">
      <fieldset><legend>Tes sorties</legend>
        ${scale('rpe', 'Effort moyen', 1, 10)}
        <div class="q"><label>En footing, tu pouvais parler…</label>${chips('parole', ['phrases complètes', 'phrases courtes', 'quelques mots'], ['en phrases complètes', 'en phrases courtes', 'quelques mots'])}</div>
        <div class="q"><label>Renforcement fait cette semaine</label>${chips('renfo', [0, 1, 2], ['aucun', '1 fois', '2 fois'])}${hints.renfo ? `<small class="prefill">Pré-rempli ${hints.renfo}</small>` : ''}</div>
        <div class="q"><label for="b_manq">Séances manquées</label><input id="b_manq" name="manquees" maxlength="200" value="${esc(b.manquees || '')}"></div>
      </fieldset>
      <fieldset><legend>Ton corps</legend>
        ${scale('douleur', 'Douleur la plus forte', 0, 10)}
        <div class="q"><label for="b_lieu">Où ?</label><input id="b_lieu" name="douleur_lieu" maxlength="120" value="${esc(b.douleur_lieu || '')}" placeholder="genou, mollet… (laisser vide si aucune)"></div>
        <div class="q"><label for="b_sh">Sommeil moyen (heures)</label><input id="b_sh" name="sommeil_h" type="number" inputmode="decimal" min="3" max="12" step="0.5" value="${esc(b.sommeil_h ?? '')}">${hints.sommeil_h ? `<small class="prefill">Pré-rempli ${hints.sommeil_h}</small>` : ''}</div>
        ${scale('sommeil_qualite', 'Qualité du sommeil', 1, 10)}${scale('fatigue', 'Fatigue', 1, 10)}${scale('stress', 'Stress', 1, 10)}
      </fieldset>
      <fieldset><legend>En mots</legend>
        <div class="q"><label for="b_sens">Sensations pendant, après, le lendemain</label><textarea id="b_sens" name="sensations" maxlength="800" rows="2" placeholder="jambes lourdes, bien dormi, point de côté…">${esc(b.sensations || '')}</textarea></div>
        <div class="q"><label for="b_contr">Contraintes pour la semaine prochaine</label><textarea id="b_contr" name="contraintes" maxlength="500" rows="2" placeholder="jours disponibles, déplacement, fêtes…">${esc(b.contraintes || '')}</textarea></div>
      </fieldset>
      <div class="fbtns"><button class="btn primary" type="submit">${sent ? 'Renvoyer le bilan' : 'Envoyer à Hermes'}</button>${last ? `<span class="program-muted">Dernière décision : ${esc(last.decision)} (semaine du ${esc(fmtDate(localDay(last.semaine), { day: 'numeric', month: 'short' }))})</span>` : ''}</div>
    </form>`;
  d.querySelectorAll('.chips').forEach(g => g.addEventListener('click', e => {
    const btn = e.target.closest('button[data-v]'); if (!btn) return; const input = g.nextElementSibling; const on = !btn.classList.contains('on');
    g.querySelectorAll('button').forEach(x => x.classList.remove('on')); if (on) btn.classList.add('on'); input.value = on ? btn.dataset.v : '';
  }));
  const f = d.querySelector('form');
  f.onsubmit = async e => {
    e.preventDefault(); const fd = new FormData(f); const bilan = {};
    for (const [k, v] of fd.entries()) { if (v === '') continue; bilan[k] = ['rpe', 'douleur', 'sommeil_h', 'sommeil_qualite', 'fatigue', 'stress', 'renfo'].includes(k) ? Number(v) : String(v); }
    if (!bilan.douleur) delete bilan.douleur_lieu;
    U.demande = { id: `d-${Date.now().toString(36)}`, creeLe: new Date().toISOString(), semaine: wk, bilan };
    const ok = await pushUser('demande'); toast(ok ? 'Bilan envoyé : Hermes prépare la semaine suivante.' : 'Envoi impossible pour le moment.'); renderProgramme(); window.scrollTo({ top: 0, behavior: 'smooth' });
  };
  return d;
}

// ---------------------------------------------------------------------------- plan : page
function moreCard(title, sub, content) { const d = el('details', { class: 'card panel more' }); d.innerHTML = `<summary><b>${title}</b>${sub ? `<small>${sub}</small>` : ''}</summary>`; d.append(content); return d; }
function renderProgramme() {
  const host = $('programmePanel'); host.innerHTML = '';
  if (!PROGRAM) { host.append(hermesCard(false), quickStartCard()); return; }
  const today = dayKey(NOW); const sorted = PROGRAM.sessions.slice().sort((a, b) => a.date.localeCompare(b.date));
  if (!sorted.length && !(PROGRAM.semaines || []).length) { host.append(hermesCard(false), quickStartCard()); return; }
  const weekly = PROGRAM.mode === 'hebdomadaire' || !!PROGRAM.cadre;
  const flow = weekly ? flowState(sorted, today) : null;
  if (flow) host.append(flowCard(flow));
  const prop = pendingProposal(); if (prop && weekly) host.append(proposalCard(prop));
  const focus = focusCard(sorted, today); if (focus) host.append(focus);
  host.append(weekList(sorted, today));
  if (weekly && !prop) host.append(bilanCard(flow));
  // --- le secondaire, replié
  const more = el('div', { class: 'moregroup' }); host.append(more);
  more.append(el('h3', { class: 'moretitle' }, 'Plus d’options'));
  const done = sorted.filter(s => s.status === 'done').length;
  const summary = el('div', { html: `${PROGRAM.objectif ? `<p>${esc(PROGRAM.objectif)}</p>` : ''}<div class="program-progress"><i style="width:${sorted.length ? Math.round(done / sorted.length * 100) : 0}%"></i></div><p class="program-muted">${done} séance${done > 1 ? 's' : ''} faite${done > 1 ? 's' : ''} sur ${sorted.length} depuis le ${fmtDate(localDay(PROGRAM.startDate || sorted[0].date), { day: 'numeric', month: 'long' })}${PROGRAM.maj ? ` · mis à jour le ${fmtDate(PROGRAM.maj, { day: 'numeric', month: 'short' })}` : ''}.</p>${PROGRAM.resume ? `<p>${esc(PROGRAM.resume)}</p>` : ''}${PROGRAM.point_etape ? `<h3 class="psub">Point d’étape</h3>${pointEtapeHtml(PROGRAM.point_etape)}` : ''}` });
  more.append(moreCard(esc(PROGRAM.titre || 'Mon programme'), PROGRAM.auteur === 'hermes' ? 'conçu avec Hermes' : '', summary));
  const garmin = el('div'); renderGarminPushCard(garmin, sorted, today);
  more.append(moreCard('Envoyer mes séances sur la montre', `compte Garmin de ${esc(PROFILE.nom || PROFILE.id || 'ce profil')}`, garmin));
  if (PROGRAM.cadre) { const c = cadreCard(PROGRAM.cadre); c.classList.remove('card', 'panel'); c.open = true; more.append(moreCard('Les règles du programme', 'ce que suit Hermes', c)); }
  const h = hermesCard(true); h.classList.remove('card', 'panel'); more.append(moreCard('Parler à Hermes', 'phrases toutes prêtes à copier', h));
  const addForm = el('form', { class: 'form', html: `<div class="f"><label>Date</label><input type="date" name="date" value="${dayKey(addDays(NOW, 1))}" required></div><div class="f"><label>Type de séance</label><select name="kind">${Object.entries(P_TYPES).map(([k, v]) => `<option value="${k}">${v}</option>`).join('')}</select></div><div class="f"><label>Durée (min)</label><input type="number" name="minutes" min="5" max="300" step="5" value="30" required></div><div class="f"><label>Consigne</label><input name="notes" maxlength="800" placeholder="Facile, conversation possible"></div><div class="fbtns"><button class="btn primary" type="submit">Ajouter au programme</button><button class="btn" id="programExport" type="button">Exporter une sauvegarde</button><button class="btn" id="programImportButton" type="button">Importer</button><input id="programImportFile" type="file" accept="application/json,.json" hidden><button class="btn danger" id="programDelete" type="button">Supprimer le programme</button></div>` });
  more.append(moreCard('Outils manuels', 'ajouter une séance, sauvegarder, supprimer', addForm));
  addForm.onsubmit = e => {
    e.preventDefault(); const fd = new FormData(addForm), date = fd.get('date'), minutes = Number(fd.get('minutes'));
    if (!validDayKey(date) || !Number.isFinite(minutes) || minutes < 5 || minutes > 300) return toast('Vérifie la date et la durée.');
    const kind = fd.get('kind');
    PROGRAM.sessions.push({ id: `u-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`, date, minutes, type: kind, title: P_TYPES[kind] || 'Séance', notes: String(fd.get('notes') || '').slice(0, 800), status: 'planned', activityId: null });
    saveProgram(PROGRAM); toast('Séance ajoutée.'); renderProgramme();
  };
  $('programExport').onclick = () => { const blob = new Blob([JSON.stringify({ schema: 'allure-programme', version: 1, exportedAt: new Date().toISOString(), program: PROGRAM }, null, 2)], { type: 'application/json' }); const url = URL.createObjectURL(blob), a = el('a', { href: url, download: 'allure-programme.json' }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); toast('Sauvegarde du programme exportée.'); };
  $('programImportButton').onclick = () => $('programImportFile').click();
  $('programImportFile').onchange = e => importProgramBackup(e.currentTarget);
  $('programDelete').onclick = () => { if (confirm('Supprimer ce programme ? Une sauvegarde exportée ne sera pas effacée.')) { saveProgram({}); renderProgramme(); toast('Programme supprimé.'); } };
  // --- actions sur les séances (carte du jour et liste de la semaine)
  host.querySelectorAll('.program-edit').forEach(form => form.onsubmit = e => {
    e.preventDefault(); const s = PROGRAM.sessions.find(x => x.id === form.dataset.id); if (!s) return;
    const fd = new FormData(form), date = fd.get('date'), minutes = Number(fd.get('minutes'));
    if (!validDayKey(date) || !Number.isFinite(minutes) || minutes < 5 || minutes > 300) return toast('Vérifie la date et la durée (5 à 300 min).');
    s.date = date; s.minutes = minutes; s.title = String(fd.get('title') || '').slice(0, 80); s.notes = String(fd.get('notes') || '').slice(0, 800); s.activityId = fd.get('activityId') || null;
    if (s.activityId) s.status = 'done';
    saveProgram(PROGRAM); toast('Séance mise à jour.'); renderProgramme();
  });
  host.querySelectorAll('button[data-action]').forEach(b => b.onclick = () => {
    const s = PROGRAM.sessions.find(x => x.id === b.dataset.id); if (!s) return;
    if (b.dataset.action === 'delete') { if (!confirm('Retirer cette séance du programme ?')) return; PROGRAM.sessions = PROGRAM.sessions.filter(x => x.id !== s.id); }
    else if (b.dataset.action === 'skip') { s.status = 'skipped'; s.activityId = null; toast('Séance passée : pas de rattrapage, c’est la règle.'); }
    else if (b.dataset.action === 'unskip') { s.status = 'planned'; }
    else if (b.dataset.action === 'toggle') { s.status = s.status === 'done' ? 'planned' : 'done'; if (s.status !== 'done') s.activityId = null; else toast('Bravo, séance validée ✓'); }
    saveProgram(PROGRAM); renderProgramme();
  });
}

function renderSettings() {
  const f = $('profileForm');
  const field = (k, label, type = 'number', hint = '', extra = '') => `<div class="f"><label for="f_${k}">${label}</label><input id="f_${k}" name="${k}" type="${type}" value="${esc(S[k] ?? '')}" ${extra}><small>${hint}</small></div>`;
  f.innerHTML = field('prenom', 'Prénom', 'text', 'Pour le bonjour.') + field('annee_naissance', 'Année de naissance', 'number', 'Sert à estimer la FC max si tu ne la connais pas.', 'min="1920" max="2020"') + field('fc_max', 'FC max (bpm)', 'number', HR.maxEst ? `Actuellement estimée à ${HR.max} (${HR.maxEst === 'observé' ? 'd’après tes sorties' : 'd’après ton âge'}).` : 'La plus fiable : observée en fin de côte ou de fractionné.', 'min="100" max="230"') + field('fc_repos', 'FC de repos (bpm)', 'number', HR.restEst ? 'Par défaut 60. Mesure-la au réveil.' : 'Au réveil, allongé.', 'min="30" max="110"') + field('fc_seuil', 'FC seuil (bpm)', 'number', 'Optionnel : FC moyenne tenue ~1 h à fond. Permet la méthode « seuil ».', 'min="100" max="230"') +
    `<div class="f"><label for="f_methode">Méthode de zones</label><select id="f_methode" name="methode_zones"><option value="fc_max"${S.methode_zones === 'fc_max' ? ' selected' : ''}>% de la FC max</option><option value="karvonen"${S.methode_zones === 'karvonen' ? ' selected' : ''}>Karvonen (réserve cardiaque)</option><option value="seuil"${S.methode_zones === 'seuil' ? ' selected' : ''}>% de la FC seuil</option></select><small>${HR.methodFallback ? 'Méthode choisie impossible avec les valeurs saisies : repli sur % FC max.' : 'Karvonen demande FC max + FC repos.'}</small></div>` +
    field('objectif_km_semaine', 'Objectif hebdo (km)', 'number', 'Affiché sur la page d’accueil.', 'min="1" max="300" step="1"') + field('poids_kg', 'Poids (kg)', 'number', 'Informatif.', 'min="30" max="200" step="0.1"') +
    `<div class="f"><label for="f_mode">Affichage</label><select id="f_mode" name="mode"><option value="simple"${!isDetail() ? ' selected' : ''}>Vue simple : l’essentiel</option><option value="detail"${isDetail() ? ' selected' : ''}>Vue détaillée : tous les indicateurs</option></select><small>La vue simple masque les indicateurs avancés (charge, efficacité, cadence…).</small></div>` +
    `<div class="fbtns"><button class="btn primary" type="submit">Enregistrer</button></div>`;
  f.onsubmit = e => { e.preventDefault(); const fd = new FormData(f); const patch = {}; for (const [k, v] of fd.entries()) patch[k] = k === 'prenom' || k === 'methode_zones' || k === 'mode' ? (v || null) : (v === '' ? null : Number(v)); saveSettings(patch); toast('Profil enregistré.'); };
  renderGoalForm();
  // zones
  const zt = $('zonesTable');
  if (!HR.bounds) { $('zonesSummary').textContent = 'Zones indisponibles : renseigne ta FC max ou ton année de naissance.'; zt.innerHTML = ''; }
  else {
    $('zonesSummary').textContent = `Basées sur ${HR.method === 'seuil' ? `une FC seuil de ${HR.lthr}` : HR.method === 'karvonen' ? `FC max ${HR.max} et FC repos ${HR.rest}` : `une FC max de ${HR.max}`}${HR.maxEst ? ' (estimée)' : ''}.`;
    const b = HR.bounds.map(Math.round); const lo = [0, ...b], hi = [...b, null];
    zt.innerHTML = `<table class="zonet"><tbody>${ZONE_NAMES.map((n, i) => `<tr><td><i style="background:var(--z${i + 1})"></i><b>Z${i + 1}</b> ${n}</td><td class="r">${i === 0 ? `< ${hi[0]}` : hi[i] ? `${lo[i]}–${hi[i]}` : `≥ ${lo[i]}`} bpm</td><td class="muted">${['footing très lent, récupération', 'endurance fondamentale : la majorité des sorties', 'allure soutenue mais conversation possible', 'proche du seuil, phrases courtes', 'fractionné, impossible de parler'][i]}</td></tr>`).join('')}</tbody></table>`;
  }
  // chaussures
  renderShoes();
  // audit
  const e = DB.etat || {};
  $('auditText').textContent = `${ACT.length} activités (${RUNS.length} de course) à partir de ${e.fichiers_sources ?? '?'} fichiers. Dernière synchronisation : ${e.derniere_synchro ? fmtDate(e.derniere_synchro, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'inconnue'}${e.synchro_ok === false ? ` (échec : ${e.erreur_synchro || '?'})` : ''}. Dashboard généré le ${fmtDate(DB.generated_at, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}. Priorité des formats : FIT > TCX > GPX > KML > CSV.${(e.erreurs || []).length ? ` ${e.erreurs.length} erreur(s) de traitement : ${e.erreurs.map(x => x.fichier || x.date).join(', ')}.` : ''}`;
  $('auditTable').innerHTML = `<table><thead><tr><th>Date</th><th>Type lu</th><th>Formats</th><th class="r">Distance</th><th>GPS</th><th>FC</th><th>Fichiers</th></tr></thead><tbody>${ACT.slice().reverse().map(a => `<tr class="link" data-id="${esc(a.id)}"><td>${esc(fmtDate(a._d, { day: 'numeric', month: 'short', year: '2-digit' }))}</td><td>${esc(a.type_brut || a.type)}</td><td>${esc((a.formats_associes || []).join(', '))}</td><td class="r">${fmtKm(a.distance_metres)} km</td><td>${a.gps ? 'oui' : '—'}</td><td>${a.fc_moyenne_bpm ? 'oui' : '—'}</td><td class="muted" style="white-space:normal;max-width:320px">${esc((a.fichiers_sources || []).join(' · '))}</td></tr>`).join('')}</tbody></table>`;
  $('auditTable').querySelectorAll('tr.link').forEach(tr => tr.addEventListener('click', () => { location.hash = `sortie/${tr.dataset.id}`; }));
}
function renderShoes() {
  const box = $('shoesBox'); const shoes = Array.isArray(S.chaussures) ? S.chaussures : [];
  const kmOf = s => (num(s.km_initiaux) || 0) + sum(RUNS.filter(a => (!s.depuis || a._d >= new Date(s.depuis)) && (!s.jusqua || a._d < new Date(s.jusqua))).map(a => a.distance_metres)) / 1000;
  box.innerHTML = '';
  const list = el('div', { class: 'shoes' });
  shoes.forEach((s, i) => { const km = kmOf(s); const lim = num(s.limite_km) || 700; list.append(el('div', { class: 'shoe', html: `<div><b>${esc(s.nom || 'Paire')}</b> <small>depuis le ${esc(fmtDate(s.depuis, { day: 'numeric', month: 'short', year: 'numeric' }))}${s.jusqua ? ` jusqu’au ${esc(fmtDate(s.jusqua, { day: 'numeric', month: 'short', year: 'numeric' }))}` : ''}</small><div class="track"><i style="width:${clamp(km / lim * 100, 0, 100)}%;background:${km > lim ? 'var(--bad)' : km > lim * 0.8 ? 'var(--warn)' : 'var(--accent)'}"></i></div><small>${fr(km)} / ${lim} km conseillés avant de surveiller l’usure</small></div><div><div class="km">${fr(km)} km</div><button type="button" data-i="${i}">retirer</button></div>` })); });
  box.append(list);
  list.querySelectorAll('button[data-i]').forEach(b => b.onclick = () => { const arr = shoes.slice(); arr.splice(Number(b.dataset.i), 1); saveSettings({ chaussures: arr }); });
  const form = el('form', { class: 'form', style: 'margin-top:10px', html: `<div class="f"><label>Nom</label><input name="nom" required placeholder="Pegasus 41"></div><div class="f"><label>Depuis le</label><input name="depuis" type="date" value="${dayKey(NOW)}"></div><div class="f"><label>Km déjà faits</label><input name="km_initiaux" type="number" value="0" min="0"></div><div class="f"><label>Seuil d’usure (km)</label><input name="limite_km" type="number" value="700" min="100"></div><div class="fbtns"><button class="btn" type="submit">+ Ajouter une paire</button></div>` });
  form.onsubmit = e => { e.preventDefault(); const fd = new FormData(form); saveSettings({ chaussures: [...shoes, { nom: fd.get('nom'), depuis: fd.get('depuis'), km_initiaux: Number(fd.get('km_initiaux')) || 0, limite_km: Number(fd.get('limite_km')) || 700 }] }); };
  box.append(form);
}

// ============================================================================ interactions globales
function setPeriod(p) { state.period = p === 'all' ? 'all' : Number(p); renderCurrent(); }
document.querySelectorAll('#periodRow button').forEach(b => b.addEventListener('click', () => setPeriod(b.dataset.period)));
document.querySelectorAll('#typeRow button').forEach(b => b.addEventListener('click', () => { state.type = b.dataset.type; renderRuns(); }));
$('runSearch').addEventListener('input', e => { state.search = e.target.value; renderRuns(); });
$('runSort').addEventListener('change', e => { state.sort = e.target.value; renderRuns(); });
// thème
const THEME_KEY = 'allure.theme';
function applyTheme(t) {
  if (t === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  const icon = t === 'dark' ? 'i-moon' : t === 'light' ? 'i-sun' : 'i-auto', label = `Thème ${t === 'auto' ? 'auto' : t === 'dark' ? 'sombre' : 'clair'}`;
  for (const id of ['themeBtn', 'themeBtnM']) { const b = $(id); if (!b) continue; b.querySelector('use').setAttribute('href', `#${icon}`); const s = b.querySelector('span'); if (s) s.textContent = label; b.title = label; }
  document.querySelector('meta[name=theme-color]').setAttribute('content', isDark() ? '#0b0b0f' : '#f5f5f8');
}
let theme = 'auto'; try { theme = localStorage.getItem(THEME_KEY) || 'auto'; } catch (e) { /* ignore */ }
applyTheme(theme);
for (const id of ['themeBtn', 'themeBtnM']) $(id).addEventListener('click', () => { theme = theme === 'auto' ? 'dark' : theme === 'dark' ? 'light' : 'auto'; try { localStorage.setItem(THEME_KEY, theme); } catch (e) { /* ignore */ } applyTheme(theme); if (currentMap) { currentMap.remove(); currentMap = null; } renderCurrent(); });
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if (theme === 'auto') { applyTheme('auto'); renderCurrent(); } });
// mise à jour
// Le serveur répond 202 tout de suite et lance la mise à jour en fond ; on suit GET /api/update/status
// (une requête longue serait coupée par le reverse proxy / Cloudflare avant la fin).
// Les deux boutons (barre latérale, barre mobile) reflètent le même état.
function setUpd(label, busy) {
  const d = $('updateBtn'), m = $('updateBtnM');
  d.disabled = m.disabled = !!busy; d.classList.toggle('spin', !!busy); m.classList.toggle('spin', !!busy);
  d.querySelector('span').textContent = label; m.title = label; m.setAttribute('aria-label', label);
}
async function followUpdate(startedAt) {
  const t0 = Date.now(); let fails = 0;
  setUpd('Mise à jour…', true); toast('Synchronisation et analyse en cours…', 600000);
  while (Date.now() - t0 < 25 * 60000) {
    await new Promise(res => setTimeout(res, 2500));
    let job = null;
    try { const r = await fetch(`/api/update/status${PQ}`, { credentials: 'same-origin', cache: 'no-store' }); const d = await r.json(); if (r.ok && d.ok) job = d.job; } catch (e) { /* proxy ou réseau : on réessaie */ }
    if (!job) { if (++fails >= 8) break; continue; }
    fails = 0;
    setUpd(`Mise à jour… ${Math.round((Date.now() - t0) / 1000)} s`, true);
    if (job.state === 'running') continue;
    if (job.state === 'ok' && (!startedAt || job.started_at >= startedAt)) { setUpd('Terminé', true); toast('Mise à jour terminée, rechargement…'); setTimeout(() => location.reload(), 700); return; }
    throw new Error(job.error || 'La mise à jour a échoué.');
  }
  throw new Error('Plus de nouvelles du serveur : la mise à jour continue peut-être, recharge la page dans une minute.');
}
function updateFailed(e) { setUpd('Réessayer', false); toast(e.message || 'Impossible de lancer la mise à jour.', 12000); }
async function startUpdate() {
  if (!SERVER) return toast('Ouvre le dashboard via le serveur pour lancer une mise à jour.');
  setUpd('Mise à jour…', true);
  try {
    const r = await fetch(`/api/update${PQ}`, { method: 'POST', credentials: 'same-origin', cache: 'no-store' }); const data = await r.json().catch(() => ({}));
    if (!r.ok || !data.ok) throw new Error(data.error || `Lancement de la mise à jour impossible (HTTP ${r.status}).`);
    await followUpdate(data.job && data.job.started_at);
  } catch (e) { updateFailed(e); }
}
$('updateBtn').addEventListener('click', startUpdate);
$('updateBtnM').addEventListener('click', startUpdate);
// Page rechargée pendant une mise à jour : on reprend le suivi.
if (SERVER) fetch(`/api/update/status${PQ}`, { credentials: 'same-origin', cache: 'no-store' }).then(r => r.json()).then(d => { if (d && d.ok && d.job && d.job.state === 'running' && !d.job.autre_profil) followUpdate(d.job.started_at).catch(updateFailed); }).catch(() => {});
// état de synchro
(function syncStatus() {
  const e = DB.etat || {}; const s = $('syncStatus'); const last = e.derniere_synchro ? new Date(e.derniere_synchro) : null;
  const age = last ? (NOW - last) / DAY : null;
  s.classList.toggle('ko', e.synchro_ok === false || (e.erreurs || []).length > 0); s.classList.toggle('old', e.synchro_ok !== false && age != null && age > 3);
  s.querySelector('span').textContent = last ? `Synchro ${fmtDate(last, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}` : `Généré ${fmtDate(DB.generated_at, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}`;
  s.title = e.synchro_ok === false ? `Dernière synchronisation en échec : ${e.erreur_synchro || ''}` : (e.erreurs || []).length ? `${e.erreurs.length} fichier(s) en erreur (voir Réglages)` : 'Synchronisation OK';
})();

// ============================================================================ démarrage
window.addEventListener('error', e => { try { toast(`Erreur d’affichage : ${e.message}`, 12000); } catch (_) { /* noop */ } });
// choix du profil (visible seulement s'il y en a plusieurs)
(function profileSwitch() {
  if (!PROFILE.autres?.length) return;
  for (const id of ['profileSel', 'profileSelM']) {
    const sel = $(id); if (!sel) continue;
    sel.innerHTML = [{ id: PROFILE.id, nom: PROFILE.nom }, ...PROFILE.autres].map(x => `<option value="${esc(x.id)}">${esc(x.nom)}</option>`).join('');
    sel.value = PROFILE.id; sel.hidden = false;
    sel.addEventListener('change', () => { location.href = `/?p=${encodeURIComponent(sel.value)}#accueil`; });
  }
  document.title = `Allure — ${PROFILE.nom}`;
})();
$('modeBtn').addEventListener('click', () => { saveSettings({ mode: isDetail() ? 'simple' : 'detail' }); applyMode(); toast(isDetail() ? 'Indicateurs avancés affichés.' : 'Retour à l’essentiel.', 2500); });
applyMode();
recompute(); computePR();
if (!location.hash) location.hash = 'accueil';
navigate();
syncUser();
