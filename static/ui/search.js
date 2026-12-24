// Поиск: строка сверху, подсказки, расширенный поиск, запуск опроса площадок и магазинов
/* global S, U, post, api, launch, productsFor, catNames, portals, isActive, umoney */
import {$, $$, esc, I, V, ui, keep, F0, norm, hit, pic, photo, M, N, dueT, when, parse, toast, fail, closePop, pop, plat, plural, editor, main} from './core.js';
import {LOTS, mk, earn, fromShops, price, reindex} from './data.js';
import {dialog, field, check, select, area, hooks} from './bridge.js';

const sf = $('.search'), sq = $('#q'), sg = $('#sug');
const seekK = () => ui.kind == 'lots' && ui.cur == 'compare' ? V.ctype : ui.kind;
export {seekK};
export const running = () => U.busy || isActive() || U.batchBusy || U.webBusy || U.job?.state == 'running';
export const lotsBusy = () => U.busy || isActive();
export const goodsBusy = () => U.batchBusy || U.job?.state == 'running';
const base = () => ({query: '', category: 'all', max_budget: '', min_budget: '', region: '', codes: '', exclude: '', model: '', quantity: 1, unit: 'шт', pages_per_query: 1, max_details: 3, requirements: '', sources: S.data.hunt_sources.map(s => s.id), shops: S.data.settings.sources, active_only: true, web: S.data.settings.discover_suppliers !== false, scheduled: false});
const remember = v => { if (!v || /^https?:/i.test(v)) return; V.recent = [v, ...V.recent.filter(x => norm(x) != norm(v))].slice(0, 5); keep(); };

