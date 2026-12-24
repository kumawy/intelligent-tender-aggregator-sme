// Карточка лота: обзор, товары, расчёт, документы, этап
/* global S, U, post, api, isActive, supplierModal, editLot, productsFor, missingAttachment */
import {$, $$, esc, I, N, M, V, ui, keep, un, dm, hm, left, when, parse, plural, state, logo, pic, photo, tabs, bars, toast, fail, roll, dueT, dueC, out, safe, calm, int, lots, busy, css} from './core.js';
import {B, lot, mk, mark, back, restore, earn, prof, calcOf, eco, loadBoard, gstat, price, forLot} from './data.js';
import {pickBtn, isChosen, where, per} from './goods.js';
import {goodsBusy} from './search.js';
import {badge, line, note, btn, plusButton, field, area, check, context, hooks, ask, upload, dialog} from './bridge.js';
import {inCmp} from './compare.js';

// названия проверок простыми словами. Сервер отдаёт их для отчёта, там нужны точные формулировки
const NAME = {eligibility: 'Можно ли вам участвовать', spec: 'Требования лота прочитаны', offers: 'Подходящий товар', selected: 'Товар выбран', technical: 'Характеристики товара', quantity: 'Количество и единица', vat: 'Цены с НДС или без', currency: 'Валюта цены', freshness: 'Цена свежая', budget_limit: 'Закупка дешевле суммы лота', economy: 'Все расходы учтены', profit: 'Прибыль не ниже желаемой', capital: 'Хватит ли своих денег', availability: 'Товара хватит на складе', stock_city: 'Откуда отгрузят', supplier_stock: 'Продавец подтвердил наличие', supplier_delivery: 'Продавец подтвердил срок и доставку', supplier_payment: 'Продавец подтвердил условия оплаты', supplier_documents: 'Продавец подтвердил документы и гарантию', delivery_days: 'Успеете поставить в срок', supplier: 'Поставщик выбран', rnu: 'Поставщик не в реестре недобросовестных', tax: 'У поставщика нет долгов', court: 'У поставщика нет опасных судов', bankruptcy: 'Поставщик не банкрот', conditions: 'Требования выписаны из документов'};
const name = x => NAME[x.id] || x.title;
// один следующий шаг: [что сделать, зачем, вкладка, место на вкладке, кнопка]
const nextStep = c => {
  const r = c.report, open = id => r.checklist.some(x => x.id == id && x.status != 'pass'), has = f => r.checklist.filter(x => x.status != 'pass' && f(x.id)), e = r.selected?.economy, miss = (e?.unknown || []).filter(x => !/^Полнота/.test(x));
  if (!r.selected || r.selected.product.id != c.inputs.product_id) return [r.offers.length ? 'Выберите товар' : 'Подберите товар', 'От его цены зависит прибыль.', 'goods', '', r.offers.length ? 'Выбрать товар' : 'Подобрать товар'];
  if (miss.length) return ['Допишите расходы', `Не указано: ${miss.join(', ').toLowerCase()}.`, 'calc', '', 'Перейти к расчёту'];
  if (open('economy')) return ['Проверьте расходы и налог', 'Отметьте в расчёте, что учли всё. Пока прибыль предварительная.', 'calc', 'conf', 'Перейти к расчёту'];
  if (open('spec') || open('eligibility')) return ['Прочитайте требования лота', 'Убедитесь, что можете участвовать и товар подходит.', 'docs', 'flags', 'Открыть требования'];
  const q = has(id => /^condition_/.test(id)); if (q.length) return ['Сверьте товар с требованиями', `Осталось отметить: ${N(q.length)}.`, 'docs', 'req', 'Сверить требования'];
  if (has(id => /^(availability|supplier_|stock_city|delivery_days)/.test(id)).length) return ['Спросите продавца', 'Нужно подтвердить наличие, срок, оплату и документы.', 'docs', 'ask', 'Записать ответ продавца'];
  if (open('supplier')) return ['Выберите поставщика', 'Так мы проверим его надёжность.', 'goods', 'sup', 'Выбрать поставщика'];
  const n = r.checklist.filter(x => x.status != 'pass').length; return n ? ['Просмотрите оставшиеся проверки', `Осталось: ${N(n)}.`, 'docs', 'chk', 'Открыть проверки'] : ['Всё готово к подаче', 'Скачайте документы и подайте заявку на площадке.', 'docs', 'pack', 'Открыть документы'];
};
// что мешает, показываем сразу под прибылью
const troubles = c => c.report.checklist.filter(x => x.status == 'fail' && !/^(offers|deadline)$/.test(x.id) && !(x.id == 'eligibility' && c.report.access?.blocked)).map(x => x.id == 'capital' ? `Своих денег не хватает: нужно ещё ${M(c.report.selected.economy.capital_gap)}` : `${name(x)}${x.detail ? ': ' + x.detail : ''}`);

