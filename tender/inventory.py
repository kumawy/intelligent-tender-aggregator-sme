"""Supplier clocks are independent of file import and HTTP download times."""
from datetime import datetime, timedelta, timezone
import re

KZ = timezone(timedelta(hours=5))
DATE_KEYS = ('stock_updated_at','as_of','updated_at','generated_at','fetched_at','timestamp','date','дата выгрузки','дата обновления','дата остатка','актуально на','дата')


def timestamp(raw):
    value = str(raw or '').strip()
    if not value:
        return ''
    try:
        if re.fullmatch(r'\d{10}|\d{13}',value):
            t = datetime.fromtimestamp(int(value)/(1000 if len(value)==13 else 1),timezone.utc)
        elif re.fullmatch(r'[3-6]\d{4}(?:[.,]\d+)?',value):
            t = datetime(1899,12,30)+timedelta(days=float(value.replace(',','.')))
        elif re.match(r'^\d\d\.\d\d\.\d{4}',value):
            t = datetime.fromisoformat(value[6:10]+'-'+value[3:5]+'-'+value[:2]+value[10:])
        else:
            t = datetime.fromisoformat(value.replace('Z','+00:00'))
        return (t if t.tzinfo else t.replace(tzinfo=KZ)).astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        return ''


def supplier_date(*rows):
    # Do not let a newer file timestamp hide older row data.
    values=[timestamp(row[k]) for row in rows if isinstance(row,dict)
            for k in DATE_KEYS if row.get(k) not in (None,'')]
    if any(not v or datetime.fromisoformat(v)>datetime.now(timezone.utc)+timedelta(minutes=5) for v in values):
        return ''
    return min(values,default='')


def clock(product):
    if product.get('origin')=='catalog' and not product.get('demo'):
        return product.get('reported_at') or ''
    return product.get('fetched_at') or ''


def freshness(product, now=None):
    stamp=timestamp(clock(product))
    if not stamp:
        return 'unknown'
    age=(now or datetime.now(timezone.utc))-datetime.fromisoformat(stamp)
    if age < -timedelta(minutes=5):
        return 'unknown'
    return 'pass' if age<timedelta(hours=24) else 'fail'


def warnings_for(rows):
    unverified=sum(freshness(row)!='pass' for row in rows)
    return [f'Без актуальной даты поставщика · {unverified}. Цена и остаток требуют сверки.'] if unverified else []


def kaspi_xml(root, filename):
    """Read a merchant-provided Kaspi XML file. No inference between city and store IDs."""
    from .parsers import product_record
    from .vendor_data import inventory
    for node in root.iter():
        node.tag=node.tag.split('}')[-1]
    company=(root.findtext('company') or filename).strip()
    rows=[]
    for pos,offer in enumerate(root.findall('./offers/offer'),1):
        sku=(offer.get('sku') or '').strip()
        title=(offer.findtext('model') or '').strip()
        stores=offer.findall('./availabilities/availability')
        cities=offer.findall('./cityprices/cityprice')
        prices=[(e.get('cityId',''),e.text) for e in cities] if cities else [('',offer.findtext('price'))]
        if not sku or not title or not stores or not prices:
            raise ValueError(f'Kaspi XML · строка {pos}, проверьте модель, артикул и склады')
        for city,amount in prices:
            if (cities and not city) or not re.fullmatch(r'[1-9]\d{0,11}',(amount or '').strip()):
                raise ValueError(f'Kaspi XML · строка {pos}, проверьте город и цену в тенге')
            matches=[s for s in stores if s.get('cityId')==city] if city else stores
            # A regional price alone cannot confirm stock at any warehouse.
            for store in matches or [None]:
                attrs=store.attrib if store is not None else {}
                depot=attrs.get('storeId','').strip()
                active=attrs.get('available','').lower()
                preorder=attrs.get('preOrder','0').strip() not in ('','0')
                count=inventory(attrs.get('stockCount'),'шт') if depot and active=='yes' and not preorder else None
                rows.append(product_record(title=title,model=title,brand=offer.findtext('brand') or '',
                    sku=sku,source=filename,seller=company,price=amount,currency='KZT',vat_basis='included',
                    unit='шт',origin='catalog',warehouse=depot,price_city=city,preorder=preorder,
                    reported_at=supplier_date(attrs,offer.attrib,root.attrib),stock=count,
                    available=False if active=='no' else True if active=='yes' and not preorder else None,
                    stock_source='Kaspi XML · '+(depot or 'уточнить склад для города '+city)))
                if len(rows)>10000:
                    raise ValueError('Более 10 000 предложений. Разделите выгрузку по складам.')
    if not rows:
        raise ValueError('В XML Kaspi отсутствуют предложения')
    notes=warnings_for(rows)
    if any(r['price_city'] and not r['warehouse'] for r in rows):
        notes.append('Город цены не связан со складом. Сверьте остаток у продавца.')
    return rows,notes
