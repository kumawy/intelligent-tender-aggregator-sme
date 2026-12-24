// В работе: доска по этапам и таблица
import {$, $$, esc, I, N, M, V, ui, lots, plural, dueT, dueC, dm, pic, state, main, calm, toast, openPop, closePop, keep} from './core.js';
import {B, lot, mk, mark, back, restore, inWork, earn, gain, eco, checksLeft, prof} from './data.js';
import {stepOf} from './lot.js';
import {hooks, dialog} from './bridge.js';

const st = l => mk(l.id).stage, plus = a => a.reduce((t, l) => t + Math.max(0, gain(l) || 0), 0), byDue = (x, y) => (x.due || 9e15) - (y.due || 9e15);
const head = a => { const live = a.filter(l => st(l) < 3), s = plus(live), won = a.filter(l => st(l) == 4), pre = live.some(l => gain(l) > 0 && eco(l).unknown.length); return `<div class="phead"><div><h1>В работе</h1><p class="mute">${live.length ? `До подачи ${lots(live.length)}${s ? `, ${pre ? 'предварительно ' : ''}прибыль <b class="num green">${M(s)}</b>` : ''}` : 'Новых заявок в подготовке нет'}${won.length ? `. ${plural(won.length, 'Выигран', 'Выиграны', 'Выиграно')} ${lots(won.length)}${plus(won) ? `, прибыль по расчёту <b class="num green">${M(plus(won))}</b>` : ''}` : ''}</p></div><div class="seg" role="group" aria-label="Вид"><button data-wv="board" aria-pressed="${V.wview == 'board'}">Доска</button><button data-wv="table" aria-pressed="${V.wview != 'board'}">Таблица</button></div></div>`; };
const nb = l => st(l) < 3 ? `<button class="btn" data-next="${esc(l.id)}">${stepOf(l)[0]}</button>` : st(l) == 3 ? `<button class="btn" data-result="${esc(l.id)}">Указать итог</button>` : '';
// выигранные и проигранные лежат в одной колонке «Итог»
const COLN = [[1, l => st(l) == 1], [2, l => st(l) == 2], [3, l => st(l) == 3], [4, l => st(l) > 3]];
const cols = f => B.stages.map((n, i) => i ? f(n, i) : '').join('');
const left1 = n => `${plural(n, 'Осталась', 'Осталось', 'Осталось')} ${N(n)} ${plural(n, 'проверка', 'проверки', 'проверок')}`;
const card = l => { const i = st(l), e = earn(l); return `<li class="kc" data-k="${esc(l.id)}"><div class="k1">${pic(l.n, l.pl)}<b class="${i < 3 ? dueC(l) : i == 4 ? 'green' : 'mute'}">${i < 3 ? (l.due ? dueT(l) : 'Срок не указан') : B.stages[i]}</b><button class="ico" data-unwork="${esc(l.id)}" aria-label="Убрать из работы: ${esc(l.n)}" title="Убрать из работы">${I('x')}</button></div><button class="kn" data-goto="${esc(l.id)}" aria-describedby="kbh">${esc(l.n)}</button><div class="small mute">${esc(l.c || l.pl.n)}</div><b class="kp num ${e[0] == 'green' ? '' : e[0]}">${e[0] == 'mute' ? 'Прибыль не посчитана' : e[1]}</b>${i < 3 && checksLeft(l) ? `<div class="small mute">${left1(checksLeft(l))}</div>` : ''}${nb(l)}</li>`; };
const board = a => `<p class="sr" id="kbh">Стрелки влево и вправо переносят лот на другой этап</p><div class="kb">${COLN.map(([i, f]) => { const n = i == 4 ? 'Итог' : B.stages[i], x = a.filter(f).sort(byDue); return `<section class="kcol" data-col="${i}" aria-label="${n}"><h3>${n} <span class="num">${x.length}</span></h3><ul>${x.map(card).join('')}</ul>${x.length ? '' : `<p class="kempty">${i == 4 ? 'Здесь будет видно, что вы выиграли' : 'Перетащите лот сюда'}</p>`}</section>`; }).join('')}</div>`;
const table = a => `<table class="wk"><thead><tr><th>Лот</th><th class="w96">Срок</th><th class="n c-sum">Сумма</th><th class="n w150">Прибыль</th><th class="c-doc">Дальше</th><th class="w136">Этап</th><th class="w48"><span class="sr">Действия</span></th></tr></thead>${cols((n, i) => { const x = a.filter(l => st(l) == i).sort(byDue); return x.length ? `<tbody><tr class="gr"><th scope="rowgroup" colspan="7">${n} <span class="mute">${x.length}</span></th></tr>${x.map(l => `<tr><td><div class="pn">${pic(l.n, l.pl)}<div><button class="t" data-goto="${esc(l.id)}">${esc(l.n)}</button><div class="small mute">${esc(l.c || l.pl.n)}</div></div></div></td><td class="nw ${i < 3 ? dueC(l) : 'mute'}"><b>${i < 3 ? dueT(l) : l.due ? dm(l.due) : ''}</b></td><td class="n num c-sum">${l.sum ? M(l.sum) : 'Не указана'}</td><td class="n">${prof(l)}</td><td class="c-doc">${nb(l)}</td><td><button class="pick" data-stb="${esc(l.id)}" aria-haspopup="dialog" aria-expanded="false" aria-label="Этап: ${n}">${n}${I('down')}</button></td><td><button class="ico" data-unwork="${esc(l.id)}" aria-label="Убрать из работы" title="Убрать из работы">${I('x')}</button></td></tr>`).join('')}</tbody>` : ''; })}</table>`;
export const viewWork = () => { const a = inWork(); main.innerHTML = `<div class="page">${a.length ? head(a) + (V.wview == 'board' ? board(a) : table(a)) + '<p class="small mute wfoot">Заявка подаётся на самой площадке. После подачи отметьте здесь этап «Подано».</p>' : state('work', 'Здесь будут лоты, за которые вы взялись', 'Откройте лот и нажмите «В работу».', '<a class="btn main" href="#lots">Выбрать лот</a>')}</div>`; };
export const moveK = (id, i) => {
  const was = st(lot(id)), old = back([id]); if (i < 1 || i > 5 || i === was) return; const pos = new Map($$('.kc').map(e => [e.dataset.k, e.getBoundingClientRect()])), sc = $('.kb')?.scrollLeft || 0, draw = () => { hooks.render(); if ($('.kb')) $('.kb').scrollLeft = sc; };
  mark([id], {stage: i}, draw);
  if (!calm.matches) $$('.kc').forEach(e => { const o = pos.get(e.dataset.k), n = e.getBoundingClientRect(); if (o && (o.x != n.x || o.y != n.y)) e.animate([{transform: `translate(${o.x - n.x}px,${o.y - n.y}px)`}, {transform: 'none'}], {duration: 260, easing: 'cubic-bezier(.2,.8,.2,1)'}); });
  toast(i > 3 ? `«${lot(id).n}»: ${B.stages[i].toLowerCase()}` : i == 3 ? `«${lot(id).n}»: заявка отмечена как поданная` : `Этап «${B.stages[i]}»: ${lot(id).n}`, () => restore(old, draw));
};
// чем закончился тендер: спрашиваем и из колонки, и из карточки лота
export const askResult = id => {
  dialog('Чем закончился тендер?', `<p class="mute">${esc(lot(id).n)}</p><div class="form-actions"><button type="button" class="btn" data-res="5">Проиграли</button><button type="button" class="btn main" data-res="4">Выиграли</button></div>`);
  $$('#editor [data-res]').forEach(b => b.onclick = () => { $('#editor').close(); moveK(id, +b.dataset.res); });
};
// колонку «Итог» нельзя выбрать молча: нужно знать, выиграли или нет
export const toCol = (id, i) => { const was = st(lot(id)); if (i < 4) moveK(id, i); else if (was < 4) askResult(id); };
let dragged = false;
document.addEventListener('pointerdown', e => {
  const c = e.target.closest?.('.kc'); dragged = false; if (!c || e.button || e.target.closest('.ico,.btn')) return; const x = e.clientX, y = e.clientY, id = c.dataset.k; let g = null, col = null;
  const mv = m => { if (!g) { if (Math.hypot(m.clientX - x, m.clientY - y) < 6) return; dragged = true; const r = c.getBoundingClientRect(); g = c.cloneNode(true); g.classList.add('fly'); Object.assign(g.style, {left: r.x + 'px', top: r.y + 'px', width: r.width + 'px'}); document.body.append(g); c.classList.add('hole'); document.body.classList.add('dragging'); } g.style.translate = `${m.clientX - x}px ${m.clientY - y}px`; const t = document.elementFromPoint(m.clientX, m.clientY)?.closest('.kcol'); if (t !== col) { col?.classList.remove('to'); col = t; col?.classList.add('to'); } };
  const end = u => { removeEventListener('pointermove', mv); removeEventListener('pointerup', end); removeEventListener('pointercancel', end); if (!g) return; g.remove(); c.classList.remove('hole'); document.body.classList.remove('dragging'); col?.classList.remove('to'); if (col && u.type == 'pointerup') toCol(id, +col.dataset.col); setTimeout(() => dragged = false); };
  addEventListener('pointermove', mv); addEventListener('pointerup', end); addEventListener('pointercancel', end);
});
export const clickWork = (D, b) => {
  if ('wv' in D) { V.wview = D.wv; keep(); hooks.render(); }
  else if ('result' in D) askResult(D.result);
  else if ('goto' in D) { if (!dragged) hooks.go('lot-' + D.goto); }
  else if ('stb' in D) openPop(b, cols((n, i) => { const on = mk(D.stb).stage == i; return `<button class="it pk" data-stv="${i}" data-lid="${esc(D.stb)}" ${on ? 'aria-current="true"' : ''}>${n}${on ? I('ok') : ''}</button>`; }));
  else if ('stv' in D) { closePop(); moveK(D.lid, +D.stv); }
  else if ('unwork' in D) { const was = back([D.unwork]); mark([D.unwork], {stage: null}, hooks.render); toast('Лот убран из работы', () => restore(was, hooks.render)); }
  else if ('next' in D) { const id = D.next, l = lot(id), to = stepOf(l)[1]; ui.ltab = to; if (to == 'docs' && st(l) < 2) mark([id], {stage: 2}); hooks.go('lot-' + id); }
  else return false;
  return true;
};
