"use strict";
const U={run:null,job:null,sellers:null,lot:null,chosen:'',query:'',view:'grid',sort:'fit',tab:'offers',limit:12,
 lotLimit:8,filter:'all',session:0,batch:0,busy:false,webBusy:false,errors:{},form:{},orders:[],fromOrder:false};
const paths={
 hunt:'M16 16l5 5M18 10A8 8 0 1 1 2 10a8 8 0 1 1 16 0',
 overview:'M3 19V5h7l2 3h9v11H3Z M3 11h18',
 suppliers:'M15 20v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2M12 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0M16 4a3.5 3.5 0 0 1 0 7M17 14c3 0 5 2 5 6',
 tenders:'M2 12h5l3-8 4 16 3-8h5',economy:'M4 21V12h3v9zM11 21V7h3v14zM18 21V3h3v18z',
 documents:'M6 2h8l5 5v15H6zM14 2v6h5M9 12h7M9 16h5',operations:'M3 3h7v7H3ZM14 3h7v7h-7ZM3 14h7v7H3ZM14 14h7v7h-7Z',
 company:'M4 21V3h11v18M15 9h5v12M2 21h20M8 7h3M8 11h3M8 15h3',
 settings:'M8 3v5m0 8v5M4 8h8v8H4ZM16 3v10m0 5v3M13 13h7v5h-7Z',
 activity:'M9 4h6v3H9zM9 5H5v16h14V5h-4m-7 9 3 3 5-6',
 arrow:'M4 12h16m-6-6 6 6-6 6',out:'M7 17 18 6M8 6h10v10',refresh:'M21 4v6h-6M3 20v-6h6M20 10a8 8 0 0 0-15-2M4 14a8 8 0 0 0 15 2',
 import:'M12 16V2m-5 5 5-5 5 5M4 14v7h16v-7',list:'M3 5h2M3 12h2M3 19h2M9 5h12M9 12h12M9 19h12',
 close:'M6 6l12 12M6 18 18 6',filter:'M3 6h5m4 0h9M3 18h10m4 0h4M8 4h4v4H8zM13 16h4v4h-4z',time:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',
 box:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7 5l9 5',
 furniture:'M4 13V7a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v6M4 11a2 2 0 0 0-2 2v5h20v-5a2 2 0 1 0-4 0v1H6v-1a2 2 0 0 0-2-2M5 18v3m14-3v3',
 computers:'M3 4h18v13H3zM3 14h18m-9 3v3m-5 0h10',
 office:'M5 9V3h13v18H5V9ZM2 7h5m-5 5h5m-5 5h5m4-10h4m-4 4h3',
 cleaning:'M7 3h10l4 3-3 2-4-2H7ZM10 6v4l-4 6v5h11V11l-4-5M7 15h10',
 tools:'M3 9h18v11H3zM8 9V5h8v4M3 14h18m-10-2h2v4h-2z',
 construction:'M2 7h10v5H2zm10 0h10v5H12ZM2 12h5v5H2zm5 0h10v5H7zm10 0h5v5h-5Z',
 electric:'M10 17h4m-4 4h4M9 17c0-4-4-4-4-9a7 7 0 1 1 14 0c0 5-4 5-4 9',
 appliances:'M5 3h14v18H5zM5 8h14M8 5.5h2M16 14a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
 textile:'M8 3a4 4 0 0 0 8 0l6 4-3 5-2-1v10H7V11l-2 1-3-5z',
 food:'M12 8C6 4 2 8 4 15c2 6 4 7 8 5 4 2 6 1 8-5 2-7-2-11-8-7ZM12 8Q12 2 7 2M12 7l5-4',
 auto:'M4 11l3-7h10l3 7M2 11h20v7H2zM5 18v3m14-3v3M6 14h2m8 0h2',all:'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z'
};
function ico(name,size=18){return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.75"><path d="${paths[name]||paths.box}"/></svg>`}
$$('.rail [data-tab]').forEach(b=>b.insertAdjacentHTML('afterbegin',ico(b.dataset.tab,19)));
$('#refresh').innerHTML=ico('refresh');
$('[data-u=import]').insertAdjacentHTML('afterbegin',ico('import',16));
const units=Object.fromEntries(['шт','комплект','упаковка','пачка','кг','л','м','м²','рулон'].map(x=>[x,x]));
const umoney=n=>n?money(Number(n)):'Бюджет не указан';
const shortDate=s=>s&&Number.isFinite(Date.parse(s))?new Date(s.replace(' ','T')).toLocaleDateString('ru-RU',{day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Almaty'}):'';
const action=(a,t,key='',c='')=>`<button type="button" data-u="${a}" data-key="${h(key)}" class="${c||'flat'}">${t}</button>`;
const ext=(url,label,c='')=>/^https?:\/\//i.test(url||'')?`<a class="${c}" href="${h(url)}" target="_blank" rel="noopener noreferrer">${h(label)}${ico('out',14)}</a>`:'';
const choices=(name,items,checked)=>items.map(x=>`<label class="opt"><input type="checkbox" name="${name}" value="${h(x.id)}" ${checked.includes(x.id)?'checked':''}>${h(x.name)}</label>`).join('');
const portals=()=>[...S.data.hunt_sources,...S.data.feeds.filter(f=>f.dataset!=='awards'&&f.url&&f.enabled)];
const availableOrders=()=>U.orders.length?U.orders:S.data.tenders.filter(t=>t.provider==='omarket');
const isActive=()=>['queued','running'].includes(U.run?.state);
const catNames={furniture:'Мебель',computers:'Компьютеры',office:'Канцтовары',cleaning:'Хозтовары',tools:'Инструменты',construction:'Стройматериалы',electric:'Электрика',appliances:'Бытовая техника',textile:'Текстиль',food:'Продукты',auto:'Автотовары',all:'Все категории'};
function autoSearch(){
 const v=U.form,categories=Object.fromEntries(Object.entries(S.data.categories).map(([k,x])=>[k,k==='all'?'Все категории':x.name]));
 if(!U.initialized){
  U.initialized=true;
  try{U.view=localStorage.getItem('ts-grid4')||'grid'}catch{}
  const last=S.data.hunts.find(r=>['queued','running'].includes(r.state));
  if(last)queueMicrotask(()=>resume(last.id));
 }
 return `<section class="finder">
 <form id="hunt-form">
  <div class="search-line"><label class="search-box">${ico('hunt',22)}<input aria-label="Название товара, модель или ссылка на тендер" name="query" type="search" maxlength="2000" value="${h(v.query||'')}" placeholder="Товар, модель или ссылка на тендер" autocomplete="off"></label>
  <button class="btn primary go" type="submit">Найти ${ico('arrow',19)}</button></div>
  <div class="line-filters">
   ${select('category','Категория',v.category||'all',categories)}
   ${input('max_budget','Бюджет лота до, ₸',v.max_budget||'','number','min="0.01" step="any" placeholder="Без ограничения"')}
   ${input('region','Место поставки',v.region||'','text','placeholder="Весь Казахстан" maxlength="100"')}
   <button type="button" data-u="filters" class="btn secondary" aria-expanded="false">${ico('filter')} Фильтры</button>
  </div>
  <details id="more-filters" ${v.open?'open':''}><summary>Дополнительные фильтры</summary>
   <div class="fields4">${input('min_budget','Бюджет от, ₸',v.min_budget||'','number','min="0" step="any"') }${input('codes','Коды ЕНСТРУ',v.codes||'') }${input('exclude','Стоп-слова через запятую',v.exclude||'') }${input('model','Точная модель',v.model||'')}</div>
   <div class="fields4">${input('quantity','Количество',v.quantity||1,'number','min="0.001" step="any"') }${select('unit','Единица',v.unit||'шт',units)}${input('pages_per_query','Страниц на запрос',v.pages_per_query||1,'number','min="1" max="10"') }${input('max_details','Проверить карточек',v.max_details??3,'number','min="0" max="100"')}</div>
   ${area('requirements','Характеристики для проверки, по одной в строке',v.requirements||'')}
   <h3>Тендеры</h3><div class="pick">${choices('hunt_source',portals(),v.sources||S.data.hunt_sources.map(s=>s.id))}</div>
   <h3>Товары</h3><div class="pick">${choices('shop',S.data.sources,v.shops||S.data.settings.sources)}</div>
   <div class="pick pref">${check('active_only','Только активные',v.active_only!==false)}${check('web','Искать поставщиков',v.web??S.data.settings.discover_suppliers!==false)}${check('scheduled','Повторять каждый час',!!v.scheduled)}</div>
  </details>
  <div class="finder-foot"><div class="market-names">${S.data.hunt_sources.map(p=>ext(p.url,p.name)).join('')}${action('omarket','Из кабинета '+ico('import',13))}</div>
   ${action('prices',ico('import',14)+' Прайс-лист')}</div>
 </form></section><div id="hub">${content4()}</div>`
}
function readForm(){
 const f=$('#hunt-form'),d=new FormData(f),v=Object.fromEntries(d);
 for(const key of ['web','active_only','scheduled'])v[key]=d.has(key);
 return {...v,query:v.query.trim(),shops:d.getAll('shop'),sources:d.getAll('hunt_source'),open:$('#more-filters').open}
}
function startView(){
 const rows=S.data.hunts.slice(0,5);
 return `<section class="start"><div class="wide-title"><h2>Поиск по категории</h2></div>
 <div class="cat-grid">${Object.entries(catNames).map(([key,name])=>action('category',`<span class="tint">${ico(key,22)}</span>${name}${ico('arrow',16)}`,key,'category')).join('')}</div></section>
 <div class="wide-title"><h2>${rows.length?'Недавние поиски':'Быстрый доступ'}</h2>${rows.length?action('saved','Все поиски '+ico('arrow',14)):''}</div>
 ${rows.length?`<section class="history4">${rows.map(r=>action('resume',`${ico('time')}<strong>${h(r.spec.name)}</strong><span>${r.spec.max_budget>=1e12?'Без лимита':'до '+money(r.spec.max_budget)}</span><span>${h(shortDate(r.started_at))}</span>${ico('arrow',16)}`,r.id,'history-row')).join('')}</section>`:
 `<div class="quick-links">${action('paste',ico('documents')+' Вставить текст ТЗ') }${action('omarket',ico('overview')+' Предзаказы OMarket') }<a href="/?view=lots">Мои документы ${ico('out',15)}</a><a href="/api/browser-helper">Помощник браузера ${ico('out',15)}</a></div>`}`
}
function content4(){
 if(!U.started)return startView();
 const running=U.batchBusy||isActive()||U.job?.state==='running'||U.webBusy||U.busy;
 return `<div class="result-head"><div class="wide-title"><h2>${h(U.query||'Все категории')}</h2>${running?'<span role="status" class="live"><i></i>Идёт поиск</span>':''}</div>
 <div class="row-actions">${running?action('cancel','Остановить'):''}${U.run?.id?action('schedule',ico('time',15)+(U.run.spec.scheduled?' Каждый час ✓':' Автопоиск')):''}${action('status','Источники') }${action('reset','Новый поиск')}</div></div>
 ${Object.values(U.errors).map(e=>notice(e,'warn')).join('')}
 <section class="lanes"><div id="lot-lane">${lotLane()}</div><div id="right-lane">${rightLane()}</div></section>`
}
function filteredLots(){
 let rows=(U.fromOrder?availableOrders():U.run?.items||[]).filter(x=>x.search_verdict!=='excluded');
 if(U.filter==='match')rows=rows.filter(x=>x.search_verdict==='match');
 return rows.slice().sort((a,b)=>Number(b.search_verdict==='match')-Number(a.search_verdict==='match')||(a.budget||Infinity)-(b.budget||Infinity));
}
function lotLane(){
 const rows=filteredLots(),r=U.run;
 return `<div class="lane-top"><h2>${U.fromOrder?'OMarket':'Тендеры'} <b>${rows.length}</b></h2>
 ${r?action('lotfilter',U.filter==='all'?'По фильтру':'Показать все'):''}</div>
 <div class="stack">${rows.slice(0,U.lotLimit).map(x=>`<article class="lot4 ${U.chosen===x.id?'selected':''}">
 <div class="lot-meta"><span>${h(x.source)}</span><small>№ ${h(x.lot_number||'—')}</small></div>
 <h3>${h(x.title)}</h3><div class="lot-price">${umoney(x.budget)} ${x.quantity?`<small>· ${fmt(x.quantity)} ${h(x.unit||'ед.')}</small>`:''}</div>
 ${x.city||x.deadline?`<p>${[x.city,x.deadline?'до '+shortDate(x.deadline):''].filter(Boolean).map(h).join(' · ')}</p>`:''}
 ${x.raw_spec?`<p class="limit2">${h(x.raw_spec.slice(0,230))}</p>`:''}
 ${x.search_verdict==='review'?`<small class="amber">${h(x.search_reason)}</small>`:''}
 <div class="lot-actions">${action('pick',U.picking===x.id?'Читаем лот и ТЗ…':U.chosen===x.id?'Товары лота ✓':'Подобрать товары '+ico('arrow',15),x.id,'pick-lot')}${ext(x.url,'Лот')}</div>
 </article>`).join('')||empty4(isActive()||U.busy?'Загружаем лоты…':r?.state==='unavailable'?'Площадки не ответили. Откройте «Источники».':r?'Подходящих лотов пока нет. Измените фильтры или проверьте источники.':'Выберите категорию или введите запрос.') }
 ${rows.length>U.lotLimit?action('morelots','Ещё лоты','','btn secondary'):''}</div>`;
}
const empty4=t=>`<div class="void4">${h(t)}</div>`;


function products4(){
 const map=new Map();
 for(const x of ([...(U.job?.products||[]),...(U.local||[])])){
  const key=x.id;
  if(!map.has(key)||(x.stock!=null&&map.get(key).stock==null)||(!map.get(key).seller&&x.seller))map.set(key,x);
 }
 const list=Array.from(map.values());
 if(U.sort==='price')list.sort((a,b)=>Number(!a.currency_ok)-Number(!b.currency_ok)||(a.price||Infinity)-(b.price||Infinity));
 if(U.sort==='stock')return list.filter(x=>!x.blocked_reason&&x.freshness==='pass'&&!x.stock_conflict&&x.available!==false&&x.stock!=null&&x.stock>=U.job.request.quantity&&x.unit===U.job.request.unit);if(U.sort==='budget')return list.filter(x=>x.currency_ok&&x.budget_status!=='above'&&x.subtotal&&(!U.job.request.budget||x.subtotal<=U.job.request.budget));
 return list;
}
function sellers4(){
 const map=new Map();
 for(const s of U.sellers?.results||[])map.set(s.name.toLowerCase(),s);
 for(const p of [...(U.job?.products||[]),...(U.local||[])]){
  const seller=p.seller||(['Alser','Technodom','Mechta','Sulpak'].includes(p.source)?p.source:'');
  if(seller&&!map.has(seller.toLowerCase()))map.set(seller.toLowerCase(),{name:seller,url:p.seller_url||p.url,origin:p.source,notes:p.title,email:p.email||'',phone:p.phone||'',kind:'wholesale',verification:'unverified'});
  else if(seller){
   const existing=map.get(seller.toLowerCase());
   if(existing?.url && [p.url,p.seller_url].includes(existing.url)){
    if(!existing.email&&p.email)existing.email=p.email;
    if(!existing.phone&&p.phone)existing.phone=p.phone;
   }
  }
 }
 return [...map.values()];
}
function offer4(p){
 const amt=p.price?`${p.price_kind==='from'?'от ':''}${fmt(p.price)} ${h(p.currency==='KZT'?'₸':p.currency||'· валюта не указана')}`:'Цена по запросу';
 const status=p.unit_ok===false?'Другая единица':p.available===false?'Нет в наличии':p.technical==='fail'?'Расхождение с ТЗ':p.budget_status==='above'?'Выше бюджета':p.freshness==='fail'?'Устаревшая цена':p.blocked_reason?'Нужны данные':p.incomplete_spec?'ТЗ неполное':p.freshness!=='pass'?'Уточнить дату':p.confirmed?'Подтверждено':p.eligible?'Параметры совпали':'Сверить условия';
 return `<article class="product4">
 <div class="product-photo">${p.image_url?`<img loading="lazy" decoding="async" referrerpolicy="no-referrer" alt="${h(p.title)}" src="${h(p.image_url)}">`:ico('box',36)}<span>${h(p.source)}</span></div>
 <div class="product-body"><div class="pro-price">${amt} <small>/ ${h(p.unit)}</small></div><h3 title="${h(p.title)}">${h(p.title)}</h3>
 ${p.stock!=null&&p.freshness==='pass'?'<small>Остаток · '+fmt(p.stock)+' '+h(p.unit)+'</small>':'<small>Остаток не подтверждён</small>'}${p.warehouse?'<small>Склад · '+h(p.warehouse)+'</small>':''}${p.as_of?'<small>Данные · '+h(date(p.as_of))+'</small>':''}${p.seller?`<p class="seller4">${h(p.seller)}</p>`:''}
 ${p.subtotal&&U.job.request.quantity!==1?`<div class="subtotal4">${fmt(U.job.request.quantity)} ${h(p.unit)} · ${money(p.subtotal)} без доставки</div>`:''}
 <button class="verify4 ${p.blocked_reason||p.technical==='fail'||p.budget_status==='above'||p.freshness==='fail'?'fail':p.eligible?'pass':''}" type="button" data-u="verify" data-key="${h(p.id)}">${status} ${ico('arrow',13)}</button>
 <div class="offer-links">${ext(p.url,'В магазин') }${U.lot&&!p.blocked_reason?action('choose',U.lot.selection?.product.id===p.id?'Выбрано ✓':'Выбрать',p.id,'pick-lot'):action('verify','Подробнее',p.id)}</div></div></article>`
}
function rightLane(){
 const list=products4(),sup=sellers4(),q=encodeURIComponent((U.job?.request?.query||U.lot?.query||U.query)+' поставщик Казахстан');
 const intro=U.lot?`<div class="lot-tag"><div><strong>${h(U.lot.title)}</strong><small>${fmt(U.lot.quantity)} ${h(U.lot.unit)} · ${umoney(U.lot.budget)} ${U.lot.city?'· '+h(U.lot.city):''}</small></div>${action('adjust','Уточнить') }${action('overview','Обзор '+ico('arrow',14))}</div>${S.context?.lot?.id===U.lot.id && !U.batchBusy && U.job?.state==='done'?decisionBox(S.context.report.decision,true):''}${(U.lot.document_warnings||[]).map(w=>notice(w,'warn')).join('')}${U.lot.document_warnings?.length?missingAttachment(U.lot):''}`:'';
 const head=`<div class="lane-top"><div class="sub-tabs">${action('offers','Товары <b>'+list.length+'</b>','',U.tab==='offers'?'on':'off') }${action('sellers','Поставщики <b>'+sup.length+'</b>','',U.tab==='sellers'?'on':'off')}</div>
 ${U.tab==='offers'?`<div class="switch4"><button type="button" title="Карточки" aria-label="Карточки" data-u="grid" class="${U.view==='grid'?'on':''}">${ico('operations',16)}</button><button type="button" title="Список" aria-label="Список" data-u="list" class="${U.view==='list'?'on':''}">${ico('list',16)}</button></div>`:''}</div>`;
 if(U.tab==='sellers')return head+intro+`<div class="web-tools">${action('web','Обновить поиск') }${action('directory','Справочник РК')}${ext('https://www.google.kz/search?q='+q,'Google') }${ext('https://yandex.kz/search/?text='+q,'Яндекс')}</div>
 ${U.webBusy?'<span class="live"><i></i>Ищем компании</span>':''}
 <div class="stack">${sup.map((s,i)=>`<article class="vendor"><div class="tile4">${h(s.name.slice(0,1))}</div><div><h3>${h(s.name)}</h3><p>${[s.origin,s.broad?'По категории':'',s.city,s.phone,s.email].filter(Boolean).map(h).join(' · ')}</p><small>${h(s.notes?.slice(0,160))}</small>
 <div class="offer-links">${ext(s.url,'Источник') }${s.website&&s.website!==s.url?ext(s.website,'Сайт компании'):''}${s.contact_sources?ext(Object.values(s.contact_sources)[0],'Источник контакта'):''}${s.partner_url?ext(s.partner_url,'Прайс / кабинет'):''}${action('vendor',s.verification==='saved'?'В базе':'Сохранить в базу',i)}</div></div></article>`).join('')||(!U.webBusy?empty4('Нет подтверждённых контактов по запросу. Проверьте источники или добавьте прайс-лист.'):'')}</div>`;
 if(!U.job)return head+intro+empty4(U.batchBusy?'Загружаем предложения…':'Выберите лот, чтобы найти товары и поставщиков по его условиям.');
 return head+intro+`<div class="pro-toolbar"><select id="sort4" aria-label="Сортировка предложений">${Object.entries({fit:'По соответствию',price:'Сначала дешевле',budget:'По цене в бюджете',stock:'Хватает на складе'}).map(([k,v])=>`<option value="${k}" ${U.sort===k?'selected':''}>${v}</option>`).join('')}</select>
 <a class="flat" href="/api/export?id=${h(U.job.id)}">Excel ${ico('out',14)}</a></div>
  ${browserLinks()}
 <div class="offers4 ${U.view==='list'?'as-list':''}">${list.slice(0,U.limit).map(offer4).join('')}</div>
 ${list.length>U.limit?action('more','Показать ещё','','btn secondary more4'):''}
 ${list.length?'':empty4(U.job.state==='running'?'Проверяем магазины…':'Нет подходящих цен. Откройте «Источники» для переноса из браузера или добавьте прайс.')}
 <div class="web-tools">${action('status','Магазины · '+U.job.sources.length+' из '+U.job.total_sources)}<a href="/?job=${h(U.job.id)}" target="_blank">Сравнить товары ${ico('out',14)}</a><a href="/api/browser-helper">Помощник браузера</a></div>`
}
let prevContent='';
function update(force=false){
 if(S.tab!=='hunt'||!$('#hub'))return;
 const sig=JSON.stringify([U.busy,U.run?.updated_at,U.job?.state,U.job?.products?.length,U.job?.sources?.length,U.webBusy,U.batchBusy,U.errors]);
 if(!force&&sig===prevContent)return;
 if(!force&&$('#hub').contains(document.activeElement)&&document.activeElement.tagName==='SELECT')return;
 prevContent=sig;
 const hub=$('#hub');
 const html=content4();
 if(hub.innerHTML!==html)hub.innerHTML=html;
}
function missingAttachment(lot){
 const all=lot.attachments||[];
 return '<div class="web-tools">'+(all.length?all.map((a,i)=>ext(a.url,'Открыть ТЗ '+(i+1))+action('attachSpec','Загрузить файл '+(i+1),i,'btn secondary small')).join(''):ext(lot.source_url,'Открыть лот')+action('attachSpec','Загрузить ТЗ','','btn secondary small'))+'</div>';
}
function browserLinks(){
 const sources=U.job?.sources?.filter(x=>['ozon','wildberries'].includes(x.id)&&!x.count)||[];
 if(!sources.length)return '';
 const q=encodeURIComponent(U.job.request.query);
 return '<div class="web-tools"><span>Перенос из браузера</span>'+sources.map(x=>ext(x.id==='ozon'?'https://ozon.kz/search/?text='+q:'https://www.wildberries.kz/catalog/0/search.aspx?search='+q,x.name)).join('')+'<a href="/api/browser-helper">Скачать помощник 1.4</a></div>';
}
function statusModal(){
 const sourceRow=(name,info,url)=>`<div class="source4"><strong>${h(name)}</strong><span>${h(info)}</span>${ext(url,'Открыть')}</div>`;
 let content='<h3>Тендеры</h3>';
 for(const s of portals().filter(p=>(U.run?.spec.sources||U.form.sources||[]).includes(p.id))){
  const x=U.run?.sources[s.id];
  content+=sourceRow(s.name,x?.errors?.[0]||(x?`Получено строк · ${x.count}`:isActive()?'Поиск…':'Не проверено'),s.url);
 }
 content+=sourceRow('OMarket','Предзаказы из кабинета · '+availableOrders().length,'https://sell.omarket.kz/preorders');
 content+=action('omarket','Добавить предзаказы');
 if(U.run?.notices.length)content+=`<details><summary>Подробности</summary>${U.run.notices.map(x=>`<p>${h(x)}</p>`).join('')}</details>`;
 content+='<h3 class="form-section">Магазины</h3>';
 for(const s of S.data.sources.filter(p=>(U.job?.request?.previous_sources||U.job?.request?.sources||U.form.shops||[]).includes(p.id))){
  const x=U.job?.sources.find(x=>x.id===s.id);
  content+=sourceRow(s.name,x?.message||(U.job?.state==='running'?'Поиск…':'Не проверено'),x?.url||s.search.replace('{query}',encodeURIComponent(U.job?.request?.query||U.form.query||'')));
 }
 content+='<p><a href="/api/browser-helper">Скачать помощник браузера</a> · Распакуйте ZIP и загрузите папку BrowserHelper через раздел расширений Chrome или Edge в режиме разработчика. На странице магазина нажмите «Прочитать», проверьте цены и передайте товары.</p><h3>Веб-поиск</h3>';
 for(const s of U.sellers?.checks||[])content+=sourceRow(s.source,s.state==='limited'?'Выдача ограничена':'Найдено · '+s.count);
 if(U.sellers?.notices?.length)content+=notice(U.sellers.notices.join(' · '));
 viewDialog('Состояние источников',content);
}
function viewDialog(title,content){
 $('#editor-title').textContent=title;$('#editor-content').innerHTML=content;
 if(!$('#editor').open)$('#editor').showModal();
}
function verify(id){
 const p=products4().find(x=>x.id===id);if(!p)return;
 viewDialog(p.title,`<div class="wide-title"><h2>${h(p.source)}</h2>${ext(p.url,'Карточка товара')}</div>
 ${p.checks.map(c=>row(c.key||c.name||c.requirement||c.label,[c.expected,c.actual,c.reason].filter(Boolean).join(' · '),'',badge(c.status))).join('')}
 ${p.risks.map(x=>notice(x,'warn')).join('')}${Object.entries(p.specs||{}).map(([k,v])=>row(k,v)).join('')}
 ${p.blocked_reason?notice(p.blocked_reason,'warn'):U.lot?action('choose','Выбрать для лота',p.id,'btn primary'):''}`);
}
async function web4(query,lot,gen){
 if(!query)return;
 U.webBusy=true;update();
 try{
  const d=await post('web-search',{query,lot_id:lot?.id||''});
  if(gen===U.batch){U.sellers=d;S.discovery=d}
 }catch(e){if(gen===U.batch)U.errors.web=e.message}
 finally{if(gen===U.batch){U.webBusy=false;update(true)}}
}
function stopJob(){
 if(U.job?.state==='running')api('/api/cancel',{id:U.job.id}).catch(()=>{});
}
async function productsFor(lot=null,local=false){
 const v=U.form,query=lot?.query||v.query||v.model;
 if(!query)return;
 const gen=++U.batch;
 stopJob();U.local=[];U.lot=lot;U.job=null;U.tab='offers';U.limit=12;U.batchBusy=true;U.webBusy=false;
 delete U.errors.products;delete U.errors.web;
  if(lot){
   try{
    const check=await post('access',{lot_id:lot.id});
    if(gen!==U.batch)return;
    if(check.blocked){
     U.sellers=null;U.batchBusy=false;U.errors.products=check.message;update(true);
     await refresh();if(gen===U.batch)await switchTab('documents');return;
    }
   }catch(e){if(gen===U.batch){U.batchBusy=false;U.errors.products=e.message;update(true)}return}
  }
 if(!local){U.sellers=null;if(v.web!==false)web4(query,lot,gen)}
 update(true);
 try{
  const payload=lot?{query:lot.query,unit:lot.unit,quantity:lot.quantity,model:lot.model,budget:lot.budget,budget_vat:lot.budget_vat,city:lot.city,requirements:lot.requirements,lot_id:lot.id}:{query,quantity:v.quantity||1,unit:v.unit||'шт',budget:v.max_budget,city:v.region,requirements:v.requirements||'',model:v.model||''};
  const {id}=await api('/api/search',{...payload,sources:local?[]:(v.shops||S.data.settings.sources),demo:false,use_catalog:true});
  if(gen!==U.batch){await api('/api/cancel',{id});return}
  do{
   const job=await api('/api/jobs/'+id);
   if(gen!==U.batch)return;
   U.job=job;U.batchBusy=false;update();
   if(job.state!=='running'){if(job.error)throw Error(job.error);if(lot){const ctx=await api('/api/work/case?id='+encodeURIComponent(lot.id));if(gen===U.batch&&S.lot===lot.id)S.context=ctx;}break}
   await new Promise(resolve=>setTimeout(resolve,1000));
  }while(gen===U.batch)
 }catch(e){if(gen===U.batch)U.errors.products=e.message}
 finally{if(gen===U.batch){U.batchBusy=false;update(true)}}
}
async function watchRun(id,gen){
 while(gen===U.session&&isActive()){
  await new Promise(resolve=>setTimeout(resolve,1100));
  if(gen!==U.session)return;
  try{
   const run=await api('/api/work/hunt?id='+encodeURIComponent(id));
   if(gen!==U.session)return;
   U.run=run;update();
  }catch(e){U.errors.hunt=e.message;update();return}
 }
}
function reset4(){
 stopJob();U.session++;U.batch++;
 Object.assign(U,{started:false,local:[],job:null,sellers:null,run:null,chosen:'',lot:null,busy:false,batchBusy:false,webBusy:false,fromOrder:false,errors:{},filter:'all',limit:12,lotLimit:8});
}
async function launch(v){
 if(/^https?:\/\//i.test(v.query))return import4(v.query);
 if(v.query.length>250)throw Error('Сократите запрос до 250 символов или вставьте текст ТЗ через импорт.');
 if(v.category==='custom'&&!v.query)throw Error('Укажите название товара');
 if(!v.sources.length&&!v.query&&!v.model)throw Error('Выберите площадку или укажите товар');
 if(v.max_budget&&Number(v.min_budget)>Number(v.max_budget))throw Error('Минимальный бюджет выше максимального');
 reset4();U.form={...v,open:false};U.started=true;U.busy=true;U.tab='offers';U.query=v.query||v.model||S.data.categories[v.category].name;
 const gen=U.session;
 $('#more-filters').open=false;update(true);
 if(v.query||v.model)productsFor();
 try{
  if(v.sources.length){
   const run=await post('hunt/start',{...v,query:v.query||v.model||''});
   if(gen!==U.session)return;
   U.run=run;S.data.hunts.unshift(run);watchRun(run.id,gen);
  }
 }catch(e){if(gen===U.session)U.errors.hunt=e.message}
 finally{if(gen===U.session){U.busy=false;update(true)}}
}
async function resume(id){
 reset4();const gen=U.session;
 const r=await api('/api/work/hunt?id='+encodeURIComponent(id));
 if(!r.id||gen!==U.session)return;
 U.run=r;U.started=true;U.form={...r.spec,max_budget:r.spec.max_budget>=1e12?'':r.spec.max_budget};U.query=r.spec.name;
 render();watchRun(id,gen);
 if(r.spec.query)productsFor();
}


function startLot(lot){
 S.lot=lot.id;$('#active-lot').value=lot.id;
 U.started=true;U.chosen=lot.id;U.query=U.query||lot.title;
 productsFor(lot);
}
function editLot(row={},options={}){
 const v={...row};const id=options.id;
 const source=id?row.url:row.source_url;
 const title=v.title||v.query||'';
 const term=v.delivery_term||v.delivery_terms||'';
 modal('Условия лота',`${v.detail_error?notice(v.detail_error,'warn'):''}${v.conditions?.length?notice('Ограничения участия · '+v.conditions.join(', '),'warn'):''}${v.combined?notice('Объединённый предзаказ. Сверьте остальные позиции.','warn'):''}${ext(source,'Проверить оригинал')}
 <div class="grid">${input('title','Наименование',title,'text','required maxlength="250"') }${input('query','Запрос для поиска',v.query||title,'text','maxlength="250"')}
 ${input('quantity','Количество',v.quantity||'','number','required min=".001" step="any"') }${select('unit','Единица',v.unit||'',{'':'Выберите',...units})}
 ${input('budget','Бюджет лота, ₸',v.budget||'','number','min=".01" step="any"') }${input('city','Место поставки',v.city||'') }
 ${input('model','Точная модель',v.model||'') }${input('delivery_term','Срок поставки',term.slice(0,500))}</div>
 ${area('requirements','Характеристики',v.requirements||'')}
 ${v.raw_spec?`<details><summary>Исходный текст</summary><p class="original4">${h(v.raw_spec)}</p></details>`:''}`,async fields=>{
  if(!fields.unit)throw Error('Выберите единицу измерения по документу');
  fields.query=fields.query||fields.title;
  if($('#editor-form .primary'))$('#editor-form .primary').textContent='Читаем вложения…';
  const lot=id?await post('hunt/adopt',{id,run_id:U.run?.id,overrides:fields}):await api('/api/lots/save',{...v,...fields,status:'draft'});
  if(!id&&!v.id){reset4();U.query=lot.query;U.form={...U.form,query:lot.query}}
  startLot(lot);if(id)U.chosen=id;
 },'Подобрать товары');
}
async function pickLot(id){
 const gen=U.session;
 if(U.picking)return;
 U.picking=id;update(true);
 try{
  const payload={id,run_id:U.run?.id};
  const row=await post('hunt/detail',payload);
  if(gen!==U.session)return;
  if(!row.quantity||!units[row.unit]||row.detail_error||!row.budget||row.combined||row.conditions?.length){editLot(row,{id});return}
  const lot=await post('hunt/adopt',payload);
  if(gen!==U.session)return;
  startLot(lot);U.chosen=id;update(true);await refresh();
  if(innerWidth<930)$('#right-lane')?.scrollIntoView({behavior:'smooth'});
 }finally{U.picking='';update(true)}
}
function openDraft(d){
 if(d.lots?.length){
  U.draftLots=d.lots;
  viewDialog('Выберите лот',d.lots.map((x,i)=>action('draft',h(x.fields.lot_number||i+1)+' · '+h(x.fields.title||'Лот'),i,'btn secondary')).join(''));return;
 }
 editLot({...d.fields,requirements:d.requirements||d.fields.requirements||'',raw_spec:d.text||''});
}
function import4(url=''){
 viewDialog('Импорт лота',`<form id="read4">${input('url','Ссылка на тендер',url,'url','placeholder="https://"')}
  <label>PDF, Word, Excel или скриншот<input type="file" name="file" accept=".pdf,.docx,.xlsx,.txt,.png,.jpg,.jpeg"></label>
  ${area('text','Или вставьте текст спецификации')}
  <div id="read-error" class="error-text" role="alert"></div>
  <div class="form-actions">${action('manual','Заполнить вручную')}<button type="submit" class="btn primary">Разобрать лот</button></div></form>`);
 $('#read4').onsubmit=async e=>{
  e.stopPropagation();e.preventDefault();
  const f=e.target,b=f.querySelector('[type=submit]'),file=f.elements.file.files[0];
  b.disabled=true;b.textContent='Читаем…';
  try{
   const result=file?await api('/api/spec/extract',{filename:file.name,data:await encodeFile(file)}):
    f.elements.text.value.trim()?await api('/api/spec/extract',{text:f.elements.text.value}):await api('/api/tender/preview',{url:f.elements.url.value});
   if(!f.isConnected||!$('#editor').open)return;
   $('#editor').close();openDraft(result);
  }catch(err){if($('#read-error'))$('#read-error').textContent=err.message}
  finally{b.disabled=false;b.textContent='Разобрать лот'}
 };
 if(url)$('#read4').requestSubmit();
}
function omarket4(){
 $('#editor').close();
 modal('Предзаказы OMarket',`${ext('https://sell.omarket.kz/preorders','Открыть кабинет поставщика')}
 <p>Скопируйте видимые строки вместе с заголовками. Нужна колонка «Наименование товара». При наличии добавьте номер предзаказа, количество, единицу, сумму и место поставки.</p>
 ${area('text','Таблица из кабинета')}<label>Или файл CSV, XLSX<input type="file" name="file" accept=".xlsx,.csv,.tsv"></label>
 ${availableOrders().length?action('orders','Ранее загружено · '+availableOrders().length):''}`,async (v,f)=>{
  const file=f.elements.file.files[0];
  const r=await post('omarket',file?{filename:file.name,data:await encodeFile(file)}:{text:v.text});
  U.orders=r.items;showOrders();
 },'Показать предзаказы');
}
function showOrders(){
 reset4();U.started=U.fromOrder=true;U.query='Предзаказы';$('#editor').close();update(true);
}
async function includeCatalog(){
 if(!U.job&&!U.lot&&!U.form.query)return;
 if(!U.job){productsFor(U.lot);return}
 const job=U.job;
 const result=await api('/api/search',{...job.request,merge_job_id:job.state==="done"?job.id:null,sources:[],links:'',use_catalog:true});
 for(let n=0;n<25;n++){
  if(U.job?.id!==job.id)return;
  const local=await api('/api/jobs/'+result.id);
  if(local.state==='done'){
   if(job.state==='done'){
    U.job=local;U.localId='';U.local=[];
    if(U.lot&&U.lot.id===S.lot)S.context=await api('/api/work/case?id='+encodeURIComponent(S.lot));
   }else{U.localId=local.id;U.local=local.products}
   update(true);toast('Прайс добавлен в подбор');return;
  }
  await new Promise(resolve=>setTimeout(resolve,250));
 }
}
document.addEventListener('tenderscout-imported',()=>includeCatalog().catch(e=>toast(e.message,true)));
document.addEventListener('submit',e=>{
 if(e.target.id!=='hunt-form')return;
 e.preventDefault();launch(readForm()).catch(err=>toast(err.message,true));
});
document.addEventListener('change',e=>{
 if(e.target.id==='sort4'){U.sort=e.target.value;U.limit=12;update(true)}
});
document.addEventListener('error',e=>{
 if(e.target.matches?.('.product-photo img'))e.target.outerHTML=ico('box',36);
},true);
document.addEventListener('click',async e=>{
 const el=e.target.closest('[data-u]');if(!el)return;
 e.preventDefault();
 const a=el.dataset.u,k=el.dataset.key;
 el.disabled=true;
 try{
  if(a==='filters'){$('#more-filters').open=!$('#more-filters').open;el.setAttribute('aria-expanded',$('#more-filters').open);return}
  if(a==='category'){$('#hunt-form').elements.category.value=k;$('#hunt-form').requestSubmit();return}
  if(a==='offers'||a==='sellers')U.tab=a;
  if(a==='lotfilter')U.filter=U.filter==='match'?'all':'match';
  if(a==='morelots')U.lotLimit+=10;
  if(a==='more')U.limit+=12;
  if(a==='grid'||a==='list'){U.view=a;try{localStorage.setItem('ts-grid4',a)}catch{}}
  if(a==='directory'){
  viewDialog('Поставщики Казахстана','<div class="quick-links">'+S.data.resources.slice(0,5).map(r=>ext(r.url,r.name)).join('')+'</div><p>Компании из справочника. Статус дилера, наличие и сроки требуют подтверждения.</p>'+S.data.directory.map((s,i)=>`<div class="source4"><strong>${h(s.name)}</strong><span>${h(s.notes)}</span>${ext(s.url,'Сайт')}${action('save-directory','В базу',i)}</div>`).join(''));return
 }
 if(a==='save-directory'){$('#editor').close();supplierModal('',S.data.directory[Number(k)]);return}
 if(a==='status'){statusModal();return}
  if(a==='verify'){verify(k);return}
  if(a==='saved'){viewDialog('История поиска',S.data.hunts.map(r=>`<div class="source4"><strong>${h(r.spec.name)}</strong><span>${shortDate(r.started_at)}</span>${action('resume','Открыть',r.id)}</div>`).join(''));return}
  if(a==='resume'){$('#editor').close();await resume(k);return}
  if(a==='schedule'){U.run=await post('hunt/schedule',{id:U.run.id,enabled:!U.run.spec.scheduled});toast(U.run.spec.scheduled?'Мониторинг включён, пока программа запущена':'Мониторинг остановлен')}
  if(a==='cancel'){
   const run=U.run;stopJob();U.batch++;U.session++;U.busy=U.webBusy=U.batchBusy=false;
   if(U.job?.state==='running')U.job.state='cancelled';
   if(isActive()){
    const task=(await api('/api/work/state')).tasks.find(x=>x.kind==='hunt'&&x.target===run.id&&['queued','running'].includes(x.state));
    if(task)await post('task/cancel',{id:task.id});
    run.state='cancelled';
   }
  }
  if(a==='reset'){reset4();U.form={};await refresh();return}
  if(a==='pick'){
   el.textContent='Проверяем лот…';
   try{await pickLot(k)}finally{update(true)}
   return
  }
  if(a==='overview'){$('#active-lot').value='';S.lot=U.lot.id;S.tab='overview';await refresh();return}
  if(a==='attachSpec'){
   const lot=U.lot,doc=k!==''?lot.attachments?.[Number(k)]:null;
   modal('ТЗ лота '+(lot.lot_number||lot.title),'<p>'+h(doc?.title||lot.title)+'</p><label>Скачайте оригинал на площадке и укажите файл до 6 МБ<input type="file" name="file" required accept=".pdf,.docx,.xlsx,.txt,.png,.jpg,.jpeg"></label>',async(v,f)=>{
    const file=f.elements.file.files[0];
    await post('document',{lot_id:lot.id,original_link:doc?.url||'',filename:file.name,data:await encodeFile(file)});
    const ctx=await api('/api/work/case?id='+encodeURIComponent(lot.id));
    return ()=>startLot(ctx.lot);
   },'Разобрать и повторить подбор');return;
  }
  if(a==='adjust'){editLot(U.lot);return}
  if(a==='choose'){
   const p=products4().find(x=>x.id===k);
   const job=U.job.products.some(x=>x.id===k)?U.job.id:U.localId;
   if(!p||!job)throw Error('Обновите подбор');
   U.lot=await api('/api/lots/choose',{lot_id:U.lot.id,job_id:job,product_id:k});
   $('#editor').close();await refresh();toast('Предложение добавлено в обзор лота');return
  }
  if(a==='vendor'){const s=sellers4()[Number(k)];supplierModal(s.verification==='saved'?s.id:'',s);return}
  if(a==='web'){await web4(U.lot?.query||U.form.query||U.query,U.lot,U.batch);return}
  if(a==='omarket'){omarket4();return}
  if(a==='orders'){showOrders();return}
  if(a==='import'||a==='paste'){import4();return}
  if(a==='manual'){$('#editor').close();editLot();return}
  if(a==='prices'){
   if($('#hunt-form'))U.form=readForm();
   modal('Добавить прайс',`<label>Файл поставщика · Kaspi XML, XLSX, CSV, YML или JSON<input type="file" name="file" required accept=".xlsx,.csv,.xml,.yml,.json"></label><p><a href="/api/template">Шаблон Excel</a> · <a href="/api/browser-helper">Помощник браузера</a></p><p class="muted">Для JSON укажите массив offers с полями title, price, currency и unit. Добавьте stock, warehouse и updated_at. В Excel используйте «Дата выгрузки» и «Склад». Без даты остаток требует проверки.</p>`,async(v,f)=>{
    const file=f.elements.file.files[0];
    const r=await api('/api/import',{filename:file.name,data:await encodeFile(file)});
    toast('Добавлено позиций · '+r.count+(r.warnings?.length?' · '+r.warnings[0]:''));
    if(U.job)await includeCatalog();else if(U.form.query)await launch(U.form);
   },'Загрузить');return
  }
  update(true);
 }catch(err){toast(err.message,true)}
 finally{el.disabled=false}
});
