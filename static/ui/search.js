// Поиск: строка сверху, подсказки, запуск опроса площадок и магазинов
/* global S, U, launch, productsFor, portals, isActive */
import {$, $$, esc, I, V, ui, keep, F0, GF0, norm, hit, pic, photo, M, N, dueT, when, parse, fail, closePop, plat, scr, int} from './core.js';
import {LOTS, fromShops, pass, price, reindex} from './data.js';
import {hooks} from './bridge.js';

const sf = $('.search'), sq = $('#q'), sg = $('#sug');
const seekK = () => ui.kind == 'lots' && ui.cur == 'compare' ? V.ctype : ui.kind;
export {seekK};
export const running = () => U.busy || isActive() || U.batchBusy || U.webBusy || U.job?.state == 'running';
export const lotsBusy = () => U.busy || isActive();
export const goodsBusy = () => U.batchBusy || U.job?.state == 'running';
const base = () => ({query: '', category: 'all', max_budget: '', min_budget: '', region: '', codes: '', exclude: '', model: '', quantity: 1, unit: 'шт', pages_per_query: 1, max_details: 3, requirements: '', sources: S.data.hunt_sources.map(s => s.id), shops: S.data.settings.sources, active_only: true, web: S.data.settings.discover_suppliers !== false, scheduled: false});
const remember = v => { if (!v || /^https?:/i.test(v)) return; V.recent = [v, ...V.recent.filter(x => norm(x) != norm(v))].slice(0, 5); keep(); };

