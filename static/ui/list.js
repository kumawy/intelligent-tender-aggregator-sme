// Список: общий каркас для лотов и товаров (вкладки, фильтры, колонки, сортировка, выбор) и строки лотов
/* global S, U, post, catNames, isActive, portals */
import {$, $$, esc, I, N, M, V, ui, keep, F0, GF0, plural, lots, goodsN, pic, logo, plat, parse, state, main, pop, app, un, dm, hm, left, dueT, dueC, int, norm, roll, money, tabs, bars, segs, toast, fail, closePop, openPop, popOwner, holdScroll, scr, calm, css, ru, when, busy} from './core.js';
import {inCat, MT, fit, B, LOTS, lot, mk, earn, prof, gain, found, scoped, pass, inTab, dirty, DUE, CALC, REASONS, mark, back, restore, cmpLots, inWork, fromShops} from './data.js';
import {drawGoods, GSORT, GFB, GFP, gchips, gfound, GCOLS, GCOL0, clickGoods, gsaveMany, offShops, setShops, setShop} from './goods.js';
import {lotsBusy, runName, runWhen, canAsk, askAgain, restart, hunt} from './search.js';
import {hooks, dialog} from './bridge.js';
import {cmpAdd} from './compare.js';

export const G = () => ui.kind == 'goods';
const flt = () => G() ? V.gf : V.f, srt = () => G() ? [V.gsort, V.grev] : [V.sort, V.rev];
const TABS = [['fit', 'Подходящие'], ['all', 'Все'], ['saved', 'Сохранённые'], ['watch', 'Слежу'], ['runs', 'Поиски']];
export const tabN = k => !S.data ? '' : k == 'watch' ? S.data.rules.length || '' : k == 'runs' ? S.data.hunts.length || '' : found(k).length;
export const lotTabs = cur => tabs('ftab', TABS.map(t => [...t, tabN(t[0])]), cur);
const SORT = [['due', 'По сроку'], ['mt', 'По совпадению'], ['profit', 'По прибыли'], ['sum', 'По сумме'], ['name', 'По названию'], ['reg', 'По региону'], ['new', 'Сначала новые']];
const DESC = ['mt', 'profit', 'sum', 'gst'], ONEWAY = ['new', 'fit'];
export const setSort = k => { const [s, r] = srt(), n = s == k && !ONEWAY.includes(k) ? !r : false; if (G()) { V.gsort = k; V.grev = n; } else { V.sort = k; V.rev = n; } };
const arr = k => { const [s, r] = srt(); return ONEWAY.includes(k) ? '' : I('down', 'ar' + (DESC.includes(k) == (s == k && r) ? ' up' : '')); };
const DIRT = {mt: ['сначала близкие к вашим товарам', 'сначала далёкие'], due: ['сначала ближайшие', 'сначала дальние'], profit: ['сначала прибыльные', 'сначала убыточные'], sum: ['сначала дорогие', 'сначала дешёвые'], gprice: ['сначала дешёвые', 'сначала дорогие'], gst: ['сначала больше', 'сначала меньше'], gsum: ['сначала дешёвые', 'сначала дорогие']};
export const sortMenu = () => { const [s] = srt(); return (G() ? GSORT : SORT).map(x => `<button class="it pk" data-sv="${x[0]}" ${x[0] == s ? 'aria-current="true"' : ''}>${x[1]}${x[0] == s ? arr(s) || I('ok') : ''}</button>`).join(''); };
export const sortBtn = () => { const [s] = srt(); $('#sortb').innerHTML = esc(((G() ? GSORT : SORT).find(x => x[0] == s) || SORT[0])[1]) + (arr(s) || I('down')); };
const COLS = [['mt', 'Совпадение', 116], ['reg', 'Регион', 140], ['sum', 'Сумма', 124], ['due', 'Срок', 108], ['prof', 'Прибыль', 176]], COL0 = {mt: false, reg: true, sum: true, due: true, prof: true}, SK = {prof: 'profit'};
export const cdef = () => G() ? [GCOLS, {...GCOL0, ...V.gcols}] : [COLS, {...COL0, ...V.cols}];
export const colh = () => { const [s, r] = srt(), hd = (k, cls, n) => `<button class="sh ${cls} ${k == s ? 'cur' : ''}" data-srt="${k}" aria-label="Сортировать: ${n}${k == s ? ', сейчас ' + (DIRT[k] || ['от А до Я', 'от Я до А'])[+r] : ''}" title="${(DIRT[k] || ['от А до Я', 'от Я до А'])[k == s ? +!r : 0]}"><span>${n}</span>${arr(k)}</button>`, e = $('.colh'); if (e) e.innerHTML = '<i></i>' + hd('name', '', G() ? 'Товар' : 'Лот') + cdef()[0].map(x => hd(SK[x[0]] || x[0], x[0], x[1])).join('') + '<i></i>'; };
export const colset = () => { const [C, c] = cdef(), on = C.filter(x => c[x[0]]), b = $('.list'), w = a => a.map(x => x[2] + 'px').join(' '); if (!b) return; C.forEach(x => b.classList.toggle('no-' + x[0], !c[x[0]])); b.classList.toggle('nocols', !on.length); b.style.setProperty('--cw', w(on)); b.style.setProperty('--cn', w(on.filter(x => !/^(reg|gsum)$/.test(x[0])))); };
export const colpan = () => { const [C, c] = cdef(); return `<h3>Колонки в списке</h3>${C.map(x => `<label class="opt"><input type="checkbox" data-cv="${x[0]}" ${c[x[0]] ? 'checked' : ''}><span>${x[1]}</span></label>`).join('')}`; };
export const setCol = (k, on) => { if (G()) V.gcols = {...GCOL0, ...V.gcols, [k]: on}; else V.cols = {...COL0, ...V.cols, [k]: on}; keep(); colset(); };

