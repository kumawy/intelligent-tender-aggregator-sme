"use strict";
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const html = escapeHtml;
const currencySymbol = c => ({KZT:"₸",RUB:"₽",USD:"$",EUR:"€"}[c] || c || "валюта не указана");
const money = (n, c="KZT") => n === null || n === undefined ? "Не указано" : new Intl.NumberFormat("ru-RU", {maximumFractionDigits:2}).format(n) + " " + currencySymbol(c);
const date = value => new Date(value).toLocaleString("ru-RU", {day:"2-digit",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit"});
const labels = {pass:"Соответствует ТЗ",unknown:"Нужно проверить",fail:"Не соответствует"};
const symbols = {pass:"✓",unknown:"?",fail:"×"};
function savedLayout() { try { return localStorage.getItem("tenderscout-layout") === "list" ? "list" : "cards"; } catch { return "cards"; } }
const state = {config:null,job:null,running:false,filter:"all",sort:"recommended",layout:savedLayout(),selected:new Set(),pollTimer:null,toastTimer:null,batches:[],lots:[],activeLot:null};

function toast(message, error=false) {
  clearTimeout(state.toastTimer);
  $("#toast").textContent = message;
  $("#toast").classList.toggle("error", error);
  $("#toast").hidden = false;
  state.toastTimer = setTimeout(() => $("#toast").hidden = true, error ? 11000 : 6500);
}
async function api(path, data) {
  const response = await fetch(path, data === undefined ? {} : {method:"POST",headers:{"Content-Type":"application/json","X-App-Token":state.config.token},body:JSON.stringify(data)});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Не удалось выполнить запрос");
  return result;
}
function safeUrl(value) {
  try { const u = new URL(value); return ["https:","http:"].includes(u.protocol) ? u.href : ""; } catch { return ""; }
}
function safeImage(value) {
  try {
    const u = new URL(value), host = u.hostname.toLowerCase().replace(/\.$/, "");
    return u.protocol === "https:" && !u.username && !u.password && (!u.port || u.port === "443") && host.includes(".") && !/^[\d.]+$/.test(host) && !/\.(localhost|local|internal|test|invalid)$/.test(host) ? u.href : "";
  } catch { return ""; }
}
function productPhoto(p) {
  const src = safeImage(p.image_url);
  return `<div class="product-photo"><span class="photo-placeholder"><svg viewBox="0 0 48 48" width="46" height="46" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true"><rect x="5" y="8" width="38" height="32" rx="5"/><circle cx="16" cy="19" r="3"/><path d="m6 34 11-10 8 7 8-10 10 12"/></svg><span>${src?"Загружаем фото…":"Фото не предоставлено"}</span></span>${src?`<img class="product-image" src="${html(src)}" alt="${html(p.title)}" width="400" height="240" loading="lazy" decoding="async" referrerpolicy="no-referrer">`:""}</div>`;
}
function showView(name) {
  $$(".view").forEach(el => el.hidden = el.id !== `view-${name}`);
  $$("[data-view]").forEach(el => el.classList.toggle("active",el.dataset.view === name));
  $("#page-title").textContent = {search:"Подбор товаров",lots:"Тендеры и лоты",history:"История поисков",catalog:"Прайс-листы",help:"Как это работает"}[name];
  if (name === "lots") loadLots();
  if (name === "history") loadHistory();
  if (name === "catalog") loadCatalog();
  $("#compare-bar").hidden = name !== "search" || state.selected.size < 1;
  window.scrollTo({top:0,behavior:"smooth"});
}
function sourceIcon(source) {
  const s = state.config.sources.find(s => s.name === source || s.id === source);
  return s ? `<span class="source-logo logo-${s.id}">${s.id === "wildberries" ? "WB" : html(s.name[0])}</span>` : "";
}
function sourceOptions() {
  $("#source-options").innerHTML = state.config.sources.map(s => `<label class="source-option"><input type="checkbox" name="source" value="${s.id}" checked>${sourceIcon(s.id)}<span>${html(s.name)}</span></label>`).join("");
  updateSelectedCount();
}
function updateSelectedCount() { $("#selected-count").textContent = `${$$("input[name=source]:checked").length} выбрано`; }
function requestData() {
  return {query:$("#query").value.trim(),model:$("#model").value.trim(),quantity:$("#quantity").value,unit:$("#unit").value,budget_vat:$("#budget-vat").value,budget:$("#budget").value,city:$("#city").value.trim() || "Алматы",requirements:$("#requirements").value,sources:$$("input[name=source]:checked").map(el=>el.value),links:$("#links").value,use_catalog:$("#use-catalog").checked,demo:false,lot_id:state.activeLot?.id};
}
function fillForm(request) {
  for (const key of ["query","model","quantity","budget","city","requirements","links"]) $("#"+key).value = request[key] ?? "";
  $("#unit").value=request.unit||"шт";$("#budget-vat").value=request.budget_vat||"unspecified";
  state.activeLot=request.lot_id?{id:request.lot_id,title:request.lot_title||request.title||request.query}:null;
  updateLotContext();
  $$("input[name=source]").forEach(el => el.checked = request.demo || (request.sources||state.config.sources.map(s=>s.id)).includes(el.value));
  $("#use-catalog").checked = request.demo || request.use_catalog;
  updateSelectedCount();
}
function setRunning(running) {
  state.running = running;
  $("#search-btn").disabled = running;
  $("#demo-btn").disabled = running;
  $("#cancel-btn").hidden = !running;
  $("#cancel-btn").disabled = false;
  $("#cancel-btn").textContent = "Остановить поиск";
  $("#search-progress").hidden = !running;
  $("#search-btn").innerHTML = running ? '<span class="spinner"></span> Идёт поиск…' : '<span>⌕</span> Найти предложения';
}
async function startSearch(request) {
  if (state.running) return toast("Дождитесь текущего поиска или остановите его.");
  try {
    setRunning(true);
    state.partialSignature = "";
    $("#previous-search-banner").hidden = true;
    $("#progress-title").textContent = "Собираем предложения…";
    $("#progress-count").textContent = "";
    $("#progress-fill").style.width = "5%";
    const {id} = await api("/api/search",request);
    state.job = {id,request,products:[],sources:[],state:"running",app_version:state.config.version};
    state.selected.clear(); updateCompareBar();
    state.filter="all"; state.sort="recommended"; $("#sort").value="recommended";
    $$("[data-filter]").forEach(el=>el.classList.toggle("active",el.dataset.filter==="all"));
    localStorage.setItem("tenderscout-last-job",id);
    $("#result-content").hidden = true;
    $("#empty-state").hidden = true;
    $("#demo-banner").hidden = !request.demo;
    $("#source-status-panel").hidden = true;
    showView("search");
    poll(id);
  } catch(error) { setRunning(false);toast(error.message,true); }
}
async function poll(id) {
  clearTimeout(state.pollTimer);
  try {
    const job = await api("/api/jobs/"+id);
    if (state.job?.id !== id) return;
    state.job = job;
    renderSources(job);
    $("#progress-count").textContent = job.total_sources ? `${job.sources.length} / ${job.total_sources}` : "";
    $("#progress-fill").style.width = `${job.total_sources ? Math.max(5,job.sources.length/job.total_sources*100) : 90}%`;
    if (job.state === "running") {
      const signature = `${job.products.length}:${job.sources.length}`;
      if (job.products.length && state.partialSignature !== signature) { renderResults(); state.partialSignature=signature; }
      state.pollTimer = setTimeout(()=>poll(id),1200); return;
    }
    setRunning(false);
    renderResults();
    loadHistory(true);
    if (job.state === "error") toast(job.error,true);
    else if (job.state === "cancelled") toast("Поиск остановлен. Уже полученные результаты сохранены.");
    else if (!job.request.demo) toast(`Поиск завершён. Предложений: ${job.products.length}.`);
  } catch (error) {
    if (state.job?.id !== id) return;
    setRunning(false);
    toast("Потеряна связь с программой. Обновите страницу, чтобы продолжить проверку.",true);
  }
}
function renderSources(job) {
  const statuses = [...job.sources];
  for (const id of job.request.sources) {
    if (!statuses.some(s=>s.id===id)) {
      const s = state.config.sources.find(s=>s.id===id);
      if (s) statuses.push({id,name:s.name,status:job.state==="running"?"pending":"empty",message:job.state==="running"?"Читаем доступные страницы…":"Нет данных",url:s.search.replace("{query}",encodeURIComponent(job.request.query))});
    }
  }
  $("#source-status-panel").hidden = !statuses.length;
  $("#source-statuses").innerHTML = statuses.map(s => `<div class="source-state ${html(s.status)}"><span class="state-icon">${s.status==="ok"?"✓":s.status==="pending"?"◷":"!"}</span><div><strong>${html(s.name)}</strong><p>${html(s.message)}</p>${s.status==="limited"?`<button class="text-btn" data-action="catalog">Перенести товары из браузера</button>`:""}${s.details?.length ? `<details><summary>Подробности</summary><p>${s.details.map(html).join("<br>")}</p></details>`:""}</div>${safeUrl(s.url)?`<a href="${html(safeUrl(s.url))}" target="_blank" rel="noopener noreferrer">Открыть</a>`:""}</div>`).join("");
}
function renderResults() {
  const job = state.job;
  if (!job) return;
  $("#empty-state").hidden = true;
  $("#result-content").hidden = false;
  $("#demo-banner").hidden = !job.request.demo;
  $("#previous-search-banner").hidden = job.request.demo || job.app_version === state.config.version;
  const products = job.products;
  const pass = products.filter(p=>p.technical==="pass");
  const confirmed = products.filter(p=>p.confirmed);
  const best = confirmed[0];
  $("#summary-stats").innerHTML = `<div class="stat"><span class="stat-label">Найдено предложений</span><strong>${products.length}</strong><small>в этом поиске</small></div><div class="stat"><span class="stat-label">Соответствуют ТЗ</span><strong>${pass.length} <span class="muted">/ ${products.length}</span></strong><small>модель и характеристики</small></div><div class="stat highlight"><span class="stat-label">Минимальный подтверждённый итог</span><strong>${best?html(money(best.total)):"—"}</strong><small>${best?`за ${job.request.quantity} ${html(job.request.unit||"шт")}, с доставкой`:"Недостаточно данных"}</small></div>`;
  $("#result-note").textContent = `${job.request.query} · ${job.request.quantity} ${html(job.request.unit||"шт")} · ${job.request.city} · ${date(job.created_at)}. ` + (best?"Минимум среди найденных предложений с подтверждёнными условиями.":"Для окончательного выбора нужны подтверждённые характеристики, цена, доставка и наличие.");
  $("#export-btn").href = "/api/export?id="+encodeURIComponent(job.id);
  const filtered = products.filter(p=>state.filter==="all" || (state.filter==="pass"?p.technical==="pass":p.confirmed));
  if (state.sort !== "recommended") {
    const field = state.sort === "price" ? "price" : "total";
    filtered.sort((a,b)=>(Number(!a.currency_ok)-Number(!b.currency_ok)) || ((a.currency_ok?a[field]??Infinity:Infinity)-(b.currency_ok?b[field]??Infinity:Infinity)));
  }
  $("#result-count").textContent = `Показано ${filtered.length} из ${products.length}`;
  $("#results").classList.toggle("is-grid", state.layout === "cards");
  $$("[data-layout]").forEach(button => { const active = button.dataset.layout === state.layout; button.classList.toggle("active", active); button.setAttribute("aria-pressed", String(active)); });
  $("#results").innerHTML = filtered.length ? filtered.map(p=>productCard(p,p.id===best?.id)).join("") : `<div class="panel no-results"><h3>${products.length?"Нет предложений по этому фильтру":"Предложения не найдены"}</h3><p>${products.length?"Выберите «Все», чтобы увидеть товары с неподтверждёнными параметрами и несоответствиями.":"Попробуйте более точное название, добавьте ссылки на карточки или загрузите прайс поставщика. Причины недоступности сайтов указаны ниже."}</p>${!products.length?'<button class="button secondary" data-action="catalog">Загрузить прайс-лист</button>':""}</div>`;
  if(job.request.lot_id){
    $$("#results .product-card").forEach((card,index)=>{
      const button=document.createElement("button");button.className="button secondary compact";button.dataset.chooseProduct=filtered[index].id;button.textContent="Сохранить в лот";
      card.querySelector(".product-actions").append(button);
    });
  }
}
$("#results").addEventListener("load", event => {
  if (event.target.matches(".product-image")) event.target.closest(".product-photo").classList.add("photo-loaded");
}, true);
$("#results").addEventListener("error", event => {
  if (!event.target.matches(".product-image")) return;
  const photo = event.target.closest(".product-photo");
  photo.classList.remove("photo-loaded");
  photo.querySelector(".photo-placeholder span").textContent = "Фото недоступно";
  event.target.remove();
}, true);
document.addEventListener("click", event => {
  const button = event.target.closest("[data-layout]");
  if (!button) return;
  state.layout = button.dataset.layout;
  try { localStorage.setItem("tenderscout-layout", state.layout); } catch { /* Preference is optional. */ }
  renderResults();
});
function productCard(p,best) {
  const matches = p.checks.filter(c=>c.status==="pass").length;
  const url = safeUrl(p.url);
  return `<article class="product-card ${state.layout==="cards"?"photo-card":""} ${best?"recommended":""}">${best?'<div class="recommend-label">✓ Минимальный подтверждённый итог среди найденных</div>':""}${state.layout==="cards"?productPhoto(p):""}<div class="product-main"><div class="product-top"><div><h3 class="product-title" title="${html(p.title)}">${html(p.title)}</h3><div class="source-label">${sourceIcon(p.source)}<span>${html(p.source)}</span>${p.seller && p.seller!==p.source?`<span>· ${html(p.seller)}</span>`:""}<span>· ${p.demo?"Учебный пример":p.origin==="browser"?"Из вашего браузера":p.origin==="catalog"?"Из прайс-листа":"Карточка магазина"}</span></div></div><div class="price-block"><span class="unit-price">${p.price_kind==="from"?"от ":""}${p.price===null?"Нет цены":html(money(p.price,p.currency))}</span><span class="price-caption">за единицу</span></div></div><div class="product-badges"><span class="badge ${p.eligible?p.technical:p.technical==='fail'?'fail':'unknown'}">${p.technical==='pass'&&!p.eligible?'Параметры совпали · требуется сверка':symbols[p.technical]+' '+labels[p.technical]}</span><span class="badge neutral">Проверено ${matches}/${p.checks.length}</span>${p.confirmed?'<span class="badge pass">Цена и параметры проверены</span>':""}${p.budget_status==="above"||p.over_budget?'<span class="badge fail">Выше бюджета</span>':""}</div><div class="product-cost"><div>${p.total===null?"Стоимость товаров без доставки":"Итого с доставкой"}<small>${state.job.request.quantity} ${html(state.job.request.unit||"шт")} ${p.shipping===null?"· доставка неизвестна":`· доставка ${html(money(p.shipping,p.currency))}`}</small></div><strong>${html(money(p.total??p.subtotal,p.currency))}</strong></div>${p.risks.length?`${state.layout==="cards"?`<details class="card-risks"><summary>Что уточнить · ${p.risks.length}</summary>`:""}<ul class="product-risks">${p.risks.map(r=>`<li>${html(r)}</li>`).join("")}</ul>${state.layout==="cards"?"</details>":""}`:""}<div class="product-actions"><label class="compare-label"><input type="checkbox" data-compare="${p.id}" ${state.selected.has(p.id)?"checked":""}>Сравнить</label><span class="price-caption">${p.as_of?'На '+html(date(p.as_of)):'Дата источника неизвестна'}</span>${url?`<a class="button secondary compact" href="${html(url)}" target="_blank" rel="noopener noreferrer">Карточка товара ↗</a>`:""}</div></div><details class="check-details"><summary>Проверка характеристик <span>${p.checks.length} параметров · раскрыть</span></summary><div class="check-list">${p.checks.length?p.checks.map(c=>`<div class="check-row"><div><strong>${html(c.key)}</strong><small>Требуется: ${html(c.expected)}</small></div><div>${html(c.actual??"Не указано")}<small>${html(c.reason)}</small></div><span class="check-status ${c.status}" title="${labels[c.status]}">${symbols[c.status]}</span></div>`).join(""):'<p class="field-help">Добавьте модель или характеристики и повторите поиск.</p>'}</div></details></article>`;
}
function updateCompareBar() {
  $("#compare-bar").hidden = !state.selected.size || $("#view-search").hidden;
  $("#compare-count").textContent = `Выбрано: ${state.selected.size} / 4`;
  $("#compare-open").disabled = state.selected.size < 2;
}
function compare() {
  const products = state.job.products.filter(p=>state.selected.has(p.id));
  const rows = [
    ["Источник",p=>html(p.source)], ["Цена за единицу",p=>html(money(p.price,p.currency))],
    ["Доставка за заказ",p=>html(money(p.shipping,p.currency))], ["Стоимость партии с доставкой",p=>html(money(p.total,p.currency))],
    ["Соответствие ТЗ",p=>`<span class="${p.technical}">${labels[p.technical]}</span>`],
  ];
  const keys = [...new Set(products.flatMap(p=>p.checks.map(c=>c.key)))];
  for (const key of keys) rows.push([key,p=>{const c=p.checks.find(c=>c.key===key);return c?`<span class="${c.status}">${symbols[c.status]} ${html(c.actual??"Не указано")}</span><br><small>${html(c.expected)}</small>`:"Не указано";}]);
  rows.push(["Что уточнить",p=>p.risks.length?p.risks.map(html).join("<br>"):"Цена и параметры проверены источника"]);
  $("#comparison").innerHTML = `<table><thead><tr><th>Параметр</th>${products.map(p=>`<th>${html(p.title)}</th>`).join("")}</tr></thead><tbody>${rows.map(([key,render])=>`<tr><td>${html(key)}</td>${products.map(p=>`<td>${render(p)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  $("#compare-dialog").showModal();
}
async function loadHistory(countOnly=false) {
  try {
    const entries = await api("/api/history");
    $("#history-count").textContent = entries.length || "";
    if(countOnly)return;
    $("#history-list").innerHTML = entries.length ? entries.map(j=>`<article class="panel history-card"><div><h3>${html(j.request.query)} ${j.request.demo?'<span class="badge unknown">Демонстрация</span>':""}</h3><p>${html(date(j.created_at))} · ${j.request.quantity} ${html(j.request.unit||"шт")} · ${html(j.request.city)} · ${j.count} предложений ${j.state==="cancelled"?"· остановлен":j.state==="error"?"· ошибка":""}</p></div><div class="history-actions"><button class="button secondary compact" data-history="${j.id}">Результаты</button><button class="button primary compact" data-repeat="${j.id}">Повторить поиск</button></div></article>`).join("") : '<div class="panel no-results"><h3>Здесь будут ваши поиски</h3><p>Завершённые подборки сохраняются автоматически.</p><button class="button secondary" data-action="search">Начать подбор</button></div>';
  } catch(error) {toast(error.message,true);}
}
async function openHistory(id, repeat=false) {
  if(state.running)return toast("Дождитесь текущего поиска или остановите его.");
  try{
    const job=await api("/api/jobs/"+id);
    fillForm(job.request);
    showView("search");
    if(repeat){
      if(job.request.demo){$$("input[name=source]").forEach(el=>el.checked=true);$("#use-catalog").checked=true;updateSelectedCount();}
      toast("Условия загружены. Проверьте их и нажмите «Найти предложения».");
      return;
    }
    state.job=job;state.selected.clear();state.filter="all";
    $$("[data-filter]").forEach(el=>el.classList.toggle("active",el.dataset.filter==="all"));
    updateCompareBar();renderResults();renderSources(job);
    localStorage.setItem("tenderscout-last-job",id);
  }catch(error){toast(error.message,true);}
}
async function loadCatalog(){try{state.batches=await api("/api/catalog");renderCatalog();}catch(error){toast(error.message,true);}}
function renderCatalog(){
  const total=state.batches.reduce((n,b)=>n+b.count,0);
  $("#catalog-count").textContent=state.batches.length||"";
  $("#catalog-total").textContent=`${state.batches.length} файлов · ${total} товаров`;
  $("#catalog-list").innerHTML=state.batches.length?state.batches.map(b=>`<div class="panel catalog-card"><div><strong>${html(b.name)}</strong><p>${b.count} товаров · включены в локальный поиск</p></div><button class="text-btn delete-btn" data-delete-batch="${html(b.name)}">Удалить</button></div>`).join(""):'<div class="panel no-results"><h3>Прайсы ещё не загружены</h3><p>Добавьте файл поставщика, чтобы искать товары даже без доступа к сайтам.</p></div>';
}
async function importFile(file){
  if(!file)return;
  if(file.size>6*1024*1024)return toast("Файл должен быть не больше 6 МБ",true);
  $("#import-message").textContent="Читаем и проверяем файл…";
  $("#file-input").disabled=true;
  try{
    const bytes=new Uint8Array(await file.arrayBuffer());let text="";
    for(let i=0;i<bytes.length;i+=0x8000)text+=String.fromCharCode(...bytes.subarray(i,i+0x8000));
    const result=await api("/api/import",{filename:file.name,data:btoa(text)});
    state.batches=result.batches;renderCatalog();
    $("#import-message").textContent=`Добавлено товаров: ${result.count}. ${result.warnings.join(". ")}`;
    toast(`Прайс загружен: ${result.count} товаров.`);
  }catch(error){$("#import-message").textContent=error.message;toast(error.message,true);}
  finally{$("#file-input").disabled=false;$("#file-input").value="";}
}
async function init(){
  try{
    state.config=await api("/api/config");state.batches=state.config.catalog;
    $("#app-version").textContent="v"+state.config.version;
    $("#startup-notice").hidden=!state.config.startup_notice;
    $("#startup-notice").textContent=state.config.startup_notice||"";
    sourceOptions();renderCatalog();loadHistory(true);renderPortals();loadLots(true);
    const requestedId=new URLSearchParams(location.search).get("job");
    const id=/^[a-f0-9]{32}$/.test(requestedId||"")?requestedId:localStorage.getItem("tenderscout-last-job");
    if(id)localStorage.setItem("tenderscout-last-job",id);
    if(id){try{const job=await api("/api/jobs/"+encodeURIComponent(id));state.job=job;fillForm(job.request);if(job.state==="running"){setRunning(true);$("#empty-state").hidden=true;poll(id);}else{renderResults();renderSources(job);}}catch{localStorage.removeItem("tenderscout-last-job");}}
    const requestedView=new URLSearchParams(location.search).get("view");
    if(["search","catalog","lots","history","help"].includes(requestedView))showView(requestedView);
  }catch(error){toast("Не удалось подключиться к программе. Перезапустите TenderScout KZ.",true);}
}

document.addEventListener("click",async(event)=>{
  const view=event.target.closest("[data-view]");if(view)showView(view.dataset.view);
  const action=event.target.closest("[data-action]");if(action)showView(action.dataset.action);
  const filter=event.target.closest("[data-filter]");if(filter){state.filter=filter.dataset.filter;$$("[data-filter]").forEach(el=>el.classList.toggle("active",el===filter));renderResults();}
  const history=event.target.closest("[data-history]");if(history)openHistory(history.dataset.history);
  const repeat=event.target.closest("[data-repeat]");if(repeat)openHistory(repeat.dataset.repeat,true);
  const del=event.target.closest("[data-delete-batch]");if(del && confirm(`Удалить прайс «${del.dataset.deleteBatch}» из программы? Исходный файл сохранится.`)){try{const r=await api("/api/catalog/delete",{name:del.dataset.deleteBatch});state.batches=r.batches;renderCatalog();toast("Прайс удалён из локального каталога.");}catch(error){toast(error.message,true);}}
});
$("#search-form").addEventListener("submit",e=>{e.preventDefault();startSearch(requestData());});
$("#repeat-updated-search").addEventListener("click",()=>{if(state.job)startSearch({...state.job.request,demo:false});});
$("#source-options").addEventListener("change",updateSelectedCount);
$("#select-all").addEventListener("click",()=>{$$("input[name=source]").forEach(el=>el.checked=true);updateSelectedCount();});
$("#select-none").addEventListener("click",()=>{$$("input[name=source]").forEach(el=>el.checked=false);updateSelectedCount();});
$("#demo-btn").addEventListener("click",()=>{fillForm(state.config.demo);startSearch({...state.config.demo});});
$("#cancel-btn").addEventListener("click",async()=>{try{await api("/api/cancel",{id:state.job.id});$("#cancel-btn").disabled=true;$("#cancel-btn").textContent="Останавливаем…";$("#progress-title").textContent="Завершаем текущие запросы…";}catch(error){toast(error.message,true);}});
$("#preset").addEventListener("change",e=>{const presets={paper:["Бумага A4","Формат = A4\nПлотность >= 80 г/м2\nЛистов в пачке >= 500"],laptop:["Ноутбук","Оперативная память >= 16 ГБ\nНакопитель >= 512 ГБ\nДиагональ >= 15.6 дюймов"],drill:["Дрель","Мощность >= 500 Вт\nВес <= 2 кг"],custom:["",""]};const p=presets[e.target.value];if(p){$("#requirements").value=p[1];if(!$("#query").value)$("#query").value=p[0];}e.target.value="";});
$("#sort").addEventListener("change",e=>{state.sort=e.target.value;renderResults();});
$("#results").addEventListener("change",e=>{const id=e.target.dataset.compare;if(!id)return;if(e.target.checked){if(state.selected.size>=4){e.target.checked=false;return toast("Одновременно можно сравнить до 4 товаров.");}state.selected.add(id);}else state.selected.delete(id);updateCompareBar();});
$("#compare-open").addEventListener("click",compare);
$("#compare-clear").addEventListener("click",()=>{state.selected.clear();updateCompareBar();renderResults();});
$("#compare-close").addEventListener("click",()=>$("#compare-dialog").close());
$("#file-input").addEventListener("change",e=>importFile(e.target.files[0]));
$("#exit-btn").addEventListener("click",async()=>{if(!confirm("Завершить работу TenderScout? Для нового запуска откройте программу снова."))return;try{await api("/api/shutdown",{});clearTimeout(state.pollTimer);toast("Программа остановлена. Эту вкладку можно закрыть.");$("#search-btn").disabled=true;$("#demo-btn").disabled=true;}catch(error){toast(error.message,true);}});

const lotFields=["id","title","query","source_url","source_file","status","raw_spec","tender_number","lot_number","customer","enstru","quantity","unit","budget","budget_vat","city","deadline","delivery_term","payment_terms","model","warranty","requirements","documents","notes"];
const lotStatus={draft:"Новый",research:"Подбор товара",ready:"Подготовлено",archive:"Архив"};
const lotControl=key=>$("#lot-"+key.replaceAll("_","-"));
function kzDate(value){return new Intl.DateTimeFormat("ru-RU",{timeZone:"Asia/Almaty",day:"2-digit",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit"}).format(new Date(value))+" (КЗ)";}
function dateInputKz(value){if(!value)return "";const d=new Date(new Date(value).getTime()+5*3600000);return d.toISOString().slice(0,16);}
function updateLotContext(){
  $("#active-lot-banner").hidden=!state.activeLot;
  $("#active-lot-title").textContent=state.activeLot?`Подбор для лота: ${state.activeLot.title}`:"";
}
function renderPortals(){
  $("#portal-directory").innerHTML=(state.config.portals||[]).map(p=>`<a class="panel portal-card" href="${html(safeUrl(p.url))}" target="_blank" rel="noopener noreferrer"><span>${html(p.kind)}</span><strong>${html(p.name)}</strong><p>${html(p.description)}</p><small>Открыть площадку</small></a>`).join("");
}
async function loadLots(countOnly=false){
  try{state.lots=await api("/api/lots");$("#lots-count").textContent=state.lots.length||"";if(!countOnly)renderLots();}catch(error){toast(error.message,true);}
}
function renderLots(){
  const query=$("#lot-search").value.trim().toLowerCase(),filter=$("#lot-filter").value;
  const lots=state.lots.filter(l=>(filter==="all"||l.status===filter)&&(!query||[l.title,l.lot_number,l.tender_number,l.enstru,l.customer].join(" ").toLowerCase().includes(query)));
  $("#lot-list").innerHTML=lots.length?lots.map(l=>{
    const expired=l.deadline&&new Date(l.deadline)<new Date();
    const selected=l.selection?.product;
    return `<article class="panel lot-card"><div class="lot-card-top"><div><div class="source-label">${html(l.tender_number?`Закупка № ${l.tender_number}`:"Номер закупки не указан")} ${l.lot_number?`· лот ${html(l.lot_number)}`:""}</div><h2>${html(l.title)}</h2><p>${html(l.customer||"Заказчик не указан")}</p></div><span class="badge ${l.status==="ready"?"pass":"neutral"}">${lotStatus[l.status]}</span></div><div class="lot-metrics"><div><small>Объём закупки</small><strong>${html(l.quantity)} ${html(l.unit)}</strong></div><div><small>Бюджет лота</small><strong>${html(money(l.budget))}</strong><small>${{included:"С НДС",excluded:"Без НДС",unspecified:"НДС не уточнён"}[l.budget_vat]}</small></div><div><small>Подача заявок до</small><strong class="${expired?"deadline-expired":""}">${l.deadline?html(kzDate(l.deadline)):"Не указано"}</strong>${expired?'<small class="deadline-expired">Указанный срок истёк</small>':""}</div></div><div class="lot-details-line">${html(l.city)} ${l.enstru?`· ЕНС ТРУ ${html(l.enstru)}`:""}${l.delivery_term?` · Поставка: ${html(l.delivery_term)}`:""}</div>${selected?`<div class="lot-selection"><strong>Выбран: ${html(selected.title)}</strong><span>${html(money(selected.total,selected.currency))} · ${selected.confirmed?"Цена и параметры проверены":"Есть условия для уточнения"}</span></div>`:'<p class="field-help">Предложение ещё не выбрано. Запустите подбор и сохраните подходящий товар в лот.</p>'}<div class="lot-actions"><button class="button primary compact" data-lot-search="${l.id}">Подобрать товар</button><button class="button secondary compact" data-lot-edit="${l.id}">Карточка и ТЗ</button>${l.last_job_id?`<button class="button secondary compact" data-history="${l.last_job_id}">Результаты поиска</button>`:""}<a class="button secondary compact" href="/api/lot-export?id=${l.id}">Отчёт по лоту</a>${safeUrl(l.source_url)?`<a class="text-btn" href="${html(l.source_url)}" target="_blank" rel="noopener noreferrer">Первоисточник</a>`:""}<button class="text-btn delete-btn" data-lot-delete="${l.id}">Удалить</button></div></article>`;
  }).join(""):'<div class="panel no-results"><h3>Сохраните первый лот</h3><p>Добавьте номер закупки, количество, бюджет и ТЗ. Лоты одного объявления можно сохранять отдельно под общим номером закупки.</p><button class="button secondary" data-new-lot>Добавить лот</button></div>';
}
function editLot(lot=null){
  resetIntake();
  $("#lot-form").reset();
  for(const key of lotFields)lotControl(key).value=lot?.[key]??({status:"draft",quantity:1,unit:"шт",city:"Алматы",budget_vat:"unspecified"}[key]??"");
  $("#lot-deadline").value=dateInputKz(lot?.deadline);
  $("#lot-dialog-title").textContent=lot?"Карточка лота":"Новый лот";
  $("#extraction-notice").hidden=true;
  $("#raw-spec-details").open=false;
  $("#lot-dialog").showModal();
}
function readLotForm(){const lot={};for(const key of lotFields)lot[key]=lotControl(key).value;return lot;}
$("#new-lot-btn").addEventListener("click",()=>editLot());
$("#lot-close").addEventListener("click",()=>$("#lot-dialog").close());
$("#lot-cancel").addEventListener("click",()=>$("#lot-dialog").close());
$("#lot-search").addEventListener("input",renderLots);
$("#lot-filter").addEventListener("change",renderLots);
$("#unlink-lot").addEventListener("click",()=>{state.activeLot=null;updateLotContext();toast("Новый поиск не будет привязан к лоту.");});
document.addEventListener("click",async event=>{
  const newButton=event.target.closest("[data-new-lot]");if(newButton)editLot();
  const edit=event.target.closest("[data-lot-edit]");if(edit)editLot(state.lots.find(l=>l.id===edit.dataset.lotEdit));
  const search=event.target.closest("[data-lot-search]");if(search){
    if(state.running)return toast("Дождитесь текущего поиска или остановите его.");
    const lot=state.lots.find(l=>l.id===search.dataset.lotSearch);
    fillForm({...lot,lot_id:lot.id,lot_title:lot.title,sources:state.config.sources.map(s=>s.id),use_catalog:true,links:""});
    showView("search");toast("Условия лота загружены. Выберите источники и нажмите «Найти предложения».");
  }
  const del=event.target.closest("[data-lot-delete]");if(del&&confirm("Удалить рабочую карточку лота? История поисков сохранится.")){try{await api("/api/lots/delete",{id:del.dataset.lotDelete});if(state.activeLot?.id===del.dataset.lotDelete){state.activeLot=null;updateLotContext();}await loadLots();}catch(error){toast(error.message,true);}}
  const choose=event.target.closest("[data-choose-product]");if(choose){try{await api("/api/lots/choose",{lot_id:state.job.request.lot_id,job_id:state.job.id,product_id:choose.dataset.chooseProduct});toast("Предложение сохранено в карточке лота. Неизвестные условия остаются помеченными для проверки.");loadLots(true);}catch(error){toast(error.message,true);}}
});
init();
