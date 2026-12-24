"""Select evidence by lot. Never concatenate a portal's listing into the specification."""
import re
from pathlib import Path
from urllib.parse import unquote,urlsplit
from .technical import selected_text
from .procurement import read_document,preview_url
from .workstore import digest
from .lot_rules import restrictions

SNAPSHOTS={'snapshot.txt','changed-source.txt'}


def signature(draft):
    body=re.sub(r'(?im)^[ \t]*(?:просмотров|количество просмотров)\s*[-:–]?\s*\d+[ \t]*$', '',draft.get('text') or '')
    return digest(dict(fields=draft.get('fields'),text=body,attachments=draft.get('attachments')))


def specific_links(links, number):
    picked={}
    for item in links:
        name=item.get('title','')
        ids=re.findall(r'(?i)(?:лот\s*№?\s*|lot[-_ ]*)(\d+)',name)
        if number and ids and str(number) not in ids:
            continue
        if re.search(r'проект договор|образец|шаблон|ценовое предложен|протокол',name,re.I):
            continue
        url=item.get('url')
        if url and url not in picked:
            picked[url]=item
    return list(picked.values())


def active_docs(work,lot):
    for doc in work.db.list('document'):
        if (doc.get('lot_id')==lot['id'] and doc.get('active',True) and doc.get('text')
                and doc.get('filename') not in SNAPSHOTS and doc.get('purpose') not in ('template','supplier_reply')):
            yield doc


def collect(work,lot,*,refresh=False):
    key=lot['id']
    number=lot.get('lot_number','')
    notes=[]
    texts=[]
    links=list(lot.get('attachments',[]))
    url=lot.get('source_url')
    original=selected_text(lot.get('raw_spec',''), number)
    if original:
        texts.append(original)
    if url and refresh:
        try:
            draft=preview_url(url,work.app.searcher.network)
            work.db.put('source_snapshot',{'id':key,'signature':signature(draft)})
            page=draft.get('text','')
            work.db.document(page.encode(),'snapshot.txt',page,key,url)
            links.extend(draft.get('attachments',[]))
            # Only a direct file or a delimited lot can serve as original text.
            if draft.get('extraction'):
                direct=selected_text(page,number)
                if direct and direct not in texts:
                    texts.append(direct)
        except Exception:
            notes.append('Страница источника недоступна. Проверьте документы вручную.')
    known={d.get('url') for d in active_docs(work,lot)}
    manual={d.get('original_link') for d in active_docs(work,lot) if d.get('original_link')}
    targets=specific_links(links,number)
    if len(targets)>10:
        notes.append('Больше 10 приложений. Проверьте остальные документы выбранного лота.')
    for item in targets[:10]:
        if item['url'] in manual or (not refresh and item['url'] in known):
            continue
        try:
            raw,final=work.app.searcher.network.get_bytes(item['url'])
            filename=Path(unquote(urlsplit(final).path)).name or 'document'
            if raw.startswith(b'%PDF') and not filename.lower().endswith('.pdf'):
                filename+='.pdf'
            elif not Path(filename).suffix and Path(item.get('title','')).suffix.lower() in ('.docx','.xlsx'):
                filename=Path(item['title']).name
            import hashlib
            sha=hashlib.sha256(raw).hexdigest()
            cached=next((d for d in active_docs(work,lot) if d.get('sha256')==sha),None)
            if cached and cached.get('url')==final:
                continue
            result=cached or read_document(raw,filename)
            if not selected_text(result['text'],number):
                notes.append('Вложение другого лота пропущено · '+filename)
                continue
            work.db.document(raw,filename,result['text'],key,final)
        except Exception:
            notes.append('Вложение не прочитано · '+str(item.get('title') or 'ТЗ')[:120]+'. Загрузите файл вручную.')
    sources=[]
    for doc in active_docs(work,lot):
        fragment=selected_text(doc['text'],number)
        if not fragment:
            notes.append('Вложение другого лота пропущено · '+doc['filename'])
            continue
        sources.append(doc['filename'])
        if fragment not in texts:
            texts.append(fragment)
    if not sources and url:
        notes.append('Отдельное ТЗ не прочитано. Загрузите оригинал выбранного лота в «Документы».')
    text='\n\n'.join(texts) or '\n'.join(str(lot.get(k,'') or '') for k in ('title','requirements','delivery_term','payment_terms','documents','warranty','notes'))
    if len(text)>180000:
        raise ValueError('Документы длиннее 180 000 символов. Оставьте документы конкретного лота.')
    return dict(id=key,text=text,notices=notes,sources=sources)


def with_docs(work,lot):
    rules=restrictions(lot)
    for doc in active_docs(work,lot):
        rules.extend(restrictions({'raw_spec':selected_text(doc['text'],lot.get('lot_number'))}))
    return {**lot,'conditions':list(dict.fromkeys(rules))}