/* поиск на площадках */
export const hunt = async (v, over = {}) => {
  const form = {...base(), ...over, query: v.trim()}; remember(form.query); sugOff();
  try {
    if (/^https?:\/\//i.test(form.query)) { sq.value = ''; return await launch(form); }
    ui.scope = 'run'; V.f = {...F0()}; V.tab = 'all'; ui.limit = 100; keep();
    const p = launch(form); if (ui.cur != 'lots') hooks.go('lots'); await p; reindex(); hooks.search();
  } catch (e) { fail(e); }
};
// поиск только по магазинам: список лотов не трогаем
export const shopHunt = async v => {
  if (!v.trim()) return sq.focus(); remember(v.trim()); sugOff(); U.form = {...base(), ...U.form, query: v.trim(), model: ''}; U.query = v.trim(); ui.gq = ''; ui.limit = 100;
  const p = productsFor(null); if (ui.cur != 'goods') hooks.go('goods'); await p;
};
export const restart = () => hunt(U.form.query || '', U.form);

/* расширенный поиск */
export const searchForm = (v = U.form) => {
  v = {...base(), ...v}; const cats = Object.fromEntries(Object.entries(S.data.categories).map(([k, x]) => [k, k == 'all' ? 'Все категории' : x.name]));
  const many = (name, items, on) => `<div class="opts">${items.map(x => `<label class="opt"><input type="checkbox" name="${name}" value="${esc(x.id)}" ${on.includes(x.id) ? 'checked' : ''}><span>${esc(x.name)}</span></label>`).join('')}</div>`;
  dialog('Поиск на площадках', `<form id="sform" novalidate><div class="fields">
   ${field('query', 'Товар или модель', v.query, 'text', 'maxlength="250" placeholder="Например, бумага А4"')}${select('category', 'Категория', v.category || 'all', cats)}
   ${field('min_budget', 'Сумма лота от', v.min_budget || '', 'number', 'min="0" step="any" placeholder="0"', '₸')}${field('max_budget', 'Сумма лота до', v.max_budget || '', 'number', 'min="0" step="any" placeholder="Любая"', '₸')}
   ${field('region', 'Регион', v.region || '', 'text', 'maxlength="100" placeholder="Весь Казахстан"')}${field('exclude', 'Без слов', v.exclude || '', 'text', 'placeholder="Через запятую"')}</div>
   <div class="opts">${check('active_only', 'Только с открытым приёмом заявок', v.active_only !== false)}${check('scheduled', 'Повторять каждый час, пока программа запущена', !!v.scheduled)}${check('web', 'Сразу искать поставщиков', v.web !== false)}</div>
   <h3>Где искать лоты</h3>${many('source', portals(), v.sources)}<h3>Где искать товары</h3>${many('shop', S.data.sources, v.shops)}
   <details><summary>Точные условия${I('down')}</summary><div class="fields">${field('codes', 'Коды ЕНСТРУ', v.codes || '')}${field('model', 'Точная модель', v.model || '')}${field('quantity', 'Количество товара', v.quantity || 1, 'number', 'min="0.001" step="any"')}${select('unit', 'Единица', v.unit || 'шт', Object.fromEntries(['шт', 'комплект', 'упаковка', 'пачка', 'кг', 'л', 'м', 'м²', 'рулон'].map(x => [x, x])))}${field('pages_per_query', 'Страниц на каждой площадке', v.pages_per_query || 1, 'number', 'min="1" max="10"')}${field('max_details', 'Открыть карточек для уточнения', v.max_details ?? 3, 'number', 'min="0" max="100"')}${area('requirements', 'Характеристики, по одной в строке', v.requirements || '')}</div></details>
   <div class="error-text" id="sf-err" role="alert"></div><div class="form-actions"><button class="btn main" type="submit">Искать</button></div></form>`);
};
sfSubmit();
function sfSubmit() {
  editor.addEventListener('submit', e => {
    if (e.target.id != 'sform') return; e.preventDefault(); e.stopImmediatePropagation();
    const d = new FormData(e.target), v = Object.fromEntries(d); for (const k of ['web', 'active_only', 'scheduled']) v[k] = d.has(k);
    v.sources = d.getAll('source'); v.shops = d.getAll('shop'); delete v.source; delete v.shop;
    const err = !v.sources.length ? 'Отметьте хотя бы одну площадку' : v.max_budget && +v.min_budget > +v.max_budget ? 'Сумма «от» больше суммы «до»' : v.category == 'custom' && !v.query.trim() ? 'Укажите название товара' : '';
    if (err) return $('#sf-err').textContent = err; editor.close(); sq.value = ''; hunt(v.query, v);
  }, true);
}

/* ---------- плавающая строка с подсказками ---------- */
let so = [], si = -1;
const seek = v => { sq.value = v; sf.requestSubmit(); sq.blur(); };
const markO = i => { si = i; const a = $$('[role=option]', sg), hl = $('.shl', sg), e = a[i]; a.forEach((x, j) => x.setAttribute('aria-selected', j == i)); e ? sq.setAttribute('aria-activedescendant', e.id) : sq.removeAttribute('aria-activedescendant'); if (hl) { hl.style.opacity = e ? 1 : 0; if (e) { hl.style.top = e.offsetTop + 'px'; hl.style.height = e.offsetHeight + 'px'; e.scrollIntoView({block: 'nearest'}); } } };
export const sugOff = () => { sf.classList.remove('open'); sg.hidden = true; sq.setAttribute('aria-expanded', 'false'); sq.removeAttribute('aria-activedescendant'); so = []; si = -1; };
const sugOn = () => {
  if (!S.data) return; const q = sq.value.trim(), Gd = seekK() == 'goods'; let top = '', bot = ''; so = [];
  const opt = (html, run, x = '') => { so.push(run); return `<li role="option" id="so${so.length - 1}" aria-selected="false" data-si="${so.length - 1}">${html}${x}</li>`; };
  if (!q) {
    top = V.recent.length ? '<div class="shd"><span>Недавние</span><button type="button" data-sclr>Очистить</button></div>' : '<p class="snone">Здесь появятся ваши недавние запросы</p>';
    const li = V.recent.map((v, i) => opt(`${I('time')}<span class="sv">${esc(v)}</span>`, () => seek(v), `<button type="button" class="sx" tabindex="-1" data-sx="${i}" aria-label="Убрать запрос: ${esc(v)}">${I('x')}</button>`)).join('');
    if (!Gd) bot = `<div class="scat"><div class="shd"><span>По категории</span></div><div class="schips">${Object.entries(catNames).filter(c => c[0] != 'all').slice(0, 8).map(c => `<button type="button" tabindex="-1" data-schip="${c[0]}">${c[1]}</button>`).join('')}</div></div>`;
    top += `<ul role="listbox" id="sl" aria-label="Недавние запросы"><span class="shl"></span>${li}${Gd ? '' : opt(`${I('flt')}<span class="sv">Расширенный поиск</span>`, () => { sugOff(); sq.blur(); searchForm(); })}</ul>`;
  } else if (/^https?:\/\//i.test(q)) {
    top = `<ul role="listbox" id="sl" aria-label="Ссылка"><span class="shl"></span>${opt(`${I('link')}<span class="sv">Открыть лот по этой ссылке</span>`, () => { sugOff(); sq.blur(); hunt(q); })}</ul>`;
  } else {
    const a = Gd ? fromShops().filter(g => hit(g.title + ' ' + (g.seller || ''), q)) : LOTS().filter(l => (!l.due || l.due > new Date) && !mk(l.id).hidden && (hit([l.n, l.c, l.num].join(' '), q) || /^\d{3,}$/.test(q) && l.num.includes(q)));
    let li = opt(`${I('find')}<span class="sv">Искать «${esc(q)}» ${Gd ? 'в магазинах' : 'на площадках'}</span>`, () => seek(q));
    if (!Gd) li += opt(`${I('flt')}<span class="sv">Уточнить регион, сумму и площадки</span>`, () => { sugOff(); sq.blur(); searchForm({...U.form, query: q}); });
    li += a.slice(0, 4).map(x => opt(Gd ? `${photo(x)}<span class="sv"><b>${esc(x.title)}</b><span class="small mute">${esc(x.seller || x.source)}</span></span><b class="num">${price(x)}</b>` : `${pic(x.n, x.pl)}<span class="sv"><b>${esc(x.n)}</b><span class="small mute">${esc([x.c, dueT(x).toLowerCase()].filter(Boolean).join(', '))}</span></span><b class="num">${x.sum ? M(x.sum) : ''}</b>`, () => { sugOff(); sq.blur(); if (Gd) { sq.value = ui.gq = ''; hooks.go('good-' + x.id); } else hooks.go('lot-' + x.id); })).join('');
    top = `<ul role="listbox" id="sl" aria-label="${Gd ? 'Товары' : 'Лоты'}"><span class="shl"></span>${li}</ul>`;
  }
  sg.innerHTML = top + bot; sg.hidden = false; sf.classList.add('open'); sq.setAttribute('aria-expanded', 'true'); markO(-1);
};
sq.addEventListener('focus', () => { closePop(); sugOn(); }); sq.addEventListener('input', () => sugOn());
sf.addEventListener('mousedown', e => { if (e.target != sq) { e.preventDefault(); if (!e.target.closest('#sug,button')) sq.focus(); } else if (sg.hidden) sugOn(); });
sf.addEventListener('mouseover', e => { const o = e.target.closest('[data-si]'); if (o && +o.dataset.si != si) markO(+o.dataset.si); });
sg.addEventListener('mouseleave', () => markO(-1));
sf.addEventListener('click', e => {
  const b = e.target.closest('button,[data-si]'); if (!b) return; const D = b.dataset; if ('kind' in D) return sugOff();
  if ('sx' in D) { V.recent.splice(+D.sx, 1); keep(); sugOn(); } else if ('sclr' in D) { V.recent = []; keep(); sugOn(); }
  else if ('schip' in D) { sq.value = ''; sugOff(); sq.blur(); hunt('', {category: D.schip}); } else if ('si' in D) so[+D.si]();
  else if (b.id == 'sclear') { sq.value = ''; sq.dispatchEvent(new Event('input', {bubbles: true})); sq.focus(); sugOn(); }
});
sq.addEventListener('keydown', e => {
  byHov = null;
  if (e.key == 'Escape') { e.stopPropagation(); e.preventDefault(); if (sq.value) { sq.value = ''; sq.dispatchEvent(new Event('input', {bubbles: true})); } else { sugOff(); sq.blur(); } }
  else if (/^Arrow(Up|Down)$/.test(e.key)) { e.preventDefault(); if (sg.hidden) sugOn(); const n = so.length; if (n) markO(e.key == 'ArrowDown' ? (si + 1) % n : si <= 0 ? n - 1 : si - 1); }
  else if (e.key == 'Enter') { e.preventDefault(); if (si >= 0 && so[si]) so[si](); else { sf.requestSubmit(); sq.blur(); } }
  else if (e.key == 'Tab') sugOff();
});
document.addEventListener('pointerdown', e => { if (!sg.hidden && !sf.contains(e.target)) sugOff(); });
// наведение открывает поиск как клик. Мышь пролетела мимо: ничего. Ушла, а человек ничего не ввёл: закрываем
let ho = 0, hc = 0, byHov = null, been = false;
sf.addEventListener('pointerover', e => { clearTimeout(hc); if (e.pointerType != 'mouse') return; if (e.target.closest('.seg')) return clearTimeout(ho); if (been || e.buttons || !sg.hidden || editor.open) return; const f = document.activeElement; if (!pop.hidden || f != sq && f?.matches('input:not([type=checkbox]),textarea,select')) return; clearTimeout(ho); ho = setTimeout(() => { been = true; byHov = sq.value; if (f == sq) sugOn(); else sq.focus({preventScroll: true}); }, 140); });
sf.addEventListener('pointerleave', () => { clearTimeout(ho); hc = setTimeout(() => { been = false; if (byHov !== null && sq.value === byHov && !sg.hidden) { sugOff(); sq.blur(); } byHov = null; }, 280); });
sf.addEventListener('pointerdown', () => { clearTimeout(ho); been = true; byHov = null; });
sf.addEventListener('submit', e => { e.preventDefault(); e.stopImmediatePropagation(); const v = sq.value.trim(); sugOff(); if (seekK() == 'goods') return shopHunt(v); if (!v) return searchForm(); hunt(v); });
export const clearQ = () => { sq.value = ''; };
export const runName = () => U.query || U.run?.spec?.name || 'Все категории';
export const runWhen = () => U.run ? when(parse(U.run.started_at)) : '';