const LT = [['info', 'Обзор'], ['goods', 'Товары'], ['calc', 'Расчёт'], ['docs', 'Документы']];
const ctx = l => l?.lid && S.context?.lot.id === l.lid ? S.context : null;
const IC = {pass: ['ok', 'green'], fail: ['x', 'red'], unknown: ['q', 'amber']};
const li = (s, t) => `<li><span class="${(IC[s] || IC.unknown)[1]}">${I((IC[s] || IC.unknown)[0])}</span><span>${t}</span></li>`;
const more = (n, body, open) => `<details ${open ? 'open' : ''}><summary>${n}${I('down')}</summary>${body}</details>`;
const long = t => t.length > 420 ? `<p class="orig">${esc(t.slice(0, 420))}…</p>${more('Весь текст', `<p class="orig">${esc(t)}</p>`)}` : `<p class="orig">${esc(t)}</p>`;
const kv = (l, d) => `<dl class="kv"><dt>Заказчик</dt><dd>${esc(l.c || 'Не указан')}</dd><dt>Количество</dt><dd class="num">${l.q ? un(l.q, l.u) : 'Не указано'}</dd>${l.sum && l.q ? `<dt>Цена за единицу</dt><dd class="num">до ${M(l.sum / l.q)}</dd>` : ''}<dt>Доставка</dt><dd>${esc(l.r || 'Место не указано')}</dd>${d.delivery_term || d.delivery_terms ? `<dt>Срок поставки</dt><dd>${esc(d.delivery_term || d.delivery_terms)}</dd>` : ''}${d.enstru ? `<dt>Код ЕНСТРУ</dt><dd class="num">${esc(d.enstru)}</dd>` : ''}${d.model ? `<dt>Точная модель</dt><dd>${esc(d.model)}</dd>` : ''}<dt>Срок подачи</dt><dd>${l.due ? `${dm(l.due)}, ${l.day ? 'время уточните на площадке' : hm(l.due) + ' по времени Астаны'}` : 'Не указан'}</dd></dl>`;
const old = l => l.due && l.due < new Date;
const late = l => old(l) ? `<div class="note bad"><b>Срок подачи истёк ${dm(l.due)}.</b> Участвовать уже нельзя.</div>` : '';

/* ---------- лот с площадки, ещё не разобранный ---------- */
const gone = {};
const raw = l => { const t = l.raw; return `${late(l)}${gone[l.id] ? `<div class="note bad"><b>Подобрать не получилось.</b> ${esc(gone[l.id])}.</div>` : ''}<section><h3 class="say">${l.v == 'match' ? 'Подходит под ваш поиск' : l.v == 'review' ? 'Нужно сверить условия' : 'Лот с площадки'}</h3><ul class="reasons">${l.why ? li(l.v == 'match' ? 'pass' : 'unknown', esc(l.why)) : ''}${(t.conditions || []).map(c => li('unknown', esc(c))).join('')}${t.combined ? li('unknown', 'Объединённый предзаказ: сверьте остальные позиции') : ''}${t.detail_error ? li('unknown', esc(t.detail_error)) : ''}${!l.q || !l.u ? li('unknown', `На карточке не указан${!l.q ? 'о количество' : 'а единица'}. Спросим, когда начнёте подбор`) : ''}</ul></section><section><h3>Условия</h3>${kv(l, t)}</section>${t.raw_spec ? `<section><h3>Описание с площадки</h3>${long(t.raw_spec)}</section>` : ''}${t.attachments?.length ? `<section><h3>Файлы на площадке</h3><ul class="lns">${t.attachments.map((a, i) => `<li class="ln"><div><b>${esc(a.title || 'Файл ' + (i + 1))}</b></div><div class="la">${out(a.url, 'Открыть', 'btn')}</div></li>`).join('')}</ul></section>` : ''}`; };

