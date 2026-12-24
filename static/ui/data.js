// Данные: переводит ответы сервера в строки списка и хранит пометки. Имена S, U, P объявлены прежним слоем логики.
/* global S, U, P, api, post, h, labels, sellers4, products4 */
import {$, V, ui, town, parse, plat, toast, fail, keep, M, N, esc, plural, dm, left, hit, int, ru} from './core.js';

export const B = {marks: {}, rows: [], goods: [], lots: {}, stages: ['Изучаю', 'Считаю', 'Готовлю', 'Подано', 'Выиграли', 'Проиграли'], cat: null};
export const REASONS = ['Не наш товар', 'Слишком дёшево', 'Далеко везти', 'Мало времени', 'Другая причина'];
let all = [], byId = new Map, byLot = new Map;
export const LOTS = () => all;
export const lot = id => byId.get(id) || byLot.get(id);
export const mk = id => B.marks[id] || {};
export const calcOf = l => l.lid ? B.lots[l.lid] : null;
export const loadBoard = async () => { const r = await api('/api/work/board/state'); for (const m of Object.values(r.marks)) if (m.stage === 0) m.stage = 1; Object.assign(B, {marks: r.marks, rows: r.rows, goods: r.goods, lots: r.lots, stages: r.stages}); reindex(); };

// площадки пишут в место поставки полный адрес: для фильтра и колонки берём область или город
const region = s => { const x = String(s || '').split(';')[0].replace(/\(.*?\)/g, '').replace(/^\d{6,}\s*,?\s*/, '').trim(); return town((x.length > 40 ? x.split(',')[0] : x).trim()); };
const line = (t, own) => ({id: t.id, reg: region(own?.city || t.city), lid: own ? own.id : t.lot_id && S.data.lots.some(x => x.id == t.lot_id) ? t.lot_id : null,
  n: own?.title || t.title, c: t.customer || own?.customer || '', r: own?.city || t.city || '', pl: plat(t.provider, t.source, t.url || t.source_url), num: t.lot_number || t.tender_number || '',
  sum: +(own?.budget || t.budget) || null, q: own?.quantity ?? t.quantity ?? null, u: own?.unit || t.unit || '', due: parse(own?.deadline || t.deadline), day: !/[T ]\d\d:\d\d/.test(own?.deadline || t.deadline || '') || /[T ]00:00/.test(own?.deadline || t.deadline), pub: parse(t.observed_at || t.created_at || t.updated_at),
  url: t.url || t.source_url || '', v: t.search_verdict || '', why: t.search_reason || '', raw: t});
export const reindex = () => {
  if (!S.data) return; const rows = new Map, own = new Map(S.data.lots.map(l => [l.id, l]));
  for (const t of [...S.data.tenders, ...B.rows, ...U.orders, ...U.run?.items || []]) if (t.id && t.search_verdict != 'excluded') rows.set(t.id, {...rows.get(t.id), ...t});
  const used = new Set; all = [];
  for (const t of rows.values()) { const o = own.get(t.lot_id); if (o) used.add(o.id); all.push(line(t, o)); }
  for (const l of S.data.lots) if (!used.has(l.id)) all.push(line(l, l));
  byId = new Map(all.map(l => [l.id, l])); byLot = new Map(all.filter(l => l.lid).map(l => [l.lid, l]));
};

/* ---------- пометки: сначала на экране, потом на сервере. Не сохранилось: возвращаем как было ---------- */
export const mark = async (ids, patch, redraw) => {
  const was = Object.fromEntries(ids.map(i => [i, B.marks[i]])); ids.forEach(i => B.marks[i] = {...B.marks[i], ...patch}); redraw?.();
  try { for (const i of ids) await post('board/mark', {id: i, ...patch}); return true; }
  catch (e) { for (const i of ids) was[i] ? B.marks[i] = was[i] : delete B.marks[i]; redraw?.(); fail(e); return false; }
};
export const back = ids => ids.map(i => [i, {saved: false, hidden: '', stage: null, compare: false, ...B.marks[i]}]);
export const restore = async (was, redraw) => { for (const [i, m] of was) await mark([i], {saved: !!m.saved, hidden: m.hidden || '', stage: m.stage ?? null, compare: !!m.compare}); redraw?.(); };
export const cmpLots = () => all.filter(l => mk(l.id).compare).map(l => l.id);
export const inWork = () => all.filter(l => mk(l.id).stage != null);
export const checksLeft = l => { const c = calcOf(l); return c && !c.error ? Math.max(0, c.total - c.passed) : 0; };

