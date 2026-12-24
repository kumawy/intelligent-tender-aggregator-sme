"""Conservative product identity and seller-specific offer observations."""
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from .workstore import digest
from .parsers import now

def normalized(value):
    return re.sub(r'\s+',' ',str(value or '').casefold().replace('ё','е')).strip()

def valid_gtin(value):
    text=re.sub(r'[\s-]','',str(value or ''))
    if len(text) not in (8,12,13,14) or not text.isdigit() or set(text)=={'0'}:return ''
    checksum=sum(int(c)*(3 if i%2==0 else 1) for i,c in enumerate(reversed(text[:-1])))
    return text if (10-checksum%10)%10==int(text[-1]) else ''

def canonical_url(url):
    p=urlsplit(str(url or ''))
    pairs=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith(('utm_','yclid','gclid','_ga'))]
    return urlunsplit((p.scheme,p.netloc.lower(),p.path.rstrip('/'),urlencode(sorted(pairs)),''))

def identify(product):
    brand=normalized(product.get('brand'));mpn=normalized(product.get('mpn'));gtin=valid_gtin(product.get('gtin'))
    variant={normalized(k):normalized(v) for k,v in product.get('specs',{}).items()}
    base=[normalized(product.get('unit')),str(product.get('pack_qty') or ''),normalized(product.get('condition')),variant]
    if gtin:
        key=digest(['gtin',gtin,base]);basis='GTIN с корректной контрольной цифрой; проверить маркировку'
    elif brand and mpn:
        key=digest(['manufacturer',brand,mpn,base]);basis='Производитель + артикул + заявленные параметры'
    else:
        key=digest(['unverified',canonical_url(product.get('url')),normalized(product.get('title')),normalized(product.get('seller')),base])
        basis='Нет подтверждённого общего идентификатора; варианты не объединены'
    offer=digest([key,canonical_url(product.get('url')),normalized(product.get('seller')),normalized(product.get('source')),product.get('currency'),product.get('unit'),product.get('pack_qty'),product.get('price_city'),product.get('condition')])
    return {'product_key':key,'offer_key':offer,'identity_basis':basis,'gtin_valid':bool(gtin)}

def observe(work,products,job_id=''):
    for product in products[:1000]:
        if product.get('demo') or product.get('price') is None:continue
        identity=identify(product)
        snapshot={k:product.get(k) for k in ('title','price','currency','shipping','stock','available','fetched_at','seller','source','url','unit','price_city','condition','pack_qty')}
        key=digest([identity['offer_key'],snapshot])
        if not work.db.get('price_observation',key):
            work.db.put('price_observation',{'id':key,**identity,**snapshot,'observed_at':now(),'job_id':job_id})

def history(work,product):
    identity=identify(product)
    rows=[r for r in work.db.list('price_observation',10000) if r.get('offer_key')==identity['offer_key']]
    rows.sort(key=lambda r:r.get('fetched_at') or r.get('observed_at',''),reverse=True)
    return {'identity':identity,'rows':rows[:100], 'note':'Сравниваются наблюдения одного продавца, валюты, региона и единицы. История не подтверждает текущую доступность.'}