/* ---------- фильтры ---------- */
const FB = [['c', 'Категория'], ['r', 'Регион'], ['sum', 'Сумма'], ['due', 'Срок'], ['pl', 'Площадка'], ['m', 'Способ закупки'], ['st', 'Статус'], ['calc', 'Прибыль'], ['ex', 'Без слов'], ['vis', 'Скрытые и старые']];
const BIG = ['Алматы', 'Астана', 'Шымкент'], big = n => (BIG.indexOf(n) + 1 || 9);
const some = a => a.length > 2 ? `${a[0]} и ещё ${a.length - 1}` : a.join(', ');
const actF = k => { const f = V.f; return k == 'sum' ? +!!(f.min || f.max) : k == 'due' ? +!!f.due : k == 'vis' ? !f.exp + f.hid : /^(c|ex|q)$/.test(k) ? +!!f[k].trim() : f[k].length; };
const sumT = f => [f.min && 'от ' + f.min, f.max && 'до ' + f.max].filter(Boolean).join(' ') + ' ₸';
const fval = k => { const f = V.f; return k == 'c' ? catNames[f.c] : k == 'ex' ? 'Без: ' + f.ex.trim() : k == 'sum' ? sumT(f) : k == 'due' ? DUE.find(d => d[0] == f.due)[1] : k == 'vis' ? [!f.exp && 'С просроченными', f.hid && 'Со скрытыми'].filter(Boolean).join(', ') : some(k == 'calc' ? f.calc.map(x => CALC[x][0]) : f[k].map(x => x || 'Не указан')); };
export const chips = () => [...V.f.q ? [['q', '', `«${V.f.q}»`]] : [], ...FB.filter(b => actF(b[0])).map(b => [b[0], '', fval(b[0])])];
const facet = (k, get, name = v => v || 'Не указан', find) => { const src = V.tab == 'saved' ? LOTS() : scoped(), vals = [...new Set([...src.map(get), ...V.f[k]])].sort((a, b) => (a == '') - (b == '') || big(a) - big(b) || ru(name(a), name(b))); return `${find && vals.length > 7 ? '<input class="find" id="ffind" placeholder="Найти" aria-label="Найти в списке">' : ''}<div>${vals.map(v => `<label class="opt" data-n="${esc(norm(name(v)))}"><input type="checkbox" data-set="${k}" value="${esc(v)}" ${V.f[k].includes(v) ? 'checked' : ''}><span>${esc(name(v))}</span><span class="num">${src.filter(l => pass(l, V.f, k) && inTab(l, V.tab) && get(l) === v).length}</span></label>`).join('')}</div>`; };
export const sumPan = R => `<div class="pad"><div class="two"><div class="f"><label for="f-min">От</label><div class="box"><input id="f-min" data-sum="min" inputmode="numeric" value="${flt().min}" placeholder="0"><span>₸</span></div></div><div class="f"><label for="f-max">До</label><div class="box"><input id="f-max" data-sum="max" inputmode="numeric" value="${flt().max}" placeholder="Любая"><span>₸</span></div></div></div><div class="quick">${R.map(x => `<button class="chip" data-range="${x[0]}|${x[1]}">${x[2]}</button>`).join('')}</div></div>`;
// площадки показываем все: видно, где лотов нет и какая не ответила в последнем поиске
const plats = () => {
  const last = U.run || S.data.hunts.find(r => r.sources && Object.keys(r.sources).length), src = V.tab == 'saved' ? LOTS() : scoped(), rows = new Map(portals().map(s => { const p = plat(s.id, s.name); return [p.n, {p, bad: last?.sources?.[s.id]?.state == 'error'}]; }));
  src.forEach(l => rows.has(l.pl.n) || rows.set(l.pl.n, {p: l.pl})); V.f.pl.forEach(n => rows.has(n) || rows.set(n, {p: plat(n)}));
  return [...rows].map(([n, {p, bad}]) => { const c = src.filter(l => pass(l, V.f, 'pl') && inTab(l, V.tab) && l.pl.n === n).length; return `<label class="opt"><input type="checkbox" data-set="pl" value="${esc(n)}" ${V.f.pl.includes(n) ? 'checked' : ''}>${logo(p, 'm')}<span>${esc(n)}</span><span class="num ${bad && !c ? 'red' : ''}">${bad && !c ? 'Не отвечает' : c}</span></label>`; }).join('');
};
const FP = {
  c: () => { const src = (V.tab == 'saved' ? LOTS() : scoped()).filter(l => pass(l, V.f, 'c') && inTab(l, V.tab)); return [['', 'Любая'], ...Object.entries(catNames).filter(x => x[0] != 'all')].map(([k, n]) => `<label class="opt"><input type="radio" name="fcat" data-fcat value="${k}" ${V.f.c == k ? 'checked' : ''}><span>${n}</span><span class="num">${k ? src.filter(l => inCat(l, k)).length : src.length}</span></label>`).join(''); },
  ex: () => `<div class="pad"><div class="f"><label for="f-ex">Не показывать лоты со словами</label><div class="box"><input id="f-ex" data-ex maxlength="300" value="${esc(V.f.ex)}" placeholder="туалетная, фильтровальная"></div></div></div>`,
  r: () => facet('r', l => l.reg, undefined, 1), pl: () => plats(), m: () => facet('m', l => l.m), st: () => facet('st', l => l.st),
  sum: () => sumPan([['', '500 000', 'До 500 тыс.'], ['500 000', '2 000 000', '500 тыс. – 2 млн'], ['2 000 000', '', 'От 2 млн']]),
  due: () => DUE.map(d => `<label class="opt"><input type="radio" name="due" data-due value="${d[0]}" ${V.f.due == d[0] ? 'checked' : ''}><span>${d[1]}</span></label>`).join(''),
  calc: () => Object.entries(CALC).map(([k, v]) => `<label class="opt"><input type="checkbox" data-set="calc" value="${k}" ${V.f.calc.includes(k) ? 'checked' : ''}><span>${v[0]}</span><span class="num">${scoped().filter(l => pass(l, V.f, 'calc') && inTab(l, V.tab) && v[1](l)).length}</span></label>`).join(''),
  vis: () => `<label class="opt"><input type="checkbox" data-flag="exp" ${V.f.exp ? '' : 'checked'}><span>Показать просроченные</span></label><label class="opt"><input type="checkbox" data-flag="hid" ${V.f.hid ? 'checked' : ''}><span>Показать скрытые мной</span></label>`};