/* ---------- прибыль. Расчёт с неизвестными расходами никогда не показываем как окончательный ---------- */
export const eco = l => calcOf(l)?.economy || null;
export const gain = l => eco(l)?.profit ?? null;
export const SHORT = {'Закупочная цена': 'нет цены закупки', 'Доставка': 'без доставки', 'Цена предложения': 'нет вашей цены', 'Полнота расходов и применимость налоговых параметров': 'расходы не подтверждены', 'Курс валюты': 'нет курса валюты'};
export const earn = l => {
  const c = calcOf(l), e = c?.economy;
  if (!l.lid) return ['mute', 'Не рассчитана', l.v == 'review' ? 'Сверьте условия' : 'Подберите товар'];
  if (!c || c.error) return ['amber', 'Не рассчитана', c?.error || 'Нет данных'];
  if (!c.product) return ['mute', 'Нет товара', 'Подберите товар'];
  if (!e || e.profit == null) return ['amber', 'Не рассчитана', e?.unknown?.length ? SHORT[e.unknown[0]] || e.unknown[0] : 'Не хватает данных'];
  const sum = (e.profit > 0 ? '+' : '') + M(e.profit);
  if (e.profit < 0) return ['red', sum, 'Убыток'];
  if (e.unknown?.length) return ['', '≈ ' + M(e.profit), SHORT[e.unknown[0]] ? 'Пока ' + SHORT[e.unknown[0]] : 'Предварительно', 1];
  if (!c.chosen) return ['', '≈ ' + M(e.profit), 'Товар не выбран', 1];
  return ['green', sum, `Маржа ${N(e.margin_pct)}%`];
};
// нечего показывать: одна серая строка, чтобы посчитанная прибыль бросалась в глаза
export const prof = l => { const e = earn(l); return e[0] == 'mute' ? `<span class="mute todo">${e[2] == 'Сверьте условия' ? 'Сверить условия' : 'Подобрать товар'}</span>` : `<b class="num ${e[0]} ${/\d/.test(e[1]) ? '' : 'word'}">${e[1]}</b><div class="sub why ${e[3] ? 'amber' : ''}">${esc(e[2])}</div>`; };

/* ---------- товары из магазинов ---------- */
const goodMark = id => B.goods.find(g => g.id == id) || {};
export const fromShops = () => { const live = U.job && !U.lot ? products4().filter(p => p.origin != 'catalog') : [], ids = new Set(live.map(p => p.id)); return [...live, ...B.goods.filter(g => !ids.has(g.id) && g.product).map(g => ({...g.product, kept: 1}))]; };
export const good = id => fromShops().find(p => p.id == id) || (U.job ? products4() : []).find(p => p.id == id) || S.context?.products?.find(p => p.id == id);
export const gmk = goodMark;
export const markGood = async (id, patch, redraw) => {
  const was = B.goods, old = goodMark(id), p = good(id); B.goods = [...was.filter(g => g.id != id), {...old, id, product: old.product || p, ...patch}].filter(g => g.saved || g.compare); redraw?.();
  try { await post('board/goods', {id, job_id: U.job?.products?.some(x => x.id == id) ? U.job.id : U.localId || U.job?.id || '', ...patch}); return true; }
  catch (e) { B.goods = was; redraw?.(); fail(e); return false; }
};
export const forLot = () => !!(U.lot && U.job?.request?.lot_id === U.lot.id);
// один итог по карточке: что с ней не так или что уже хорошо
export const gstat = p => p.blocked_reason ? ['red', p.unit_ok === false ? 'Другая единица' : 'Нельзя сравнить', p.blocked_reason] : p.available === false ? ['red', 'Нет в наличии', 'Магазин не продаёт этот товар сейчас'] : p.technical == 'fail' ? ['red', 'Расходится с ТЗ', 'Характеристики не совпали с требованиями'] : p.budget_status == 'above' ? ['red', 'Дороже лимита', 'Стоимость партии выше суммы лота'] : p.freshness == 'fail' ? ['red', 'Цена устарела', 'Обновите цену у продавца'] : p.freshness != 'pass' ? ['amber', 'Уточните дату цены', 'Источник не сообщил, когда обновлял цену'] : p.eligible ? ['green', 'Параметры совпали', 'Характеристики проверены'] : ['amber', 'Сверьте условия', 'Не все характеристики известны'];
export const price = p => p.price ? (p.price_kind == 'from' ? 'от ' : '') + (p.currency == 'KZT' ? M(p.price) : `${N(p.price)}\u00a0${esc(p.currency || '')}`) : 'По запросу';