/* поиск на площадках */
export const hunt = async (v, over = {}, f = F0()) => {
  const form = {...base(), ...over, query: v.trim()}; remember(form.query); sugOff();
  try {
    if (/^https?:\/\//i.test(form.query)) { sq.value = ''; return await launch(form); }
    ui.scope = 'run'; V.f = f; V.tab = 'all'; ui.limit = 100; keep();
    const p = launch(form); if (ui.cur != 'lots') hooks.go('lots'); await p; reindex(); hooks.search();
  } catch (e) { fail(e); }
};
// поиск только по магазинам: список лотов не трогаем
export const shopHunt = async v => {
  if (!v.trim()) return sq.focus(); remember(v.trim()); sugOff(); U.form = {...base(), ...U.form, query: v.trim(), model: '', shops: S.data.settings.sources}; U.query = v.trim(); ui.gq = ''; ui.limit = 100;
  // новый поиск всегда открываем с начала: прошлая вкладка или фильтр могли спрятать найденное
  V.gtab = 'all'; V.gf = GF0(); keep(); sq.value = '';
  const p = productsFor(null); if (ui.cur != 'goods') hooks.go('goods'); const at = scr(); if (at) at.scrollTop = 0; await p;
};
export const restart = () => hunt(U.form.query || '', U.form, V.f);
// Фильтры отбирают уже найденное. Эти условия умеют и сами площадки: с ними на первую страницу попадут другие лоты
const asked = () => {
  const f = V.f, run = ui.scope == 'run' ? U.run?.spec : null, o = {}; if (V.tab == 'saved' || ui.scope == 'orders' || lotsBusy()) return null;
  if (f.min || f.max) Object.assign(o, {min_budget: int(f.min) || '', max_budget: int(f.max) || ''});
  if (f.c) o.category = f.c; if (f.ex.trim()) o.exclude = f.ex.trim();
  if (f.pl.length) { const ids = portals().filter(s => f.pl.includes(plat(s.id, s.name).n)).map(s => s.id); if (ids.length) o.sources = ids; }
  const same = k => run && (k == 'sources' ? o[k].every(x => run.sources.includes(x)) : k == 'max_budget' ? (o[k] || 1e12) == run[k] : k == 'min_budget' ? (o[k] || 0) == run[k] : o[k] == run[k]);
  return Object.keys(o).some(k => !same(k)) ? o : null;
};
export const canAsk = () => !!asked();
export const askAgain = () => { const o = asked(); if (!o) return; const run = ui.scope == 'run', {name, ...form} = run ? U.form : {}; return hunt((run ? U.form.query : V.f.q) || '', {...form, ...o, scheduled: false}, {...V.f, q: run ? V.f.q : ''}); };

/* ---------- плавающая строка с подсказками ---------- */
let so = [], si = -1;
const seek = v => { sq.value = v; sf.requestSubmit(); sq.blur(); };
const markO = i => { si = i; const a = $$('[role=option]', sg), hl = $('.shl', sg), e = a[i]; a.forEach((x, j) => x.setAttribute('aria-selected', j == i)); e ? sq.setAttribute('aria-activedescendant', e.id) : sq.removeAttribute('aria-activedescendant'); if (hl) { hl.style.opacity = e ? 1 : 0; if (e) { hl.style.top = e.offsetTop + 'px'; hl.style.height = e.offsetHeight + 'px'; e.scrollIntoView({block: 'nearest'}); } } };
export const sugOff = () => { sf.classList.remove('open'); sg.hidden = true; sq.setAttribute('aria-expanded', 'false'); sq.removeAttribute('aria-activedescendant'); so = []; si = -1; };
const sugOn = () => {
  if (!S.data) return; const q = sq.value.trim(), Gd = seekK() == 'goods'; let top = ''; so = [];
  const opt = (html, run, x = '') => { so.push(run); return `<li role="option" id="so${so.length - 1}" aria-selected="false" data-si="${so.length - 1}">${html}${x}</li>`; };
  if (!q) {
    top = V.recent.length ? '<div class="shd"><span>Недавние</span><button type="button" data-sclr>Очистить</button></div>' : '<p class="snone">Здесь появятся ваши недавние запросы</p>';
    const li = V.recent.map((v, i) => opt(`${I('time')}<span class="sv">${esc(v)}</span>`, () => seek(v), `<button type="button" class="sx" tabindex="-1" data-sx="${i}" aria-label="Убрать запрос: ${esc(v)}">${I('x')}</button>`)).join('');
    top += `<ul role="listbox" id="sl" aria-label="Недавние запросы"><span class="shl"></span>${li}</ul>`;
  } else if (/^https?:\/\//i.test(q)) {
    top = `<ul role="listbox" id="sl" aria-label="Ссылка"><span class="shl"></span>${opt(`${I('link')}<span class="sv">Открыть лот по этой ссылке</span>`, () => { sugOff(); sq.blur(); hunt(q); })}</ul>`;
  } else {
    const a = Gd ? fromShops().filter(g => !g.kept && hit(g.title + ' ' + (g.seller || ''), q)) : LOTS().filter(l => pass(l, {...F0(), q})), whole = a.length;
    if (!Gd && !whole && /^\d{3,}$/.test(q)) a.push(...LOTS().filter(l => l.num.includes(q)));
    let li = opt(`${I('find')}<span class="sv">Искать «${esc(q)}» ${Gd ? 'в магазинах' : 'на площадках'}</span>`, () => seek(q));
    if (!Gd) li += opt(`${I('find')}<span class="sv">Искать «${esc(q)}» в магазинах</span>`, () => { sq.blur(); shopHunt(q); });
    if (a.length) li += '<li class="shd" role="presentation">Уже найдены</li>';
    li += a.slice(0, 4).map(x => opt(Gd ? `${photo(x)}<span class="sv"><b>${esc(x.title)}</b><span class="small mute">${esc(x.seller || x.source)}</span></span><b class="num">${price(x)}</b>` : `${pic(x.n, x.pl)}<span class="sv"><b>${esc(x.n)}</b><span class="small mute">${esc([x.c, dueT(x).toLowerCase()].filter(Boolean).join(', '))}</span></span><b class="num">${x.sum ? M(x.sum) : ''}</b>`, () => { sugOff(); sq.blur(); if (Gd) { sq.value = ui.gq = ''; hooks.go('good-' + x.id); } else hooks.go('lot-' + x.id); })).join('');
    if (whole > 4) li += opt(`<span class="sv allq">Показать все: ${N(whole)}</span>`, () => { sugOff(); sq.blur(); sq.value = ''; ui.limit = 100; if (Gd) { V.gtab = 'all'; V.gf = GF0(); ui.gq = q; } else { ui.scope = 'all'; V.tab = 'all'; V.f = {...F0(), q}; } keep(); hooks.go(Gd ? 'goods' : 'lots'); });
    top = `<ul role="listbox" id="sl" aria-label="${Gd ? 'Товары' : 'Лоты'}"><span class="shl"></span>${li}</ul>`;
  }
  sg.innerHTML = top; sg.hidden = false; sf.classList.add('open'); sq.setAttribute('aria-expanded', 'true'); markO(-1);
};
sq.addEventListener('focus', () => { closePop(); sugOn(); }); sq.addEventListener('input', () => sugOn());
sf.addEventListener('mousedown', e => { if (e.target != sq) { e.preventDefault(); if (!e.target.closest('#sug,button')) sq.focus(); } else if (sg.hidden) sugOn(); });
sf.addEventListener('mouseover', e => { const o = e.target.closest('[data-si]'); if (o && +o.dataset.si != si) markO(+o.dataset.si); });
sg.addEventListener('mouseleave', () => markO(-1));
sf.addEventListener('click', e => {
  const b = e.target.closest('button,[data-si]'); if (!b) return; const D = b.dataset; if ('kind' in D) return sugOff();
  if ('sx' in D) { V.recent.splice(+D.sx, 1); keep(); sugOn(); } else if ('sclr' in D) { V.recent = []; keep(); sugOn(); }
  else if ('si' in D) so[+D.si]();
  else if (b.id == 'sclear') { sq.value = ''; sq.dispatchEvent(new Event('input', {bubbles: true})); sq.focus(); sugOn(); }
});
sq.addEventListener('keydown', e => {
  if (e.key == 'Escape') { e.stopPropagation(); e.preventDefault(); if (sq.value) { sq.value = ''; sq.dispatchEvent(new Event('input', {bubbles: true})); } else { sugOff(); sq.blur(); } }
  else if (/^Arrow(Up|Down)$/.test(e.key)) { e.preventDefault(); if (sg.hidden) sugOn(); const n = so.length; if (n) markO(e.key == 'ArrowDown' ? (si + 1) % n : si <= 0 ? n - 1 : si - 1); }
  else if (e.key == 'Enter') { e.preventDefault(); if (si >= 0 && so[si]) so[si](); else { sf.requestSubmit(); sq.blur(); } }
  else if (e.key == 'Tab') sugOff();
});
document.addEventListener('pointerdown', e => { if (!sg.hidden && !sf.contains(e.target)) sugOff(); });
sf.addEventListener('submit', e => { e.preventDefault(); e.stopImmediatePropagation(); const v = sq.value.trim(); sugOff(); if (seekK() == 'goods') return shopHunt(v); if (v) hunt(v); });
export const clearQ = () => { sq.value = ''; };
export const runName = () => U.query || U.run?.spec?.name || 'Все категории';
export const runWhen = () => U.run ? when(parse(U.run.started_at)) : '';
