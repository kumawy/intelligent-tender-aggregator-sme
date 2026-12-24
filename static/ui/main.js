// Точка входа: вход в аккаунт, адреса страниц, общие клики
/* global S, U, P, post, api, watchRun, isActive */
import {$, $$, esc, I, N, M, V, F0, ui, app, main, pop, editor, keep, loadPrefs, parse, bars, segs, closePop, openPop, onPopClose, popOwner, paint, theme, toast, fail, state, calm, css, holdScroll, scr, when} from './core.js';
import {B, lot, mk, mark, loadBoard, reindex, forLot, good, cmpLots} from './data.js';
import {hooks, context, newToken, dialog} from './bridge.js';
import {seekK, sugOff, clearQ, lotsBusy, hunt} from './search.js';
import {drawList, clickList, bulk, counts, setP, unanchor, toWork, fsync} from './list.js';
import {drawLot, clickLot, dropCalc, files} from './lot.js';
import {drawGoods, drawGood, clickGoods, tray, cmpGood} from './goods.js';
import {viewWork, clickWork, toCol} from './work.js';
import {viewCmp, clickCmp, cmpAdd, cmpDel, inCmp} from './compare.js';
import {VIEW, clickSections} from './sections.js';
import {SITE, viewSite, leaveSite, loadAuth, logout} from './site.js';

