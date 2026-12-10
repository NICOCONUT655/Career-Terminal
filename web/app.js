/* Career Terminal — static site. Reads data.json (scan) + suivi.json (your follow-up, from decisions.csv).
   Your clicks apply at once (kept in this browser) and are saved for good through a GitHub issue you submit:
   a workflow that only accepts the repository owner writes them to decisions.csv. No token in this page. */
'use strict';
const $ = (s, el = document) => el.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const today = new Date().toISOString().slice(0, 10);
const PENDING_KEY = 'career-terminal-pending-v1';
const TIER = {1: ['🔴', 'Cible', 't1'], 2: ['🟠', 'Proche', 't2'], 3: ['🟢', 'Ouvert', 't3'], 4: ['⚪', 'Hors cible', 't4']};
const CONF = {'Ouverture observée': ['Observé', 'elevee'], 'Estimation': ['Moyenne', 'moyenne'], 'Indicatif (1 cycle)': ['Indicatif', 'indicatif']};
let DATA, SUIVI, OFFERS = [], BY_ID = {}, pending = {}, selected = new Set(), undoStack = [];
const ui = {opp: 'cibles', q: '', level: '', country: '', category: '', semester: '', limit: 150, trash: false,
            coQ: '', coFam: '', coMode: '', radarH: 60};

/* ---------- state ---------- */
function loadPending() { try { pending = JSON.parse(localStorage.getItem(PENDING_KEY) || '{}'); } catch { pending = {}; } }
function storePending() { localStorage.setItem(PENDING_KEY, JSON.stringify(pending)); renderSavebar(); }
function serverRow(key) { const [k, v] = [key[0], key.slice(2)]; return (k === 'o' ? SUIVI.offers : SUIVI.companies)[v] || {}; }
function follow(id) { return Object.assign({}, SUIVI.offers[id] || {}, (pending['o:' + id] || {}).set || {}); }
function companyFollow(name) { return Object.assign({}, SUIVI.companies[name] || {}, (pending['c:' + name] || {}).set || {}); }
function dropSynced() { // pending changes already present in suivi.json are done
  for (const [key, p] of Object.entries(pending)) {
    const row = serverRow(key);
    if (Object.entries(p.set).every(([f, v]) => (row[f] || '') === (v || ''))) delete pending[key];
  }
}
function change(kind, id, values, info = {}) {
  const key = kind + ':' + id;
  const before = pending[key] ? JSON.parse(JSON.stringify(pending[key])) : null;
  const p = pending[key] || {set: {}, info: {}};
  Object.assign(p.set, values); Object.assign(p.info, info);
  pending[key] = p;
  return [key, before];
}
function act(ids, values, label) {
  const snapshot = ids.map(id => {
    const o = BY_ID[id];
    const info = o ? {entreprise: o.company, poste: o.title, lieu: o.place, url: o.url} : {};
    if (values.statut && values.statut !== '' && !follow(id).date_candidature && values.statut !== 'À postuler') values = Object.assign({date_candidature: today}, values);
    if (values.statut && !follow(id).semestre && o && o.semester && o.semester !== 'À préciser') values = Object.assign({semestre: o.semester}, values);
    return change('o', id, values, info);
  });
  undoStack.push(snapshot); storePending(); render(); toast(label + (ids.length > 1 ? ` (${ids.length})` : ''));
}
function actCompany(name, values, label) { undoStack.push([change('c', name, values, {entreprise: name})]); storePending(); render(); toast(label); }
function undo() {
  const snap = undoStack.pop(); if (!snap) return;
  for (const [key, before] of snap) { if (before) pending[key] = before; else delete pending[key]; }
  storePending(); render(); toast('Action annulée', false);
}
function toast(text, canUndo = true) {
  const t = $('#toast');
  t.innerHTML = esc(text) + (canUndo ? ' <button class="btn ghost" id="undo">Annuler</button>' : '');
  t.classList.remove('hidden');
  if (canUndo) $('#undo').onclick = undo;
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.add('hidden'), 6000);
}

/* ---------- save through a GitHub issue ---------- */
function repo() {
  if (DATA.meta.repo) return DATA.meta.repo;
  const owner = location.hostname.split('.')[0]; const name = location.pathname.split('/').filter(Boolean)[0];
  return owner && name ? `${owner}/${name}` : '';
}
function actionList() {
  return Object.entries(pending).map(([key, p]) => {
    const kind = key[0], id = key.slice(2);
    return Object.assign(kind === 'o' ? {id} : {id: '', entreprise: id}, p.info, {set: p.set});
  });
}
function issueUrls() {
  const all = actionList(), urls = [];
  let chunk = [];
  const url = items => `https://github.com/${repo()}/issues/new?labels=career-actions&title=${encodeURIComponent('Career Terminal — enregistrer ' + items.length + ' action(s)')}&body=${encodeURIComponent('Ne modifie pas ce texte : clique simplement sur « Submit new issue » / « Create ».\n\n```json\n' + JSON.stringify(items) + '\n```\n<!-- career-terminal-actions -->')}`;
  for (const item of all) {
    if (chunk.length && url(chunk.concat([item])).length > 7000) { urls.push(url(chunk)); chunk = []; }
    chunk.push(item);
  }
  if (chunk.length) urls.push(url(chunk));
  return urls;
}
function renderSavebar() {
  const n = Object.keys(pending).length, bar = $('#savebar');
  bar.classList.toggle('hidden', !n);
  if (!n) return;
  const urls = issueUrls();
  bar.innerHTML = `<b>${n} modification(s) en attente</b><span class="muted">Appliquées dans ce navigateur. Pour les garder partout (Excel, e-mail, autres appareils) :</span>` +
    urls.map((u, i) => `<a class="btn" target="_blank" rel="noopener" href="${esc(u)}">Enregistrer sur GitHub${urls.length > 1 ? ` (${i + 1}/${urls.length})` : ''}</a>`).join('') +
    `<span class="muted">puis « Create » sur GitHub · mise à jour en ~1 min</span><button class="btn ghost" id="discard">Tout annuler</button>`;
  $('#discard').onclick = () => { if (confirm('Annuler toutes les modifications non enregistrées ?')) { pending = {}; storePending(); render(); } };
}

