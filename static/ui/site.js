// Лендинг, вход, регистрация, сброс пароля
import {$, $$, esc, I, N, M, ui, css, pic, logo, plural, paint, theme, busy, toast, calm, dueT} from './core.js';
import {scene, sceneHTML, sceneStop, sceneToggle, EX, PL, DOCS, TAX, wCalc, mark36} from './scene.js';
import {hooks} from './bridge.js';

const site = document.createElement('div'); site.id = 'site'; site.hidden = true; document.body.prepend(site);
export let auth = {token: '', google: false, mail: false};
export const loadAuth = async () => { const r = await fetch('/api/auth/state'); if (!r.ok) throw new Error('Программа не отвечает'); return auth = await r.json(); };
const send = async (what, data) => { let r; for (let i = 0; i < 2; i++) { try { r = await fetch('/api/auth/' + what, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-App-Token': auth.token}, body: JSON.stringify(data)}); } catch { throw new Error('Нет связи с программой TenderScout'); } if (r.status != 403) break; await loadAuth(); } const j = await r.json(); if (!r.ok) throw new Error(j.error || 'Не получилось. Попробуйте ещё раз'); return j; };
export const logout = async () => { await send('logout', {}); location.hash = '#welcome'; location.reload(); };

const brand = `<a class="s-logo" href="#welcome" aria-label="TenderScout KZ, на главную">${mark36}<span>TenderScout <small>KZ</small></span></a>`, thmB = '<button class="ico" data-thm></button>';
const tick = (t, on = 1) => `<li class="${on ? '' : 'off'}"><i>${on ? I('ok') : ''}</i><span>${t}</span></li>`;
const STG = ['Считаю', 'Готовлю', 'Подано'];
const PATH = () => { const l = EX[0], s = wCalc(l); return [
  ['Находим лот', 'Опрашиваем площадки по товару или категории и показываем, какие лоты подходят, а где нужно сверить условия.', `<div class="vs"><div class="vs-l">${pic(l.n, l.pl)}<span><b>${l.n}</b><small>${l.c}</small></span></div><ul class="vt">${tick('Название и регион подходят')}${tick('Приём заявок открыт')}${tick('Сумма в ваших пределах')}</ul></div>`],
  ['Подбираем товар', 'Проверяем ваши прайсы и цены магазинов под условия лота. Видно, где характеристики не совпали.', `<div class="vs"><div class="vs-l">${pic(l.n)}<span><b>Стол двухместный</b><small>${M(l.buy)} за штуку</small></span></div><ul class="vt">${tick('Единица и количество совпали')}${tick('Партия дешевле суммы лота')}${tick('Уточнить остаток у продавца', 0)}</ul></div>`],
  ['Считаем прибыль', 'Вычитаем закупку, налог и ваши расходы. Показываем, до какой цены можно опуститься и не уйти в минус.', `<div class="vs gr"><span class="lwc-t">Прибыль</span><b class="vs-b num">+${M(s.profit)}</b><dl><dt>Сумма лота</dt><dd class="num">${M(l.sum)}</dd><dt>Закупка</dt><dd class="num">−${M(s.cost)}</dd><dt>Налог ${N(TAX)}%</dt><dd class="num">−${M(l.sum * TAX / 100)}</dd></dl><p>В ноль при цене <b class="num">${M(Math.ceil(s.zero))}</b></p></div>`],
  ['Готовим заявку', 'Выписываем требования из документов и собираем черновики в один архив. Подаёте вы сами на площадке, со своей ЭЦП.', `<div class="vs"><ol class="vr">${STG.map((n, i) => `<li class="${i == 2 ? 'now' : ''}"><i>${I('ok')}</i>${n}</li>`).join('')}</ol><div class="vs-l">${pic(l.n, l.pl)}<span><b>${l.n}</b><small>Заявка подана</small></span></div></div>`]]; };
const FAQ = [['Нужна ли ЭЦП?', 'Для TenderScout не нужна. Она понадобится на самой площадке, когда будете подавать заявку.'], ['Вы подаёте заявку за меня?', 'Нет. Мы помогаем выбрать лот, посчитать его и собрать документы. Подаёте вы сами, на сайте площадки.'], ['Откуда берутся лоты?', 'Из открытых страниц Госзакупок, Самрук-Қазына, MITWORK, OMarket и TenderPlus. Поиск запускаете вы. Можно включить повтор каждый час, он работает, пока программа запущена.'], ['Как считается прибыль?', 'Из вашей цены вычитаем закупку, доставку, налог и другие расходы, которые вы укажете. Пока расходы не подтверждены, сумму помечаем как предварительную.'], ['Где хранятся данные?', 'На вашем компьютере. Лоты, расчёты и документы никуда не отправляются, пока вы сами не подключите внешние сервисы.'], ['Что нужно, чтобы начать?', 'Почта и пароль. Прайс и данные компании можно добавить позже.']];
const viewLanding = () => {
  const user = !!ui.user, P = PATH(), cm = [EX[0], EX[2]].map(l => [l, wCalc(l)]), go = t => user ? '<a class="btn main big" href="#lots">Открыть лоты</a>' : `<a class="btn main big" href="#signup">${t}</a>`;
  site.innerHTML = `<header class="s-h"><div class="s-in">${brand}<nav aria-label="По странице"><button data-to="path">Как это работает</button><button data-to="can">Возможности</button><button data-to="faq">Вопросы</button></nav><div class="s-r">${thmB}${user ? '<a class="btn" href="#lots">Открыть лоты</a>' : '<a class="btn" href="#login">Войти</a>'}</div></div></header>
 <main><section class="s-hero"><div class="s-in"><div class="s-say"><h1>Найдите тендер, на котором заработаете</h1><p>TenderScout ищет лоты на площадках Казахстана, подбирает к ним товар и считает прибыль ещё до подачи заявки.</p><div class="s-go">${go('Подобрать лоты')}</div></div>${sceneHTML()}</div></section>
 <section class="s-pl"><div class="s-in"><p>Ищем лоты здесь</p><ul>${Object.values(PL).map(p => `<li>${logo(p)}<b>${p.n}</b></li>`).join('')}</ul></div></section>
 <section class="s-path" id="s-path"><div class="s-in"><h2>Один лот от поиска до заявки</h2><div class="s-steps"><ol>${P.map((p, i) => `<li data-st="${i}" class="${i ? '' : 'on'}"><b class="s-n num">${i + 1}</b><div><h3>${p[0]}</h3><p>${p[1]}</p><div class="s-in-v">${p[2]}</div></div></li>`).join('')}</ol><div class="s-stage" aria-hidden="true">${P.map((p, i) => `<div class="${i ? '' : 'on'}">${p[2]}</div>`).join('')}</div></div></div></section>
 <section class="s-can" id="s-can"><div class="s-in"><h2>Что ещё под рукой</h2><div class="s-grid"><article class="g1"><h3>Прайсы и магазины вместе</h3><p>Загрузите прайс поставщика. При подборе сравним его с ценами магазинов.</p><ul class="g-m">${EX.slice(0, 3).map(l => `<li>${pic(l.n)}<span><b>${esc(l.n)}</b><small>${M(l.buy)} за штуку</small></span><i></i><span class="g-l"><b class="num green">+${M(wCalc(l).profit)}</b><small>${esc(l.c)}</small></span></li>`).join('')}</ul></article>
 <article class="g2"><h3>Сравнение лотов</h3><p>До четырёх рядом, лучшее значение отмечено.</p><table><thead><tr><td></td>${cm.map(x => `<th scope="col">${pic(x[0].n)}</th>`).join('')}</tr></thead><tbody><tr><th scope="row">Прибыль</th>${cm.map((x, i) => `<td class="num ${i ? '' : 'best'}">${M(x[1].profit)}</td>`).join('')}</tr><tr><th scope="row">Маржа</th>${cm.map((x, i) => `<td class="num ${i ? '' : 'best'}">${N(x[1].mar)}%</td>`).join('')}</tr></tbody></table></article>
 <article class="g3"><h3>Уведомления</h3><p>Скажем, когда появится лот по вашему фильтру или заказчик изменит условия.</p><div class="g-n">${I('bell')}<span><b>Новый лот по фильтру «Бумага»</b><small>Бумага офисная А4</small></span></div></article></div></div></section>
 <section class="s-faq" id="s-faq"><div class="s-in"><h2>Вопросы</h2><div>${FAQ.map((q, i) => `<details ${i ? '' : 'open'}><summary>${q[0]}${I('down')}</summary><p>${q[1]}</p></details>`).join('')}</div></div></section>
 <section class="s-end"><div class="s-in"><div class="s-box"><div><h2>Посмотрите, какие лоты подходят вам</h2><p>Для начала хватит почты и пароля.</p></div><div class="s-go">${go('Создать аккаунт')}</div></div></div></section></main>
 <footer class="s-f"><div class="s-in">${brand}</div></footer>`;
  const io = new IntersectionObserver(es => es.forEach(e => { if (!e.isIntersecting) return; const i = e.target.dataset.st; $$('[data-st]', site).forEach(x => x.classList.toggle('on', x.dataset.st == i)); $$('.s-stage>div', site).forEach((x, j) => x.classList.toggle('on', j == i)); }), {root: site, rootMargin: '-48% 0px -48% 0px'}); $$('[data-st]', site).forEach(e => io.observe(e)); site._io?.disconnect(); site._io = io;
};
const G_ICON = '<svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true"><path fill="#EA4335" d="M24 9.500c3.500 0 6.700 1.200 9.200 3.600l6.900-6.900C35.900 2.400 30.500 0 24 0 14.600 0 6.500 5.400 2.600 13.200l8 6.200C12.400 13.700 17.700 9.500 24 9.500z"/><path fill="#4285F4" d="M47 24.600c0-1.600-.2-3.100-.4-4.600H24v9h12.900c-.6 3-2.200 5.500-4.800 7.200l7.700 6C44.400 38 47 31.900 47 24.600z"/><path fill="#FBBC05" d="M10.500 28.600a14.500 14.500 0 0 1 0-9.200l-8-6.200a24 24 0 0 0 0 21.600z"/><path fill="#34A853" d="M24 48c6.500 0 11.900-2.100 15.900-5.800l-7.700-6c-2.200 1.500-4.900 2.300-8.200 2.300-6.300 0-11.600-4.200-13.500-9.900l-8 6.200C6.500 42.600 14.600 48 24 48z"/></svg>';
const af = (id, n, type, ac, h = '', x = '') => `<div class="f" data-w="${id}"><label for="${id}">${n}</label>${x}<div class="box"><input id="${id}" type="${type}" autocomplete="${ac}" ${type == 'email' ? 'inputmode="email" placeholder="name@company.kz"' : id == 'a-code' ? 'inputmode="numeric" maxlength="9" placeholder="1234 5678"' : 'placeholder="••••••••"'} aria-describedby="${id}-h">${type == 'password' ? '<button type="button" class="eye" data-eye aria-pressed="false">Показать</button>' : ''}</div><div class="hint" id="${id}-h">${h}</div></div>`;
let step = 0, mailed = '';
const pwHint = () => ui.cur == 'login' ? '' : 'Не короче 8 символов';
const viewAuth = h => {
  const up = h == 'signup', rs = h == 'reset';
  site.innerHTML = `<div class="a-pg"><div class="a-l"><div class="a-t">${brand}${thmB}</div><div class="a-m"><h1>${rs ? (step ? 'Проверьте почту' : 'Сброс пароля') : up ? 'Создайте аккаунт' : 'Вход'}</h1>${rs ? (step ? `<p class="mute">Если на <b>${esc(mailed)}</b> открыт аккаунт, туда ушёл код. Он действует 15 минут.</p>` : '<p class="mute">Укажите почту, на которую открыт аккаунт. Пришлём код для нового пароля.</p>') : up ? '<p class="mute">Нужны только почта и пароль. О компании спросим потом.</p>' : ''}
 <form id="af" novalidate>${!rs && auth.google ? `<button type="button" class="btn a-g" data-goog>${G_ICON}${up ? 'Продолжить' : 'Войти'} через Google</button><div class="a-or"><span>или по почте</span></div>` : ''}${rs && step ? af('a-code', 'Код из письма', 'text', 'one-time-code', '8 цифр') + af('a-pw', 'Новый пароль', 'password', 'new-password', pwHint()) : af('a-mail', 'Почта', 'email', 'email') + (rs ? '' : af('a-pw', 'Пароль', 'password', up ? 'new-password' : 'current-password', pwHint(), !up && auth.mail ? '<a class="a-fg" href="#reset">Забыли пароль?</a>' : ''))}<div class="error-text" id="a-err" role="alert"></div><button class="btn main big" type="submit">${rs ? (step ? 'Сохранить пароль' : 'Прислать код') : up ? 'Создать аккаунт' : 'Войти'}</button></form>
 <p class="a-sw">${rs ? '<a href="#login">Вернуться ко входу</a>' : up ? 'Уже есть аккаунт? <a href="#login">Войти</a>' : 'Ещё нет аккаунта? <a href="#signup">Создать</a>'}</p></div><div class="a-b"><span class="small mute">${up && !auth.mail ? 'Запомните пароль: восстановить его по почте пока нельзя.' : ''}</span></div></div>
 <section class="a-r" aria-label="Как выглядит сайт">${sceneHTML()}</section></div>`;
  if (/google=error/.test(location.search + location.hash) || ui.gerr) { ui.gerr = false; fetch('/api/auth/error').then(r => r.json()).then(j => { const e = $('#a-err'); if (e) e.textContent = j.error || 'Google не подтвердил вход. Попробуйте ещё раз'; }).catch(() => {}); }
};
export const SITE = {welcome: viewLanding, login: () => viewAuth('login'), signup: () => viewAuth('signup'), reset: () => viewAuth('reset')};
export const viewSite = () => { $('#toast')?.remove(); if (ui.cur != 'reset') step = 0; if (ui.cur == 'reset' && !auth.mail) ui.cur = 'login'; document.documentElement.classList.add('out'); site.hidden = false; site.scrollTop = 0; SITE[ui.cur](); css(site); paint(); scene(ui.cur != 'welcome'); };
export const leaveSite = () => { if (site.hidden) return; document.documentElement.classList.remove('out'); site.hidden = true; site._io?.disconnect(); sceneStop(); site.innerHTML = ''; };

const mailBad = v => !v ? 'Введите почту' : !/^\S+@\S+\.\S{2,}$/.test(v) ? 'Проверьте адрес: нужен вид name@company.kz' : '';
const pwBad = v => !v ? 'Введите пароль' : ui.cur != 'login' && v.length < 8 ? `Добавьте ещё ${8 - v.length} ${plural(8 - v.length, 'символ', 'символа', 'символов')}` : '';
const codeBad = v => v.replace(/\D/g, '').length == 8 ? '' : 'Введите 8 цифр из письма';
const BAD = {'a-mail': mailBad, 'a-pw': pwBad, 'a-code': codeBad};
const aErr = (id, t) => { const f = $(`[data-w="${id}"]`, site); f.classList.toggle('err', !!t); $('.hint', f).textContent = t || (id == 'a-pw' ? pwHint() : id == 'a-code' ? '8 цифр' : ''); $('input', f).toggleAttribute('aria-invalid', !!t); };
site.addEventListener('click', e => {
  e.stopPropagation(); const b = e.target.closest('button,a'); if (!b) return; const D = b.dataset;
  if ('thm' in D) return theme(); if ('to' in D) return $('#s-' + D.to).scrollIntoView({behavior: calm.matches ? 'auto' : 'smooth'}); if ('pz' in D) return sceneToggle();
  if ('goog' in D) return location.href = '/api/auth/google';
  if ('eye' in D) { const i = b.previousElementSibling, on = i.type == 'password'; i.type = on ? 'text' : 'password'; b.textContent = on ? 'Скрыть' : 'Показать'; b.setAttribute('aria-pressed', on); return i.focus(); }
  const h = b.getAttribute('href'); if (h?.[0] == '#') { e.preventDefault(); h.slice(1) == ui.cur ? site.scrollTo({top: 0, behavior: 'smooth'}) : hooks.go(h.slice(1)); }
});
site.addEventListener('input', e => { e.stopPropagation(); const t = e.target; $('#a-err') && ($('#a-err').textContent = ''); if (t.closest('.f.err')) aErr(t.id, BAD[t.id](t.value.trim())); });
for (const n of ['keydown', 'pointerdown', 'dblclick', 'mousedown', 'change']) site.addEventListener(n, e => { if (n != 'keydown' || e.key != 'Tab') e.stopPropagation(); });
site.addEventListener('submit', async e => {
  e.preventDefault(); e.stopPropagation(); let first; for (const i of $$('#af input', site)) { const t = BAD[i.id](i.type == 'password' ? i.value : i.value.trim()); aErr(i.id, t); if (t) first ??= i; } if (first) return first.focus();
  const b = $('#af .btn.main'), pw = $('#a-pw')?.value, m = $('#a-mail')?.value.trim() || mailed; if (b.disabled) return; busy(b, true);
  try {
    if (ui.cur == 'reset' && !step) { await send('forgot', {email: m}); mailed = m; step = 1; return viewSite(); }
    await send(ui.cur == 'signup' ? 'register' : ui.cur, {email: m, password: pw, code: $('#a-code')?.value});
    const how = ui.cur; step = 0; await hooks.enter(how);
  } catch (x) { const el = $('#a-err'); if (el) el.textContent = x.message; } finally { if (b.isConnected) busy(b, false); }
});
