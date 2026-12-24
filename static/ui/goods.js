// Товары: предложения магазинов по последнему подбору, сохранённые карточки и продавцы
/* global S, U, post, api, products4, sellers4, umoney */
import {$, $$, esc, I, N, M, V, ui, keep, plural, goodsN, photo, plat, logo, state, un, when, parse, hit, int, ru, tabs, bars, segs, toast, openPop, closePop, out, safe, main} from './core.js';
import {B, fromShops, good, gmk, markGood, forLot, gstat, price, lot} from './data.js';
import {frame, ckb, skel, sortBtn, colh, colset, fsync, bulk, counts, sumPan, upd, again} from './list.js';
import {goodsBusy, shopHunt, restart} from './search.js';
import {hooks} from './bridge.js';
import {cmpAdd, cmpDel} from './compare.js';

export const GSORT = [['fit', 'Сначала подходящие'], ['gprice', 'По цене'], ['gsum', 'По стоимости партии'], ['gst', 'По остатку'], ['src', 'По магазину'], ['name', 'По названию']];
export const GCOLS = [['src', 'Магазин', 124], ['gst', 'Остаток', 112], ['gprice', 'Цена', 128], ['gsum', 'Партия', 128], ['gchk', 'Проверка', 160]], GCOL0 = {src: false, gst: true, gprice: true, gsum: false, gchk: true};
export const GFB = [['src', 'Магазин'], ['sum', 'Цена'], ['av', 'Условия']];
const AV = {ok: ['Параметры совпали', p => p.eligible && !p.blocked_reason], in: ['Остаток известен', p => p.stock != null], fresh: ['Цена свежая', p => p.freshness == 'pass'], bud: ['Укладывается в сумму лота', p => p.budget_status != 'above' && !!p.subtotal]};
const GT = [['all', 'Все'], ['fit', 'Подходят'], ['saved', 'Сохранённые'], ['sell', 'Продавцы']];
const shop = p => p.source || 'Магазин';
// снятый магазин не показываем и не опрашиваем. Выбор хранится в настройках на сервере
export const offShops = () => S.data ? S.data.sources.filter(s => !S.data.settings.sources.includes(s.id)) : [];
let saving = Promise.resolve();
export const setShops = ids => { const was = S.data.settings.sources; S.data.settings.sources = ids; if (U.form) U.form.shops = ids; upd(); saving = saving.then(() => post('settings', {sources: ids})).catch(e => { S.data.settings.sources = was; if (U.form) U.form.shops = was; upd(); again(); toast(e.message); }); };
export const setShop = t => { const on = S.data.settings.sources, id = t.dataset.shop, ids = S.data.sources.map(s => s.id).filter(x => x == id ? t.checked : on.includes(x)); if (!ids.length) { t.checked = true; return toast('Оставьте хотя бы один магазин'); } setShops(ids); again(); $(`[data-shop="${id}"]`)?.focus({preventScroll: true}); };
const asked = () => !U.job || U.lot ? null : U.job.request.previous_sources || U.job.request.sources || [];
const notAsked = () => { const a = asked(); return a && !goodsBusy() ? S.data.settings.sources.filter(id => !a.includes(id)) : []; };
const shopsPan = () => { const on = S.data.settings.sources, a = asked(), miss = notAsked(), all = fromShops(); return `<p class="small mute pp">Снятые магазины не показываем и не опрашиваем</p>${miss.length ? `<div class="askm"><span class="small">Не искали: ${esc(S.data.sources.filter(s => miss.includes(s.id)).map(s => s.name).join(', '))}</span><button class="btn" data-askmore>Искать и здесь</button></div>` : ''}${S.data.sources.map(s => { const x = a && U.job.sources?.find(y => y.id == s.id), n = all.filter(p => gpass(p, 'src') && inTab(p, V.gtab == 'sell' ? 'all' : V.gtab) && shop(p) == s.name).length, say = n || (!a || !on.includes(s.id) ? '' : !x ? (miss.includes(s.id) ? 'Не искали' : '') : x.status != 'ok' && !x.count ? 'Не проверен' : 0); return `<label class="opt"><input type="checkbox" data-shop="${esc(s.id)}" ${on.includes(s.id) ? 'checked' : ''}>${logo(plat(s.name), 'm')}<span>${esc(s.name)}</span><span class="num" ${x?.message ? `title="${esc(x.message)}"` : ''}>${say}</span></label>`; }).join('')}`; };
const gpass = (p, skip) => { const f = V.gf; return (!ui.gq || hit(p.title + ' ' + (p.seller || ''), ui.gq)) && (skip == 'src' || !offShops().some(s => s.name == shop(p))) && (skip == 'av' || f.av.every(k => AV[k][1](p))) && (!f.min || p.price >= int(f.min)) && (!f.max || p.price && p.price <= int(f.max)); };
const inTab = (p, t) => t == 'saved' ? !!gmk(p.id).saved : !p.kept && (t != 'fit' || !p.blocked_reason && p.technical != 'fail' && p.available !== false && p.budget_status != 'above');
const RANK = {green: 0, amber: 1, red: 2}, GV = {gprice: p => p.price || null, gsum: p => p.subtotal || null, gst: p => p.stock, src: shop, name: p => p.title, gchk: p => RANK[gstat(p)[0]], fit: p => RANK[gstat(p)[0]]};
export const gfound = (t = V.gtab) => { const v = GV[V.gsort] || GV.fit, m = (V.gsort == 'gst' ? -1 : 1) * (V.grev ? -1 : 1); return fromShops().filter(p => gpass(p) && inTab(p, t)).map((p, i) => [p, v(p), i]).sort((x, y) => (x[1] == null) - (y[1] == null) || (typeof x[1] == 'string' ? ru(x[1], y[1]) : x[1] - y[1]) * m || x[2] - y[2]).map(x => x[0]); };
export const gchips = () => { const f = V.gf, c = []; if (ui.gq) c.push(['q', '', `«${ui.gq}»`]); const no = offShops(); if (no.length) c.push(['src', '', no.length < 3 ? 'Без ' + no.map(s => s.name).join(' и ') : `Магазины: ${S.data.sources.length - no.length} из ${S.data.sources.length}`]); if (f.min || f.max) c.push(['sum', '', [f.min && 'от ' + f.min, f.max && 'до ' + f.max].filter(Boolean).join(' ') + ' ₸']); f.av.forEach(v => c.push(['av', v, AV[v][0]])); return c; };
const gopt = (k, v, n, t) => `<label class="opt"><input type="checkbox" data-set="${k}" value="${esc(v)}" ${V.gf[k].includes(v) ? 'checked' : ''}><span>${esc(n)}</span><span class="num">${fromShops().filter(p => gpass(p, k) && inTab(p, V.gtab == 'sell' ? 'all' : V.gtab) && t(p)).length}</span></label>`;
export const GFP = {src: () => shopsPan(), av: () => Object.keys(AV).map(v => gopt('av', v, AV[v][0], AV[v][1])).join(''), sum: () => sumPan([['', '5 000', 'До 5 тыс.'], ['5 000', '50 000', '5–50 тыс.'], ['50 000', '', 'От 50 тыс.']])};