/* ---------- offers ---------- */
const isHidden = o => follow(o.id).masque || companyFollow(o.company).masque;
const status = o => follow(o.id).statut || '';
const submitted = s => s && s !== 'À postuler';
function stars(score) { const n = score >= 90 ? 5 : score >= 75 ? 4 : score >= 55 ? 3 : score >= 35 ? 2 : 1; return '★'.repeat(n) + '☆'.repeat(5 - n); }
function dl(o) {
  if (!o.deadline) return '';
  const d = Math.round((new Date(o.deadline) - new Date(today)) / 864e5);
  return `<span class="dl ${d <= 7 ? 'soon' : d <= 14 ? 'near' : ''}">${o.deadline.slice(8, 10)}/${o.deadline.slice(5, 7)} · J-${d}</span>`;
}
const CLOSED = ['Fermée confirmée', 'Deadline passée', 'Retirée selon Jobfeed', 'Lien expiré'];
function applyLink(o) { // exact posting in a new tab, or an explicit « unavailable » + the official career site
  const url = o.url || '', career = o.career || '';
  if (url && o.link !== 'expiré') {
    const ok = o.link === 'vérifié';
    return `<a class="apply" href="${esc(url)}" target="_blank" rel="noopener" title="${ok ? 'Lien direct vérifié' : 'Lien direct vers l’annonce officielle'}">Postuler ↗${ok ? ' <span class="ok">✓</span>' : ''}</a>`;
  }
  const why = o.link === 'expiré' ? 'Lien expiré' : 'Lien direct indisponible';
  return `<span class="nolink">${why}</span>${career ? `<a class="apply ghost" href="${esc(career)}" target="_blank" rel="noopener">Site carrière ↗</a>` : ''}`;
}
function groups(list) { // same employer + title + place = one line « ×N » (distinct official postings, never merged)
  const map = new Map();
  for (const o of list) { const k = [o.company, o.title.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim(), o.place].join('|'); if (!map.has(k)) map.set(k, []); map.get(k).push(o); }
  return [...map.values()];
}
function offerRows(list, {group = true, showWhy = true} = {}) {
  const gs = group ? groups(list) : list.map(o => [o]);
  const shown = gs.slice(0, ui.limit);
  const rows = shown.map(g => {
    const o = g[0], ids = g.map(x => x.id).join(','), f = follow(o.id), cf = companyFollow(o.company), [dot, , cls] = TIER[o.tier] || TIER[4];
    const st = status(o), hid = isHidden(o);
    return `<tr class="${submitted(st) ? 'applied' : ''} ${hid ? 'hiddenrow' : ''}" data-ids="${esc(ids)}">
      <td><input type="checkbox" class="sel" ${g.every(x => selected.has(x.id)) ? 'checked' : ''}></td>
      <td class="dot ${cls}" title="${esc((TIER[o.tier] || TIER[4])[1])}">${dot}</td>
      <td class="co"><a href="#entreprise/${encodeURIComponent(o.company)}">${esc(o.icon)} ${esc(o.company)}</a>${cf.favori ? ' <span title="Entreprise favorite">⭐</span>' : ''}</td>
      <td class="title">${esc(o.title)}${o.new ? '<span class="badge b-new">NOUVEAU</span>' : ''}${g.length > 1 ? `<span class="badge b-n" title="${g.length} postes distincts (numéros officiels différents)">×${g.length}</span>` : ''}${st ? `<span class="badge b-app">${esc(st)}</span>` : ''}
        ${showWhy ? `<div class="why">${esc(o.why)}</div>` : ''}</td>
      <td>${esc(o.level)}</td><td>${esc(o.place)}</td><td class="muted">${esc(o.category)}</td>
      <td class="stars" title="Score ${o.score}/100">${stars(o.score)}</td><td>${dl(o)}</td>
      <td class="acts">
        <button class="act ok ${submitted(st) ? 'on' : ''}" data-a="ok" title="Postulé">✓</button>
        <button class="act fav ${f.favori ? 'on' : ''}" data-a="fav" title="Favori">☆</button>
        <button class="act x ${hid ? 'on' : ''}" data-a="x" title="Masquer / pas intéressé">✕</button>
        ${applyLink(o)}</td></tr>`;
  }).join('');
  const more = gs.length > shown.length ? `<button class="more" data-more>Afficher plus (${gs.length - shown.length} restantes)</button>` : '';
  return `<table class="offers"><thead><tr><th><input type="checkbox" class="selall"></th><th></th><th>Entreprise</th><th>Poste</th><th>Niveau</th><th>Lieu</th><th>Catégorie</th><th>Pertinence</th><th>Deadline</th><th></th></tr></thead>
    <tbody>${rows || '<tr><td colspan="10" class="muted pad">Aucune offre.</td></tr>'}</tbody></table>${more}`;
}
function bindOffers(root) {
  root.querySelectorAll('tr[data-ids]').forEach(tr => {
    const ids = tr.dataset.ids.split(',');
    tr.querySelectorAll('.act[data-a]').forEach(b => b.onclick = () => {
      const o = BY_ID[ids[0]], a = b.dataset.a;
      if (a === 'ok') act(ids, {statut: submitted(status(o)) ? '' : 'Postulé'}, submitted(status(o)) ? 'Candidature retirée' : 'Marqué postulé');
      if (a === 'fav') act(ids, {favori: follow(o.id).favori ? '' : '1'}, follow(o.id).favori ? 'Retiré des favoris' : 'Ajouté aux favoris');
      if (a === 'x') act(ids, {masque: follow(o.id).masque ? '' : '1'}, follow(o.id).masque ? 'Offre rétablie' : 'Offre masquée');
    });
    const box = tr.querySelector('.sel');
    if (box) box.onchange = () => { ids.forEach(id => box.checked ? selected.add(id) : selected.delete(id)); renderBulk(); };
  });
  const all = root.querySelector('.selall');
  if (all) all.onchange = () => { root.querySelectorAll('tr[data-ids]').forEach(tr => tr.dataset.ids.split(',').forEach(id => all.checked ? selected.add(id) : selected.delete(id))); render(); };
  const more = root.querySelector('[data-more]');
  if (more) more.onclick = () => { ui.limit += 300; render(); };
}
function renderBulk() {
  const el = $('#bulk'); if (!el) return;
  el.classList.toggle('hidden', !selected.size);
  el.innerHTML = `<b>${selected.size} sélectionnée(s)</b><button data-b="x">✕ Masquer</button><button data-b="fav">☆ Favori</button><button data-b="ok">✓ Postulé</button><button class="ghost" data-b="none">Désélectionner</button>`;
  el.querySelectorAll('button').forEach(b => b.onclick = () => {
    const ids = [...selected];
    if (b.dataset.b === 'x') act(ids, {masque: '1'}, 'Offres masquées');
    if (b.dataset.b === 'fav') act(ids, {favori: '1'}, 'Ajoutées aux favoris');
    if (b.dataset.b === 'ok') act(ids, {statut: 'Postulé'}, 'Marquées postulées');
    selected.clear(); render();
  });
}

