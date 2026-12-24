// Мост к прежнему слою логики (workspace.js, workspace_plus.js, unified.js).
// Он умеет запускать поиск, задачи и формы. Здесь его «кирпичики» заменены на детали нового дизайна,
// поэтому все старые окна выглядят как сайт, а сервер и сама логика не меняются.
/* global S, U, P, post, h, labels, titles */
import {$, $$, esc, I, V, ui, toast, editor, css, closePop, busy} from './core.js';
import {loadBoard, reindex, lot} from './data.js';

export const hooks = {render() {}, soft() {}, search() {}, out() {}, go() {}, off() {}};
const G = window;
let n = 0;
const uid = k => `fx-${++n}-${String(k).replace(/\W/g, '')}`;

/* ---------- поля и строки ---------- */
const TONE = {pass: 'green', done: 'green', ok: 'green', sent: 'green', prepared: 'green', fail: 'red', error: 'red', blocked: 'red', uncertain: 'amber', needs_review: 'amber', unknown: 'amber', not_configured: 'mute', cancelled: 'mute', empty: 'mute'};
export const field = (name, label, value = '', type = 'text', extra = '', unit = '', hint = '') => { const id = uid(name); return `<div class="f"><label for="${id}">${esc(label)}</label><div class="box"><input id="${id}" name="${esc(name)}" type="${type}" value="${esc(value)}" ${extra}>${unit ? `<span>${unit}</span>` : ''}</div>${hint ? `<div class="hint">${hint}</div>` : ''}</div>`; };
export const badge = s => `<span class="st ${TONE[s] || 'mute'}">${esc(labels[s] || s)}</span>`;
export const line = (title, detail, actions = '', status = '') => `<div class="ln"><div><b>${esc(title)}</b>${status ? ' ' + badge(status) : ''}${detail ? `<div class="small mute">${esc(detail)}</div>` : ''}</div>${actions ? `<div class="la">${actions}</div>` : ''}</div>`;
export const note = (text, kind = '') => `<div class="note ${/error|bad/.test(kind) ? 'bad' : ''}">${esc(text)}</div>`;
const kindC = k => /primary/.test(k) ? 'main' : '';
Object.assign(G, {
  badge, row: line, notice: note, input: field,
  btn: (t, a, id = '', k = '') => `<button type="button" class="btn ${kindC(k)}" data-act="${esc(a)}" data-id="${esc(id)}">${esc(t)}</button>`,
  plusButton: (t, a, id = '', k = '') => `<button type="button" class="btn ${kindC(k)}" data-plus="${esc(a)}" data-key="${esc(id)}">${esc(t)}</button>`,
  area: (name, label, value = '', extra = '') => { const id = uid(name); return `<div class="f wide" ${extra.replace(/class="[^"]*"/, '')}><label for="${id}">${esc(label)}</label><div class="box ta"><textarea id="${id}" name="${esc(name)}">${esc(value)}</textarea></div></div>`; },
  check: (name, label, on = false) => `<label class="opt"><input type="checkbox" name="${esc(name)}" ${on ? 'checked' : ''}><span>${esc(label)}</span></label>`,
  select: (name, label, value, options) => { const id = uid(name); return `<div class="f"><label for="${id}">${esc(label)}</label><div class="box sel"><select id="${id}" name="${esc(name)}">${Object.entries(options).map(([k, v]) => `<option value="${esc(k)}" ${String(k) === String(value) ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select>${I('down')}</div></div>`; },
  ico: name => name === 'out' || name === 'arrow' ? '' : I({import: 'up', refresh: 're', time: 'time', close: 'x', hunt: 'find'}[name] || 'ok'),
  toast: (m, bad = false) => { if (!bad && S.busy) { S.pendingToast = m; return; } toast(m, null, bad); },
  decisionBox: d => d ? `<div class="note ${d.state == 'blocked' ? 'bad' : ''}"><b>${esc(d.label)}.</b> Пройдено ${d.passed} из ${d.total}.${d.reasons.length ? `<ul>${d.reasons.slice(0, 3).map(r => `<li>${esc(r.reason)}</li>`).join('')}</ul>` : ''}</div>` : '',
  noLot: () => '',
});
export const {btn, plusButton, area, check, select} = G;

/* ---------- запросы ---------- */
export const newToken = async () => { S.token = (await (await fetch('/api/config')).json()).token; };
G.api = async (path, data, again) => {
  let r;
  try { r = await fetch(path, data === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json', 'X-App-Token': S.token}, body: JSON.stringify(data)}); }
  catch { hooks.off(true); throw new Error('Нет связи с программой TenderScout'); }
  hooks.off(false);
  const j = await r.json().catch(() => ({error: 'Программа ответила неожиданно. Обновите страницу'}));
  if (r.ok) return j;
  if (r.status == 401 && j.auth) { hooks.out(); throw new Error('Войдите ещё раз'); }
  // программу перезапустили, пока страница была открыта: ключ страницы сменился
  if (r.status == 403 && data !== undefined && !again) { await newToken(); return G.api(path, data, true); }
  throw new Error(j.error || 'Не удалось выполнить действие');
};

/* ---------- данные и перерисовка ---------- */
export const context = async (force) => {
  if (!S.lot) { S.context = null; return; }
  if (!force && S.context?.lot.id === S.lot) return;
  const id = S.lot, c = await G.api('/api/work/case?id=' + encodeURIComponent(id)); if (S.lot === id) S.context = c;
};
G.populateLots = () => { if (S.lot && !S.data.lots.some(l => l.id === S.lot)) S.lot = ''; };
let pending = '';
G.refresh = async () => {
  S.data = await G.api('/api/work/state'); G.populateLots();
  await Promise.all([context(true), loadBoard()]); sign();
  if (pending) { const l = lot(pending); pending = ''; if (l) { ui.ltab = 'goods'; return hooks.go('lot-' + l.id); } }
  hooks.render();
};
G.render = () => hooks.render();
const TO = {hunt: 'lots', overview: 'info', economy: 'calc', documents: 'docs', company: 'company', settings: 'links', suppliers: 'suppliers', tenders: 'watch', activity: 'tasks', operations: 'service'};
G.switchTab = async tab => { const to = TO[tab] || 'lots', l = lot(S.lot); if (/^(info|calc|docs)$/.test(to)) { if (l) { ui.ltab = to; hooks.go('lot-' + l.id); } } else hooks.go(to); };
G.update = () => hooks.search();
const start0 = G.startLot;
G.startLot = l => { pending = l.id; start0(l); };
export const awaitLot = id => { pending = id; };

/* ---------- окна ---------- */
$('#close-editor').addEventListener('click', () => editor.close());
editor.addEventListener('mousedown', e => { if (e.target === editor && !$('#editor-content form')) editor.close(); });
new MutationObserver(() => css(editor)).observe(editor, {childList: true, subtree: true});
export const dialog = (title, body) => { closePop(); $('#editor-title').textContent = title; $('#editor-content').innerHTML = body; if (!editor.open) editor.showModal(); };
// вопрос перед необратимым действием
export const ask = (title, text, label, fn) => { closePop(); G.modal(title, `<p>${esc(text)}</p>`, fn, label); };
// прежний слой спрашивал системным confirm(). Показываем то же самое своим окном
const ASK = {
  'delete-rule': ['Удалить фильтр?', 'Новые лоты по нему больше не придут.', 'Удалить', id => post('rule/delete', {id})],
  'unlink-doc': ['Убрать документ?', 'Файл исчезнет из этого лота.', 'Убрать', id => post('document/unlink', {id})],
  'clear-secret': ['Удалить ключ?', 'Подключение перестанет работать, пока вы не введёте новый ключ.', 'Удалить', id => post('settings', {clear_secrets: [id]})],
  'retry-send': ['Отправить ещё раз?', 'Сначала проверьте получателя: если первое сообщение всё же дошло, придёт дубликат.', 'Не дошло, отправить', id => post('send/retry', {id, confirmed_not_delivered: true})],
};
document.addEventListener('click', e => {
  const b = e.target.closest?.('[data-act]'), a = b && ASK[b.dataset.act]; if (!a) return;
  e.stopPropagation(); e.preventDefault(); ask(a[0], a[1], a[2], () => a[3](b.dataset.id));
}, true);

/* ---------- фоновое обновление: раз в 4 секунды, пока страница на экране ---------- */
let sig = '', polling = false;
const sign = () => { const d = S.data; sig = JSON.stringify([d.tasks.map(t => [t.id, t.state, t.stage, t.message]), d.notifications.map(x => [x.id, x.read]), d.lots.length]); return sig; };
G.poll = async () => {
  if (polling || S.busy || !S.token || !ui.user || document.hidden) return; polling = true;
  try {
    const d = await G.api('/api/work/state'), was = sig; if (S.busy) return; S.data = d;
    if (sign() !== was || ui.wasOff) {
      ui.wasOff = false; await Promise.all([context(true), loadBoard()]);
      if (ui.cur == 'suppliers') S.discovery = await G.api('/api/work/discovery?id=' + encodeURIComponent(S.lot || 'general'));
      hooks.soft();
    } else reindex();
  } catch {} finally { polling = false; }
};
setInterval(() => G.poll(), 4000);

/* ---------- отправка форм ---------- */
export const formBusy = async (f, fn) => { const b = $('[type=submit],.btn.main', f); busy(b, true); S.busy = true; try { return await fn(); } finally { S.busy = false; if (b?.isConnected) busy(b, false); } };
export const upload = async (files, lotId, more = {}) => { const a = [...files]; if (a.length > 10) throw new Error('Не больше 10 файлов за раз'); for (const f of a) await post('document', {lot_id: lotId, filename: f.name, data: await G.encodeFile(f), ...more}); };
export const vals = f => G.values(f);
export {$$ as all};
