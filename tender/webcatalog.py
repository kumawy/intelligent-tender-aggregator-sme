"""Seller and product evidence from public Kazakhstan catalogues."""
from concurrent.futures import Future
from urllib.parse import urljoin, urlsplit
from threading import Lock
import time
import re
from .htmltree import Tree
from .parsers import product_record, availability, safe_link

_lock=Lock()

def cached_listing(network,url):
    # Share in-flight downloads between products and suppliers. Never cache failures.
    with _lock:
        if not hasattr(network,'catalog_cache'):network.catalog_cache={}
        cache=network.catalog_cache
        for k,(ts,ready) in list(cache.items()):
            if ready.done() and time.monotonic()-ts>90:cache.pop(k)
        if url in cache: return_future=cache[url][1]
        else:
            if len(cache)>=10:cache.pop(next(iter(cache)))
            return_future=None
            pending=Future()
            cache[url]=(time.monotonic(),pending)
    if return_future:return return_future.result(timeout=60)
    try:
        try:body,final=network.get(url)
        except Exception as exc:
            if not isinstance(exc.__cause__,TimeoutError):raise
            body,final=network.get(url)
        from .parsers import parse_html
        rows,links=parse_html(body,final,'Satu' if 'satu.kz' in url else 'Allbiz')
        pending.set_result((rows,links))
        return rows,links
    except Exception as exc:
        pending.set_exception(exc)
        with _lock:cache.pop(url,None)
        raise

def public_link(base,href,host):
    url=safe_link(urljoin(base,href or ''))
    domain=urlsplit(url).hostname or ''
    return url if href and (domain==host or domain.endswith('.'+host)) else ''

from .vendor_data import public_contact

def listing_stock(text):
    m=re.search(r'(?:остаток|на складе|в наличии)\s*[:–—-]?\s*(\d+)\s*(шт|пач(?:ка|ек)?|упак(?:овка)?|компл(?:ект)?)\.?(?!\w)',text,re.I)
    return {'value':m[1],'unitText':m[2]} if m else None

def parse_catalog(body,url):
    root=Tree(body).root
    host=urlsplit(url).hostname
    rows=[]
    if host in ('satu.kz','www.satu.kz'):
        for block in root.all():
            if block.attrs.get('data-qaid')!='product_block':continue
            tags={n.attrs['data-qaid']:n for n in block.all() if n.attrs.get('data-qaid')}
            if 'product_link' not in tags or 'product_name' not in tags:continue
            link=public_link(url,tags['product_link'].attrs.get('href'),'satu.kz')
            if not link:continue
            price=tags.get('product_price')
            attrs=price.attrs if price else {}
            cur=attrs.get('data-qacurrency','')
            company=tags.get('company_name')
            unit=cur.partition('/')[2].strip().rstrip('.')
            seller_link=public_link(url,company.parent.attrs.get('href'),'satu.kz') if company else ''
            img=tags.get('image_link') or block.first('img')
            rows.append(product_record(title=tags['product_name'].text(),url=link,source='Satu',
                image_url=img.attrs.get('src') if img else '',price=attrs.get('data-qaprice'),
                price_kind='from' if price and price.text().lower().startswith('от') else 'exact',
                currency='KZT' if re.search('₸|тг|KZT',cur,re.I) else 'RUB' if '₽' in cur else '',
                unit={'компл':'комплект','упак':'упаковка','кв.м':'м²'}.get(unit,unit or 'шт'),
                stock=listing_stock(tags['product_presence'].text()) if 'product_presence' in tags else None,
                available=availability(tags['product_presence'].text()) if 'product_presence' in tags else None,
                seller=company.text()[:200] if company else '',seller_url=seller_link))
    elif host=='kz.all.biz':
        for block in root.all(cls='b-product--grid-item-inner'):
            title=block.first(cls='b-product--grid__name')
            a=title.first('a') if title else None
            link=public_link(url,a.attrs.get('href'),'all.biz') if a else ''
            if not link:continue
            attrs={n.attrs['itemprop']:n.attrs.get('content') or n.attrs.get('href') or n.text()
                   for n in block.all() if n.attrs.get('itemprop')}
            img=block.first(cls='new-product-list-photo__img')
            company=block.first(cls='company-name')
            price=block.first(cls='b-product--grid__price')
            raw=price.text() if price else ''
            m=re.search(r'(\d[\d\s]*(?:[.,]\d+)?)\s*(тг|₸|KZT)',raw,re.I)
            rows.append(product_record(title=a.text(),url=link,source='Allbiz',
                image_url=(img.attrs.get('data-src') or img.attrs.get('src')) if img else '',
                price=m[1] if m else attrs.get('price'),price_kind='from' if 'от' in raw.lower() or '–' in raw else 'exact',
                currency=attrs.get('priceCurrency') or ('KZT' if m else ''),
                stock=attrs.get('inventoryLevel'),email=public_contact(attrs.get('email'),'email'),
                available=availability(attrs.get('availability','')),description=attrs.get('description','')[:1000],
                seller=company.text()[:200] if company else '',phone=attrs.get('telephone','')[:80],
                seller_city=attrs.get('addressLocality','')[:100]))
    return rows

def seller_candidates(network,source,query):
    from .sources import search_url
    from .relevance import select_candidates,query_variants
    from .workstore import digest
    candidates={}
    for q in query_variants(query)[:2]:
        rows,_=cached_listing(network,search_url(source,q))
        for item in select_candidates(rows,query):
            name=item.get('seller','').strip()
            if not name:continue
            key=digest([source['id'],name.casefold()])[:32]
            candidates.setdefault(key,dict(id=key,name=name,url=item.get('seller_url') or item['url'],
                origin=source['name'],kind='wholesale',verification='unverified',notes=item['title'],
                evidence_url=item['url'],email=item.get("email",""),phone=item.get('phone',''),city=item.get('seller_city',''),found_at=item['fetched_at']))
        if candidates:break
    return list(candidates.values())[:25]