let fsec = 'c', gsec = 'src';
export const fpan = () => { const [Bs, P, s] = G() ? [GFB, GFP, gsec] : [FB, FP, fsec]; return `<div id="fpan"><div class="fl1" role="group" aria-label="Разделы фильтра">${Bs.map(b => `<button data-fsec="${b[0]}" ${b[0] == s ? 'aria-current="true"' : ''}><span>${b[1]}</span><small></small></button>`).join('')}</div><div class="fl2">${P[s]()}</div><div class="fl3"><button class="btn text" data-reset>Сбросить</button><button class="btn main" data-fdone></button></div></div>`; };
export const fsync = () => { const p = $('#fpan'); if (!p) return; const g = G(); $$('[data-fsec]', p).forEach(b => { const k = b.dataset.fsec; $('small', b).textContent = g ? gchips().filter(x => x[0] == k).map(x => x[2]).join(', ') : actF(k) ? fval(k) : ''; }); const n = (g ? gfound() : found()).length; $('[data-fdone]', p).textContent = n ? `Показать ${g ? goodsN(n) : lots(n)}` : g && !fromShops().length ? 'Готово' : 'Ничего не найдено'; $('[data-reset]', p).style.visibility = (g ? gchips() : chips()).length ? '' : 'hidden'; };
export const again = () => { const p = $('#fpan'); if (p) { p.outerHTML = fpan(); fsync(); } };

/* ---------- строки ---------- */
export const ckb = (id, n) => `<label class="ck"><input type="checkbox" data-pick ${ui.picked.has(id) ? 'checked' : ''} aria-label="Выбрать: ${esc(n)}"></label>`;
const fresh = l => l.pub && ui.last && l.pub > ui.last && !V.seen.includes(l.id);
const mtc = l => { const x = fit(l); return x ? `<b class="${x.score >= 60 ? 'green' : x.score < 30 ? 'mute' : ''}">${x.score}</b>` : '<span class="mute">Нет</span>'; };
const row = l => { const m = mk(l.id), s = !!m.saved; return `<li class="row ${l.id === ui.openId ? 'sel' : ''} ${V.seen.includes(l.id) ? 'seen' : ''}" data-id="${esc(l.id)}">${ckb(l.id, l.n)}${pic(l.n, l.pl)}<div><button class="open" data-open="${esc(l.id)}">${fresh(l) ? '<i class="new" title="Новый с прошлого визита"></i>' : ''}${esc(l.n)}</button><div class="sub">${l.q ? `<b class="qt num">${un(l.q, l.u)}</b>, ` : ''}${l.reg ? `<span class="rg">${esc(l.reg)}, </span>` : ''}${esc(l.c || l.pl.n)}</div></div><div class="mt num">${mtc(l)}</div><div class="reg">${esc(l.reg) || '<span class="mute">Не указан</span>'}</div><div class="sum num">${l.sum ? M(l.sum) : '<span class="mute">Не указана</span>'}</div><div class="due"><b class="${dueC(l)}">${dueT(l)}</b><div class="sub">${!l.due ? '' : l.due < new Date || l.day ? dm(l.due) : 'до ' + hm(l.due)}</div></div><div class="prof"><div data-prof="${esc(l.id)}">${prof(l)}</div><div class="due2 ${dueC(l)}">${dueT(l)}</div></div><div class="acts"><button class="ico ${s ? 'on' : ''}" data-save aria-label="${s ? 'Убрать из сохранённых' : 'Сохранить'}" title="${s ? 'Убрать из сохранённых' : 'Сохранить'}">${I('save')}</button><button class="ico" data-hide aria-label="${m.hidden ? 'Вернуть' : 'Не подходит'}" title="${m.hidden ? 'Вернуть в список' : 'Не подходит'}">${I(m.hidden ? 'up' : 'hide')}</button></div></li>`; };
const gh = (n, g) => `<div class="gh solo"><div class="ght"><h2>${n} <span class="num">${g.length}</span></h2></div></div>`;
const GR = [[-1, 'Срок истёк', l => l.due && l.due < new Date], [0, 'Сегодня и завтра', l => l.due && l.due >= new Date && left(l.due) < 2], [0, 'На этой неделе', l => l.due && left(l.due) > 1 && left(l.due) < 8], [0, 'Позже', l => l.due && left(l.due) > 7]];
const groups = a => { if (V.sort != 'due') return `<ul>${a.map(row).join('')}</ul>`; const p = GR.map(([, n, f]) => { const g = a.filter(f); return g.length ? gh(n, g) + `<ul>${g.map(row).join('')}</ul>` : ''; }); if (V.rev) p.reverse(); const no = a.filter(l => !l.due); if (no.length) p.push(gh('Срок не указан', no) + `<ul>${no.map(row).join('')}</ul>`); return p.join(''); };
export const skel = n => `<ul aria-label="Загрузка">${Array.from({length: n}, (_, i) => `<li class="row sk"><i class="skp"></i><div><i data-css="width:${62 - i % 3 * 11}%"></i><i data-css="width:${38 + i % 2 * 9}%"></i></div><i class="reg"></i><i class="sum"></i><i class="due"></i><i class="prof"></i><span></span></li>`).join('')}</ul>`;