/* ---------- карточка и строка ---------- */
const per = u => ({шт: 'за штуку', 'шт.': 'за штуку', пачка: 'за пачку', упаковка: 'за упаковку', комплект: 'за комплект'})[u] || (u ? 'за ' + esc(u) : '');
export {per};
export const where = p => { const x = plat(shop(p)); return `<span class="src">${x.f ? `<img src="/ui/logos/${x.f}.png" alt="">` : ''}${esc(shop(p))}</span>`; };
const stock = p => p.available === false ? '<span class="red">Нет в наличии</span>' : p.stock == null ? '<span class="mute">Не указан</span>' : un(p.stock, p.unit);
const stat = p => { const s = gstat(p); return `<span class="${s[0]}" title="${esc(s[2])}">${s[1]}</span>`; };
const gsv = p => { const s = !!gmk(p.id).saved, n = s ? 'Убрать из сохранённых' : 'Сохранить'; return `<button class="ico ${s ? 'on' : ''}" data-gsave="${esc(p.id)}" aria-label="${n}" title="${n}">${I('save')}</button>`; };
const cbtn = p => { const on = !!gmk(p.id).compare; return `<button class="cbtn" data-gc="${esc(p.id)}" aria-pressed="${on}" aria-label="Сравнить: ${esc(p.title)}">${I(on ? 'ok' : 'cmp')}<span>${on ? 'В сравнении' : 'Сравнить'}</span></button>`; };
export const isChosen = p => forLot() && (S.context?.lot.id == U.lot.id ? S.context.inputs.product_id : U.lot.selection?.product.id) === p.id;
export const pickBtn = (p, c = '') => !forLot() || p.kept ? '' : isChosen(p) ? `<span class="sent">${I('ok')}Выбран</span>` : p.blocked_reason ? '' : `<button class="btn ${c}" data-choose="${esc(p.id)}">Выбрать</button>`;
const grow = p => `<li class="row ${p.id == ui.openG ? 'sel' : ''}" data-id="${esc(p.id)}">${ckb(p.id, p.title)}${photo(p)}<div><button class="open" data-gopen="${esc(p.id)}">${esc(p.title)}</button><div class="sub">${esc([shop(p), p.seller].filter(Boolean).join(', '))}</div></div><div class="src1">${esc(shop(p))}</div><div class="gst num">${stock(p)}</div><div class="gprice"><b class="num">${price(p)}</b><div class="sub">${per(p.unit)}</div></div><div class="gsum num">${p.subtotal ? M(p.subtotal) : '<span class="mute">Не посчитать</span>'}</div><div class="gchk small">${stat(p)}</div><div class="prof"><b class="num">${price(p)}</b><div class="sub">${per(p.unit)}</div></div><div class="acts"><button class="ico ${gmk(p.id).compare ? 'on' : ''}" data-gc="${esc(p.id)}" aria-pressed="${!!gmk(p.id).compare}" aria-label="Сравнить" title="Сравнить">${I(gmk(p.id).compare ? 'ok' : 'cmp')}</button>${gsv(p)}</div></li>`;
const gcard = p => `<li class="gc ${p.id == ui.openG ? 'sel' : ''}" data-id="${esc(p.id)}">${ckb(p.id, p.title)}<div class="gp">${photo(p)}</div><div class="gsv">${gsv(p)}</div><div class="gw small mute">${where(p)}</div><button class="gn open" data-gopen="${esc(p.id)}">${esc(p.title)}</button><div class="gpr"><b class="num">${price(p)}</b> <span class="small mute">${per(p.unit)}</span></div><div class="small">${stat(p)}</div><div class="gf">${cbtn(p)}${pickBtn(p)}</div></li>`;
const sellers = () => { const a = sellers4(); return `<div class="la sell-t"><button class="btn" data-u="web" data-key="">${I('re')}Искать ещё</button></div>${U.webBusy ? '<p class="mute" role="status">Ищем компании</p>' : ''}${a.length ? `<ul class="lns">${a.map((s, i) => `<li class="ln"><div><b>${esc(s.name)}</b><div class="small mute">${esc([s.origin, s.city, s.phone, s.email].filter(Boolean).join(', '))}</div>${s.notes ? `<div class="small mute cut">${esc(s.notes.slice(0, 160))}</div>` : ''}</div><div class="la">${out(s.website || s.url, 'Открыть сайт', 'btn')}<button class="btn" data-u="vendor" data-key="${i}">${s.verification == 'saved' ? 'В вашей базе' : 'Сохранить'}</button></div></li>`).join('')}</ul>` : U.webBusy ? '' : state('box', 'Продавцов пока нет', 'Найдите товар, и здесь появятся магазины и компании, которые его предлагают.', '<button class="btn main" data-focusq>Найти товар</button>')}`; };
const body = a => {
  const cut = gchips().length && fromShops().some(p => inTab(p, V.gtab));
  if (V.gtab == 'sell') return sellers(); if (goodsBusy() && !U.lot && !a.length) return skel(6);
  if (a.length) { const g = V.gview == 'grid'; return `<ul class="${g ? 'gg' : ''}">${a.slice(0, ui.limit).map(g ? gcard : grow).join('')}</ul>${a.length > ui.limit ? '<div class="morel"><button class="btn" data-morel>Показать ещё</button></div>' : ''}`; }
  if (V.gtab == 'saved' && !cut) return state('saved', 'Сохранённых товаров пока нет', 'Нажмите на закладку у товара, чтобы вернуться к нему позже.', '<button class="btn main" data-gt="all">Смотреть все товары</button>');
  if (cut) return state('find', 'С такими фильтрами товаров нет', 'Измените или сбросьте фильтры.', '<button class="btn main" data-reset>Сбросить фильтры</button>');
  if (V.gtab == 'fit' && gfound('all').length) return state('box', 'Точных совпадений нет', 'У найденных товаров другая единица, цена или характеристики.', '<button class="btn main" data-gt="all">Показать все товары</button>');
  if (!U.job || U.lot) return state('box', 'Найдите товар в магазинах', 'Введите название в строке поиска. Товары для лота подбираются в его карточке.', '<button class="btn main" data-focusq>Найти товар</button><button class="btn" data-kind="lots">К лотам</button>');
  return state('find', 'Магазины ничего не показали', 'Попробуйте короче: только тип товара и модель. Некоторые магазины не отвечают программам.', '<button class="btn main" data-focusq>Изменить запрос</button>');
};
const shopsBar = () => { if (!goodsBusy() || U.lot) return ''; const j = U.job, done = j?.sources?.length || 0, all = j?.total_sources || S.data.settings.sources.length; return `<div class="bar2 poll" role="status"><span>Проверяем магазины: ${N(done)} из ${N(all)}</span><button class="btn text" data-u="cancel" data-key="">Остановить</button></div>`; };
const forBar = () => { if (!U.job || U.lot) return ''; return `<div class="runbar"><span>По запросу <b>${esc(U.job.request.query)}</b></span><a class="btn text" href="/api/export?id=${esc(U.job.id)}">Скачать Excel</a></div>`; };
export const drawGoods = full => {
  const box = $('.list'); if (!box) return; const gr = V.gview == 'grid', sl = V.gtab == 'sell';
  if (full) box.innerHTML = frame(tabs('gt', GT.map(t => [...t, ' ']), V.gtab), `<div class="seg" role="group" aria-label="Вид"><button data-gv="grid" aria-pressed="${gr}">Сетка</button><button data-gv="list" aria-pressed="${!gr}">Список</button></div>`);
  box.classList.add('goods'); box.classList.toggle('gridv', gr);
  const a = sl ? [] : gfound(), n = sl ? sellers4().length : a.length, c = gchips();
  $$('[data-gt]', box).forEach(b => { if (b.getAttribute('role') != 'tab') return; const t = b.dataset.gt; b.setAttribute('aria-selected', t == V.gtab); $('.num', b).textContent = t == 'sell' ? sellers4().length : gfound(t).length; });
  $('#cnt').textContent = sl ? `${N(n)} ${plural(n, 'продавец', 'продавца', 'продавцов')}` : V.gtab == 'saved' ? `${plural(n, 'Сохранён', 'Сохранено', 'Сохранено')} ${goodsN(n)}` : !n && !U.lot && (U.batchBusy || U.job?.state == 'running') ? 'Ищем товары' : U.job && !U.lot || n ? goodsN(n) : 'Товары';
  $('.runs', box).innerHTML = forBar() + (U.errors.products ? `<div class="note bad">${esc(U.errors.products)}</div>` : '') + (U.errors.web && sl ? `<div class="note">${esc(U.errors.web)}</div>` : '');
  $('.filters', box).innerHTML = c.map(x => `<button class="chip" data-gdel="${x[0]}" data-v="${esc(x[1])}" aria-label="Убрать фильтр ${esc(x[2])}">${esc(x[2])}${I('x')}</button>`).join('') + '<button class="btn text" data-reset>Сбросить</button>'; $('.filters', box).hidden = !c.length || sl; $('#fltb b').textContent = new Set(c.map(x => x[0])).size || '';
  $('.scroll', box).innerHTML = shopsBar() + body(a); sortBtn(); colh(); colset(); $('.colh', box).hidden = gr || !a.length || sl; $('#colb').hidden = gr; $('.tools', box).hidden = sl; $('.hd .seg', box).hidden = sl; fsync();
  const v = new Set(a.map(p => p.id)); ui.picked.forEach(i => v.has(i) || ui.picked.delete(i)); bars(); bulk(); counts(); tray();
};
export const tray = () => { $('#tray')?.remove(); const a = B.goods.filter(g => g.compare && g.product); if (!a.length || ui.kind != 'goods' || ui.openG) return; const e = document.createElement('div'); e.id = 'tray'; e.innerHTML = `<div class="tp">${a.map(g => `<button data-gc="${esc(g.id)}" aria-label="Убрать из сравнения: ${esc(g.product.title)}" title="Убрать: ${esc(g.product.title)}">${photo(g.product)}<i>${I('x')}</i></button>`).join('')}</div><button class="btn lime" data-tocmp="goods">Сравнить <span class="num">${a.length}</span></button>`; main.append(e); };