/* ---------- обзор ---------- */
const STG = {documents: 'Читаем документы', analysis: 'Разбираем требования', suppliers: 'Ищем поставщиков', search: 'Ищем товары', evaluation: 'Считаем', complete: 'Готово'};
const task = l => S.data.tasks.find(t => t.kind == 'prepare' && t.target == l.lid);
const active = t => t && ['queued', 'running'].includes(t.state);
const FLD = {price: 'Цена', currency: 'Валюта', stock: 'Остаток', available: 'Наличие', unit: 'Единица', min_quantity: 'Минимальная партия', max_quantity: 'Лимит количества', model: 'Модель', brand: 'Производитель', mpn: 'Артикул', gtin: 'GTIN', condition: 'Состояние', pack_qty: 'В упаковке', specs: 'Характеристики'};
const val = v => v == null || v === '' ? 'нет данных' : typeof v == 'object' ? Object.entries(v).map(x => x.join(': ')).join('; ') : typeof v == 'number' ? N(v) : String(v);
const say = (l, c) => { const r = c.report, e = r.selected?.economy; return r.access?.blocked ? 'Есть препятствие для участия' : !r.offers.length ? 'Подберите товар, чтобы посчитать прибыль' : e?.profit == null ? 'Прибыль пока не посчитать' : ''; };
const auto = t => `<div class="prep"><b>Подготовить лот автоматически</b><span class="small mute">${t?.state == 'error' ? esc(t.message) : 'Прочитаем документы, найдём товар и поставщиков, посчитаем прибыль.'}</span><button class="btn" data-prep>${t ? 'Запустить ещё раз' : 'Запустить'}</button></div>`;
const T = {
  info: (l, c) => {
    const r = c.report, t = task(l), ph = c.price_history, tr = troubles(c), st = nextStep(c);
    return `${late(l)}${c.inputs.source_changed ? '<div class="note"><b>Площадка изменила лот.</b> Сверьте условия и отметьте это на вкладке «Документы».</div>' : ''}${r.access?.blocked ? `<div class="note bad"><b>Участие под вопросом.</b> ${esc(r.access.message)}</div>` : ''}
 <section class="top1">${say(l, c) ? `<h3 class="say">${say(l, c)}</h3>` : ''}${tr.length ? `<div class="note bad"><b>Что мешает.</b> ${tr.slice(0, 3).map(esc).join('. ')}${tr.length > 3 ? `. И ещё ${tr.length - 3}` : ''}</div>` : ''}${old(l) || r.access?.blocked ? '' : `<div class="step"><span class="small mute">Следующий шаг</span><b>${st[0]}</b><span>${esc(st[1])}</span></div>`}</section>
 ${active(t) ? `<section><div class="prep" role="status"><b>${STG[t.stage] || 'Готовим лот'}</b><span class="small mute">${esc(t.message || '')}</span>${btn('Остановить', 'cancel-task', t.id)}</div></section>` : c.inputs.product_id || old(l) ? '' : `<section>${auto(t)}</section>`}
 <section><h3>Условия</h3>${kv(l, c.lot)}${c.lot.requirements ? `<h4>Характеристики</h4><p class="orig">${esc(c.lot.requirements)}</p>` : ''}<div class="la"><button class="btn" data-ledit>Изменить условия</button></div></section>
 ${c.lot.raw_spec ? `<section><h3>Описание с площадки</h3>${long(c.lot.raw_spec)}</section>` : ''}
 <section>${more('Ещё', `${c.inputs.product_id && !active(t) ? auto(t) : ''}${ph?.rows?.length ? `<h4>Как менялась цена</h4><dl class="kv">${ph.rows.slice(0, 15).map(x => `<dt>${when(x.fetched_at)}</dt><dd><b class="num">${N(x.price)} ${esc(x.currency == 'KZT' ? '₸' : x.currency)}</b> <span class="mute">${esc(x.seller || x.source)}</span></dd>`).join('')}</dl>` : ''}<div class="la"><button class="btn" data-ldel>Удалить лот из моих</button></div>`)}</section>`; },

  goods: (l, c) => {
    const r = c.report, mine = U.lot?.id == l.lid && U.job, run = U.lot?.id == l.lid && goodsBusy(), a = (mine ? [...U.job.products, ...U.local || []] : r.offers.map(o => o.product)).filter((p, i, A) => A.findIndex(x => x.id == p.id) == i);
    const good = a.filter(p => !p.blocked_reason && p.technical != 'fail').sort((x, y) => (x.budget_status == 'above') - (y.budget_status == 'above') || !x.eligible - !y.eligible || (x.price || 9e15) - (y.price || 9e15)), show = good.slice(0, 12), rest = good.slice(12), sel = c.inputs.product_id;
    if (sel && !show.some(p => p.id == sel)) { const x = a.find(p => p.id == sel) || c.report.selected?.product; if (x) show.unshift(x); }
    const own = show.filter(p => p.origin == 'catalog'), shop = show.filter(p => p.origin != 'catalog');
    const opt = p => { const s = gstat(p); return `<label class="offer"><span class="opt"><input type="radio" name="offer" value="${esc(p.id)}" ${p.id == sel ? 'checked' : ''} aria-label="Выбрать: ${esc(p.title)}"></span>${photo(p)}<span><b>${esc(p.title)}</b><span class="small mute">${esc([p.source, p.seller].filter(Boolean).join(', '))}</span><span class="small ${s[0]}">${s[1]}</span></span><span class="pr"><b class="num">${price(p)}</b><span class="small mute">${p.subtotal ? 'Партия ' + M(p.subtotal) : per(p.unit)}</span></span></label>`; };
    const grp = (n, h, x) => x.length ? `<section><h3>${n}</h3><p class="mute small">${h}</p>${x.map(opt).join('')}</section>` : '';
    const sup = S.data.suppliers;
    return `${(c.lot.document_warnings || []).map(w => note(w)).join('')}${c.lot.document_warnings?.length ? `<div class="la att">${(c.lot.attachments || []).map((x, i) => out(x.url, 'Открыть ТЗ ' + (i + 1), 'btn')).join('')}<button class="btn" data-lt="docs">Загрузить ТЗ</button></div>` : ''}
 ${run ? `<div class="bar2 poll" role="status"><span>Проверяем магазины: ${N(U.job?.sources?.length || 0)} из ${N(U.job?.total_sources || S.data.settings.sources.length)}</span><button class="btn text" data-u="cancel" data-key="">Остановить</button></div>` : ''}
 ${show.length ? grp('Из ваших прайсов', 'Цена и остаток из загруженного файла.', own) + grp('Из магазинов', 'Наличие всей партии магазин обычно не подтверждает. Уточните его у продавца.', shop) + (rest.length ? more(`Показать ещё ${N(rest.length)}`, rest.map(opt).join('')) : '') : run ? '' : state('box', a.length ? 'Подходящих предложений нет' : 'Товар ещё не подобран', a.length ? esc(a[0].blocked_reason || 'У найденных товаров другие характеристики.') : 'Проверим ваши прайсы и магазины под условия этого лота.', `<button class="btn main" data-reprod>${a.length ? 'Обновить подбор' : 'Подобрать товары'}</button><button class="btn" data-ledit>Изменить условия</button>`)}
 ${a.length ? `<div class="la">${run || !show.length ? '' : '<button class="btn" data-reprod>Обновить подбор</button>'}<button class="btn" data-u="prices" data-key="">Загрузить прайс</button></div>` : ''}
 ${r.rejected?.length ? `<section>${more(`Не подошли: ${N(r.rejected.length)}`, `<ul class="lns">${r.rejected.slice(0, 20).map(x => line(x.title, x.reason)).join('')}</ul>`)}</section>` : ''}
 <section data-sec="sup"><h3>Поставщик</h3>${sup.length ? `<div class="f"><label for="l-sup">У кого закупаете</label><div class="box sel"><select id="l-sup" data-supp><option value="">Не выбран</option>${sup.map(s => `<option value="${esc(s.id)}" ${s.id == c.inputs.supplier_id ? 'selected' : ''}>${esc(s.name)}</option>`).join('')}</select>${I('down')}</div></div>` : '<p class="mute small">Сохраните компанию в базе поставщиков, чтобы записать её ответ и проверить надёжность.</p>'}<div class="la">${btn('Добавить поставщика', 'supplier')}${sup.length && c.inputs.supplier_id ? '<button class="btn" data-rfq>Написать запрос</button>' : ''}<a class="btn" href="/api/work/rfq?id=${esc(l.lid)}">Скачать запрос</a></div></section>`; },

  calc: (l, c) => {
    const p = c.report.selected?.product; if (!p) return state('box', 'Сначала выберите товар', c.report.access?.message ? esc(c.report.access.message) : 'Без цены закупки прибыль не посчитать.', '<button class="btn main" data-lt="goods">Перейти к товарам</button>');
    const f = form(l, c), I1 = (k, n, u = '₸', h = '') => `<div class="f" data-w="${k}"><label for="c-${k}">${n}</label><div class="box"><input id="c-${k}" data-calc="${k}" inputmode="decimal" autocomplete="off" value="${f[k] === '' || f[k] == null ? '' : N(f[k])}" placeholder="${{shipping: '25 000', bid_total: l.sum ? N(l.sum) : '500 000', fx: '500'}[k] || '0'}"><span>${u}</span></div><div class="hint">${h}</div></div>`;
    return `<div class="result" id="res"></div><div class="slide" id="slide" hidden><div class="sh"><label for="s-price">Подвигайте вашу цену</label><b class="num" id="s-val"></b></div><input type="range" id="s-price"><div class="marks" id="s-marks"></div></div>
 <p class="calc-of">${photo(p)}<span><b>${esc(p.title)}</b><span class="small mute">${price(p)} × ${un(c.lot.quantity, c.lot.unit)}${c.inputs.product_id == p.id ? '' : '. Товар предложен автоматически, <button class="t" data-lt="goods">выберите его</button>'}</span></span></p>
 <div class="fields">${I1('bid_total', 'Ваша цена за всю партию', '₸', l.sum ? `Не выше ${M(l.sum)}` : '')}${I1('shipping', 'Доставка всей партии')}${p.currency != 'KZT' ? I1('fx', `Курс ${esc(p.currency)}`, '₸', 'Тенге за единицу валюты') : ''}${I1('tax_pct', 'Налог', '%', f.tax_basis == 'profit' ? 'От прибыли' : 'От выручки')}${I1('target_margin_pct', 'Желаемая маржа', '%')}</div>
 ${more('Другие расходы', `<div class="fields">${I1('packaging', 'Упаковка')}${I1('certification', 'Документы и сертификация')}${I1('customs', 'Таможня')}${I1('other', 'Прочее')}${I1('tax_fixed', 'Налоги суммой')}${I1('commission_pct', 'Комиссия площадки', '%')}${I1('reserve_pct', 'Запас на непредвиденное', '%')}</div>`, ['packaging', 'certification', 'customs', 'other', 'tax_fixed', 'commission_pct', 'reserve_pct'].some(k => +f[k]))}
 ${more('Обеспечение и деньги в обороте', `<div class="fields">${I1('bid_security_pct', 'Обеспечение заявки', '%')}${I1('contract_security_pct', 'Обеспечение договора', '%')}${I1('guarantee_fee', 'Комиссия за гарантию')}${I1('cash_days', 'Когда вернутся деньги', 'дней')}${I1('annual_finance_pct', 'Кредит, в год', '%')}<div class="f"><label for="c-basis">Налог считать</label><div class="box sel"><select id="c-basis" data-calcs="tax_basis"><option value="revenue">От выручки</option><option value="profit" ${f.tax_basis == 'profit' ? 'selected' : ''}>От прибыли</option></select>${I('down')}</div></div></div>`, ['bid_security_pct', 'contract_security_pct', 'guarantee_fee', 'cash_days', 'annual_finance_pct'].some(k => +f[k]))}
 <label class="opt conf" data-sec="conf"><input type="checkbox" data-calcs="costs_confirmed" ${f.costs_confirmed ? 'checked' : ''}><span>Все расходы учтены, ставки налогов проверены</span></label><p class="small mute">Ставки мы не подставляем: они зависят от вашего режима. Изменения сохраняются сами.</p>`; },

  docs: (l, c) => {
    const r = c.report, p = c.preflight, st = {fail: 0, unknown: 1, pass: 2}, ck = r.checklist.slice().sort((a, b) => st[a.status] - st[b.status]), todo = ck.filter(x => x.status != 'pass'), done = ck.filter(x => x.status == 'pass'), files = c.documents, on = id => r.checklist.some(x => x.id == id && x.status == 'pass');
    const ans = c.inputs.lot_hash === r.lot_hash && c.inputs.review_hash === c.review.source_hash && c.inputs.answers_product_id === r.selected?.product.id ? c.inputs.condition_answers || {} : {}, cl = x => li(x.status, `${esc(name(x))}${x.detail && x.status != 'pass' ? `<div class="small mute">${esc(x.detail)}</div>` : ''}`), cs = c.review.conditions || [];
    return `<section data-sec="chk">${more(todo.length ? `Все проверки, осталось ${N(todo.length)}` : 'Все проверки пройдены', `<ul class="reasons">${todo.concat(done).map(cl).join('')}</ul>`)}</section>
 <section><h3>Файлы лота</h3><label class="drop" data-drop="doc">${I('up')}<b>Перетащите файлы или выберите на компьютере</b><span class="small mute">PDF, Word, Excel, изображения до 6 МБ</span><input type="file" multiple data-file="doc" accept=".pdf,.docx,.xlsx,.txt,.png,.jpg,.jpeg,.webp,.bmp"></label><ul class="lns">${files.map(d => `<li class="ln"><div><b>${/\.zip$/i.test(d.filename) ? esc(d.filename) : `<a href="/evidence?id=${esc(d.id)}" target="_blank">${esc(d.filename)}</a>`}</b><div class="small mute">${N(Math.max(1, Math.round(d.size / 1024)))} КБ, ${when(d.created_at)}${d.active === false ? ', прошлая версия' : ''}${d.template ? ', шаблон' : ''}</div></div><div class="la"><a class="btn" href="/api/work/file?id=${esc(d.id)}">Скачать</a><button class="ico" data-act="unlink-doc" data-id="${esc(d.id)}" aria-label="Убрать ${esc(d.filename)}" title="Убрать из лота">${I('x')}</button></div></li>`).join('')}</ul></section>
 <section data-sec="req"><h3>Требования из документов</h3>${cs.length ? `<p class="small mute">Отметьте, соответствует ли выбранный товар, и чем это подтверждается.</p>${cs.map(x => more(`<span class="${(IC[ans[x.id]?.status] || IC.unknown)[1]}">${I((IC[ans[x.id]?.status] || IC.unknown)[0])}</span><span>${esc(x.requirement)}</span>`, `<blockquote>${esc(x.quote)}</blockquote><div class="la">${(x.evidence || []).map(e => `<a class="btn" target="_blank" href="/evidence?id=${esc(e.document_id)}&condition=${esc(x.id)}&page=${e.page || 1}">${esc(e.filename)}${e.page ? ', стр. ' + e.page : ''}</a>`).join('')}</div><form class="condition-form" data-condition="${esc(x.id)}"><div class="fields">${window.select('status', 'Результат', ans[x.id]?.status || 'unknown', {unknown: 'Не проверено', pass: 'Соответствует', fail: 'Не соответствует'})}${field('evidence', 'Чем подтверждается', ans[x.id]?.evidence || '')}</div><button class="btn" type="submit">Сохранить</button></form>`)).join('')}` : '<p class="mute small">Загрузите документы лота, и мы выпишем из них требования с цитатами.</p>'}${(c.review.warnings || []).map(w => note(w)).join('')}</section>
 <section data-sec="ask"><h3>Ответ продавца</h3><p class="mute small">${c.supplier ? esc(c.supplier.name) + '. ' : ''}Наличие всей партии, сроки, оплата и документы. Действует только для выбранного товара.</p>${btn('Записать ответ', 'confirmation')}</section>
 <section data-sec="flags"><h3>Что проверили вы</h3><form id="review-flags"><div class="opts">${check('spec_reviewed', 'Требования лота прочитаны полностью', on('spec'))}${check('company_reviewed', 'Компания может участвовать в этой закупке', on('eligibility'))}${check('monitor', 'Следить за изменениями лота каждые 30 минут, пока программа запущена', c.inputs.monitor)}${c.inputs.source_changed ? check('source_reviewed', 'Изменения на площадке сверены', false) : ''}</div>${r.access?.rules?.length ? `<div class="note">${r.access.rules.map(esc).join('. ')}</div>` + field('access_evidence', 'Документ или запись реестра, которая даёт право участвовать', c.inputs.access_evidence || '') : ''}${more('Сроки и ссылки на товары', `<div class="fields">${field('delivery_days_limit', 'Поставить нужно за', c.inputs.delivery_days_limit ?? '', 'number', 'min="0"', 'дней')}${field('buffer_days', 'Запас по сроку', c.inputs.buffer_days ?? 0, 'number', 'min="0"', 'дней')}${area('product_links', 'Ссылки на товары поставщиков, по одной в строке', c.inputs.product_links || '')}</div>`)}<button class="btn" type="submit">Сохранить</button></form></section>
 <section><h3>Цена не изменилась?</h3><p class="mute small">Ещё раз откроем страницу товара и документы лота и сравним с тем, что вы выбрали.</p>${p?.checked_at ? `<p class="small">Проверено ${when(p.checked_at)}</p>${p.warnings.map(x => note(x)).join('')}${p.changes.length ? `<dl class="kv">${p.changes.map(x => `<dt>${FLD[x.field] || esc(x.field)}</dt><dd><s class="mute">${esc(val(x.before))}</s> ${esc(val(x.after))}</dd>`).join('')}</dl>` : ''}` : ''}<div class="la">${plusButton('Проверить ещё раз', 'preflight')}${p?.fresh_product ? plusButton('Взять новую цену', 'preflight-apply') : ''}</div></section>
 <section data-sec="pack"><h3>Документы для заявки</h3><p class="mute small">Предложение, расчёт, проверки и оригиналы одним архивом. Подаёте и подписываете вы, на самой площадке.</p><div class="la"><a class="btn" href="/api/work/pack?id=${esc(l.lid)}">Скачать ZIP</a><a class="btn" href="/api/work/proposal?id=${esc(l.lid)}" target="_blank">Ценовое предложение</a><a class="btn" href="/api/lot-export?id=${esc(l.lid)}">Сравнение в Excel</a></div></section>`; },
};