/* ---------- экраны ---------- */
const split = what => `<div class="split ${what ? 'open' : ''}"><div class="list"></div>${what ? `<div class="grip" role="separator" tabindex="0" aria-orientation="vertical" aria-label="Ширина панели" title="Потяните, чтобы изменить ширину"></div><section class="lot" aria-label="${what}"></section>` : ''}</div>`;
const pwidth = () => { if (V.pw) $('.split').style.setProperty('--pw', V.pw + 'px'); };
let frameOf = '', timer = 0;
const seen = id => { if (!V.seen.includes(id)) { V.seen = [...V.seen, id].slice(-3000); keep(); } };
const viewLots = () => { ui.openG = null; if (ui.openId) seen(ui.openId); main.innerHTML = split(ui.openId && 'Лот'); pwidth(); drawList(true); if (ui.openId) drawLot(); };
const viewGoods = () => { ui.openId = null; main.innerHTML = split(ui.openG && 'Товар'); pwidth(); drawGoods(true); if (ui.openG) drawGood(); };
const wait = () => { main.innerHTML = '<div class="page"><div class="lwait" aria-label="Загрузка"><i></i><i></i><i></i></div></div>'; };
const TITLE = {work: 'В работе', compare: 'Сравнение', suppliers: 'Поставщики', watch: 'Слежу', runs: 'Поиски', tasks: 'Уведомления', company: 'Компания', service: 'Настройки сайта', welcome: '', login: 'Вход', signup: 'Регистрация', reset: 'Сброс пароля'};
const render = () => {
  const h = ui.cur; if (popOwner()) closePop();
  if (SITE[h] && (h == 'welcome' || !ui.user)) { viewSite(); document.title = [TITLE[h], 'TenderScout KZ'].filter(Boolean).join(' · '); return; }
  leaveSite(); let nav = 'lots'; if (!/^(lot|good)/.test(h)) ui.picked.clear();
  const lm = h.match(/^lot-([\w-]+)$/), gm = h.match(/^good-([\w-]+)$/); ui.openId = lm ? lm[1] : null; ui.openG = gm ? gm[1] : null;
  if (ui.dead) main.innerHTML = `<div class="page">${ui.dead}</div>`;
  else if (ui.kind == 'goods') viewGoods();
  else if (ui.loading && !/^lot/.test(h)) wait();
  else if (h == 'compare') { nav = ''; viewCmp(); }
  else if (h == 'work') { nav = 'work'; viewWork(); }
  else if (VIEW[h]) { nav = {watch: 'lots', runs: 'lots', tasks: '', service: ''}[h] ?? h; VIEW[h](); }
  else viewLots();
  // строка поиска нужна только в лотах (вместе с их вкладками) и товарах
  $('#wrap').classList.toggle('noq', !seekable()); if (!seekable()) sugOff();
  frameOf = h; css(main);
  $$('[data-nav]').forEach(a => a.dataset.nav == nav && ui.kind == 'lots' ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  $$('[data-kind]').forEach(b => b.setAttribute('aria-pressed', b.dataset.kind == seekK())); $('#cmpb').toggleAttribute('data-on', h == 'compare');
  $('#q').placeholder = seekK() == 'goods' ? 'Название товара или модель' : 'Товар, модель или ссылка на тендер';
  document.title = [TITLE[h] || (ui.kind == 'goods' ? good(ui.openG)?.title || 'Товары' : lot(ui.openId)?.n || 'Лоты'), 'TenderScout KZ'].filter(Boolean).join(' · ');
  segs(); bars(); counts();
};
const seekable = () => ui.kind == 'goods' || /^(lots|lot-.+|watch|runs)$/.test(ui.cur);
const toSearch = () => { if (!seekable()) go('lots'); $('#q').focus(); $('#q').select(); };
const listBase = () => /^(lots|lot-.+|goods|good-.+)$/.test(ui.cur);
// перерисовать, не сбивая прокрутку и открытую панель
const redraw = () => { if (SITE[ui.cur]) return; reindex(); if (listBase() && $('.list') && !ui.dead && frameOf == ui.cur) holdScroll(() => { drawList(); if (ui.openId) drawLot(); if (ui.openG) drawGood(); }); else holdScroll(render); };
// обновление само собой: не мешаем человеку печатать и читать открытое окно
const typing = () => editor.open || popOwner() || document.body.classList.contains('dragging') || document.activeElement?.closest?.('main')?.contains(document.activeElement) && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) && !/checkbox|radio/.test(document.activeElement.type);
let late = false;
const soft = () => { if (SITE[ui.cur]) return; if (typing()) { late = true; return counts(); } late = false; dropCalc(); redraw(); };
addEventListener('focusout', () => { if (late) setTimeout(() => late && soft(), 300); });
let sf = 0;
Object.assign(hooks, {
  render: () => { if (ui.user) { reindex(); dropCalc(); redraw(); } }, soft,
  search: () => { if (!ui.user || ui.loading || sf) return; sf = requestAnimationFrame(() => { sf = 0; soft(); }); if (document.hidden) { cancelAnimationFrame(sf); sf = 0; soft(); } },
  lists: () => { if (listBase()) holdScroll(() => { drawList(); if (ui.openId) drawLot(); }); else { holdScroll(render); } counts(); },
  listOnly: () => { if (listBase()) holdScroll(() => drawList()); counts(); }, panel: () => ui.kind == 'goods' ? drawGood() : drawLot(),
  close: () => closePanel(), closePop, after: () => { css(main); segs(); counts(); }, go: h => go(h), openGood: (id, el) => openPanel('good-' + id, el),
  resume: id => resume(id), out: () => { if (ui.user) location.reload(); }, enter: how => enterApp(how), bye: () => { clearInterval(timer); ui.user = null; editor.close(); ui.dead = state('off', 'Программа завершена', 'Данные сохранены. Чтобы продолжить, запустите TenderScout и обновите страницу.'); ui.kind = 'lots'; ui.cur = 'service'; const u = ui.user; render(); ui.user = u; },
  off: on => { if (on === ui.off || !ui.user) return; ui.off = on; if (on) { ui.wasOff = true; offline(); } else { $('#off')?.remove(); clearInterval(timer); toast('Связь есть'); setTimeout(() => window.poll(), 50); } counts(); },
});
const offline = () => { $('#off')?.remove(); const e = document.createElement('div'); e.id = 'off'; e.setAttribute('role', 'alert'); e.innerHTML = '<span><b>Нет связи с программой.</b> Скорее всего, TenderScout закрыт. Запустите его, и страница подключится. Если нет, откройте её заново.</span><button class="btn" data-ping>Проверить</button>'; $('#wrap').append(e); };

