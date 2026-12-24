"use strict";
let capture=null;
const $=id=>document.getElementById(id);
const direct=document.createElement('button');direct.id='send-direct';direct.textContent='Передать товары в TenderScout';direct.hidden=true;$('save').after(direct);
new MutationObserver(()=>{direct.hidden=$('save').hidden;}).observe($('save'),{attributes:true,attributeFilter:['hidden']});
function selectedProducts(){
  return Array.from(document.querySelectorAll('.row')).filter(r=>r.querySelector('.selected').checked).map(r=>{
    const value=k=>r.querySelector('.'+k).value.trim();
    const url=value('url'),unit=value('unit'),stock=value('quantity');
    const verified=r.querySelector('.verified').checked;
    if(verified && (!stock || Number(stock)<0 || !Number.isFinite(Number(stock))))throw Error('Укажите числовой остаток или снимите отметку о проверке.');
    return {title:value('title'),price:Number(value('price')),currency:value('currency'),url,unit,
       image_url:url===r.dataset.originalUrl?r.dataset.image:'',seller:value('merchant-name'),email:value('email'),phone:value('phone'),
       stock:verified?Number(stock):null,stock_reviewed:verified,stock_unit:unit};
  });
}
direct.addEventListener('click',async()=>{
  direct.disabled=true;
  try{
    if(!capture)throw new Error('Сначала прочитайте страницу магазина.');
    const products=selectedProducts();
    if(!products.length||products.some(p=>!p.title||!Number.isFinite(p.price)||p.price<=0||!p.currency||!/^https?:\/\//.test(p.url)))throw new Error('Проверьте название, цену, валюту и ссылку отмеченных товаров.');
    const tabs=await chrome.tabs.query({url:['http://127.0.0.1/*','http://localhost/*']});
    tabs.sort((a,b)=>(b.lastAccessed||0)-(a.lastAccessed||0));
    let delivered=null,importError='';
    for(const tab of tabs){
      try{
        const [reply]=await chrome.scripting.executeScript({target:{tabId:tab.id},args:[{...capture,products}],func:async data=>{
          const health=await fetch('/api/health').then(r=>r.json());
          if(health.app!=='tenderscout-kz')return {skip:true};
          const config=await fetch('/api/config').then(r=>r.json());
          const bytes=new TextEncoder().encode(JSON.stringify(data));let raw='';for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.slice(i,i+8192));
          const response=await fetch('/api/import',{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':config.token},body:JSON.stringify({filename:'Browser-'+String(data.source||'shop')+'.json',data:btoa(raw)})});
          const result=await response.json();
          if(response.ok && document.querySelector('#hunt-form')){
            document.dispatchEvent(new Event('tenderscout-imported'));
            return {ok:true,count:result.count,inline:true};
          }
          return response.ok?{ok:true,count:result.count}:{error:result.error||'Ошибка импорта'};
        }});
        if(reply?.result?.error){importError=reply.result.error;continue;}
        if(reply?.result?.ok){delivered={...tab,inline:!!reply.result.inline};break;}
      }catch(error){if(error.message?.includes('Ошибка импорта'))throw error;}
    }
    if(!delivered)throw new Error(importError||'Откройте запущенный TenderScout в этом браузере и повторите. Можно также сохранить JSON и загрузить вручную.');
    $('status').textContent=delivered.inline?'Товары переданы. Откройте подбор TenderScout.':'Сохранено. Повторите поиск с прайс-листами.';
    if(!delivered.inline)await chrome.tabs.reload(delivered.id);await chrome.tabs.update(delivered.id,{active:true});
  }catch(error){$('status').textContent=error.message;}finally{direct.disabled=false;}
});
function row(product={}) {
  const element=document.createElement('div');element.className='row';
  element.dataset.image=product.image_url||'';element.dataset.originalUrl=product.url||'';
  const checked=document.createElement('input');checked.type='checkbox';checked.className='selected';checked.checked=true;checked.setAttribute('aria-label','Сохранить товар');
  const title=document.createElement('input');title.className='title';title.value=product.title||'';title.placeholder='Название товара';
  const fields=document.createElement('div');fields.className='fields';
  const price=document.createElement('input');price.type='number';price.min='0.01';price.step='0.01';price.className='price';price.value=product.price??'';price.placeholder='Полная цена';
  const currency=document.createElement('select');currency.className='currency';
  for(const [value,label] of [['','Валюта'],['KZT','Тенге ₸'],['RUB','Рубли ₽']]){const option=new Option(label,value);currency.add(option);}currency.value=product.currency||'';
  fields.append(price,currency);
  if(product.price_options?.length>1){const choices=document.createElement('select');choices.add(new Option('Выберите цену со страницы',''));product.price_options.forEach((p,i)=>choices.add(new Option(`${p.price} ${p.currency}`,String(i))));choices.addEventListener('change',()=>{if(choices.value==='')return;const p=product.price_options[Number(choices.value)];price.value=p.price;currency.value=p.currency;});fields.append(choices);}
  const url=document.createElement('input');url.type='url';url.className='url';url.placeholder='Ссылка на карточку товара';url.value=product.url||capture?.source_url||'';
  const extra=document.createElement('div');extra.className='merchant';
  function field(key,label,initial,type='text'){
    const container=document.createElement('label');container.textContent=label;
    const input=document.createElement(type==='select'?'select':'input');input.className=key;
    if(type==='select'){
      for(const u of ['шт','пачка','упаковка','комплект','рулон','кг','м','м²','л'])input.add(new Option(u,u));
    }else input.type=type;
    input.value=initial??'';container.append(input);extra.append(container);return input;
  }
  const unit=field('unit','Единица цены',product.unit||'шт','select');
  const stock=field('quantity','Остаток со страницы',product.stock,'number');stock.min=0;stock.step='any';
  field('merchant-name','Продавец',product.seller);
  field('phone','Телефон компании',product.phone);
  field('email','Email компании',product.email,'email');
  const verification=document.createElement('label');verification.className='verify';
  const flag=document.createElement('input');flag.type='checkbox';flag.className='verified';
  verification.append(flag,'Я сверил количество и единицу остатка в карточке продавца');
  extra.append(verification);
  for(const input of [stock,unit,url,title,extra.querySelector(".merchant-name")])input.addEventListener('input',()=>{flag.checked=false});
  element.append(checked,title,fields,url,extra);$('rows').append(element);
}
$('read').addEventListener('click',async()=>{
  $('read').disabled=true;$('status').textContent='Читаем видимые карточки…';
  try{
    const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
    await chrome.scripting.executeScript({target:{tabId:tab.id},files:['collector.js']});
    const [result]=await chrome.scripting.executeScript({target:{tabId:tab.id},func:async()=>{
      let page=globalThis.tenderScoutCollect();
      for(let n=0;n<4&&!page.products.length;n++){
        await new Promise(resolve=>setTimeout(resolve,600));
        page=globalThis.tenderScoutCollect();
      }
      return page;
    }});
    capture=result.result;$('rows').replaceChildren();capture.products.forEach(row);
    $('status').textContent=capture.products.length?`${capture.source}: найдено ${capture.products.length}. Проверьте выбранные цены.`:'Карточки не распознаны. Откройте отдельный товар или добавьте его вручную.';
    $('add').hidden=false;$('save').hidden=false;
  }catch(error){$('status').textContent='Не удалось прочитать страницу: '+error.message;}
  finally{$('read').disabled=false;}
});
$('add').addEventListener('click',()=>row());
$('save').addEventListener('click',async()=>{
  if(!capture)return;
  try{
    const products=selectedProducts();
    if(!products.length||products.some(p=>!p.title||!Number.isFinite(p.price)||p.price<=0||!p.currency||!/^https?:\/\//.test(p.url)))throw new Error('Укажите название, полную цену, валюту и ссылку для всех отмеченных товаров.');
    const data={...capture,products};
    const url='data:application/json;charset=utf-8,'+encodeURIComponent(JSON.stringify(data,null,2));
    await chrome.downloads.download({url,filename:`TenderScout-${capture.source}-${capture.captured_at.replace(/[:.]/g,'-')}.json`,saveAs:true});
    $('status').textContent='Файл подготовлен. Загрузите его в TenderScout → Прайс-листы.';
  }catch(error){$('status').textContent=error.message;}
});