/* ---------- расчёт: считает сервер, экран только показывает ---------- */
const NUM = ['bid_total', 'shipping', 'packaging', 'customs', 'certification', 'other', 'tax_fixed', 'commission_pct', 'tax_pct', 'reserve_pct', 'bid_security_pct', 'contract_security_pct', 'guarantee_fee', 'cash_days', 'annual_finance_pct', 'target_margin_pct'];
const form = (l, c) => { if (ui.calc.id === l.lid) return ui.calc.v; const p = c.report.selected?.product, v = c.inputs.economy || {}, base = Object.fromEntries(NUM.map(k => [k, v[k] ?? 0])); ui.calc = {id: l.lid, dirty: false, v: {...base, bid_total: v.bid_total ?? c.lot.budget ?? '', shipping: v.shipping ?? p?.shipping ?? '', target_margin_pct: v.target_margin_pct ?? S.data.company.target_margin_pct ?? 10, tax_basis: v.tax_basis || 'revenue', costs_confirmed: !!v.costs_confirmed, ...p && p.currency != 'KZT' ? {fx: v.fx ?? ''} : {}}}; return ui.calc.v; };
export const dropCalc = () => { if (!ui.calc.dirty) ui.calc = {}; };
let seq = 0, ct = 0;
const reckon = async l => {
  const c = ctx(l), p = c?.report.selected?.product; if (!p) return; const n = ++seq, v = form(l, c);
  try { const r = await post('calculate', {...v, quantity: c.lot.quantity, unit_price: p.price, currency: p.currency, budget: c.lot.budget, available_capital: S.data.company.available_capital, ...p.currency == 'KZT' ? {fx: 1} : {}}); if (n === seq && ui.openId == l.id) { ui.calc.r = r; result(l); } }
  catch (e) { if (n === seq) fail(e); }
};
const later = l => { clearTimeout(ct); ct = setTimeout(() => reckon(l), 160); };
const persist = async l => { const c = ctx(l); if (!c || !ui.calc.dirty) return; ui.calc.dirty = false; const v = {...ui.calc.v}; if (v.fx === '') delete v.fx; try { await post('case', {lot_id: l.lid, economy: v}); await Promise.all([context(true), loadBoard()]); live(lot(l.id)); hooks.listOnly(); } catch (e) { ui.calc.dirty = true; fail(e); } };
const slide = (l, r) => {
  const b = $('#slide'); if (!b) return; const top = l.sum, zero = r.break_even, goal = r.target_price, ok = top && zero != null && r.revenue != null; b.hidden = !ok; if (!ok) return;
  const tg = +ui.calc.v.target_margin_pct || 0, step = 10 ** Math.max(0, Math.floor(Math.log10(top)) - 3), lo = top - Math.ceil((top - Math.min(zero, top) * .9) / step) * step, at = x => Math.max(0, Math.min(100, (x - lo) / (top - lo) * 100)), i = $('#s-price');
  i.min = lo; i.max = top; i.step = step; if (document.activeElement != i) i.value = ui.calc.v.bid_total; i.style.setProperty('--a', at(zero) + '%'); i.style.setProperty('--g', at(goal ?? 9e15) + '%'); i.setAttribute('aria-valuetext', M(r.revenue)); $('#s-val').textContent = M(r.revenue);
  $('#s-marks').innerHTML = zero > top ? '<span>Даже по полной сумме лота выйдет убыток</span>' : `<span><i class="z"></i>В ноль при <b class="num">${M(Math.ceil(zero))}</b></span><span><i class="t"></i>${goal != null && goal <= top ? `Маржа ${N(tg)}% от <b class="num">${M(Math.ceil(goal))}</b>` : `Маржа ${N(tg)}% не выйдет: сумма лота мала`}</span>`;
};
const result = l => {
  const b = $('#res'), r = ui.calc.r; if (!b || !r) return; slide(l, r); const tg = +ui.calc.v.target_margin_pct || 0;
  if (r.profit == null) { b.className = 'result edge'; b.innerHTML = `<div class="r-no"><div class="word">Не хватает данных</div><p>Не указано: ${esc(r.unknown.filter(x => !/^Полнота/.test(x)).join(', ').toLowerCase())}.</p></div>`; delete b.dataset.on; }
  else {
    if (!b.dataset.on) { b.innerHTML = '<div><div class="word"></div><div class="big num"></div><div class="small mg"></div></div><dl><dt>Все расходы</dt><dd class="num c1"></dd><dt>Из них налоги и комиссии</dt><dd class="num c2"></dd><dt>Нужно денег в обороте</dt><dd class="num c3"></dd></dl><div class="tip"></div>'; b.dataset.on = 1; }
    const un = r.unknown.length, loss = r.profit < 0, edge = !loss && r.margin_pct < tg; b.className = 'result ' + (loss ? 'loss' : edge || un ? 'edge' : '');
    $('.word', b).textContent = loss ? 'Убыток' : un ? 'Предварительно' : edge ? 'Ниже желаемой маржи' : 'Прибыль'; roll($('.big', b), Math.round(r.profit), M); roll($('.mg', b), Math.round(r.margin_pct * 10) / 10, x => `Маржа ${N(x)}%`); roll($('.c1', b), r.expenses, M); roll($('.c2', b), r.tax + r.commission, M); roll($('.c3', b), r.capital_required, M);
    $('.tip', b).innerHTML = un ? `Не подтверждено: ${esc(r.unknown.map(x => /^Полнота/.test(x) ? 'все ли расходы учтены' : x.toLowerCase()).join(', '))}.` : r.capital_gap > 0 ? `Своих денег не хватает: нужно ещё <b class="num">${M(r.capital_gap)}</b>.` : r.target_price ? `Чтобы заработать ${N(tg)}%, не опускайтесь ниже <b class="num">${M(Math.ceil(r.target_price))}</b>.` : '';
  }
  const f = $('[data-w=bid_total]'); if (f && l.sum) { f.classList.toggle('err', r.budget_exceeded); $('.hint', f).textContent = r.budget_exceeded ? 'Выше суммы лота. Заявку отклонят' : `Не выше ${M(l.sum)}`; }
};
document.addEventListener('input', e => {
  const t = e.target, k = t.dataset?.calc; if (!k && t.id != 's-price') return; const l = lot(ui.openId), c = ctx(l); if (!c) return; const v = form(l, c); ui.calc.dirty = true;
  if (t.id == 's-price') { v.bid_total = +t.value; $('#c-bid_total').value = N(v.bid_total); $('#s-val').textContent = M(v.bid_total); }
  else { const pc = /_pct$|^cash_days$|^fx$/.test(k); if (pc) t.value = t.value.replace(/[^\d.,]/g, '').slice(0, 9); else { const at = t.value.slice(0, t.selectionStart).replace(/\D/g, '').length, d = t.value.replace(/\D/g, '').slice(0, 12); t.value = d ? N(+d) : ''; let i = 0, n = 0; while (n < at && i < t.value.length) if (/\d/.test(t.value[i++])) n++; t.setSelectionRange(i, i); } v[k] = t.value === '' ? (/^(shipping|bid_total|fx)$/.test(k) ? '' : 0) : pc ? +t.value.replace(',', '.') || 0 : int(t.value); }
  later(l);
});
document.addEventListener('change', async e => {
  const t = e.target, D = t.dataset; if (t.closest('#editor') || !ui.openId) return; const l = lot(ui.openId), c = ctx(l); if (!c) return;
  if (D.calcs) { form(l, c)[D.calcs] = t.type == 'checkbox' ? t.checked : t.value; ui.calc.dirty = true; reckon(l); persist(l); if (D.calcs == 'tax_basis') $('[data-w=tax_pct] .hint').textContent = t.value == 'profit' ? 'От прибыли' : 'От выручки'; }
  else if (D.calc || t.id == 's-price') persist(l);
  else if (t.name == 'offer') choose(t.value);
  else if ('supp' in D) act(async () => { await post('case', {lot_id: l.lid, supplier_id: t.value}); await window.refresh(); toast(t.value ? 'Поставщик выбран' : 'Поставщик снят'); });
  else if (D.file == 'doc') { const f = [...t.files]; t.value = ''; files(f); }
});
const act = async (fn, b) => { busy(b, true); try { return await fn(); } catch (e) { fail(e); hooks.panel(); } finally { if (b?.isConnected) busy(b, false); } };
export const files = f => { const l = lot(ui.openId); if (!l?.lid || !f.length) return; $('.drop')?.classList.add('wait'); const had = ctx(l)?.inputs.product_id; return act(async () => { await upload(f, l.lid); await window.refresh(); if (had && !ctx(l)?.inputs.product_id) return toast('Файл загружен. В нём новые требования, подберите товар заново'); toast(f.length > 1 ? `Загружено файлов: ${f.length}` : 'Файл загружен'); }); };
export const choose = (id, b) => act(async () => {
  const lid = ui.kind == 'goods' ? U.lot.id : lot(ui.openId).lid, job = forLot() && U.lot.id == lid && (U.job.products.some(p => p.id == id) ? U.job.id : U.local?.some(p => p.id == id) ? U.localId : '');
  if (job) U.lot = await api('/api/lots/choose', {lot_id: lid, job_id: job, product_id: id}); else await post('case', {lot_id: lid, product_id: id});
  ui.calc = {}; if (S.lot != lid) S.lot = lid; await window.refresh(); toast('Товар выбран, расчёт обновлён');
}, b);