/* ---------- состояние площадок ---------- */
const srcOf = id => portals().find(p => p.id == id) || {id, name: id};
const srcs = () => U.run ? U.run.spec.sources.map(id => { const s = srcOf(id), x = U.run.sources[id]; return {s, p: plat(id, s.name), x, bad: x?.state == 'error', n: x?.count || 0}; }) : [];
const pollBar = () => `<div class="bar2 poll" role="status">${srcs().map(({p, s, x, bad, n}) => `<span class="${x ? '' : 'w'}">${p.f ? logo(p).replace('plogo ', '') : ''} ${esc(s.name)}${bad ? ', не отвечает' : x?.state == 'ok' ? `, ${N(n)} ${I('ok', 'green')}` : ', ищем'}</span>`).join('') || '<span class="w">Отправляем запрос на площадки</span>'}<button class="btn text" data-u="cancel" data-key="">Остановить</button></div>`;
const warnBar = () => { const bad = ui.scope == 'run' && !lotsBusy() ? srcs().filter(x => x.bad) : [], err = U.errors.hunt; if (!bad.length && !err) return ''; const one = bad.length == 1; return `<div class="warnbar" role="status">${one && bad[0].p.f ? `<img src="/ui/logos/${bad[0].p.f}.png" alt="">` : ''}<span><b>${err ? 'Поиск не выполнен.' : one ? `${esc(bad[0].s.name)} не отвечает.` : `Не отвечают ${bad.length} ${plural(bad.length, 'площадка', 'площадки', 'площадок')}.`}</b> ${err ? esc(err) : 'Лотов отсюда в списке нет. Остальные площадки проверены.'}</span>${bad.length ? '<button class="btn" data-u="status" data-key="">Подробнее</button>' : ''}<button class="btn" data-rerun>Повторить</button></div>`; };
const runBar = () => ui.scope == 'all' ? '' : `<div class="runbar"><span><b>${ui.scope == 'orders' ? 'Предзаказы OMarket' : esc(runName())}</b> <span class="mute">${ui.scope == 'run' ? runWhen() : ''}</span></span>${ui.scope == 'run' && U.run && !lotsBusy() ? `<button class="btn text" data-u="schedule" data-key="" aria-pressed="${!!U.run.spec.scheduled}" title="Работает, пока программа запущена">${U.run.spec.scheduled ? 'Повторяется каждые 30 минут' : 'Повторять каждые 30 минут'}</button>` : ''}<button class="btn text" data-scope="all">Все мои лоты</button></div>`;

