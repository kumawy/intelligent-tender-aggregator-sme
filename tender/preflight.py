"""Fresh public offer/document checks; failures remain visible and never invent stock."""
from .identity import identify, canonical_url, observe
from .parsers import parse_html, now
from .procurement import preview_url
from .workstore import digest
from .readiness import lot_fingerprint


def run(work, key):
    context=work.context(key);lot=context['lot']
    old=(context['report'].get('selected') or {}).get('product') or {}
    result={'id':key,'checked_at':now(),'lot_hash':lot_fingerprint(lot),'product_id':old.get('id'),'offer_status':'unknown','source_status':'unknown','changes':[],'warnings':[]}
    if old.get('url'):
        try:
            body,final=work.app.searcher.network.get(old['url'])
            products,_=parse_html(body,final,old.get('source',''))
            matches=[p for p in products if canonical_url(p.get('url','')) in (canonical_url(old['url']),canonical_url(final)) and (not old.get('seller') or p.get('seller')==old.get('seller'))]
            exact=[p for p in matches if identify(p)['product_key']==identify(old)['product_key']]
            if exact:matches=exact
            if len(matches)!=1 or matches[0].get('price') is None:
                raise ValueError('Не удалось однозначно подтвердить вариант товара и его цену на открытой странице')
            fresh=matches[0]
            observe(work,[fresh],'preflight-'+key)
            result['fresh_product']=fresh
            result['offer_status']='checked'
            for field in ('price','currency','stock','available','unit','min_quantity','max_quantity','model','brand','mpn','gtin','condition','pack_qty','specs'):
                if old.get(field)!=fresh.get(field):result['changes'].append({'field':field,'before':old.get(field),'after':fresh.get(field)})
            if fresh.get('stock') is None:result['warnings'].append('Сайт не сообщил количество на складе. Нужен ответ поставщика.')
            if result['changes']:
                inputs=work.db.get('case',key,{'id':key})
                work.db.put('case',{**inputs,'confirmation':{},'condition_answers':{}})
        except Exception as exc:
            result['warnings'].append(str(exc)[:400] if isinstance(exc,ValueError) else 'Источник цены не ответил; откройте его через BrowserHelper или запросите свежий прайс')
    else:result['warnings'].append('У выбранного товара нет ссылки; загрузите актуальный прайс или ответ поставщика')
    if lot.get('source_url'):
        try:
            draft=preview_url(lot['source_url'],work.app.searcher.network)
            from .lot_documents import signature as source_signature
            signature=source_signature(draft)
            previous=work.db.get('source_snapshot',key)
            changed=bool(previous and previous.get('signature')!=signature)
            # Re-fetch known attachments too: a stable URL may serve a changed PDF.
            for doc in work.db.list('document'):
                if doc.get('lot_id')==key and doc.get('url') and doc.get('active',True) and doc['url']!=lot['source_url'] and doc.get('purpose') not in ('template','supplier_reply'):
                    import hashlib
                    raw,_=work.app.searcher.network.get_bytes(doc['url'])
                    if hashlib.sha256(raw).hexdigest()!=doc['sha256']:changed=True
            result['source_status']='changed' if changed else 'checked'
            if changed:
                inputs=work.db.get('case',key,{'id':key})
                work.db.put('case',{**inputs,'source_changed':True,'spec_reviewed':False,'condition_answers':{},'confirmation':{}})
                result['warnings'].append('Изменились условия или документы. Загрузите актуальную версию и повторите подготовку.')
            elif not previous:result['warnings'].append('Исходный снимок отсутствовал: сравнение изменений недоступно.')
            work.db.put('source_snapshot',{'id':key,'signature':signature})
        except Exception:
            result['warnings'].append('Не удалось проверить актуальность всех документов на площадке.')
    else:result['warnings'].append('Нет ссылки на тендер: сверяйте актуальность загруженных документов вручную.')
    return work.db.put('preflight',result)


def apply(work,data):
    import uuid
    key=str(data.get('lot_id',''));result=work.db.get('preflight',key,{})
    lot=work.lot(key)
    if data.get('confirmed') is not True or not result.get('fresh_product') or result.get('lot_hash')!=lot_fingerprint(lot):raise ValueError('Сверьте актуальное предложение и условия лота')
    from .matching import validate_request, evaluate
    from .runtime import VERSION
    product=result['fresh_product'];job_id=uuid.uuid4().hex
    request=validate_request({**lot,'sources':[],'demo':False})
    job={'id':job_id,'app_version':VERSION,'created_at':now(),'state':'done','request':request,'products':[evaluate(product,request)],'sources':[],'error':None}
    work.app.store.save(job)
    case=work.db.get('case',key,{'id':key})
    work.db.put('case',{**case,'product_id':product['id'],'job_id':job_id,'confirmation':{},'condition_answers':{}})
    work.db.put('preflight',{**result,'applied_at':now(),'applied_product_id':product['id']})
    return {'ok':True}
