"""Merge repeated observations only within the same variant, price tier and seller."""
from collections import defaultdict
from urllib.parse import parse_qsl, urlencode, urlsplit
import re
from .lot_rules import clean
from .inventory import clock, freshness


def company(value):
    name=clean(value)
    name=re.sub(r'^(?:тоо|ип|ооо|ао|llp|llc)\s+|[,\s]+(?:тоо|ип|ооо|ао|llp|llc)$','',name)
    return re.sub(r'[\W_]+','',name)


def link(url):
    try:
        p=urlsplit(url)
        host=(p.hostname or '').removeprefix('www.')
        rest=sorted((k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith(('utm_','gclid','fbclid','yclid')))
        return (host,p.path.rstrip('/'),urlencode(rest),p.fragment)
    except ValueError:
        return ('',url,'','')


def offers(records, preferred=''):
    groups=defaultdict(list)
    for p in records:
        url=p.get('url')
        seller=company(p.get('seller'))
        if url:
            key=link(url)
        elif seller:
            key=(seller,clean(p.get('title')),p.get('source',''))
        else:
            key=(p['id'],)
        tier=tuple(clean(p.get(k)) for k in ('price','currency','unit','min_quantity','max_quantity','warehouse',
            'price_city','sku','model','mpn','gtin','pack_qty','condition','price_kind','vat_basis','shipping'))
        variants=tuple(sorted((clean(k),clean(v)) for k,v in (p.get('specs') or {}).items()
                              if re.search('размер|цвет|объем|вариант|исполнени|модификац|артикул',clean(k))))
        groups[key,tier,variants].append(p)

    for rows in groups.values():
        merchants=defaultdict(list)
        for row in rows:
            merchants[company(row.get('seller'))].append(row)
        if '' in merchants and len(merchants)==2:
            silent=merchants.pop('')
            next(iter(merchants.values())).extend(silent)
        for versions in merchants.values():
            if len(versions)==1:
                yield versions[0]
                continue
            versions.sort(key=lambda p:(freshness(p)=='pass',bool(p.get('seller')),p.get('stock') is not None,
                                         clock(p),len(p.get('specs') or {})),reverse=True)
            best=dict(versions[0])
            for row in versions:
                if preferred and row['id']==preferred:
                    best['id']=preferred
                for k in ('seller','seller_url','email','phone','image_url','seller_city'):
                    if not best.get(k) and row.get(k):
                        best[k]=row[k]
            counts={v.get('stock') for v in versions if v.get('stock') is not None and freshness(v)=='pass'}
            if len(counts)>1 or any(v.get('available') is False and freshness(v)=='pass' for v in versions) and best.get('available'):
                best.update(stock=None,available=None,stock_conflict=True)
            best['merged_count']=len(versions)
            yield best


def companies(rows):
    kept=[]
    for row in sorted(rows,key=lambda r:r.get('verification')!='saved'):
        name=company(row['name'])
        if not name:
            continue
        def same(other):
            if row.get('bin') and other.get('bin'):
                return row['bin']==other['bin']
            if name!=company(other['name']):
                return False
            a,b=link(row.get('url','')),link(other.get('url',''))
            return not a[0] or not b[0] or a==b or bool(row.get('email') and row['email']==other.get('email')) or (
                a[0]==b[0] and row.get('origin')==other.get('origin') and row.get('origin') in ('Satu','Allbiz','Справочник РК'))
        prev=next((item for item in kept if same(item)),None)
        if not prev:
            kept.append(dict(row))
        else:
            for key in ('phone','email','url','evidence_url','partner_url','city','contact_sources'):
                if not prev.get(key) and row.get(key):
                    prev[key]=row[key]
    return kept