/* ---------- адреса ---------- */
const OLD = {catalog: ['company', 'prices'], sources: ['company', 'company'], money: ['work', ''], links: ['company', 'company']};
const setHash = h => { ui.cur = h; if (location.hash !== '#' + h) history.pushState(null, '', '#' + h); };
const enter = h => {
  h = h.split('?')[0]; if (OLD[h]) { const [p, t] = OLD[h]; ui.ptab[p] = t; h = p; }
  ui.cur = h; const k = /^good/.test(h) ? 'goods' : 'lots'; if (k != ui.kind) { ui.kind = k; ui.picked.clear(); unanchor(); clearQ(); }
  if (/^(service|suppliers)$/.test(h)) P.data = null; if (h != 'compare') ui.keepType = false;
  render();
};
const go = h => { if (h == 'compare' && ui.cur != 'compare') ui.ret = {h: ui.cur, y: scr()?.scrollTop || 0, lt: ui.ltab}; setHash(h); enter(h); };
const back = () => { const r = ui.ret || {h: V.ctype == 'goods' ? 'goods' : 'lots', y: 0, lt: 'info'}; ui.ret = null; ui.ltab = r.lt; go(r.h); const s = scr(); if (s) s.scrollTop = r.y; };
const home = () => ui.user ? 'lots' : 'welcome';
addEventListener('popstate', () => { const h = location.hash.slice(1) || home(); if (h !== ui.cur) { editor.close(); enter(h); } });
addEventListener('hashchange', () => { const h = location.hash.slice(1) || home(); if (h.split('?')[0] !== ui.cur) enter(h); });
const ghost = r => { const p = $('.lot'); if (!p || !r || calm.matches || document.hidden) return; const t = p.getBoundingClientRect(), g = document.createElement('div'); g.className = 'ghost'; document.body.append(g); p.classList.add('in'); Object.assign(g.style, {left: t.left + 'px', top: t.top + 'px', width: t.width + 'px', height: t.height + 'px'}); g.animate([{clipPath: 'inset(0)', transform: `translate(${r.left - t.left}px,${r.top - t.top}px) scale(${r.width / t.width},${r.height / t.height})`, transformOrigin: '0 0', opacity: 1}, {transform: 'none', transformOrigin: '0 0', opacity: 1, offset: .75}, {transform: 'none', transformOrigin: '0 0', opacity: 0}], {duration: 290, easing: 'cubic-bezier(.2,.8,.2,1)'}).onfinish = () => g.remove(); };
const openPanel = (h, el) => {
  const id = h.replace(/^(lot|good)-/, ''), G = /^good/.test(h), r = el?.getBoundingClientRect(), was = $('.lot') && listBase() && (G ? ui.kind == 'goods' : ui.kind == 'lots'), had = listBase() && $('.list') && (G == (ui.kind == 'goods')), y = scr()?.scrollTop || 0;
  G ? ui.glt = 'info' : ui.ltab = 'info'; ui.calc = {}; setHash(h);
  if (was) { frameOf = h; if (G) ui.openG = id; else { ui.openId = id; seen(id); } $$('.list [data-id]').forEach(x => { x.classList.toggle('sel', x.dataset.id == id); if (x.dataset.id == id) x.classList.add('seen'); }); G ? drawGood(true) : drawLot(true); return; }
  enter(h); if (had) scr().scrollTop = y; ghost(r); $('.list .sel')?.scrollIntoView({block: 'nearest'});
};
const closePanel = () => { if (!listBase()) return render(); const id = ui.openId || ui.openG, y = scr()?.scrollTop || 0; ui.calc = {}; go(ui.kind == 'goods' ? 'goods' : 'lots'); const s = scr(); if (s) s.scrollTop = y; $(`.list [data-id="${CSS.escape(id || '')}"] .open`)?.focus({preventScroll: true}); };

