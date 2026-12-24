"""Explicit inventory and public supplier data. No inferred quantities or private endpoints."""
import json
import re
from html import unescape
from urllib.parse import urljoin,urlsplit,unquote
from .htmltree import Tree
from .lot_rules import unit_name,UNIT_LABELS,clean


def inventory(value,unit):
    if isinstance(value,dict):
        code=value.get('unitCode') or value.get('unitText')
        if code and unit_name(code)!=unit_name(unit):
            return None
        value=value.get('value')
    if value is None or isinstance(value,bool):
        return None
    raw=str(value).strip()
    if not re.fullmatch(r'\d{1,10}(?:[.,]\d{1,3})?',raw):
        return None
    n=float(raw.replace(',','.'))
    if n>10**9 or unit_name(unit) not in ('кг','л','м','м²') and not n.is_integer():
        return None
    return n if not n.is_integer() else int(n)


def public_contact(value,kind):
    raw=unquote(str(value or '').split('?',1)[0]).strip()
    raw=re.sub('^(?:mailto|tel):','',raw,flags=re.I)
    if kind=='email':
        return raw[:200] if re.fullmatch(r'[\w.+-]+@[\w.-]+\.[\w-]{2,24}',raw) else ''
    digits=re.sub(r'\D','',raw)
    return raw if len(raw)<=40 and re.fullmatch(r'\+?[\d ()-]+',raw) and 9<=len(digits)<=15 else ''


def seller_details(offer):
    from .parsers import safe_link
    seller=offer.get('seller') or {}
    if not isinstance(seller,dict):
        return {}
    contact=seller.get('contactPoint') or {}
    if isinstance(contact,list):
        contact=next((c for c in contact if isinstance(c,dict)),{})
    if not isinstance(contact,dict):
        contact={}
    return dict(phone=public_contact(seller.get('telephone') or contact.get('telephone'),'phone'),
                email=public_contact(seller.get('email') or contact.get('email'),'email'),
                seller_url=safe_link(seller.get('url') or ''))


def lookup(network,url,name):
    """One supplier site and at most one public same-host contacts page."""
    from .parsers import safe_link,parse_html,now
    from .sources import SOURCES,belongs
    if not safe_link(url) or not name:
        raise ValueError('Укажите название и сайт компании')
    result={'phone':'','email':'','sources':{},'website':'','checked_at':now()}
    def save(kind,val,origin):
        if isinstance(val,list):
            for part in val[:8]:
                save(kind,part,origin)
            return
        value=public_contact(val,kind)
        if value and not result[kind]:
            result[kind]=value
            result['sources'][kind]=origin
    def identity(value):
        return re.sub(r'[\W_]+','',re.sub(r'(?i)\b(тоо|ип|ооо|ао|llp)\b','',clean(unescape(value))))
    queue=[url]
    visited=set()
    while queue and len(visited)<2:
        target=queue.pop(0)
        if target in visited:
            continue
        visited.add(target)
        try:
            html,final=network.get(target)
        except Exception:
            if len(visited)==1:
                raise ValueError('Страница контактов недоступна. Проверьте сайт компании вручную.') from None
            break
        if urlsplit(final).hostname.removeprefix("www.")!=urlsplit(target).hostname.removeprefix("www."):
            continue
        tree=Tree(html).root
        from .parsers import PageParser,walk
        from .consolidate import company
        page=PageParser()
        page.feed(html)
        def marketplace(link):
            return any(belongs(link,src) for src in SOURCES) or (urlsplit(link).hostname or '').endswith(('optoviki.kz','tenderbot.kz'))
        for block in page.scripts:
            for node in walk(block):
                if not re.search('organization|store|localbusiness',str(node.get('@type','')),re.I):
                    continue
                if not company(name) or company(node.get('name',''))!=company(name):
                    continue
                contacts=node.get('contactPoint') or []
                for entry in [node]+(contacts if isinstance(contacts,list) else [contacts]):
                    if isinstance(entry,dict):
                        save('phone',entry.get('telephone'),final)
                        save('email',entry.get('email'),final)
                website=safe_link(str(node.get('url') or ''))
                if website and not marketplace(website):
                    result['website']=website
                    result['sources']['website']=final
        if marketplace(final):
            if result['phone'] and result['email']:
                break
            # A marketplace footer belongs to the platform, not the merchant.
            rows,_=parse_html(html,final)
            for row in rows:
                if identity(row.get('seller',''))==identity(name) and identity(name):
                    for k in ('phone','email'):
                        save(k,row.get(k),final)
            continue
        if not result['website']:
            result['website']=final
        for a in tree.all('a'):
            href=a.attrs.get('href') or ''
            if href.lower().startswith('mailto:'):
                save('email',href,final)
            elif href.lower().startswith('tel:'):
                save('phone',href,final)
            elif len(visited)==1 and not queue and re.search('контакты|байланыс|contacts?',a.text()[:80],re.I):
                child=safe_link(urljoin(final,href))
                if child and urlsplit(child).hostname==urlsplit(final).hostname and child!=final:
                    queue.append(child)
        for n in tree.all():
            if n.attrs.get('itemprop') in ('telephone','email'):
                save('phone' if n.attrs['itemprop']=='telephone' else 'email',n.attrs.get('content') or n.text(),final)
        if all(result[k] for k in ('phone','email')):
            break
    return result