/* ---------- пустые состояния ---------- */
const start = () => { const rs = S.data.hunts.slice(0, 5); return `<div class="start"><h2>С чего начнём</h2><ol class="way"><li><b>Найдите лот</b></li><li><b>Выберите товар</b></li><li><b>Увидите прибыль</b></li></ol><p class="mute">Введите товар в строке сверху или выберите категорию. Опросим ${S.data.hunt_sources.length} ${plural(S.data.hunt_sources.length, 'площадку', 'площадки', 'площадок')}.</p><div class="cats">${Object.entries(catNames).map(([k, n]) => `<button data-cat="${k}">${pic(PICN[k] || n, '')}<b>${n}</b></button>`).join('')}</div>${rs.length ? `<h3>Недавние поиски</h3><ul class="hist">${rs.map(r => `<li><button data-hist="${esc(r.id)}">${I('time')}<b>${esc(r.spec.name)}</b><span class="mute">${when(parse(r.started_at))}</span></button></li>`).join('')}</ul>` : ''}<h3>Уже есть лот?</h3><div class="la"><button class="btn" data-imp>${I('link')}По ссылке или файлу</button><button class="btn" data-u="omarket" data-key="">Предзаказы OMarket</button></div></div>`; };
const PICN = {furniture: 'Стол', computers: 'Ноутбук', office: 'Бумага', cleaning: 'Мыло', tools: 'Шуруповёрт', construction: 'Цемент', electric: 'Кабель', appliances: 'Холодильник', textile: 'Ткань', food: 'Продукты', auto: 'Автомобиль', all: 'Все'};
const emptyList = () => {
  const f = V.f;
  if (V.tab == 'saved' && !dirty()) return state('saved', 'Сохранённых лотов пока нет', 'Нажмите на закладку в строке лота, чтобы вернуться к нему позже.', '<button class="btn main" data-ftab="all">Смотреть все лоты</button>');
  if (!LOTS().length && !U.run) return start();
  if (ui.scope == 'run' && U.run?.state == 'unavailable') return state('off', 'Площадки не ответили', 'Это не значит, что лотов нет: сайты могли быть недоступны. Попробуйте ещё раз через несколько минут.', '<button class="btn main" data-rerun>Повторить</button><button class="btn" data-u="status" data-key="">Что случилось</button>');
  const all = found('all').length;
  if (V.tab == 'fit' && all) return state('box', 'Точных совпадений нет', `${plural(all, 'Найден', 'Найдены', 'Найдено')} ${lots(all)}, где нужно проверить условия: на карточке не хватает данных.`, '<button class="btn main" data-ftab="all">Показать все найденные</button>');
  const src = V.tab == 'saved' ? LOTS() : scoped(), loose = [['c', 'категорию'], ['ex', 'слова-исключения'], ['r', 'регион'], ['sum', 'сумму'], ['due', 'срок'], ['pl', 'площадку'], ['m', 'способ закупки'], ['st', 'статус'], ['calc', 'условие по прибыли'], ['q', 'слово из поиска']].filter(x => actF(x[0])).map(([k, n]) => [k, n, src.filter(l => pass(l, f, k) && inTab(l, V.tab)).length]).filter(x => x[2]);
  const old = !dirty() && src.length;
  return state('find', ui.scope == 'run' && !src.length ? `По запросу «${esc(runName())}» ничего нет` : old ? 'Открытых лотов не осталось' : 'С такими фильтрами лотов нет', loose.length ? `Уберите ${loose[0][1]}, и найдётся ${lots(loose[0][2])}.` : old ? 'У остальных истёк срок подачи, или вы их скрыли.' : 'Попробуйте более общее слово или другие условия.',
    (loose.length ? `<button class="btn main" data-loose="${loose[0][0]}">Показать ${lots(loose[0][2])}</button>` : '') + (dirty() ? '<button class="btn" data-reset>Сбросить фильтры</button>' : old ? '<button class="btn main" data-old>Показать все</button>' : '<button class="btn main" data-focusq>Изменить поиск</button>') + (canAsk() ? '<button class="btn" data-ask>Искать на площадках</button>' : ''), dirty() ? '' : '<button data-watch>Сообщить, когда появится такой лот</button>');
};

/* ---------- каркас ---------- */
export const frame = (tabsHtml, seg, goods) => `<div class="ls"><div class="top"><div class="hd"><h1 id="cnt" aria-live="polite"></h1>${seg}</div><div class="runs"></div><div class="tl">${tabsHtml}<div class="tools"><label class="pick allb" title="Ctrl A или ⌘ A"><span class="ck"><input type="checkbox" data-allx aria-label="Выбрать все в списке"></span><span class="at">Выбрать все</span></label><button class="pick" id="fltb" aria-haspopup="dialog" aria-expanded="false">${I('flt', 'ic')}Фильтры <b class="num"></b></button><button class="pick" id="colb" aria-haspopup="dialog" aria-expanded="false">${I('cols', 'ic')}Колонки</button><button class="pick" id="sortb" aria-haspopup="dialog" aria-expanded="false"></button></div><div class="filters"></div><div class="gh colh"></div></div></div><div class="warn"></div><div class="scroll"></div></div>`;
export const drawList = full => {
  if (G()) return drawGoods(full); const box = $('.list'); if (!box) return;
  if (full) box.innerHTML = frame(tabs('ftab', TABS.map(t => [...t, ' ']), V.tab), '');
  const n = found().length, all = LOTS().length || U.run, wait = lotsBusy();
  $$('[data-ftab]', box).forEach(b => { if (b.getAttribute('role') != 'tab') return; b.setAttribute('aria-selected', V.tab == b.dataset.ftab); if (/watch|runs/.test(b.dataset.ftab)) $('.num', b).textContent = tabN(b.dataset.ftab); else roll($('.num', b), found(b.dataset.ftab).length, x => N(Math.round(x))); });
  $('#cnt').textContent = ui.loading ? 'Загружаем лоты' : !all && !wait ? 'Лоты' : V.tab == 'saved' ? `${plural(n, 'Сохранён', 'Сохранено', 'Сохранено')} ${lots(n)}` : V.tab == 'fit' ? `${plural(n, 'Подходит', 'Подходят', 'Подходит')} ${lots(n)}` : `${plural(n, 'Найден', 'Найдено', 'Найдено')} ${lots(n)}`;
  $('.runs', box).innerHTML = runBar(); $('.tl', box).hidden = !all && !wait && !S.data?.rules.length;
  const c = chips(); $('.filters', box).innerHTML = c.map(x => `<span class="fw act"><button class="fbtn" data-f="${x[0]}" aria-expanded="false" aria-haspopup="dialog"><span>${esc(x[2])}</span></button><button class="fx" data-fclr="${x[0]}" aria-label="Сбросить фильтр: ${esc(x[2])}">${I('x')}</button></span>`).join('') + (n && canAsk() ? '<button class="btn text" data-ask title="Спросим площадки заново с этими условиями">Искать на площадках</button>' : '') + (c.length ? '<button class="btn text" data-reset>Сбросить</button><button class="btn text" data-watch>Следить за новыми</button>' : ''); $('.filters', box).hidden = !c.length;
  $('#fltb b').textContent = c.length || ''; sortBtn(); colset(); fsync();
  $('.warn', box).innerHTML = (wait ? pollBar() : '') + warnBar();
  const a = found(); $('.scroll', box).innerHTML = ui.loading ? skel(8) : (a.length ? groups(a.slice(0, ui.limit)) + (a.length > ui.limit ? `<div class="morel"><button class="btn" data-morel>Показать ещё ${N(Math.min(100, a.length - ui.limit))}</button></div>` : '') : wait ? skel(6) : emptyList());
  colh(); $('.colh', box).hidden = !a.length;
  const v = new Set(a.map(l => l.id)); ui.picked.forEach(i => v.has(i) || ui.picked.delete(i));
  bars(); bulk(); counts();
};
export const upd = () => { keep(); ui.limit = 100; drawList(); };