/* ---------- фильтры списка лотов ---------- */
export const DUE = [[0, 'Любой срок'], [3, 'До 3 дней'], [7, 'До недели'], [30, 'До месяца']];
export const CALC = {done: ['Прибыль рассчитана', l => gain(l) != null], plus: ['В плюсе', l => gain(l) > 0], none: ['Без расчёта', l => gain(l) == null]};
export const scoped = () => ui.scope == 'run' && U.run ? (ids => all.filter(l => ids.has(l.id)))(new Set((U.run.items || []).map(x => x.id))) : ui.scope == 'orders' ? (ids => all.filter(l => ids.has(l.id)))(new Set(U.orders.map(x => x.id))) : all;
export const pass = (l, f, skip) => (skip == 'q' || !f.q || hit([l.n, l.c, l.r, l.num, l.raw.enstru].join(' '), f.q)) && (skip == 'r' || !f.r.length || f.r.includes(l.reg)) && (skip == 'pl' || !f.pl.length || f.pl.includes(l.pl.n)) && (skip == 'calc' || !f.calc.length || f.calc.some(k => CALC[k][1](l))) &&
  (skip == 'sum' || (!f.min || l.sum >= int(f.min)) && (!f.max || l.sum && l.sum <= int(f.max))) && (skip == 'due' || !f.due || l.due && l.due > new Date && left(l.due) <= f.due) && (!f.exp || !l.due || l.due > new Date || mk(l.id).stage != null) && (f.hid || !mk(l.id).hidden);
export const inTab = (l, t) => t == 'all' || (t == 'fit' ? l.v == 'match' || !l.v && !!l.lid : !!mk(l.id).saved);
const LS = {due: (a, b) => (a.due || 9e15) - (b.due || 9e15), sum: (a, b) => (b.sum || -1) - (a.sum || -1), new: (a, b) => (b.pub || 0) - (a.pub || 0), name: (a, b) => ru(a.n, b.n), reg: (a, b) => ru(a.r || 'яя', b.r || 'яя')};
export const found = (t = V.tab) => {
  const a = (t == 'saved' ? all : scoped()).filter(l => pass(l, V.f) && inTab(l, t)), k = V.rev ? -1 : 1;
  if (V.sort == 'profit') return a.sort((x, y) => { const p = gain(x), q = gain(y); return (p == null) - (q == null) || (q - p) * k || LS.due(x, y); });
  // без даты или суммы: всегда в конце, в какую сторону ни сортируй
  const no = V.sort == 'due' ? l => !l.due : V.sort == 'sum' ? l => !l.sum : () => false;
  return a.sort((x, y) => no(x) - no(y) || (LS[V.sort] || LS.due)(x, y) * k);
};
export const dirty = () => { const f = V.f; return !!(f.q || f.min || f.max || f.due || f.r.length || f.pl.length || f.calc.length); };