/* ---------- панель товара ---------- */
const IC = {pass: ['ok', 'green'], fail: ['x', 'red'], unknown: ['q', 'amber']};
const li = (s, t) => `<li><span class="${IC[s][1]}">${I(IC[s][0])}</span><span>${t}</span></li>`;
const GLT = [['info', 'Обзор'], ['spec', 'Характеристики'], ['price', 'Похожие']];
const GTB = {
  info: p => { const s = gstat(p); return `<section><h3 class="say">${s[1]}</h3><ul class="reasons">${p.blocked_reason ? li('fail', esc(p.blocked_reason)) : ''}${(p.checks || []).map(c => li(c.status in IC ? c.status : 'unknown', `${esc(c.key || c.requirement || '')}: ${c.actual ? esc(c.actual) : 'не указано'}${c.expected && c.expected != 'contains ' + c.actual ? `<span class="mute">, нужно ${esc(c.expected.replace(/^=\s*/, ''))}</span>` : ''}`)).join('')}${(p.risks || []).map(r => li('unknown', esc(r))).join('')}${!p.blocked_reason && !p.checks?.length && !p.risks?.length ? li('unknown', 'Требований для сравнения нет. Сверьте товар с описанием лота') : ''}</ul></section>
 <section><h3>О предложении</h3><dl class="kv"><dt>Магазин</dt><dd>${where(p)}</dd><dt>Продавец</dt><dd>${esc(p.seller || 'Не указан')}</dd>${p.phone || p.email ? `<dt>Контакты</dt><dd>${esc([p.phone, p.email].filter(Boolean).join(', '))}</dd>` : ''}<dt>Остаток</dt><dd>${stock(p)}</dd>${p.warehouse ? `<dt>Склад</dt><dd>${esc(p.warehouse)}</dd>` : ''}${p.subtotal && forLot() ? `<dt>Вся партия</dt><dd class="num">${M(p.subtotal)}, без доставки</dd>` : ''}<dt>Данные на</dt><dd>${p.as_of ? when(p.as_of) : `<span class="mute">Магазин не сообщил дату</span>`}</dd></dl></section>`; },
  spec: p => { const s = Object.entries(p.specs || {}); return s.length ? `<section><dl class="kv">${s.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl></section>` : state('find', 'Характеристик нет', 'Магазин не показал их на карточке. Откройте страницу товара.', out(p.url, 'Открыть в магазине', 'btn main')); },
  price: p => { const a = fromShops().filter(x => x.id != p.id && x.price && x.unit == p.unit && x.currency == p.currency && !x.kept).sort((x, y) => x.price - y.price).slice(0, 12); return a.length ? `<section><h3>Другие предложения</h3><p class="mute small">Из того же поиска, сначала дешёвые.</p>${a.map(x => { const d = x.price - p.price; return `<button class="offer lnk" data-gopen="${esc(x.id)}">${photo(x)}<span><b>${esc(x.title)}</b><span class="small mute">${esc([shop(x), x.seller].filter(Boolean).join(', '))}</span></span><span class="pr"><b class="num">${price(x)}</b><span class="small ${d < 0 ? 'amber' : 'mute'}">${!p.price ? '' : d ? `${d > 0 ? 'Дороже' : 'Дешевле'} на ${M(Math.abs(d))}` : 'Та же цена'}</span></span></button>`; }).join('')}</section>` : state('find', 'Похожих товаров нет', 'В этом поиске сравнить не с чем.'); },
};
export const drawGood = anim => {
  const b = $('.lot'); if (!b) return; const p = good(ui.openG);
  if (!p) { b.innerHTML = `<div class="lhead nx"><button class="ico" data-close aria-label="Закрыть">${I('x')}</button></div><div class="scroll">${state('lost', 'Товар не найден', 'Возможно, вы начали новый поиск. Найдите товар ещё раз.', '<button class="btn main" data-close>К товарам</button>')}</div>`; return; }
  b.innerHTML = `<div class="lhead"><div class="r1"><span class="gsrc">${where(p)}</span><span class="right">${cbtn(p)}${gsv(p)}<button class="ico" data-close aria-label="Закрыть товар" title="Закрыть (Esc)">${I('x')}</button></span></div><div class="lt">${photo(p, 'xl')}<h2>${esc(p.title)}</h2></div><dl class="facts"><div><dt>Цена ${per(p.unit)}</dt><dd class="num">${price(p)}</dd></div><div><dt>Остаток</dt><dd class="num">${stock(p)}</dd></div></dl>${tabs('glt', GLT, ui.glt)}</div><div class="lbody">${GTB[ui.glt](p)}</div><div class="lfoot"><div>${forLot() ? `<span class="small mute">Для лота</span><b class="word">${esc(U.lot.title)}</b>` : `<span class="small mute">По запросу «${esc(U.job?.request.query || '')}»</span>`}</div>${out(p.url, 'В магазин', 'btn')}${pickBtn(p, 'main')}</div>`;
  bars(); if (anim) { b.classList.remove('in'); void b.offsetWidth; b.classList.add('in'); }
};
const redraw = () => { drawGoods(); if (ui.openG) drawGood(); };
export const cmpGood = id => { const on = !!gmk(id).compare; on ? cmpDel('goods', id, redraw) : cmpAdd('goods', [id], redraw); };
export const gsaveMany = (what, ids) => { if (what == 'cmp') { if (cmpAdd('goods', ids)) { ui.picked.clear(); V.ctype = 'goods'; hooks.go('compare'); } return; } ids.forEach(i => markGood(i, {saved: true})); ui.picked.clear(); redraw(); toast(`Сохранено: ${goodsN(ids.length)}`, () => ids.forEach(i => markGood(i, {saved: false}, redraw))); };
export const clickGoods = (D, b) => {
  if ('gopen' in D) hooks.openGood(D.gopen, b.closest('.list [data-id]'));
  else if ('gt' in D) { V.gtab = D.gt; upd(); }
  else if ('gv' in D) { V.gview = D.gv; keep(); $$('[data-gv]').forEach(x => x.setAttribute('aria-pressed', x == b)); segs(); drawGoods(); }
  else if ('gsave' in D) { const had = !!gmk(D.gsave).saved; markGood(D.gsave, {saved: !had}, redraw); toast(had ? 'Убрано из сохранённых' : 'Товар сохранён', () => markGood(D.gsave, {saved: had}, redraw)); }
  else if ('askmore' in D) { closePop(1); shopHunt(U.job.request.query); }
  else if ('gdel' in D) { const f = V.gf, k = D.gdel; if (k == 'src') { setShops(S.data.sources.map(s => s.id)); return true; } if (k == 'q') ui.gq = ''; else if (k == 'sum') f.min = f.max = ''; else f[k] = f[k].filter(x => x != D.v); upd(); }
  else if ('glt' in D) { ui.glt = D.glt; drawGood(); }
  else return false;
  return true;
};
