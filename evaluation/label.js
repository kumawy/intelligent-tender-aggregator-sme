const page = document.querySelector('#page'), esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const GRADES = [[2, 'Подходит'], [1, 'Частично'], [0, 'Не подходит']], money = n => n ? Number(n).toLocaleString('ru-RU') + ' ₸' : 'Не указана';
let member = '', rows = [], at = 0, busy = false;
const load = async (path, data) => { const r = await fetch(path, data && {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)}), j = await r.json(); if (!r.ok) throw new Error(j.error); return j; };
const start = (error = '') => {
  page.innerHTML = `<h1>Разметка лотов</h1><p>Представьте, что вы поставщик. Решите, стал бы он участвовать в этом лоте со своими товарами.</p>
  <ul class="rules"><li><b>Подходит.</b> Лот про товар, который есть в списке.</li><li><b>Частично.</b> Тот же вид товара, но размер, модель или назначение под вопросом.</li><li><b>Не подходит.</b> Другой товар.</li></ul>
  <p class="rules">Ответы друг друга не смотрите и не обсуждайте до конца.</p>${error ? `<p class="note bad">${esc(error)}</p>` : ''}
  <div class="who"><button class="btn main" data-who="1">Участник 1</button><button class="btn main" data-who="2">Участник 2</button></div>`;
};
const show = () => {
  const done = rows.filter(r => r.grade != null).length, r = rows[at];
  if (!r) { page.innerHTML = `<h1>Готово, все ${rows.length} пар размечены</h1><p>Когда закончит второй участник, запустите evaluate.py.</p><div class="who"><button class="btn" data-move="-1">Вернуться к последней</button></div>`; return; }
  page.innerHTML = `<div class="top"><span>Участник ${member}</span><span class="num">${at + 1} из ${rows.length}, размечено ${done}</span></div><progress max="${rows.length}" value="${done}"></progress>
  <div class="sell"><b>${esc(r.profile)}</b>${r.offers.map(esc).join(', ')}</div>
  <div class="lot"><h1>${esc(r.lot.title)}</h1><p class="mute">${esc(r.lot.raw_spec || 'Описания нет')}</p><p>Сумма: <b>${money(r.lot.budget)}</b>${r.lot.quantity ? `, количество: <b>${esc(r.lot.quantity)}</b>` : ''}</p><p><a href="${esc(/^https:/.test(r.lot.url) ? r.lot.url : '#')}" target="_blank" rel="noopener noreferrer">Открыть на площадке</a></p></div>
  <div class="grades">${GRADES.map(([g, n], i) => `<button class="btn ${r.grade === g ? 'on' : ''}" data-grade="${g}">${n} <kbd>${i + 1}</kbd></button>`).join('')}</div>
  <div class="who"><button class="btn" data-move="-1" ${at ? '' : 'disabled'}>Назад</button>${r.grade != null ? '<button class="btn" data-move="1">Дальше</button>' : ''}</div>`;
};
const grade = async g => {
  if (busy || !rows[at]) return; busy = true;
  try { await load('/api/vote/' + member, {key: rows[at].key, grade: g}); rows[at].grade = g; at++; show(); } catch (e) { alert(e.message); } finally { busy = false; }
};
const move = n => { at = Math.max(0, Math.min(rows.length, at + n)); show(); };
document.addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.who) { member = b.dataset.who; try { rows = (await load('/api/pairs/' + member)).rows; at = rows.findIndex(r => r.grade == null); if (at < 0) at = rows.length; show(); } catch (x) { start(x.message); } }
  else if (b.dataset.grade) grade(+b.dataset.grade); else if (b.dataset.move) move(+b.dataset.move);
});
document.addEventListener('keydown', e => { if (!member || e.repeat || e.metaKey || e.ctrlKey || e.altKey) return; if (/^[123]$/.test(e.key)) grade(GRADES[e.key - 1][0]); else if (e.key == 'ArrowLeft') move(-1); else if (e.key == 'ArrowRight' && rows[at]?.grade != null) move(1); });
start();
