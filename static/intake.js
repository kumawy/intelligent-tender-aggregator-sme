"use strict";
const intake = {parts:[],generation:0,busy:false,draft:null,pendingChoice:false,analysisError:""};
const fieldNames = {title:"Название",query:"Запрос",quantity:"Количество",unit:"Единица",budget:"Бюджет",budget_vat:"НДС",customer:"Заказчик",lot_number:"Лот",tender_number:"Закупка",enstru:"ЕНС ТРУ",city:"Место поставки",deadline:"Подача заявок",delivery_term:"Срок поставки",payment_terms:"Оплата",warranty:"Гарантия",model:"Модель",documents:"Документы"};

function resetIntake() {
  intake.generation++; intake.parts=[]; intake.draft=null; intake.pendingChoice=false;intake.analysisError="";
  $("#intake-files").replaceChildren(); $("#intake-lot-picker").hidden=true;
  setIntakeBusy(false); $("#intake-progress").hidden=true;
}
function setIntakeBusy(busy,message="") {
  intake.busy=busy;
  for(const id of ["spec-file","preview-tender","extract-text-btn","save-lot-btn","save-search-lot-btn","lot-review-fields","intake-lot-choice"]) $("#"+id).disabled=busy;
  $("#intake-progress").hidden=!message;
  $("#intake-progress").textContent=message;
  $("#spec-dropzone").setAttribute("aria-busy",String(busy));
}
function renderIntakeFiles() {
  $("#intake-files").innerHTML=intake.parts.map((part,index)=>`<div class="intake-file"><div><strong>${html(part.name)}</strong><small>${part.error?html(part.error):`${part.report?.pages||1} стр. ${part.report?.ocr_pages?.length?`· распознано страниц: ${part.report.ocr_pages.length}`:"· текст прочитан"}`}</small></div><button type="button" class="text-btn" data-remove-spec="${index}" ${intake.busy?"disabled":""}>Убрать</button></div>`).join("");
}
function fillDraftFields(draft) {
  // Replacing an import must never retain the previous product's quantity or characteristics.
  for(const key of Object.keys(fieldNames)) if(lotFields.includes(key)) lotControl(key).value="";
  $("#lot-budget-vat").value="unspecified";
  $("#lot-requirements").value=draft.requirements||"";
  for(const [key,value] of Object.entries(draft.fields||{})) {
    if(!lotFields.includes(key)) continue;
    if(key==="source_url" && $("#lot-source-url").value) continue;
    lotControl(key).value=String(value);
  }
  $("#lot-raw-spec").value=draft.text||"";
  $("#lot-query").value=draft.fields?.query||draft.fields?.title||"";
  $("#lot-source-file").value=intake.parts.map(part=>part.name).join("; ").slice(0,500);
  if(draft.unparsed?.length) $("#lot-notes").value="Условия для ручной проверки:\n"+draft.unparsed.join("\n");
  else $("#lot-notes").value="";
}
function draftNotice(draft) {
  const warnings=[...(draft.warnings||[]),...intake.parts.flatMap(part=>part.report?.warnings||[])];
  const attachments=intake.parts.flatMap(part=>part.attachments||[]).filter((a,index,all)=>all.findIndex(b=>b.url===a.url)===index);
  $("#extraction-notice").hidden=false;
  $("#extraction-notice").innerHTML=`<strong>Условия извлечены — проверьте их ниже.</strong><p>${html(draft.notice)}</p>${draft.missing?.length?`<p class="missing-fields">Не найдено в тексте: ${draft.missing.map(k=>html(fieldNames[k]||k)).join(", ")}. Заполните нужные поля вручную.</p>`:""}${warnings.length?`<ul>${[...new Set(warnings)].map(w=>`<li>${html(w)}</li>`).join("")}</ul>`:""}${attachments.length?`<details open><summary>Документы на странице тендера</summary><div class="attachment-list">${attachments.map(a=>`<div class="attachment-row"><span>${html(a.title)}</span><button type="button" class="button secondary compact" data-read-attachment="${html(safeUrl(a.url))}">Прочитать ТЗ</button></div>`).join("")}</div></details>`:""}${Object.keys(draft.evidence||{}).length?`<details><summary>Откуда взяты поля</summary>${Object.entries(draft.evidence).map(([k,v])=>`<p><b>${html(fieldNames[k]||k)}</b>: ${html(v)}</p>`).join("")}</details>`:""}${draft.unparsed?.length?`<details><summary>Условия для ручной проверки · ${draft.unparsed.length}</summary><ul>${draft.unparsed.map(line=>`<li>${html(line)}</li>`).join("")}</ul></details>`:""}`;
}
function showDraft(draft) {
  intake.analysisError="";
  intake.draft=draft;intake.pendingChoice=Boolean(draft.lots?.length);
  $("#intake-lot-picker").hidden=!intake.pendingChoice;
  if(intake.pendingChoice) {
    $("#intake-lot-choice").innerHTML='<option value="">Выберите лот</option>'+draft.lots.map((lot,index)=>`<option value="${index}">${html(lot.fields.lot_number||index+1)} · ${html(lot.fields.title||"Название не извлечено")}</option>`).join("");
  }
  fillDraftFields(draft);draftNotice(draft);
  $("#lot-dialog-title").textContent="Подбор по условиям тендера";
}
async function analyzeParts(generation) {
  intake.analysisError="Не удалось обновить условия по всем документам. Уберите лишние файлы или повторите разбор.";
  const successful=intake.parts.filter(part=>part.text);
  if(!successful.length) return;
  const text=successful.map(part=>`[Источник: ${part.name}]\n${part.text}`).join("\n\n");
  if(text.length>180000) throw new Error("Суммарный текст больше 180 000 символов. Уберите лишние документы и оставьте нужный лот.");
  const draft=await api("/api/spec/extract",{text});
  if(generation!==intake.generation) return;
  const source=successful.find(part=>part.source)?.source;
  if(source) draft.fields.source_url=source;
  showDraft(draft);
}
async function documentImport(files) {
  files=[...files];if(!files.length)return;
  if(intake.busy)return toast("Дождитесь чтения текущих файлов.");
  if(intake.parts.length+files.length>10)return toast("Можно добавить до 10 файлов. Уберите лишние страницы.",true);
  const generation=intake.generation;
  setIntakeBusy(true,"Читаем документы…");
  try {
    for(let index=0;index<files.length;index++) {
      const file=files[index],part={name:file.name||`Скриншот ${index+1}.png`};
      $("#intake-progress").textContent=`Читаем ${index+1} из ${files.length}: ${part.name}. Распознавание PDF-сканов может занять несколько минут…`;
      try {
        if(file.size>6*1024*1024)throw new Error("Файл больше 6 МБ. Загрузите отдельные страницы нужного лота.");
        const bytes=new Uint8Array(await file.arrayBuffer());let binary="";
        for(let i=0;i<bytes.length;i+=0x8000)binary+=String.fromCharCode(...bytes.subarray(i,i+0x8000));
        const draft=await api("/api/spec/extract",{filename:part.name,data:btoa(binary)});
        if(generation!==intake.generation)return;
        part.text=draft.text;part.report=draft.extraction;
      } catch(error) {part.error=error.message;}
      if(generation!==intake.generation)return;
      intake.parts.push(part);renderIntakeFiles();
    }
    await analyzeParts(generation);
  } catch(error) {if(generation===intake.generation)toast(error.message,true);}
  finally {
    if(generation===intake.generation) {
      const failed=intake.parts.some(part=>part.error);
      setIntakeBusy(false,failed?"Не все файлы прочитаны. Замените или уберите файлы с ошибками перед подбором.":"");
      renderIntakeFiles();$("#spec-file").value="";
    }
  }
}
async function readTender(url,append=false) {
  if(intake.busy)return;
  const generation=intake.generation;
  intake.analysisError="Ссылка не прочитана. Повторите чтение или загрузите PDF/скриншоты.";
  setIntakeBusy(true,"Читаем доступные условия по ссылке…");
  try {
    const draft=await api("/api/tender/preview",{url});
    if(generation!==intake.generation)return;
    if(!append)intake.parts=[];
    intake.parts.push({name:draft.extraction?.filename||url,text:draft.text,report:draft.extraction,source:draft.fields.source_url||url,attachments:draft.attachments});
    if(!append)$("#lot-source-url").value=draft.fields.source_url||url;
    await analyzeParts(generation);
  } catch(error) {if(generation===intake.generation){toast(error.message,true);$("#extraction-notice").hidden=false;$("#extraction-notice").textContent=error.message;}}
  finally {if(generation===intake.generation){setIntakeBusy(false);renderIntakeFiles();}}
}
async function saveLot(event) {
  event.preventDefault();
  if(intake.busy)return;
  if(intake.analysisError)return toast(intake.analysisError,true);
  if(intake.pendingChoice)return toast("Сначала выберите нужный лот из документа.",true);
  if(intake.parts.some(part=>part.error))return toast("Не все документы прочитаны. Замените или уберите файлы с ошибками.",true);
  const search=event.submitter?.id==="save-search-lot-btn";
  if(search&&state.running)return toast("Дождитесь завершения текущего поиска.");
  const lotData=readLotForm();
  if(lotData.requirements.length>8000||lotData.requirements.split(/\r?\n/).length>50)return toast("Для автоматической проверки оставьте до 50 характеристик и 8000 символов.",true);
  setIntakeBusy(true,search?"Сохраняем условия и запускаем подбор…":"Сохраняем лот…");
  try {
    const lot=await api("/api/lots/save",lotData);
    $("#lot-dialog").close();await loadLots();
    if(search) {
      const request={...lot,lot_id:lot.id,lot_title:lot.title,sources:state.config.sources.map(s=>s.id),use_catalog:true,links:"",demo:false};
      fillForm(request);showView("search");await startSearch(request);
    } else toast("Лот сохранён. Теперь можно перейти к подбору товара.");
  } catch(error) {toast(error.message,true);}
  finally {setIntakeBusy(false);}
}
$("#intake-open").addEventListener("click",()=>{editLot();$("#lot-dialog-title").textContent="Подбор по условиям тендера";$("#spec-dropzone").focus();});
$("#lot-dialog").addEventListener("close",()=>{intake.generation++;intake.busy=false;});
$("#lot-form").addEventListener("submit",saveLot);
$("#spec-file").addEventListener("change",event=>documentImport(event.target.files));
$("#preview-tender").addEventListener("click",()=>readTender($("#lot-source-url").value));
$("#extract-text-btn").addEventListener("click",async()=>{
  if(intake.busy)return;
  const generation=intake.generation,text=$("#lot-raw-spec").value;
  intake.analysisError="Текст не разобран. Исправьте его и нажмите «Разобрать условия».";
  setIntakeBusy(true,"Разбираем условия…");
  try {const draft=await api("/api/spec/extract",{text});if(generation===intake.generation){intake.parts=[{name:"Вставленный текст",text}];showDraft(draft);}}
  catch(error){if(generation===intake.generation)toast(error.message,true);}
  finally{if(generation===intake.generation){setIntakeBusy(false);renderIntakeFiles();}}
});
$("#intake-lot-choice").addEventListener("change",event=>{
  intake.pendingChoice=event.target.value==="";
  const draft=intake.pendingChoice?intake.draft:intake.draft.lots[Number(event.target.value)];
  fillDraftFields(draft);draftNotice(draft);
});
$("#lot-dialog").addEventListener("click",async event=>{
  const attachment=event.target.closest("[data-read-attachment]");
  if(attachment){await readTender(attachment.dataset.readAttachment,true);return;}
  const remove=event.target.closest("[data-remove-spec]");
  if(!remove||intake.busy)return;
  intake.parts.splice(Number(remove.dataset.removeSpec),1);const generation=intake.generation;
  setIntakeBusy(true,"Обновляем условия…");
  try {if(intake.parts.some(p=>p.text))await analyzeParts(generation);else{fillDraftFields({fields:{}});$("#extraction-notice").hidden=true;$("#intake-lot-picker").hidden=true;intake.pendingChoice=false;intake.analysisError="";}}
  catch(error){toast(error.message,true);}finally{if(generation===intake.generation){setIntakeBusy(false);renderIntakeFiles();}}
});
const specDrop=$("#spec-dropzone");
for(const name of ["dragenter","dragover"])specDrop.addEventListener(name,event=>{event.preventDefault();specDrop.classList.add("drag-over");});
for(const name of ["dragleave","drop"])specDrop.addEventListener(name,event=>{event.preventDefault();specDrop.classList.remove("drag-over");});
specDrop.addEventListener("drop",event=>documentImport(event.dataTransfer.files));
$("#lot-dialog").addEventListener("paste",event=>{
  const files=[...(event.clipboardData?.items||[])].filter(item=>item.type.startsWith("image/")).map(item=>item.getAsFile()).filter(Boolean);
  if(files.length){event.preventDefault();documentImport(files);}
});