/* ---------- вход и загрузка ---------- */
const latest = async () => { const r = S.data.hunts[0]; if (!r) return; const run = await api('/api/work/hunt?id=' + encodeURIComponent(r.id)); if (!run?.id) return; Object.assign(U, {run, started: true, query: run.spec.name, form: {...run.spec, max_budget: run.spec.max_budget >= 1e12 ? '' : run.spec.max_budget}}); if (isActive()) { ui.scope = 'run'; watchRun(run.id, U.session); } };
const lastJob = async () => { const h = await api('/api/history'), j = h?.[0] && await api('/api/jobs/' + h[0].id).catch(() => null); if (!j || U.job) return; U.job = j; const own = j.request?.lot_id && S.data.lots.find(l => l.id == j.request.lot_id); if (own) U.lot = own; if (!U.form.query && !own) U.form.query = j.request?.query || ''; };
const resume = async id => { try { const run = await api('/api/work/hunt?id=' + encodeURIComponent(id)); if (!run?.id) return toast('Этого поиска больше нет'); U.session++; Object.assign(U, {run, started: true, busy: false, fromOrder: false, query: run.spec.name, form: {...run.spec, max_budget: run.spec.max_budget >= 1e12 ? '' : run.spec.max_budget}}); delete U.errors.hunt; ui.scope = 'run'; V.tab = 'all'; V.f = F0(); reindex(); go('lots'); watchRun(id, U.session); } catch (e) { fail(e); } };
const boot = async () => {
  ui.loading = true; ui.dead = ''; loadPrefs(ui.user.id); ui.last = V.last ? new Date(V.last) : null; V.last = Date.now(); keep(); if (SITE[ui.cur] && ui.cur != 'welcome') setHash('lots'); enter(ui.cur);
  try {
    await newToken(); S.data = await api('/api/work/state'); S.lot = ''; await loadBoard(); await Promise.all([latest(), lastJob(), api('/api/work/discovery?id=general').then(d => S.discovery = d)].map(p => p.catch(() => {})));
    ui.loading = false; reindex(); render();
  } catch (e) { ui.loading = false; ui.dead = ui.off ? state('off', 'Нет связи с программой', 'Ваши лоты и расчёты на месте. Запустите TenderScout и нажмите кнопку.', '<button class="btn main" data-reboot>Проверить сейчас</button>') : state('srv', 'Не получилось загрузить данные', esc(e.message), '<button class="btn main" data-reboot>Повторить</button>'); render(); }
};
const enterApp = async how => { ui.user = (await loadAuth()).user; if (!ui.user) throw new Error('Вход не сохранился. Разрешите cookies для этого адреса'); setHash('lots'); await boot(); toast(how == 'signup' ? 'Аккаунт создан. Данные компании заполните, когда будет удобно' : how == 'reset' ? 'Пароль изменён, вы вошли' : 'Вы вошли'); };
(async () => {
  if (/Mac|iPhone|iPad/.test(navigator.platform)) $('.search kbd').textContent = '⌘ K';
  paint(); wide(false); const h = location.hash.slice(1); ui.gerr = /google=error/.test(h); ui.cur = h.split('?')[0] || '';
  try { ui.user = (await loadAuth()).user; } catch { document.documentElement.classList.remove('boot'); ui.dead = state('off', 'Программа не отвечает', 'Запустите TenderScout и обновите страницу.', '<button class="btn main" data-reload>Обновить</button>'); ui.cur = 'lots'; return render(); }
  document.documentElement.classList.remove('boot');
  if (!ui.user) { if (!SITE[ui.cur]) ui.cur = ui.cur ? 'login' : 'welcome'; return render(); }
  if (!ui.cur || ui.cur == 'login' || ui.cur == 'signup') setHash('lots'); ui.kind = /^good/.test(ui.cur) ? 'goods' : 'lots'; await boot();
})();

