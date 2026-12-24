// Основа: форматирование, память интерфейса, окна, тема. Ничего не знает о разделах.
import {DRAW, KIND, state as stateRaw} from './art.js';

export const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
export const I = (n, c = '') => `<svg class="i ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const nf = new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 1});
export const N = n => nf.format(n).replace(/\u00a0|\u202f/g, '\u00a0').replace('-', '−');
export const M = n => N(Math.round(n)) + '\u00a0₸';
export const plural = (n, a, b, c) => { const d = n % 10, h = n % 100; return d == 1 && h != 11 ? a : d > 1 && d < 5 && (h < 12 || h > 14) ? b : c; };
export const lots = n => `${N(n)} ${plural(n, 'лот', 'лота', 'лотов')}`;
export const goodsN = n => `${N(n)} ${plural(n, 'товар', 'товара', 'товаров')}`;
const UF = {'пачка': ['пачка', 'пачки', 'пачек'], 'упаковка': ['упаковка', 'упаковки', 'упаковок'], 'комплект': ['комплект', 'комплекта', 'комплектов'], 'рулон': ['рулон', 'рулона', 'рулонов'], 'шт': ['шт.', 'шт.', 'шт.']};
export const un = (n, u) => n == null || n === '' ? 'Не указано' : N(n) + '\u00a0' + (UF[u] ? plural(+n, ...UF[u]) : esc(u || 'ед.'));
export const calm = matchMedia('(prefers-reduced-motion: reduce)');
export const main = $('#main'), pop = $('#pop'), app = $('#app'), editor = $('#editor');
export const ru = (x, y) => String(x).localeCompare(y, 'ru');
export const int = s => +String(s).replace(/\D/g, '') || 0;

/* ---------- политика страницы запрещает style="" в разметке, поэтому ширины и позиции ставятся отсюда ---------- */
export const css = root => { for (const e of [root, ...root.querySelectorAll?.('[data-css]') || []]) if (e.dataset?.css) { e.style.cssText += ';' + e.dataset.css; delete e.dataset.css; } };
new MutationObserver(l => l.forEach(m => m.addedNodes.forEach(n => n.nodeType == 1 && css(n)))).observe(document.body, {childList: true, subtree: true});
export const state = (k, h, p, btns = '', more = '') => stateRaw(k, h, p, btns, more);

/* ---------- память интерфейса: своя у каждого аккаунта. Рабочие данные живут на сервере ---------- */
export const F0 = () => ({q: '', c: '', ex: '', r: [], pl: [], m: [], st: [], calc: [], min: '', max: '', due: 0, exp: true, hid: false});
export const GF0 = () => ({av: [], min: '', max: ''});
const V0 = () => ({tab: 'fit', sort: 'due', rev: false, gtab: 'all', gsort: 'fit', grev: false, gf: GF0(), cols: {}, gcols: {}, f: F0(), seen: [], recent: [], wview: 'board', gview: 'grid', ctype: 'lots', cdiff: false, pw: 0, sp: {}});
export const V = V0();
export const ui = {cur: '', kind: 'lots', user: null, features: {}, scope: 'all', openId: null, ltab: 'info', openG: null, glt: 'info', gq: '', picked: new Set, ret: null, calc: {}, loading: true, off: false, ptab: {}, limit: 100};
let key = '';
export const keep = () => { if (key) try { localStorage.setItem(key, JSON.stringify(V)); } catch {} };
export const loadPrefs = id => { key = 'tenderscout-live:' + id; Object.assign(V, V0()); try { Object.assign(V, JSON.parse(localStorage.getItem(key) || '{}')); } catch {} V.f = {...F0(), ...V.f}; V.gf = {...GF0(), ...V.gf};
  // регион теперь виден сразу, а города без «г.»: один раз поправляем то, что запомнил браузер
  if (!V.reg2) { V.reg2 = 1; V.cols = {...V.cols}; delete V.cols.reg; V.f.r = V.f.r.map(town); } };
export const town = s => s.replace(/^(?:г\.\s*|г\s+|город\s+)(?=[А-ЯЁA-Z])/i, '');

/* ---------- даты: время Астаны ---------- */
const TZ = {timeZone: 'Asia/Almaty'}, dayNo = d => Math.floor((+d + 5 * 36e5) / 864e5);
export const parse = s => { if (!s) return null; let t = String(s).trim().replace(' ', 'T'); if (/^\d{4}-\d\d-\d\d$/.test(t)) t += 'T23:59'; if (!/(Z|[+-]\d\d:?\d\d)$/.test(t)) t += '+05:00'; const d = new Date(t); return isNaN(d) ? null : d; };
export const left = d => dayNo(d) - dayNo(new Date);
export const hm = d => d.toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit', ...TZ});
export const dm = d => d.toLocaleDateString('ru-RU', {day: 'numeric', month: 'long', ...(d.getFullYear() != new Date().getFullYear() && Math.abs(d - new Date) > 180 * 864e5 ? {year: 'numeric'} : {}), ...TZ});
export const when = s => { const d = s instanceof Date ? s : parse(s); return d ? (left(d) == 0 ? 'сегодня' : left(d) == -1 ? 'вчера' : dm(d)) + ' в ' + hm(d) : 'нет данных'; };
export const dueT = l => { if (!l.due) return 'Не указан'; if (l.due < new Date) return 'Срок истёк'; const n = left(l.due); return n == 0 ? 'Сегодня' : n == 1 ? 'Завтра' : `${N(n)} ${plural(n, 'день', 'дня', 'дней')}`; };
export const dueC = l => { if (!l.due) return 'mute'; const n = l.due < new Date ? -1 : left(l.due); return n < 2 ? 'red' : n < 4 ? 'amber' : ''; };

/* ---------- поиск по тексту ---------- */
export const norm = s => String(s ?? '').toLowerCase().replace(/ё/g, 'е');
export const words = s => norm(s).match(/[a-zа-яәғқңөұүһі0-9]+/g) || [];
const stem = w => w.length > 4 ? w.slice(0, Math.max(4, w.length - 2)) : w;
export const hit = (t, q) => { const a = words(t); return words(q).every(w => { const k = stem(w); return a.some(x => x.startsWith(k)); }); };

/* ---------- площадки, логотипы, картинки ---------- */
const PLAT = [[/госзакуп|goszakup|тизб/i, 'gz', 'Госзакупки', 'goszakup'], [/самрук|samruk|zakup\.sk/i, 'sk', 'Самрук-Қазына', 'samruk'], [/mitwork/i, 'mw', 'MITWORK', 'mitwork'], [/omarket|tenderbot/i, 'om', 'OMarket', 'omarket'], [/tenderplus/i, 'tp', 'TenderPlus', ''], [/kaspi/i, 'ka', 'Kaspi', 'kaspi'], [/satu/i, 'sa', 'Satu', 'satu']];
export const plat = (...from) => { for (const s of from) { const p = s && PLAT.find(x => x[0].test(s)); if (p) return {k: p[1], n: p[2], f: p[3]}; } const n = String(from.find(Boolean) || 'Добавлен вручную'); return {k: 'x-' + n, n, f: ''}; };
export const logo = (p, c = '') => p?.f ? `<img class="plogo ${c}" src="/ui/logos/${p.f}.png" alt="${esc(p.n)}" title="${esc(p.n)}">` : c ? `<span class="plogo ${c} ltr" aria-hidden="true">${esc((p?.n || '?')[0])}</span>` : '';
export const kindOf = n => (KIND.find(k => k[0].test(n)) || [0, 'box'])[1];
const glyph = n => `<svg viewBox="0 0 48 48" aria-hidden="true">${DRAW[kindOf(n)]}</svg>`;
export const pic = (n, p, c = '') => `<span class="pic ${c}">${glyph(n)}${p ? logo(p) : ''}</span>`;
// настоящее фото товара. Не загрузилось: остаётся рисунок
export const photo = (g, c = '') => { let u = ''; try { const x = new URL(g.image_url); if (x.protocol == 'https:' && !x.username) u = x.href; } catch {} return `<span class="pic ${c}">${glyph(g.title || g.n || '')}${u ? `<img class="ph" src="${esc(u)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer">` : ''}</span>`; };
document.addEventListener('error', e => { if (e.target.matches?.('img.ph')) e.target.remove(); }, true);
document.addEventListener('load', e => { const i = e.target; if (i.matches?.('img.ph')) i.naturalWidth < 40 ? i.remove() : i.classList.add('ok'); }, true);
export const safe = url => { try { const u = new URL(url); return /^https?:$/.test(u.protocol) ? u.href : ''; } catch { return ''; } };
export const out = (url, label, c = 'lnk') => safe(url) ? `<a class="${c}" href="${esc(safe(url))}" target="_blank" rel="noopener noreferrer">${label}</a>` : '';

/* ---------- сообщения и всплывающее окно ---------- */
let tt;
export const toast = (t, undo, bad) => {
  $('#toast')?.remove(); const e = document.createElement('div'); e.id = 'toast'; e.setAttribute('role', bad ? 'alert' : 'status'); e.innerHTML = `<span>${esc(t)}</span>`;
  if (undo) { const b = document.createElement('button'); b.textContent = 'Отменить'; b.onclick = () => { undo(); e.remove(); }; e.append(b); }
  // открытое окно лежит поверх страницы, поэтому сообщение показываем внутри него
  (editor.open ? editor : document.body).append(e); clearTimeout(tt); tt = setTimeout(() => e.remove(), bad ? 9000 : 5000);
};
export const fail = e => ui.off && /Нет связи/.test(e?.message) ? undefined : toast(e?.message || String(e), null, true);
let popFor = null;
export const popOwner = () => popFor;
export const onPopClose = {fn: () => {}};
export const closePop = f => { if (!popFor) return; pop.hidden = true; popFor.setAttribute('aria-expanded', 'false'); const was = popFor; popFor = null; if (f) was.focus(); onPopClose.fn(was); };
export const openPop = (btn, html, up) => {
  const same = popFor === btn; closePop(); if (same) return false; popFor = btn; btn.setAttribute('aria-expanded', 'true'); pop.innerHTML = html; css(pop); pop.hidden = false; pop.scrollTop = 0;
  const r = btn.getBoundingClientRect(), below = innerHeight - r.bottom - 16; pop.style.maxHeight = Math.min(pop.querySelector('#fpan') ? 528 : 460, !up && below > 220 ? below : Math.max(r.top - 16, 220)) + 'px';
  const h = pop.offsetHeight, w = pop.offsetWidth; const lim = main.contains(btn) ? main.getBoundingClientRect().right - 24 : innerWidth - 12; pop.style.left = Math.max(8, Math.min(r.left, lim - w)) + 'px'; pop.style.top = (up || r.bottom + h + 8 > innerHeight ? Math.max(8, r.top - h - 6) : r.bottom + 6) + 'px';
  pop.querySelector('input,button,a')?.focus({preventScroll: true}); return true;
};
export const roll = (e, to, fmt) => {
  if (!e) return; const from = +(e.dataset.v ?? to); e.dataset.v = to; if (calm.matches || from === to || document.hidden || !isFinite(from)) { e.textContent = fmt(to); return; }
  const t0 = performance.now(), id = String(e.dataset.k = Math.random()); setTimeout(() => { if (e.dataset.k == id) e.textContent = fmt(to); }, 300);
  const st = t => { if (e.dataset.k != id) return; const k = Math.min(1, (t - t0) / 240); e.textContent = fmt(from + (to - from) * (1 - (1 - k) ** 3)); if (k < 1) requestAnimationFrame(st); }; requestAnimationFrame(st);
};
export const money = e => { const d = e.value.slice(0, e.selectionStart).replace(/\D/g, '').length, v = e.value.replace(/\D/g, '').slice(0, 12); e.value = v ? N(+v) : ''; let i = 0, c = 0; while (c < d && i < e.value.length) if (/\d/.test(e.value[i++])) c++; e.setSelectionRange(i, i); };

/* ---------- переключатели и вкладки: плашка переезжает ---------- */
const segAt = {};
export const segs = () => $$('.seg').forEach(s => { const b = $('[aria-pressed=true]', s); if (!b) return; const k = s.getAttribute('aria-label') + (s.closest('main') ? ui.cur : ''), x = [b.offsetLeft, b.offsetWidth], o = segAt[k]; const put = v => { s.style.setProperty('--x', v[0] + 'px'); s.style.setProperty('--w', v[1] + 'px'); }; if (o && !s.on) { s.classList.add('still'); put(o); void s.offsetWidth; s.classList.remove('still'); } s.on = 1; put(x); segAt[k] = x; });
let barAt = {};
const tabRO = new ResizeObserver(() => bars());
export const bars = () => $$('.tabs').forEach(t => { const a = $('[aria-selected=true]', t), b = $('.bar', t); if (!a || !b) return; if (!a.ro) { a.ro = 1; tabRO.observe(a); } 
  // вкладки только что появились: плашка сразу на месте. Едет она, только когда человек переключил вкладку на этой же странице
  const k = $$('[role=tab]', t).map(x => Object.values(x.dataset)[0]).join(), x = [a.offsetLeft, a.offsetWidth], put = v => { b.style.transform = `translateX(${v[0]}px)`; b.style.width = v[1] + 'px'; };
  if (barAt.page != ui.cur) barAt = {page: ui.cur};
  if (!b.on) { b.on = 1; b.style.transition = 'none'; put(barAt[k] || x); void b.offsetWidth; b.style.transition = ''; }
  put(x); barAt[k] = x; });
export const tabs = (attr, list, cur) => `<div class="tabs" role="tablist">${list.map(t => `<button role="tab" data-${attr}="${t[0]}" aria-selected="${cur == t[0]}">${t[1]}${t[2] != null && t[2] !== '' ? ` <span class="num">${t[2]}</span>` : ''}</button>`).join('')}<i class="bar"></i></div>`;

/* ---------- тема ---------- */
const root = document.documentElement;
export const dark = () => root.classList.contains('dark');
export const paint = () => { const d = dark(), n = d ? 'Включить светлую тему' : 'Включить тёмную тему'; $$('#thm,[data-thm]').forEach(b => { b.innerHTML = I(d ? 'sun' : 'moon'); b.title = n; b.setAttribute('aria-label', n); }); };
const JUMP = '.logo svg,.nav a,#fresh,#ava,header .search,header .right .ico,h1,h2,.hd .btn,.hd .seg,[role=tab],.tools .pick,.chip,.colh .sh,.row,.gc,.kc,.kcol,.lhead .r1,.lhead .lt,.facts>div,.route,.lbody>section,.lfoot>*,.page>*,.page>*>*,.state>*,.wk tr,.srcs li,.ct tr,.s-logo,.s-h .btn,.s-say>*,.s-pl li,.s-steps>ol>li,.s-grid article>*,.s-faq details,.a-m>*,#af>*';
// d: на сколько прыгает, at(y): когда до высоты y дошла очередь
const jump = (sel, d, at, ms = 560) => { if (calm.matches) return; const H = innerHeight; $$(sel).filter(e => !e.querySelector(sel)).map(e => [e, e.getBoundingClientRect()]).filter(([, r]) => r.height && r.bottom > 0 && r.top < H).forEach(([e, r]) => e.animate([{translate: `0 ${d}px`, scale: '.97'}, {translate: `0 ${-d * .32}px`, scale: '1.012', offset: .45}, {translate: `0 ${d * .1}px`, scale: '1', offset: .75}, {translate: '0 0', scale: '1'}], {duration: ms, delay: at(Math.max(0, Math.min(1, (r.top + r.height / 2) / H)), r), easing: 'ease-out', fill: 'backwards'})); };
let vt = null;
export const theme = () => {
  const dn = !dark(), T = 820, set = () => { root.classList.toggle('dark', dn); paint(); }; try { localStorage.setItem('tenderscout-theme', dn ? 'dark' : 'light'); } catch {}
  if (calm.matches || !document.startViewTransition || document.hidden) return set();
  vt?.skipTransition(); closePop(); root.classList.add('swap'); root.classList.toggle('rise', !dn); const v = vt = document.startViewTransition(set);
  v.ready.then(() => {
    const es = t => t < .5 ? 2 * t * t : 1 - 2 * (1 - t) ** 2, inv = y => y < .5 ? Math.sqrt(y / 2) : 1 - Math.sqrt((1 - y) / 2), f = [...Array(31)].map((_, i) => `ellipse(170% ${(dn ? es(i / 30) : 1 - es(i / 30)) * 112}% at 50% 0%)`);
    root.animate({clipPath: f}, {duration: T, fill: 'both', pseudoElement: `::view-transition-${dn ? 'new' : 'old'}(root)`});
    jump(JUMP, dn ? 26 : -22, y => T * inv(dn ? y / 1.1 : 1 - y / 1.1) - 60);
  }).catch(() => {});
  v.finished.finally(() => { if (vt == v) { vt = null; root.classList.remove('swap', 'rise'); } });
};

/* ---------- прокрутка переживает перерисовку ---------- */
export const holdScroll = fn => { const at = ['.list .ls', '#main .page', '.lbody', '.cw'].map(s => [s, $(s)?.scrollTop || 0, $(s)?.scrollLeft || 0]), kb = $('.kb')?.scrollLeft || 0; fn(); at.forEach(([s, y, x]) => { const e = $(s); if (e) { e.scrollTop = y; e.scrollLeft = x; } }); if ($('.kb')) $('.kb').scrollLeft = kb; };
export const scr = () => $('.list .ls') || $('#main .page');
export const busy = (b, on) => { if (!b) return; b.classList.toggle('wait', on); b.toggleAttribute('aria-busy', on); b.disabled = on; };