/* ---------- выбор строк: от опорной anc до текущей, как в проводнике ---------- */
let anc = null, base = new Set, hd = null;
export const unanchor = () => { anc = null; };
const rids = () => $$('.list [data-id]').map(x => x.dataset.id);
const syncP = () => { $$('[data-pick]').forEach(x => x.checked = ui.picked.has(x.closest('[data-id]').dataset.id)); bulk(); };
export const setP = ids => { ui.picked.clear(); ids.forEach(i => ui.picked.add(i)); syncP(); };
const toRow = id => { hd = id; const r = $(`.list [data-id="${CSS.escape(id)}"]`); $('[data-pick]', r)?.focus({preventScroll: true}); r?.scrollIntoView({block: 'nearest'}); };
const range = to => { const ids = rids(); if (!ids.includes(anc)) { anc = to; base = new Set(ui.picked); } const [x, y] = [ids.indexOf(anc), ids.indexOf(to)].sort((p, q) => p - q); setP([...base, ...ids.slice(x, y + 1)]); toRow(to); };
export const bulk = () => { const n = ui.picked.size, p = $('.list'); let b = $('#bulk'); const x = $('[data-allx]'), all = rids().length; if (x) { x.checked = !!n && n == all; x.indeterminate = !!n && n < all; x.closest('label').hidden = !all; } if (!n) return b?.remove(); if (!b) { b = document.createElement('div'); b.id = 'bulk'; p.append(b); } b.innerHTML = `<span class="num">Выбрано: ${n} из ${all}</span><button class="btn lime" data-b="cmp">Сравнить</button><button class="btn" data-b="save">Сохранить</button>${G() ? '' : '<button class="btn" data-b="work">В работу</button><button class="btn" data-b="hide">Скрыть</button>'}<button class="ico" data-b="x" aria-label="Снять выбор">${I('x')}</button>`; };
export const counts = () => {
  if (!S.data) return; const f0 = F0(); $('#nLots').textContent = LOTS().filter(l => pass(l, f0) && inTab(l, 'fit')).length || ''; $('#nWork').textContent = inWork().filter(l => mk(l.id).stage < 4).length || '';
  const un = S.data.notifications.filter(x => !x.read).length; $('#bell').classList.toggle('read', !un);
  $('#who').textContent = S.data.company.name || 'Ваша компания'; $('.ava').textContent = (S.data.company.name || ui.user?.email || 'К').replace(/^(ТОО|ИП|АО)\s*[«"]?/i, '').trim()[0]?.toUpperCase() || 'К';
  const nc = cmpLots().length + B.goods.filter(g => g.compare).length; $('#nCmp').textContent = nc || ''; $('#cmpb').setAttribute('aria-label', nc ? `Сравнение, выбрано: ${nc}` : 'Сравнение');
  const fr = $('#fresh'), last = S.data.hunts[0], bad = ui.off ? 'Нет связи' : ''; fr.className = 'fresh' + (bad ? ' bad' : ''); $('span', fr).textContent = bad || (lotsBusy() ? 'Обновляем лоты' : last ? 'Поиск ' + when(parse(last.completed_at || last.updated_at || last.started_at)) : 'Поиска ещё не было');
  $('.logo').classList.toggle('busy', lotsBusy());
};

/* ---------- действия над лотами ---------- */
const both = () => hooks.lists();
export const save = id => { const had = !!mk(id).saved; mark([id], {saved: !had}, both); if (!had) $$('[data-save]').filter(e => (e.closest('.row')?.dataset.id || ui.openId) == id).forEach(e => e.classList.add('pop')); toast(had ? 'Убрано из сохранённых' : 'Лот сохранён', () => mark([id], {saved: had}, both)); };
export const hide = (ids, why) => { ids.forEach(id => $(`.row[data-id="${CSS.escape(id)}"]`)?.classList.add('out')); setTimeout(() => { const was = back(ids); ui.picked.clear(); if (ids.includes(ui.openId)) hooks.close(); mark(ids, {hidden: why}, both); toast(ids.length > 1 ? `Скрыто: ${lots(ids.length)}` : `Лот скрыт: ${why.toLowerCase()}`, () => restore(was, both)); }, calm.matches ? 0 : 180); };
export const fly = el => { const a = el?.getBoundingClientRect(), n = $('[data-nav=work]'), bump = () => { n.classList.remove('bump'); void n.offsetWidth; n.classList.add('bump'); }; if (!a || !a.width || calm.matches || document.hidden) return bump(); const b = $('.i', n).getBoundingClientRect(), g = el.cloneNode(true); g.classList.add('flyp'); Object.assign(g.style, {left: a.x + 'px', top: a.y + 'px', width: a.width + 'px', height: a.height + 'px'}); document.body.append(g); const dx = b.x + b.width / 2 - a.x - a.width / 2, dy = b.y + b.height / 2 - a.y - a.height / 2; g.animate([{transform: 'none', opacity: 1}, {transform: `translate(${dx * .5}px,${dy * .5 - 46}px) scale(.8)`, opacity: 1, offset: .45}, {transform: `translate(${dx}px,${dy}px) scale(.28)`, opacity: .5}], {duration: 300, easing: 'ease-in-out'}).onfinish = () => { g.remove(); bump(); }; };
export const toWork = (ids, from) => { const was = back(ids), add = ids.filter(i => mk(i).stage == null); fly(from); if (add.length) mark(add, {stage: 1}, both); ui.picked.clear(); bulk(); toast(ids.length > 1 ? `В работе: ещё ${lots(add.length)}` : 'Лот в работе', () => restore(was, both)); };
// «сообщить о новых»: это фильтр мониторинга, он живёт на сервере
const watchForm = () => { const f = V.f, q = ui.scope == 'run' ? U.form.query || '' : '', cat = q ? '' : f.c || (ui.scope == 'run' ? U.form.category : ''), kw = q || (S.data.categories[cat]?.queries || []).filter(Boolean).join(', '); return `<form class="pad" id="ssf"><h3>Следить за новыми лотами</h3><div class="f"><label for="ss-n">Название</label><div class="box"><input id="ss-n" maxlength="60" placeholder="Бумага, Алматы" value="${esc([q || (cat && cat != 'all' ? S.data.categories[cat]?.name : ''), f.r.length == 1 ? f.r[0] : ''].filter(Boolean).join(', ') || 'Мой поиск')}"></div></div><div class="f"><label for="ss-k">Слова в названии</label><div class="box"><input id="ss-k" value="${esc(kw)}" placeholder="бумага, картридж"></div></div><p class="small mute">${[f.r.length == 1 ? `Регион: ${esc(f.r[0])}.` : f.r.length ? 'Следить можно за одним регионом, поэтому регионы не учтём.' : '', f.min || f.max ? `Сумма ${sumT(f)}.` : '', f.ex.trim() ? `Без слов: ${esc(f.ex.trim())}.` : ''].join(' ')} Проверяем площадки каждые 30 минут, пока программа запущена. ${S.data.alerts.telegram || S.data.alerts.email ? `Новые лоты пришлём ${[S.data.alerts.telegram && 'в Telegram', S.data.alerts.email && 'на почту'].filter(Boolean).join(' и ')}.` : 'О новых лотах сообщим в уведомлениях.'}</p><button class="btn main wide" type="submit">Следить</button></form>`; };
document.addEventListener('submit', async e => { if (e.target.id != 'ssf') return; e.preventDefault(); e.stopImmediatePropagation(); const f = V.f, b = $('.btn', e.target); busy(b, true); try { await post('rule', {name: $('#ss-n').value.trim() || 'Мой поиск', keywords: $('#ss-k').value.trim(), exclude: f.ex.trim(), region: f.r.length == 1 ? f.r[0] : '', min_budget: int(f.min) || '', max_budget: int(f.max) || '', enabled: true, active_only: true}); closePop(); await window.refresh(); toast('Следим. Изменить можно в разделе «Мониторинг»'); } catch (x) { busy(b, false); fail(x); } }, true);

/* ---------- события списка. true: событие моё ---------- */
export const clickList = (D, b, id) => {
  if (G() && clickGoods(D, b)) return true;
  const f = flt();
  if ('srt' in D) { setSort(D.srt); upd(); $(`[data-srt=${D.srt}]`)?.focus({preventScroll: true}); }
  else if ('ftab' in D) { if (/watch|runs/.test(D.ftab)) return hooks.go(D.ftab), true; V.tab = D.ftab; $('.list') ? upd() : (keep(), hooks.go('lots')); }
  else if ('scope' in D) { ui.scope = D.scope; V.tab = 'all'; upd(); }
  else if ('ask' in D) { closePop(); askAgain(); }
  else if ('rerun' in D) restart();
  else if ('cat' in D) hunt('', {category: D.cat});
  else if ('hist' in D) hooks.resume(D.hist);
  else if ('imp' in D) window.import4();
  else if ('morel' in D) { ui.limit += 100; holdScroll(() => drawList()); }
  else if ('save' in D) save(id);
  else if ('hide' in D) { if (mk(id).hidden) { mark([id], {hidden: ''}, both); toast('Лот снова в списке'); } else openPop(b, '<h3>Почему не подходит?</h3>' + REASONS.map(r => `<button class="it" data-why="${r}" data-id="${esc(id)}">${r}</button>`).join('')); }
  else if ('why' in D) { closePop(); hide([D.id], D.why); }
  else if ('f' in D) D.f == 'q' ? $('#q').focus() : openPop(b, FP[D.f]());
  else if ('fclr' in D) { const k = D.fclr, z = F0(); if (k == 'sum') f.min = f.max = ''; else if (k == 'vis') { f.exp = z.exp; f.hid = z.hid; } else f[k] = z[k]; upd(); }
  else if (b.id == 'fltb') { if (openPop(b, fpan())) fsync(); }
  else if ('fsec' in D) { G() ? gsec = D.fsec : fsec = D.fsec; again(); $(`[data-fsec=${D.fsec}]`).focus(); }
  else if ('fdone' in D) closePop(1);
  else if (b.id == 'colb') openPop(b, colpan());
  else if (b.id == 'sortb') openPop(b, sortMenu());
  else if ('sv' in D) { if (D.sv == 'mt' && !G()) { if (!MT.offers) { closePop(); toast('Напишите, что вы продаёте, и мы сравним с лотами'); hooks.go('company'); return true; } setCol('mt', true); } setSort(D.sv); closePop(1); upd(); }
  else if ('reset' in D) { if (G()) { V.gf = GF0(); ui.gq = ''; if (offShops().length) setShops(S.data.sources.map(s => s.id)); } else V.f = F0(); upd(); again(); }
  else if ('old' in D) { V.f.exp = false; V.f.hid = true; upd(); }
  else if ('loose' in D) { const k = D.loose, z = F0(); if (k == 'sum') f.min = f.max = ''; else f[k] = z[k]; upd(); }
  else if ('range' in D) { [f.min, f.max] = D.range.split('|'); upd(); $('#fpan') ? again() : closePop(1); }
  else if ('watch' in D) openPop(b, watchForm());
  else if ('b' in D) { const a = [...ui.picked]; if (D.b == 'x') setP([]); else if (G()) gsaveMany(D.b, a); else if (D.b == 'cmp') { if (cmpAdd('lots', a)) { ui.picked.clear(); V.ctype = 'lots'; hooks.go('compare'); } } else if (D.b == 'save') { const was = back(a); mark(a, {saved: true}, both); setP([]); toast(`Сохранено: ${lots(a.length)}`, () => restore(was, both)); } else if (D.b == 'work') toWork(a, $(`.row[data-id="${CSS.escape(a[0])}"] .pic`)); else hide(a, 'Другая причина'); }
  else return false;
  return true;
};
document.addEventListener('change', e => {
  const t = e.target, D = t.dataset, f = flt(); if (!ui.user || t.closest('#editor')) return;
  if ('cv' in D) setCol(D.cv, t.checked);
  else if ('pick' in D) { const id = t.closest('[data-id]').dataset.id; t.checked ? ui.picked.add(id) : ui.picked.delete(id); anc = hd = id; base = new Set(ui.picked); bulk(); }
  else if ('allx' in D) { anc = null; setP(t.checked ? rids() : []); }
  else if ('shop' in D) setShop(t);
  else if ('set' in D) { f[D.set] = t.checked ? [...f[D.set], t.value] : f[D.set].filter(x => x != t.value); upd(); }
  else if ('fcat' in D) { f.c = t.value; upd(); }
  else if ('due' in D) { f.due = +t.value; upd(); }
  else if ('flag' in D) { D.flag == 'exp' ? f.exp = !t.checked : f.hid = t.checked; upd(); }
});
document.addEventListener('input', e => { const t = e.target; if ('sum' in t.dataset) { money(t); flt()[t.dataset.sum] = t.value; upd(); } else if ('ex' in t.dataset) { V.f.ex = t.value; upd(); } else if (t.id == 'ffind') $$('#pop [data-n]').forEach(x => x.hidden = !x.dataset.n.includes(norm(t.value))); });
// в сетке вверх и вниз: ближайшая карточка соседнего ряда
const near = (id, d) => { const E = $$('.list [data-id]'), b = E.find(x => x.dataset.id == id).getBoundingClientRect(), c = E.map(x => [x.dataset.id, x.getBoundingClientRect()]).filter(x => (x[1].top - b.top) * d > 20); if (!c.length) return; const y = Math.min(...c.map(x => Math.abs(x[1].top - b.top))); return c.filter(x => Math.abs(x[1].top - b.top) < y + 20).sort((p, q) => Math.abs(p[1].left - b.left) - Math.abs(q[1].left - b.left))[0][0]; };
// строки с клавиатуры: Shift и стрелки, Ctrl A, пробел отмечает, Enter открывает
document.addEventListener('keydown', e => {
  const t = e.target, inL = !!t.closest?.('.list'), free = t == document.body; if (popOwner() || e.altKey || !(inL || free) || !$('.list')?.offsetWidth) return;
  const ids = rids(); if (!ids.length) return;
  if ((e.ctrlKey || e.metaKey) && e.code == 'KeyA' && (inL || !$('.lot'))) { e.preventDefault(); anc = null; return setP(ids); }
  if (e.ctrlKey || e.metaKey) return; const at = t.closest?.('.list [data-id]')?.dataset.id;
  if (e.key == 'Enter' && 'pick' in t.dataset) { e.preventDefault(); return $('.open', t.closest('[data-id]')).click(); }
  const grid = !!$('.list .gc'), d = {ArrowDown: 1, ArrowUp: -1, ...grid && {ArrowRight: 1, ArrowLeft: -1}}[e.key]; if (!d || !e.shiftKey && !at) return; e.preventDefault();
  const h = at || hd, i = ids.indexOf(h), n = grid && i >= 0 && /Up|Down/.test(e.key) ? near(h, d) || h : ids[i < 0 ? 0 : Math.max(0, Math.min(ids.length - 1, i + d))];
  if (!e.shiftKey) { anc = null; return toRow(n); }
  if (!ids.includes(anc)) { anc = i < 0 ? n : h; base = new Set(ui.picked); } range(n);
});
// Shift и клик по любой части строки отмечает всё между двумя
const shRow = e => e.shiftKey && e.detail && !e.target.closest('.acts,.gf') && e.target.closest('.list [data-id]');
document.addEventListener('mousedown', e => { if (shRow(e)) e.preventDefault(); });
document.addEventListener('click', e => { const r = shRow(e); if (!r) return; e.preventDefault(); e.stopPropagation(); setTimeout(() => range(r.dataset.id)); }, true);