/* ---------- клики ---------- */
const bell = () => { const a = S.data.notifications.slice(0, 6); return `<h3>Уведомления</h3>${a.map(n => { const l = n.lot_id && lot(n.lot_id); return `<a class="it" href="#${l ? 'lot-' + l.id : 'tasks'}" data-note="${esc(n.id)}"><b class="${n.read ? 'was' : ''}">${esc(n.title)}</b><div class="small mute">${esc(n.detail)}</div></a>`; }).join('') || '<p class="small mute pp">Пока ничего нового</p>'}<hr><a class="it" href="#tasks">Все уведомления</a>`; };
document.addEventListener('click', e => {
  const t = e.target, b = t.closest('button,a,label'), D = b?.dataset || {}; if (popOwner() && !pop.contains(t) && !popOwner().contains(t)) closePop();
  if (!b || t.closest('#editor') && !('imp' in D)) return; const id = b.closest('.row')?.dataset.id || ui.openId;
  if (b.classList.contains('logo')) { e.preventDefault(); b.classList.remove('spin'); void b.offsetWidth; b.classList.add('spin'); setTimeout(() => b.classList.remove('spin'), 520); clearQ(); V.f = F0(); return go('lots'); }
  if (b.id == 'thm') return theme(); if ('reload' in D) return location.reload();
  const to = b.getAttribute('href'); if ('note' in D && S.data.notifications.some(n => n.id == D.note && !n.read)) post('notification/read', {id: D.note}).then(() => window.poll()).catch(fail);
  if (to?.[0] == '#' && to.length > 1) { e.preventDefault(); if (e.metaKey || e.ctrlKey) return window.open(to); closePop(); if (!hov) wide(false); if (/^#lot-/.test(to)) ui.ltab = 'info'; return go(to.slice(1)); }
  if (!ui.user && !('reboot' in D)) return;
  if ('reboot' in D || 'ping' in D) return 'ping' in D ? window.poll() : boot();
  if ('kind' in D) return go(D.kind); if ('close' in D) return closePanel(); if ('back' in D) return back();
  if ('open' in D) return openPanel('lot-' + D.open, b.closest('.row'));
  if ('focusq' in D) { sugOff(); return toSearch(); }
  if (b.id == 'cmpb' || 'tocmp' in D) { V.ctype = D.tocmp || (ui.kind == 'goods' ? 'goods' : 'lots'); return go('compare'); }
  if ('gc' in D) return cmpGood(D.gc);
  if ('lc' in D) { const on = !!mk(D.lc).compare, dr = () => hooks.lists(); if (on) cmpDel('lots', D.lc, dr); else if (!cmpAdd('lots', [D.lc], dr)) return; return toast(on ? 'Лот убран из сравнения' : `Лот добавлен к сравнению: ${cmpLots().length} из 4`); }
  if ('work' in D) return toWork([ui.openId], $('.lot .pic'));
  if ('goto' in D && !$('.kc')?.contains(b) && ui.cur != 'work') { ui.ltab = 'info'; return go('lot-' + D.goto); }
  if ('gopen' in D && ui.kind != 'goods') return go('good-' + D.gopen);
  if (b.id == 'bell') return openPop(b, bell());
  if (b.id == 'ava') return openPop(b, `<div class="pad"><b>${esc(S.data?.company.name || 'Ваша компания')}</b><div class="small mute">${esc(ui.user.email)}</div></div><hr><a class="it" href="#welcome">О сервисе</a><hr><button class="it" data-out>Выйти</button>`, 1);
  if ('out' in D) return logout().catch(fail);
  if (!S.data) return;
  clickSections(D, b) || clickWork(D, b) || (ui.cur == 'compare' && clickCmp(D, b)) || clickLot(D, b) || clickList(D, b, id);
});
document.addEventListener('change', e => { if (e.target.id == 'cdiff') { V.cdiff = e.target.checked; keep(); const y = $('.cw').scrollTop; viewCmp(); hooks.after(); $('.cw').scrollTop = y; $('#cdiff').focus(); } });
document.addEventListener('keydown', e => {
  if (!ui.user || document.documentElement.classList.contains('out') || editor.open) return; const c = e.ctrlKey || e.metaKey;
  if (c && e.code == 'KeyK') { e.preventDefault(); toSearch(); }
  else if (popOwner() && /^Arrow(Up|Down)$/.test(e.key) && !/^(text|radio)$/.test(e.target.type) && pop.contains(e.target)) { e.preventDefault(); const a = $$('button,a,input', pop), i = a.indexOf(e.target); a[(i + (e.key == 'ArrowDown' ? 1 : a.length - 1)) % a.length]?.focus(); }
  else if (e.target.classList?.contains('kn') && /Arrow(Left|Right)/.test(e.key)) { e.preventDefault(); const id = e.target.dataset.goto; toCol(id, Math.min(mk(id).stage, 4) + (e.key == 'ArrowLeft' ? -1 : 1)); $(`.kn[data-goto="${CSS.escape(id)}"]`)?.focus(); }
  else if (e.key == 'Escape') { if (popOwner()) closePop(1); else if (ui.picked.size) { unanchor(); setP([]); } else if (app.classList.contains('over')) wide(false); else if (ui.openId || ui.openG) closePanel(); else if (ui.cur == 'compare') back(); }
  else if (e.target.classList?.contains('grip') && /Arrow(Left|Right)/.test(e.key)) { e.preventDefault(); setW($('.lot').offsetWidth + (e.key == 'ArrowLeft' ? 24 : -24)); }
});
const setW = w => { const s = $('.split'); V.pw = Math.round(Math.max(420, Math.min(w, s.offsetWidth - 330))); s.style.setProperty('--pw', V.pw + 'px'); bars(); keep(); };
document.addEventListener('pointerdown', e => { const g = e.target.closest?.('.grip'); if (!g) return; e.preventDefault(); g.setPointerCapture(e.pointerId); g.classList.add('drag'); const r = $('.split').getBoundingClientRect().right, mv = x => setW(r - x.clientX - 4); g.addEventListener('pointermove', mv); g.addEventListener('lostpointercapture', () => { g.classList.remove('drag'); g.removeEventListener('pointermove', mv); }, {once: true}); });
document.addEventListener('dblclick', e => { if (e.target.closest?.('.grip')) { V.pw = 0; $('.split').style.removeProperty('--pw'); keep(); bars(); } });
for (const n of ['dragover', 'dragleave', 'drop']) document.addEventListener(n, e => { const d = e.target.closest?.('[data-drop]'); if (n != 'dragleave') e.preventDefault(); $$('.drop').forEach(x => x.classList.toggle('over', n == 'dragover' && x == d)); if (n == 'drop' && d) files([...e.dataTransfer.files]); });

/* ---------- меню: узкая полоса, раскрывается под курсором ---------- */
const side = $('#app>aside'); var hov = false, ht, byKey = false; addEventListener('keydown', e => { if (e.key == 'Tab') byKey = true; }, true); addEventListener('pointerdown', () => { byKey = false; }, true);
function wide(on) { if (on && popOwner() && !side.contains(popOwner())) closePop(); app.classList.toggle('over', on); app.classList.toggle('min', !on); }
const rest = () => { if (!hov && !(popOwner() && side.contains(popOwner())) && !(byKey && side.contains(document.activeElement))) wide(false); };
onPopClose.fn = was => { if (side.contains(was)) { clearTimeout(ht); ht = setTimeout(rest, 160); } };
side.addEventListener('pointerenter', e => { if (e.pointerType == 'touch') return; hov = true; clearTimeout(ht); ht = setTimeout(() => wide(true), 100); });
side.addEventListener('pointerleave', e => { if (e.pointerType == 'touch') return; hov = false; clearTimeout(ht); ht = setTimeout(rest, 160); });
side.addEventListener('focusin', () => { if (byKey) { clearTimeout(ht); wide(true); } });
side.addEventListener('focusout', () => { if (hov) return; clearTimeout(ht); ht = setTimeout(rest, 160); });
document.addEventListener('pointerdown', e => { if (app.classList.contains('over') && !e.target.closest('aside,#pop')) wide(false); });
new ResizeObserver(() => { bars(); segs(); }).observe(main); let ww = innerWidth; addEventListener('resize', () => { if (ww != innerWidth) { ww = innerWidth; closePop(); wide(false); } }); document.fonts?.ready.then(() => { bars(); segs(); });