/* ---------- каркас панели ---------- */
const lp = l => { const e = earn(l); return `<span class="small mute">Прибыль</span><b class="num ${e[0]} ${/\d/.test(e[1]) ? '' : 'word'}">${e[1]}</b><span class="small ${e[3] ? 'amber' : 'mute'}">${esc(e[2])}</span>`; };
// куда вести из доски: [подпись, вкладка]
export const stepOf = l => { const c = calcOf(l), e = c?.economy; return !l.lid ? ['Подобрать товары', 'goods'] : !c?.chosen ? ['Выбрать товар', 'goods'] : mk(l.id).stage < 2 && (e?.profit == null || e.unknown?.length) ? ['Посчитать прибыль', 'calc'] : ['Собрать документы', 'docs']; };
const go = (label, tab, at = '') => `<button class="btn main" data-lt="${tab}" data-at="${at}" data-bump>${label}</button>`;
// внизу карточки всегда одна главная кнопка: следующий шаг
const mainBtn = (l, c) => { const i = mk(l.id).stage; if (!l.lid) return `<button class="btn main" data-pickl="${esc(l.id)}">Подобрать товары</button>`; if (i > 3) return `<span class="sent ${i == 5 ? 'lost' : ''}">${I(i == 5 ? 'x' : 'ok')}${B.stages[i]}</span>`; if (i == 3) return `<button class="btn main" data-result="${esc(l.id)}">Указать итог</button>`; if (!c || old(l)) return ''; const on = c.report.selected && c.report.selected.product.id == c.inputs.product_id; if (ui.ltab == 'info') { const s = nextStep(c); return go(s[4], s[2], s[3]); } if (ui.ltab == 'goods') return on ? go('Перейти к расчёту', 'calc') : ''; if (ui.ltab == 'calc') return on ? go('Собрать документы', 'docs') : ''; const todo = c.report.checklist.some(x => x.status != 'pass'), s = nextStep(c); return todo ? `<button class="btn" data-stage="3">Отметить поданной</button>${go('Пройти проверки', s[2], s[3])}` : '<button class="btn main" data-stage="3">Отметить поданной</button>'; };
const lfoot = (l, c) => `<div class="lfoot"><div data-lprof>${lp(l)}</div>${mk(l.id).stage == null ? '<button class="btn" data-work>В работу</button>' : ''}${mainBtn(l, c)}</div>`;
let eyeO = null;
const eye = () => { eyeO?.disconnect(); const f = $('.lfoot'), r = $('#res'); f?.classList.remove('dup'); if (!f || !r || ui.ltab != 'calc') return; eyeO = new IntersectionObserver(e => f.classList.toggle('dup', e.at(-1).intersectionRatio >= .5), {root: $('.lbody'), threshold: [0, .5, 1]}); eyeO.observe(r); };
const live = l => { if (!l) return; $$(`[data-prof="${CSS.escape(l.id)}"]`).forEach(e => e.innerHTML = prof(l)); const x = $('[data-lprof]'); if (x && ui.openId == l.id) x.innerHTML = lp(l); };
const panel = (l, c) => !l.lid ? raw(l) : c ? T[ui.ltab](l, c) : '<div class="lwait" aria-label="Загрузка"><i></i><i></i><i></i><i></i></div>';
export const drawLot = anim => {
  const p = $('.lot'); if (!p || ui.kind == 'goods') return; const l = lot(ui.openId);
  if (!l) { p.innerHTML = `<div class="lhead nx"><button class="ico" data-close aria-label="Закрыть">${I('x')}</button></div><div class="scroll">${ui.loading ? '' : state('lost', 'Лот не найден', 'Возможно, его удалили или он был в старом поиске. Найдите его ещё раз по названию или ссылке.', '<button class="btn main" data-close>К списку лотов</button><button class="btn" data-focusq>Найти лот</button>')}</div>`; return; }
  if (l.lid && S.lot !== l.lid) { S.lot = l.lid; S.context = null; }
  const c = ctx(l), m = mk(l.id), s = !!m.saved; if (l.lid && !c) context().then(() => { if (ui.openId == l.id && ctx(l)) drawLot(); }).catch(e => { const b = $('.lbody'); if (b) b.innerHTML = state('srv', 'Не получилось открыть лот', esc(e.message), '<button class="btn main" data-again>Повторить</button>'); });
  const y = !anim && $('.lbody')?.scrollTop || 0, opens = anim ? [] : $$('.lbody details').map(d => d.open);
  p.innerHTML = `<div class="lhead"><div class="r1">${logo(l.pl)}${out(l.url, esc(l.pl.n), '') || `<span>${esc(l.pl.n)}</span>`}${l.num ? `<span class="num">№ ${esc(l.num)}</span>` : ''}<span class="right">${l.num ? `<button class="ico" data-copy="${esc(l.num)}" aria-label="Скопировать номер" title="Скопировать номер">${I('copy')}</button>` : ''}<button class="cbtn" data-lc="${esc(l.id)}" aria-pressed="${!!m.compare}">${inCmp(l.id)}</button><button class="ico ${s ? 'on' : ''}" data-save aria-label="${s ? 'Убрать из сохранённых' : 'Сохранить'}">${I('save')}</button><button class="ico" data-close aria-label="Закрыть лот" title="Закрыть (Esc)">${I('x')}</button></span></div><div class="lt">${pic(l.n, '', 'xl')}<h2>${esc(l.n)}</h2></div><dl class="facts"><div><dt>Сумма</dt><dd class="num">${l.sum ? M(l.sum) : 'Не указана'}</dd></div><div><dt>${old(l) ? 'Срок' : 'До конца подачи'}</dt><dd class="${dueC(l)}">${dueT(l)}${!l.due || old(l) || l.day ? '' : `, ${hm(l.due)}`}</dd></div>${m.stage == null ? '' : `<div><dt>Этап</dt><dd><button class="pick" data-stb="${esc(l.id)}" aria-haspopup="dialog" aria-expanded="false">${B.stages[m.stage]}${I('down')}</button></dd></div>`}</dl>${l.lid ? tabs('lt', LT, ui.ltab) : ''}</div><div class="lbody">${panel(l, c)}</div>${lfoot(l, c)}`;
  css(p);
  $$('.lbody details').forEach((d, i) => { if (opens[i] != null && opens.length == $$('.lbody details').length) d.open = opens[i]; }); $('.lbody').scrollTop = y;
  bars(); if (ui.ltab == 'calc' && c) { result(l); reckon(l); } eye(); if (anim) { p.classList.remove('in'); void p.offsetWidth; p.classList.add('in'); }
};
export const setStage = async (id, i) => { const was = back([id]), prev = mk(id).stage; if (prev === i) return; await mark([id], {stage: i}, hooks.lists); if (i == 3) toast(`«${lot(id).n}»: заявка отмечена как поданная`, () => restore(was, hooks.lists)); };
export const clickLot = (D, b) => {
  const l = lot(ui.openId);
  if ('lt' in D) { ui.ltab = D.lt; if ('bump' in D && D.lt == 'docs' && mk(l.id).stage === 1) mark([l.id], {stage: 2}); drawLot(); const at = D.at && $(`.lbody [data-sec=${D.at}]`); $('.lbody').scrollTop = 0; if (at) { if ($('details', at) && D.at == 'chk') $('details', at).open = true; at.scrollIntoView({block: 'start'}); } $(`.tabs [data-lt=${D.lt}]`)?.focus({preventScroll: true}); }
  else if ('stage' in D) setStage(ui.openId, +D.stage);
  else if ('again' in D) drawLot();
  else if ('copy' in D) navigator.clipboard?.writeText(D.copy).then(() => toast('Скопировано: ' + D.copy), () => toast('Браузер не дал скопировать. ' + D.copy));
  else if ('pickl' in D) act(async () => { delete gone[D.pickl]; try { await window.pickLot(D.pickl); } catch (e) { gone[D.pickl] = e.message; throw e; } hooks.panel(); }, b);
  else if ('prep' in D) act(async () => { await post('prepare', {lot_id: l.lid}); await window.refresh(); toast('Начали. Можно закрыть лот, работа продолжится'); }, b);
  else if ('ledit' in D) editLot(ctx(l).lot);
  else if ('reprod' in D) { const c = ctx(l)?.lot || U.lot; if (c) { S.lot = c.id; productsFor(c).then(() => hooks.search()); } }
  else if ('choose' in D) choose(D.choose, b);
  else if ('rfq' in D) { ui.ptab.suppliers = 'rfq'; hooks.go('suppliers'); }
  else if ('ldel' in D) ask('Удалить лот?', 'Пропадут условия, расчёт и выбранный товар. Вернуть их не получится. Карточка с площадки останется в списке.', 'Удалить', async () => { await api('/api/lots/delete', {id: l.lid}); S.lot = ''; S.context = null; hooks.close(); });
  else return false;
  return true;
};
export {ctx};