def enrich_contacts(network,rows,limit=5):
    from concurrent.futures import ThreadPoolExecutor
    candidates=[r for r in rows if r.get('url') and r.get('origin') in
        ('Справочник РК','Satu','Allbiz','Tenderbot','Продавец товара') and not r.get('broad')
        and not (r.get('phone') and r.get('email'))]
    candidates.sort(key=lambda r:(r.get('origin') not in ('Satu','Справочник РК'),bool(r.get('phone') or r.get('email'))))
    def find(row):
        try:
            hit=lookup(network,row['url'],row['name'])
            for k in ('phone','email','website'):
                if hit.get(k) and not row.get(k):
                    row[k]=hit[k]
                    row.setdefault('contact_sources',{})[k]=hit['sources'].get(k,row['url'])
            row['contact_checked_at']=hit['checked_at']
        except (TypeError,ValueError,KeyError,OSError,RecursionError,AttributeError):
            row['contact_notice']='Проверьте контакты вручную'
    if candidates:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(find,candidates[:limit]))
    return sum(bool(r.get('phone') or r.get('email')) for r in rows)


def parse_feed(text,filename):
    """Import an authorized JSON price/stock export supplied by a merchant."""
    from .parsers import product_record,availability
    from .matching import money
    data=json.loads(text)
    from .inventory import supplier_date, warnings_for
    items=data.get('offers',data.get('products')) if isinstance(data,dict) else data
    if not isinstance(items,list) or not 1<=len(items)<=10000:
        raise ValueError('Нужен JSON с массивом offers или products, от 1 до 10 000 строк.')
    result=[]
    for i,row in enumerate(items,1):
        if not isinstance(row,dict):
            raise ValueError(f'Строка {i} · неверный формат')
        unit=unit_name(row.get('unit'))
        price=money(row.get('price')) if re.fullmatch(r'\d{1,12}(?:[.,]\d{1,2})?',str(row.get('price'))) else None
        name=str(row.get('title') or row.get('name') or '').strip()
        cur=str(row.get('currency') or '').upper()
        if not price or not name or unit not in UNIT_LABELS or cur not in ('KZT','RUB','USD','EUR'):
            raise ValueError(f'Строка {i} · проверьте название, цену, валюту и единицу цены.')
        raw=row.get('stock',row.get('quantity_in_stock'))
        count=inventory(raw,unit)
        if raw not in ('',None) and (count is None or row.get('stock_unit') and unit_name(row['stock_unit'])!=unit):
            raise ValueError(f'Строка {i} · остаток должен быть выражен в единицах цены.')
        specs=row.get('specs') or {}
        if not isinstance(specs,dict) or len(specs)>150:
            raise ValueError(f'Строка {i} · некорректные характеристики.')
        result.append(product_record(title=name,model=str(row.get('model') or '')[:150],source=filename,
            reported_at=supplier_date(row,data),warehouse=str(row.get('warehouse') or row.get('storeId') or '')[:120],
            sku=str(row.get('sku') or '')[:120],brand=str(row.get('brand') or '')[:120],
            contents=str(row.get('contents') or '')[:400],pack_qty=row.get('pack_qty'),
            vat_basis=row.get('vat_basis') if row.get('vat_basis') in ('included','excluded') else 'unknown',
            origin='catalog',price=price,unit=unit,currency=cur,stock=count,stock_source='Выгрузка поставщика · '+filename,
            seller=str(row.get('seller') or '')[:200],phone=public_contact(row.get('phone'),'phone'),
            email=public_contact(row.get('email'),'email'),available=availability(row.get('available')),
            url=str(row.get('url') or ''),image_url=str(row.get('image_url') or ''),
            specs={str(k)[:120]:str(v)[:500] for k,v in specs.items()}))
    return result,warnings_for(result)