/* ---------- views ---------- */
const visible = o => !isHidden(o) && !submitted(status(o));
const OPP = {
  cibles: ['🔴 Cibles', o => o.tier === 1 && o.palier < 3],
  proches: ['🟠 Proches', o => o.tier === 2 && o.palier < 3],
  ouverts: ['🟢 Ouverts', o => o.tier === 3],
  nouvelles: ['🆕 Nouvelles', o => o.new && o.tier <= 2],
  decouverte: ['🔎 Découverte', o => o.palier >= 3 && o.tier <= 2],
  vie: ['🌍 VIE', o => o.level === 'VIE'],
  deadlines: ['⏳ Deadlines', o => o.days != null && o.days >= 0 && o.days <= 30 && o.tier <= 2],
  toutes: ['Toutes', o => o.tier <= 3],
};
function viewOpportunites() {
  const [, test] = OPP[ui.opp];
  let list = OFFERS.filter(o => test(o) && (ui.trash ? isHidden(o) : visible(o)) && !CLOSED.includes(o.status));
  const q = ui.q.toLowerCase();
  if (q) list = list.filter(o => (o.company + ' ' + o.title + ' ' + o.place + ' ' + o.category).toLowerCase().includes(q));
  for (const k of ['level', 'country', 'category', 'semester']) if (ui[k]) list = list.filter(o => o[k] === ui[k]);
  if (ui.opp === 'deadlines') list.sort((a, b) => a.days - b.days);
  const opts = (k, label) => `<select data-f="${k}"><option value="">${label}</option>${[...new Set(OFFERS.map(o => o[k]).filter(Boolean))].sort().map(v => `<option ${ui[k] === v ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select>`;
  return `<div class="chips">${Object.entries(OPP).map(([k, [l, t]]) => `<span class="chip ${ui.opp === k ? 'on' : ''}" data-opp="${k}">${l} <small>${OFFERS.filter(o => t(o) && visible(o)).length}</small></span>`).join('')}</div>
    <div class="filters"><input type="search" id="q" placeholder="Rechercher entreprise, poste, ville… ( / )" value="${esc(ui.q)}">${opts('level', 'Niveau')}${opts('country', 'Pays')}${opts('category', 'Catégorie')}${semSelect('data-f="semester"', ui.semester, 'Semestre')}
      <label class="muted"><input type="checkbox" id="trash" ${ui.trash ? 'checked' : ''}> Corbeille</label><span class="muted">${list.length} offre(s)</span></div>
    <div id="bulk" class="bulk hidden"></div>${offerRows(list)}`;
}
function viewDashboard() {
  const open = OFFERS.filter(visible);
  const newTop = open.filter(o => o.new && o.tier === 1).sort((a, b) => b.score - a.score);
  const soon = open.filter(o => o.days != null && o.days >= 0 && o.days <= 14 && o.tier <= 2).sort((a, b) => a.days - b.days);
  const apps = trackedOffers();
  const todo = apps.filter(a => a.f.statut === 'À postuler'), running = apps.filter(a => submitted(a.f.statut) && !['Refusé', 'Retiré'].includes(a.f.statut));
  const relances = apps.filter(a => a.f.relance && a.f.relance <= addDays(today, 3));
  const radar = DATA.radar.filter(r => r[5] && r[5] >= today && r[5] <= addDays(today, 30));
  const tile = (n, label, cls, href) => `<div class="tile ${cls}" onclick="location.hash='${href}'"><b>${n}</b><span>${label}</span></div>`;
  return `<div class="tiles">${tile(newTop.length, '🆕 Nouvelles cibles', 'red', 'opportunites/nouvelles')}${tile(open.filter(o => o.tier === 1 && o.palier < 3).length, '🔴 Cibles ouvertes', 'red', 'opportunites/cibles')}
    ${tile(soon.length, '⏳ Deadlines ≤ 14 j', 'orange', 'opportunites/deadlines')}${tile(todo.length, '📝 À postuler', 'gold', 'candidatures')}
    ${tile(running.length, '✅ Candidatures en cours', 'green', 'candidatures')}${tile(relances.length, '🔔 Relances ≤ 3 j', 'gold', 'candidatures')}${tile(radar.length, '📡 Ouvertures ≤ 30 j', '', 'radar')}</div>
    <h2>Mes semestres <small><a href="#semestres">bilan complet →</a></small></h2><div class="tiles">${semTiles(semBoard().filter(b => DATA.meta.semesters.includes(b.label) && !b.state.startsWith('⚫')))}</div>
    <h2>À faire aujourd’hui <small>nouvelles cibles, puis deadlines</small></h2>${offerRows(newTop.slice(0, 12), {showWhy: false})}
    <h2>Deadlines imminentes</h2>${offerRows(soon.slice(0, 12), {showWhy: false})}
    <div class="grid2"><div><h2>Mes candidatures à faire / relancer</h2>${appTable(todo.concat(relances).slice(0, 12), true)}</div>
    <div><h2>Programmes qui devraient ouvrir (30 j)</h2>${radarTable(radar.slice(0, 12))}</div></div>`;
}
function addDays(d, n) { const x = new Date(d); x.setDate(x.getDate() + n); return x.toISOString().slice(0, 10); }
function trackedOffers() {
  const ids = new Set([...Object.keys(SUIVI.offers), ...Object.keys(pending).filter(k => k[0] === 'o').map(k => k.slice(2))]);
  return [...ids].map(id => {
    const f = follow(id), o = BY_ID[id], info = (pending['o:' + id] || {}).info || {};
    return {id, f, o, company: o?.company || f.entreprise || info.entreprise || '', title: o?.title || f.poste || info.poste || '(offre)',
            place: o?.place || f.lieu || info.lieu || '', url: o ? o.url : (f.url || info.url || ''), link: o?.link || 'direct',
            career: o?.career || '', deadline: o?.deadline || '', sem: f.semestre || o?.semester || 'À préciser'};
  }).filter(a => a.f.statut);
}
const stageSelect = a => `<select data-k="etape_refus" title="Jusqu’où la candidature est allée avant le refus"><option value="">— à préciser —</option>${DATA.meta.refusal_stages.map(s => `<option ${a.f.etape_refus === s ? 'selected' : ''}>${esc(s)}</option>`).join('')}</select>`;
function refusalStage(previous) { // prefilled from the status before the « no », editable
  const S = DATA.meta.refusal_stages;
  return previous === 'Entretien' ? S[2] : ['Online Assessment', 'HireVue'].includes(previous) ? S[1] : S[0];
}
function appTable(list, compact = false) {
  if (!list.length) return '<p class="muted">Rien pour l’instant. Marque une offre ✓ ou choisis le statut « À postuler ».</p>';
  const sel = a => `<select data-k="statut"><option value="">—</option>${DATA.meta.statuses.map(s => `<option ${a.f.statut === s ? 'selected' : ''}>${esc(s)}</option>`).join('')}</select>`;
  return `<table class="apps"><thead><tr><th>Statut</th><th>Étape du refus</th><th>Semestre</th><th>Entreprise</th><th>Poste</th>${compact ? '' : '<th>Lieu</th>'}<th>Candidature</th><th>Prochaine action</th><th>Relance</th>${compact ? '' : '<th>Contact</th><th>Note</th>'}<th>Deadline</th><th></th></tr></thead><tbody>
    ${list.map(a => `<tr data-id="${esc(a.id)}"><td>${sel(a)}</td><td>${a.f.statut === 'Refusé' ? stageSelect(a) : ''}</td><td>${semSelect('data-k="semestre"', a.sem)}</td><td class="co">${esc(a.company)}</td><td>${esc(a.title)}</td>${compact ? '' : `<td>${esc(a.place)}</td>`}
      <td><input type="date" data-k="date_candidature" value="${esc(a.f.date_candidature || '')}"></td><td><input data-k="prochaine_action" value="${esc(a.f.prochaine_action || '')}" placeholder="ex. OA à faire"></td>
      <td><input type="date" data-k="relance" value="${esc(a.f.relance || '')}"></td>${compact ? '' : `<td><input data-k="contact" value="${esc(a.f.contact || '')}"></td><td><textarea data-k="note">${esc(a.f.note || '')}</textarea></td>`}
      <td>${a.deadline ? esc(a.deadline) : ''}</td><td class="acts">${applyLink(a)}</td></tr>`).join('')}</tbody></table>`;
}
function bindApps(root) {
  root.querySelectorAll('table.apps tr[data-id]').forEach(tr => tr.querySelectorAll('[data-k]').forEach(el => el.onchange = () => {
    const id = tr.dataset.id, o = BY_ID[id], values = {[el.dataset.k]: el.value}, before = follow(id);
    if (el.dataset.k === 'statut' && el.value === 'Refusé' && !before.etape_refus) values.etape_refus = refusalStage(before.statut);
    undoStack.push([change('o', id, values, o ? {entreprise: o.company, poste: o.title, lieu: o.place, url: o.url} : {})]);
    storePending(); toast(values.etape_refus ? `Refus enregistré : ${values.etape_refus} (modifiable)` : 'Suivi modifié');
    if (el.dataset.k === 'statut') render();
  }));
}
function viewCandidatures() {
  const apps = trackedOffers().sort((a, b) => (DATA.meta.statuses.indexOf(a.f.statut) - DATA.meta.statuses.indexOf(b.f.statut)) || (b.f.date_candidature || '').localeCompare(a.f.date_candidature || ''));
  const counts = DATA.meta.statuses.map(s => `<span class="chip">${esc(s)} <small>${apps.filter(a => a.f.statut === s).length}</small></span>`).join('');
  return `<div class="chips">${counts}</div>${appTable(apps)}<p class="muted">L’historique reste ici même quand l’offre est fermée. Les champs s’enregistrent avec la barre du bas.</p>`;
}
/* ---------- semesters (McGill: Fall = Sept–Dec, Winter = Jan–Apr, Summer = May–Aug) ---------- */
const SEM_ORDER = s => { const t = DATA.meta.semesters.indexOf(s); if (t >= 0) return t; const m = /^(Winter|Summer|Fall) (\d{4})$/.exec(s || '');
  return m ? 100 + (+m[2]) * 3 + ['Winter', 'Summer', 'Fall'].indexOf(m[1]) : s === 'Temps plein' ? 9e4 : 9e5; };
function semSelect(attr, value, empty = '') {
  const all = [...new Set([...DATA.meta.semesters, ...OFFERS.map(o => o.semester), ...DATA.meta.semester_extra, value].filter(Boolean))].sort((a, b) => SEM_ORDER(a) - SEM_ORDER(b));
  return `<select ${attr}>${empty ? `<option value="">${esc(empty)}</option>` : ''}${all.map(s => `<option ${s === value ? 'selected' : ''}>${esc(s)}</option>`).join('')}</select>`;
}
function semStart(s) { const m = /^(Winter|Summer|Fall) (\d{4})$/.exec(s); return m ? `${m[2]}-${{Winter: '01', Summer: '05', Fall: '09'}[m[1]]}-01` : null; }
function blockers(apps) { // same rules as semesters.blockers() in Python
  const S = DATA.meta.refusal_stages, lost = {cv: 0, test: 0, itw: 0}, reached = [0, 0, 0];
  let sent = 0, silences = 0, unknown = 0;
  for (const a of apps) {
    const st = a.f.statut;
    if (!st || st === 'À postuler' || st === 'Retiré') continue;
    sent++;
    let level = st === 'Offre reçue' ? 3 : st === 'Entretien' ? 2 : ['Online Assessment', 'HireVue'].includes(st) ? 1 : 0;
    if (st === 'Refusé') {
      const i = S.indexOf(a.f.etape_refus);
      if (i >= 0) { level = Math.min(i, 2); lost[['cv', 'test', 'itw'][level]]++; } else unknown++;
    } else if (st === 'Postulé' && a.f.date_candidature && (new Date(today) - new Date(a.f.date_candidature)) / 864e5 > DATA.meta.silence_days) { silences++; lost.cv++; }
    for (let i = 0; i < 3; i++) reached[i] += level >= i + 1;
  }
  const known = lost.cv + lost.test + lost.itw;
  const LABEL = {cv: 'CV / premier tri', test: 'Tests en ligne', itw: 'Entretiens'};
  const ADVICE = {cv: 'La plupart des « non » arrivent avant tout test ou entretien : c’est le premier tri du CV. Fais relire ton CV (une page, chiffres, mots-clés de l’offre), adapte-le à chaque poste et postule dans les premiers jours.',
    test: 'Tu passes le CV mais tu bloques aux tests en ligne : entraîne-toi aux tests numériques / logiques et aux HireVue (réponses structurées, chronométrées).',
    itw: 'Tu obtiens des entretiens mais pas d’offre : travaille les entretiens (pourquoi ce métier / cette banque, questions techniques, actualité des marchés) et fais des entretiens blancs.'};
  let where = '—', advice;
  if (!sent) advice = 'Aucune candidature envoyée pour l’instant.';
  else if (known < 3) advice = `Pas encore assez de réponses pour savoir où ça bloque (${known} sur les 3 nécessaires).`;
  else { const key = ['cv', 'test', 'itw'].reduce((b, k) => lost[k] > lost[b] || (lost[k] === lost[b] && k === 'itw') ? k : b, 'cv'); where = LABEL[key]; advice = ADVICE[key]; }
  if (unknown) advice += ` ${unknown} refus sans étape : renseigne-la ci-dessous.`;
  return {sent, reachedTest: reached[0], reachedItw: reached[1], offers: reached[2], silences, lost, unknown, where, advice};
}
function semBoard() { // same rules as semesters.board() in Python: only my own numbers, nothing estimated
  const apps = trackedOffers();
  const open = {}; OFFERS.filter(o => visible(o) && o.tier <= 2 && !CLOSED.includes(o.status)).forEach(o => open[o.semester] = (open[o.semester] || 0) + 1);
  const labels = [...new Set([...DATA.meta.semesters, ...apps.map(a => a.sem)])].sort((a, b) => SEM_ORDER(a) - SEM_ORDER(b));
  return labels.map(label => {
    const st = apps.filter(a => a.sem === label).map(a => a.f.statut), n = s => st.filter(x => x === s).length;
    const todo = n('À postuler'), sent = st.length - todo, tests = n('Online Assessment') + n('HireVue'), itw = n('Entretien'), offers = n('Offre reçue'),
          refused = n('Refusé'), withdrawn = n('Retiré'), base = sent - withdrawn, rate = base > 0 ? Math.round(100 * (tests + itw + offers + refused) / base) : null;
    const start = semStart(label), started = start && start <= today, opened = open[label] || 0;
    const months = start ? (+start.slice(0, 4) - +today.slice(0, 4)) * 12 + (+start.slice(5, 7)) - (+today.slice(5, 7)) : 0;
    let state, advice;
    if (offers) [state, advice] = ['✅ Couvert', 'Offre reçue : ce semestre est couvert.'];
    else if (label === 'Temps plein') [state, advice] = ['—', 'Postes à temps plein (graduate / analyst) : pour après le diplôme, hors semestres de stage.'];
    else if (label === 'À préciser') [state, advice] = ['❔', 'Semestre non détecté : choisis-le dans la colonne « Semestre » ci-dessous.'];
    else if (started) [state, advice] = ['⚫ Commencé', 'Ce semestre a déjà commencé.'];
    else if (tests || itw) [state, advice] = ['🟡 En cours', itw ? `${itw} entretien(s) en cours : prépare-les à fond.` : `${tests} test(s) en ligne : fais-les vite, ils ont souvent un délai.`];
    else {
      state = '🔴 À couvrir';
      if (!sent && opened) advice = `Aucune candidature envoyée alors que ${opened} offre(s) 🔴🟠 sont ouvertes : commence par les deadlines.`;
      else if (!sent) advice = months > 6 ? `Encore très peu d’offres publiées, normal à ${months} mois du début : surveille le Radar.` : 'Aucune offre 🔴🟠 ouverte pour l’instant : élargis aux 🟢 et au Radar.';
      else if (sent < 10) advice = `${sent} candidature(s) seulement : volume encore faible pour en tirer une conclusion, continue.`;
      else if (rate !== null && rate < 15) advice = `${rate} % de réponses sur ${sent} candidatures : beaucoup de silences. Revois CV / lettre, postule dans les premiers jours après publication et privilégie les 🔴.`;
      else advice = `${rate} % de réponses sur ${sent} candidatures : continue au même rythme.`;
    }
    if (todo && !offers && !started) advice += ` ${todo} offre(s) « À postuler » en attente.`;
    return {where: blockers(apps.filter(a => a.sem === label)).where, label, opened, todo, sent, waiting: n('Postulé'), tests, itw, offers, refused, withdrawn, rate, state, advice, apps: apps.filter(a => a.sem === label)};
  });
}
function semTiles(list) {
  return list.map(b => `<div class="tile ${b.state.startsWith('✅') ? 'green' : b.state.startsWith('🟡') ? 'gold' : b.state.startsWith('⚫') ? '' : 'red'}" data-sem="${esc(b.label)}" title="${esc(b.advice)}">
      <b>${b.state.split(' ')[0]} ${esc(b.label)}</b><span>${b.sent} envoyée(s) · ${b.itw} entretien(s) · ${b.offers} offre(s)<br>${b.opened} offre(s) 🔴🟠 ouvertes</span></div>`).join('');
}
function funnel(b) {
  const pct = n => b.sent ? Math.round(100 * n / b.sent) + ' %' : '—';
  const step = (label, n, loss) => `<tr><td>${label}</td><td><b>${n}</b></td><td>${pct(n)}</td><td><div class="bar" style="width:${b.sent ? Math.round(100 * n / b.sent) : 0}%"></div></td><td class="muted">${loss}</td></tr>`;
  return `<h2>Où ça bloque <small>toutes candidatures confondues</small></h2>
    <table class="funnel"><thead><tr><th>Étape</th><th>Candidatures</th><th>Part</th><th></th><th>Perdues avant l’étape suivante</th></tr></thead><tbody>
    ${step('Envoyées', b.sent, '')}${step('Test ou entretien obtenu (CV passé)', b.reachedTest, `${b.lost.cv} au CV (dont ${b.silences} silence(s) > ${DATA.meta.silence_days} j)`)}
    ${step('Entretien obtenu', b.reachedItw, `${b.lost.test} après un test`)}${step('Offre reçue', b.offers, `${b.lost.itw} après entretien`)}</tbody></table>
    <div class="card"><b>Diagnostic : ${esc(b.where)}</b><br>${esc(b.advice)}</div>`;
}
function viewSemestres() {
  const board = semBoard(), targets = board.filter(b => DATA.meta.semesters.includes(b.label));
  const total = board.reduce((t, b) => t + b.sent, 0);
  const cards = semTiles(targets);
  const rows = board.map(b => `<tr><td class="co">${esc(b.label)}</td><td>${b.opened ? `<a href="#opportunites/toutes" data-semgo="${esc(b.label)}">${b.opened}</a>` : 0}</td><td>${b.todo}</td><td><b>${b.sent}</b></td><td>${b.waiting}</td><td>${b.tests}</td><td>${b.itw}</td><td>${b.offers}</td><td>${b.refused}</td><td>${b.withdrawn}</td>
      <td>${b.rate === null ? '—' : b.rate + ' %'}</td><td>${esc(b.where)}</td><td>${esc(b.state)}</td><td class="why">${esc(b.advice)}</td></tr>`).join('');
  const lists = board.filter(b => b.apps.length).map(b => `<h2>${esc(b.label)} <small>${b.apps.length}</small></h2>${appTable(b.apps.sort((x, y) => DATA.meta.statuses.indexOf(x.f.statut) - DATA.meta.statuses.indexOf(y.f.statut)), true)}`).join('');
  return `<p class="muted">Calendrier McGill : Fall = septembre–décembre · Winter = janvier–avril · Summer = mai–août. Chaque candidature est rangée dans le semestre visé par l’offre (détecté automatiquement, modifiable dans la colonne « Semestre »). ${total} candidature(s) envoyée(s) au total.</p>
    <div class="tiles">${cards}</div>
    <h2>Bilan par semestre <small>tes chiffres, rien d’estimé</small></h2>
    <table><thead><tr><th>Semestre</th><th>Offres 🔴🟠</th><th>À postuler</th><th>Envoyées</th><th>Sans réponse</th><th>Tests</th><th>Entretiens</th><th>Offres reçues</th><th>Refus</th><th>Retirées</th><th>Réponses</th><th>Où ça bloque</th><th>État</th><th>Conseil</th></tr></thead><tbody>${rows}</tbody></table>
    ${funnel(blockers(trackedOffers()))}
    ${lists || '<p class="muted">Aucune candidature suivie : marque une offre ✓ dans Opportunités.</p>'}`;
}
function viewFavoris() {
  const offers = OFFERS.filter(o => follow(o.id).favori);
  const cos = DATA.companies.filter(c => companyFollow(c.name).favori);
  return `<h2>Offres favorites <small>${offers.length}</small></h2>${offerRows(offers)}<h2>Entreprises favorites <small>${cos.length}</small></h2>${companyTable(cos)}`;
}
function radarTable(list) {
  if (!list.length) return '<p class="muted">Aucune ouverture attendue sur cette période.</p>';
  return `<table><thead><tr><th>Surveiller dès</th><th>Entreprise</th><th>Programme</th><th>Cycle</th><th>Confiance</th><th>Base</th><th></th></tr></thead><tbody>
    ${list.map(r => { const [lab, cls] = CONF[r[0]] || [r[0], 'indicatif']; return `<tr><td class="dl">${esc(r[5] || '')}</td><td class="co"><a href="#entreprise/${encodeURIComponent(r[1])}">${esc(r[1])}</a></td><td>${esc(r[2])}</td><td>${esc(r[3])}</td>
      <td><span class="conf c-${cls}">${esc(lab)}</span></td><td class="why">${esc(r[7])}</td><td>${r[8] ? `<a href="${esc(r[8])}" target="_blank" rel="noopener">↗</a>` : ''}</td></tr>`; }).join('')}</tbody></table>`;
}
function viewRadar() {
  const h = ui.radarH, end = h ? addDays(today, h) : '9999';
  const list = DATA.radar.filter(r => r[5] && r[6] >= today && r[5] <= end).sort((a, b) => a[5].localeCompare(b[5]));
  return `<div class="chips">${[7, 30, 60, 90, 0].map(n => `<span class="chip ${ui.radarH === n ? 'on' : ''}" data-h="${n}">${n ? n + ' jours' : 'Tous les cycles'}</span>`).join('')}</div>
    <p class="muted">Les dates prédites ne sont jamais officielles. « Observé » = ouverture vue par le scanner lors d’un cycle précédent ; « Indicatif » = un seul cycle observé.</p>${radarTable(list)}`;
}
function companyTable(list) {
  const mine = {}; trackedOffers().forEach(a => { if (submitted(a.f.statut)) mine[a.company] = (mine[a.company] || 0) + 1; });
  return `<table><thead><tr><th>Entreprise</th><th>Catégorie</th><th>Offres</th><th>Pour moi</th><th>Mes candidatures</th><th>Surveillance</th><th>Liens</th><th></th></tr></thead><tbody>
    ${list.map(c => { const cf = companyFollow(c.name); return `<tr class="${cf.masque ? 'hiddenrow' : ''}"><td class="co"><a href="#entreprise/${encodeURIComponent(c.name)}">${esc(c.name)}</a></td><td class="muted">${esc(c.family)}</td>
      <td>${c.open}</td><td>${c.match}</td><td>${mine[c.name] || ''}</td><td>${esc(health(c))}</td>
      <td class="links">${pageLinks(c, true)}</td>
      <td class="acts"><button class="act fav ${cf.favori ? 'on' : ''}" data-co="${esc(c.name)}" data-a="fav" title="Entreprise favorite">☆</button><button class="act x ${cf.masque ? 'on' : ''}" data-co="${esc(c.name)}" data-a="x" title="Masquer l’entreprise">✕</button></td></tr>`; }).join('')}</tbody></table>`;
}
function pageLinks(c, short) {
  const items = [[c.career, short ? 'Carrières' : 'Site carrière ↗'], [c.students, short ? 'Étudiants' : 'Stages & étudiants ↗'],
                 [c.graduate, short ? 'Graduate' : 'Graduate programmes ↗']];
  return items.filter(([u]) => u).map(([u, l]) => `<a href="${esc(u)}" target="_blank" rel="noopener">${l}</a>`).join('');
}
function health(c) {
  if (c.mode !== 'auto') return '🧭 Non suivie : à visiter';
  return {'Collecte terminee': '✅ Surveillée', 'Erreur': '⚠️ Indisponible', 'Timeout': '⏱ Reportée', 'En attente': '… En attente'}[c.health] || c.health || '… En attente';
}
function bindCompanies(root) {
  root.querySelectorAll('[data-co]').forEach(b => b.onclick = () => {
    const name = b.dataset.co, cf = companyFollow(name);
    if (b.dataset.a === 'fav') actCompany(name, {favori: cf.favori ? '' : '1'}, cf.favori ? 'Entreprise retirée des favoris' : 'Entreprise favorite');
    else actCompany(name, {masque: cf.masque ? '' : '1'}, cf.masque ? 'Entreprise rétablie' : 'Entreprise masquée (historique conservé)');
  });
}
function viewEntreprises() {
  const q = ui.coQ.toLowerCase();
  let list = DATA.companies.filter(c => (!q || c.name.toLowerCase().includes(q)) && (!ui.coFam || c.family === ui.coFam) && (!ui.coMode || health(c) === ui.coMode));
  list.sort((a, b) => b.match - a.match || b.open - a.open || a.name.localeCompare(b.name));
  const fams = [...new Set(DATA.companies.map(c => c.family))].sort(), modes = [...new Set(DATA.companies.map(health))].sort();
  const visit = DATA.companies.filter(c => c.mode !== 'auto').length, broken = DATA.companies.filter(c => health(c) === '⚠️ Indisponible').length;
  const chip = (mode, label, n) => `<span class="chip ${ui.coMode === mode ? 'on' : ''}" data-comode="${esc(mode)}">${label} <small>${n}</small></span>`;
  return `<div class="chips">${chip('', 'Toutes', DATA.companies.length)}${chip('🧭 Non suivie : à visiter', '🧭 Non suivies : à visiter toi-même', visit)}${chip('⚠️ Indisponible', '⚠️ Suivi en panne', broken)}${chip('✅ Surveillée', '✅ Suivies automatiquement', DATA.companies.filter(c => health(c) === '✅ Surveillée').length)}</div>
    ${ui.coMode === '🧭 Non suivie : à visiter' ? '<p class="muted">Ces employeurs ne publient pas de flux lisible automatiquement (ou l’interdisent). Ouvre leur site carrière, et crée une alerte e-mail quand le site le propose.</p>' : ''}
    <div class="filters"><input type="search" id="coq" placeholder="Rechercher une entreprise" value="${esc(ui.coQ)}">
    <select id="cofam"><option value="">Catégorie</option>${fams.map(f => `<option ${ui.coFam === f ? 'selected' : ''}>${esc(f)}</option>`).join('')}</select>
    <select id="comode"><option value="">Statut</option>${modes.map(f => `<option ${ui.coMode === f ? 'selected' : ''}>${esc(f)}</option>`).join('')}</select>
    <span class="muted">${list.length} entreprise(s) sur ${DATA.companies.length}</span></div>${companyTable(list)}`;
}
function viewEntreprise(name) {
  const c = DATA.companies.find(x => x.name === name) || {name, family: '', career: '', students: '', mode: '', open: 0, match: 0};
  const offers = OFFERS.filter(o => o.company === name && !CLOSED.includes(o.status));
  const radar = DATA.radar.filter(r => r[1] === name);
  return `<p><a href="#entreprises">← Toutes les entreprises</a></p><div class="card"><h2 style="margin-top:0">${esc(name)} <small>${esc(c.family)}</small></h2>
    <p class="links">${pageLinks(c, false) || '<span class="muted">Aucune page carrière connue.</span>'}</p>
    <p class="muted">Surveillance : ${esc(health(c))}${c.checked ? ' · dernière vérification ' + esc(c.checked) : ''}${c.detail && c.health !== 'Collecte terminee' ? ' · ' + esc(c.detail) : ''} · ${c.open} offre(s) suivie(s), ${c.match} pour toi</p>
    ${companyTable([c]).replace(/<thead>.*?<\/thead>/s, '')}</div>
    <h2>Offres</h2>${offerRows(offers)}${radar.length ? '<h2>Radar</h2>' + radarTable(radar) : ''}`;
}
function viewTechnique() {
  const order = {'Erreur': 0, 'Timeout': 1, 'En attente': 2, 'Veille manuelle': 3, 'Collecte terminee': 4};
  const rows = DATA.health.slice().sort((a, b) => (order[a[2]] ?? 2) - (order[b[2]] ?? 2) || a[0].localeCompare(b[0]));
  const count = s => DATA.health.filter(h => h[2] === s).length;
  return `<div class="tiles"><div class="tile green"><b>${count('Collecte terminee')}</b><span>Sources fonctionnelles</span></div><div class="tile red"><b>${count('Erreur')}</b><span>Temporairement indisponibles</span></div>
    <div class="tile orange"><b>${count('Timeout')}</b><span>Reportées (temps écoulé)</span></div><div class="tile"><b>${count('Veille manuelle')}</b><span>Contrôle manuel</span></div></div>
    ${linkTiles()}
    <p class="muted">Une source en erreur ne ferme jamais ses offres : elles restent « présumées ouvertes » jusqu’à la prochaine collecte réussie.</p>
    <table><thead><tr><th>Entreprise</th><th>Résultat</th><th>Dernière tentative</th><th>En panne depuis</th><th>Détail</th></tr></thead><tbody>${rows.map(h => `<tr><td class="co">${esc(h[0])}</td><td>${esc(h[2])}</td><td class="muted">${esc(h[1])}</td><td>${esc(h[3])}</td><td class="why">${esc(h[4])}</td></tr>`).join('')}</tbody></table>`;
}

function linkTiles() {
  const L = DATA.meta.links; if (!L) return '';
  const pct = (n, d) => d ? Math.round(100 * n / d) + ' %' : '—';
  const direct = L['vérifié'] + L.direct;
  return `<h2>Liens vers les offres <small>offres ouvertes</small></h2><div class="tiles">
    <div class="tile green"><b>${pct(L['vérifié'], L.total)}</b><span>Lien direct vérifié (${L['vérifié']} / ${L.total})</span></div>
    <div class="tile green"><b>${pct(L['pertinentes_vérifiées'], L.pertinentes)}</b><span>Vérifiés parmi 🔴🟠 (${L['pertinentes_vérifiées']} / ${L.pertinentes})</span></div>
    <div class="tile"><b>${pct(direct, L.total)}</b><span>Lien direct (vérifié ou non)</span></div>
    <div class="tile orange"><b>${L.indisponible}</b><span>Lien direct indisponible</span></div>
    <div class="tile red"><b>${L['expirées']}</b><span>Liens expirés (offres retirées)</span></div></div>
    <p class="muted">Vérifié = la page officielle de l’annonce répond et correspond à son identifiant ou à son titre. Les offres pertinentes sont revérifiées tous les 3 jours.</p>`;
}

/* ---------- router ---------- */
function render() {
  const [view, arg] = (location.hash.slice(1) || 'dashboard').split('/').map(decodeURIComponent);
  if (view === 'opportunites' && arg && OPP[arg]) ui.opp = arg;
  document.querySelectorAll('#nav a').forEach(a => a.classList.toggle('active', a.dataset.view === (view === 'entreprise' ? 'entreprises' : view)));
  const main = $('#main'), y = scrollY;
  const views = {dashboard: viewDashboard, opportunites: viewOpportunites, candidatures: viewCandidatures, favoris: viewFavoris,
                 radar: viewRadar, semestres: viewSemestres, entreprises: viewEntreprises, entreprise: () => viewEntreprise(arg), technique: viewTechnique};
  main.innerHTML = (views[view] || viewDashboard)();
  bindOffers(main); bindApps(main); bindCompanies(main); renderBulk();
  main.querySelectorAll('[data-opp]').forEach(c => c.onclick = () => { location.hash = 'opportunites/' + c.dataset.opp; ui.limit = 150; });
  main.querySelectorAll('[data-comode]').forEach(c => c.onclick = () => { ui.coMode = c.dataset.comode; render(); });
  main.querySelectorAll('[data-semgo]').forEach(a => a.onclick = () => { ui.semester = a.dataset.semgo; ui.opp = 'toutes'; });
  main.querySelectorAll('.tile[data-sem]').forEach(t => t.onclick = () => { ui.semester = t.dataset.sem; ui.opp = 'toutes'; location.hash = 'opportunites/toutes'; });
  main.querySelectorAll('[data-h]').forEach(c => c.onclick = () => { ui.radarH = +c.dataset.h; render(); });
  main.querySelectorAll('[data-f]').forEach(s => s.onchange = () => { ui[s.dataset.f] = s.value; ui.limit = 150; render(); });
  const bindInput = (sel, key) => { const el = $(sel); if (el) el.oninput = () => { ui[key] = el.value; ui.limit = 150; clearTimeout(el._t); el._t = setTimeout(() => { render(); const n = $(sel); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }, 250); }; };
  bindInput('#q', 'q'); bindInput('#coq', 'coQ');
  const tr = $('#trash'); if (tr) tr.onchange = () => { ui.trash = tr.checked; render(); };
  for (const [id, key] of [['#cofam', 'coFam'], ['#comode', 'coMode']]) { const el = $(id); if (el) el.onchange = () => { ui[key] = el.value; render(); }; }
  window.scrollTo(0, y);
}
window.addEventListener('hashchange', () => { selected.clear(); window.scrollTo(0, 0); render(); });
document.addEventListener('keydown', e => {
  if (e.target.matches('input,textarea,select')) return;
  if (e.key === '/') { const q = $('#q') || $('#coq'); if (q) { e.preventDefault(); q.focus(); } }
  if ((e.ctrlKey || e.metaKey) && e.key === 'z') { e.preventDefault(); undo(); }
});

async function boot() {
  try {
    const [data, suivi] = await Promise.all(['data.json', 'suivi.json'].map(f => fetch(f + '?t=' + Date.now(), {cache: 'no-store'}).then(r => { if (!r.ok) throw new Error(f); return r.json(); })));
    DATA = data; SUIVI = suivi;
  } catch (e) { $('#main').innerHTML = `<p class="pad">Données indisponibles (${esc(e.message)}).</p>`; return; }
  const F = DATA.meta.fields;
  OFFERS = DATA.offers.map(a => Object.fromEntries(F.map((f, i) => [f, a[i]])));
  OFFERS.forEach(o => { o.days = o.deadline ? Math.round((new Date(o.deadline) - new Date(today)) / 864e5) : null; BY_ID[o.id] = o; });
  loadPending(); dropSynced(); storePending();
  $('#updated').textContent = 'Scan : ' + new Date(DATA.meta.generated).toLocaleString('fr-FR', {dateStyle: 'short', timeStyle: 'short'}) +
    ' · suivi : ' + new Date(SUIVI.updated).toLocaleString('fr-FR', {dateStyle: 'short', timeStyle: 'short'});
  render();
}
boot();
