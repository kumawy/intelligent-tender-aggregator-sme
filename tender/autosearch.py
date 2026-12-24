"""Resumable category/budget search of public listings and configured feeds.

Unknown fields are kept unknown. No login wall, CAPTCHA or subscription is bypassed.
"""
import copy
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import re
import time
import uuid
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from .htmltree import Tree, Element
from .connections import normalize_tender, feed_read, request_json
from .economics import number, parse_date
from .parsers import now
from .workstore import digest

CATEGORIES = {
    'all': {'name':'Все товары', 'queries':['']},
    'furniture': {'name':'Мебель и производственные столы','queries':['стол','стул','шкаф'],'terms':['мебел','стол','стул','шкаф','кресл','стеллаж','диван','кровать','үстел','орындық']},
    'computers': {'name':'Компьютеры и оргтехника','queries':['компьютер','ноутбук','принтер'],'terms':['компьютер','ноутбук','принтер','монитор','сканер','картридж','накопител','сервер','мышь','клавиатур']},
    'office': {'name':'Канцелярия и бумага','queries':['бумага','канцеляр','ручка'],'terms':['бумаг','канцеляр','ручка','папка','тетрад','карандаш','степлер','қағаз']},
    'cleaning': {'name':'Хозяйственные товары и уборка','queries':['моющее','мыло','мешки'],'terms':['моющ','мыло','мыл','чистящ','швабр','ведро','мусор','мешки','салфет','перчатк','щетк','сабын']},
    'tools': {'name':'Инструменты и оборудование','queries':['инструмент','дрель','насос'],'terms':['инструмент','дрель','перфоратор','насос','станок','компрессор','аппарат','сверл','инвертор']},
    'construction': {'name':'Стройматериалы и сантехника','queries':['цемент','краска','труба'],'terms':['цемент','краск','труб','кирпич','плитк','смесител','сантех','гипс','клей','доска','песок']},
    'electric': {'name':'Электрика и освещение','queries':['кабель','светильник','лампа'],'terms':['кабел','светильник','ламп','провод','розетк','выключател','автоматический выключатель','щиток']},
    'appliances': {'name':'Бытовая и климатическая техника','queries':['холодильник','кондиционер','чайник'],'terms':['холодильник','кондиционер','чайник','печь','плита','стиральн','вентилятор','обогревател']},
    'textile': {'name':'Одежда, текстиль и спецодежда','queries':['одежда','белье','обувь'],'terms':['одежд','бель','обув','ткань','полотен','халат','костюм','куртк','перчатк','киім']},
    'food': {'name':'Продукты питания','queries':['молоко','мясо','овощи'],'terms':['молок','мяс','овощ','хлеб','крупа','сахар','мука','масло сливочное','фрукт','рыба','кефир','сыр','сүт']},
    'auto': {'name':'Автотовары и запчасти','queries':['шина','запасные части','аккумулятор'],'terms':['шин','запчаст','запасн','аккумулятор','автомобил','фильтр масляный','автошин']},
    'custom': {'name':'Своя категория / точный запрос','queries':[]},
}
PUBLIC_SOURCES = [
    {'id':'public_omarket','name':'OMarket · Tenderbot','url':'https://tenderbot.kz/preorders'},
    {'id':'public_mitwork','name':'MITWORK','url':'https://eep.mitwork.kz/ru/publics/lots'},
    {'id':'public_goszakup','name':'Госзакуп РК','url':'https://goszakup.gov.kz/ru/search/lots'},
    {'id':'public_samruk','name':'Самрук-Қазына','url':'https://zakup.sk.kz/#/ext?tabs=lot'},
    {'id':'public_tenderplus','name':'TenderPlus','url':'https://tenderplus.kz/zakupki'}]
# N01: a repeated search starts every 30 minutes.
INTERVAL = 30
VOID_VALUES = {'не указано','не задан','не указан','неизвестно',''}

def amount(text):
    value=re.sub(r'[^\d,.\-]', '', str(text).replace('\xa0',''))
    if not value or '-' in value:
        return None
    try:
        result=float(number(value.replace(',','.')))
        return result if result>0 else None
    except ValueError:
        return None

def validate(data):
    category=str(data.get('category','all'))
    if category not in CATEGORIES:
        raise ValueError('Выберите категорию товаров')
    query=str(data.get('query','')).strip()[:250]
    if category=='custom' and not query:
        raise ValueError('Для своей категории укажите название товара')
    maximum=float(number(data.get('max_budget') if data.get('max_budget') not in (None,'') else 10**12,0,10**12))
    minimum=float(number(data.get('min_budget'),0,10**12))
    if not maximum or minimum>maximum:
        raise ValueError('Укажите максимальный бюджет лота; нижняя граница не должна быть больше верхней')
    sources=data.get('sources') or [s['id'] for s in PUBLIC_SOURCES]
    if not isinstance(sources,list) or len(sources)>20 or any(not isinstance(x,str) for x in sources):
        raise ValueError('Некорректные источники')
    return {'category':category,'query':query,'max_budget':maximum,'min_budget':minimum,
            'region':str(data.get('region','')).strip()[:150],'exclude':str(data.get('exclude','')).strip()[:500],
            'codes':str(data.get('codes','')).strip()[:300], 'sources':list(dict.fromkeys(sources)),
            'active_only':bool(data.get('active_only',True)), 'goods_only':True,
            'pages_per_query':int(number(data.get('pages_per_query'),2,10)) or 2,
            'max_details':int(number(data.get('max_details'),25,100)),
            'interval_minutes':max(15,int(number(data.get('interval_minutes'),INTERVAL,10080))),
            'scheduled':bool(data.get('scheduled',False)), 'name':str(data.get('name') or query or CATEGORIES[category]['name'])[:180]}

def listing_url(source, query, spec):
    if source=='public_omarket':
        return 'https://api.tenderbot.kz/api/preorders/list?page=1'
    if source=='public_mitwork':
        p={'filter[search]':query,'filter[type][]':'G','filter[amount_from]':spec['min_budget'],'filter[amount_to]':spec['max_budget']}
        if spec['active_only']: p['filter[lot_status]']='5'
        return 'https://eep.mitwork.kz/ru/publics/lots?'+urlencode(p)
    if source=='public_samruk':
        return samruk_url(query,spec['active_only'],1)
    if source=='public_goszakup':
        p={'filter[name]':query,'filter[amount_from]':spec['min_budget'],'filter[amount_to]':spec['max_budget'],'filter[trade_type]':'g','count_record':50}
        if spec['active_only']:
            p['filter[more]']='5'
        if spec['codes'] and ',' not in spec['codes']:
            p['filter[enstru]']=spec['codes']
        return 'https://old.goszakup.gov.kz/ru/search/lots?'+urlencode(p)
    p={'s[keywords]':query,'s[beginSum]':spec['min_budget'],'s[endSum]':spec['max_budget'],'s[not_overdue]':int(spec['active_only']),'s[enable_without_cost]':0}
    return 'https://tenderplus.kz/zakupki?'+urlencode(p)

def next_page(tree, url):
    try:current=int(parse_qs(urlsplit(url).query).get('page',['1'])[0])
    except ValueError:return ''
    for group in tree.all(cls='pagination'):
        for a in group.all('a'):
            target=urljoin(url,a.attrs.get('href',''))
            parsed=urlsplit(target)
            try:
                page=int(parse_qs(parsed.query).get('page',['0'])[0])
            except ValueError:
                continue
            if parsed.netloc==urlsplit(url).netloc and parsed.path==urlsplit(url).path and page==current+1:
                return target
    return ''

def parse_listing(html, url, source):
    tree=Tree(html).root; rows=[]
    if '/login' in urlsplit(url).path:
        raise ValueError('Источник требует входа; подключите API или откройте источник в браузере')
    if source=='public_goszakup':
        for tr in tree.all('tr'):
            cells=[n for n in tr.children if isinstance(n,Element) and n.tag=='td']
            if len(cells)!=7:
                continue
            card=next((a for a in cells[2].all('a') if re.search(r'/subpriceoffer/index/\d+/\d+',a.attrs.get('href',''))),None)
            if not card:
                continue
            announcement=cells[1].first('a')
            customer=re.split(r'Заказчик\s*:',cells[1].text(),maxsplit=1)
            row={'title':card.text(), 'url':urljoin(url,card.attrs['href']), 'lot_number':cells[0].text(),
                 'quantity':amount(cells[3].text()),'budget':amount(cells[4].text()),'status':cells[6].text(),
                 'customer':customer[1].strip() if len(customer)>1 else '', 'raw_spec':announcement.text() if announcement else '',
                 'tender_number':announcement.text().split()[0] if announcement else '', 'procurement_kind':'goods'}
            row=normalize_tender(row,'Госзакуп');row.update(provider=source,listing_url=url,budget_basis='Сумма лота на площадке; НДС уточнить',procurement_kind='goods',method=cells[5].text()[:200])
            rows.append(row)
    elif source=='public_mitwork':
        for tr in tree.all('tr',cls='item'):
            cells=[n for n in tr.children if isinstance(n,Element) and n.tag=='td']
            if len(cells)<6: continue
            card=cells[1].first('a')
            link=urljoin(url,card.attrs.get('href','')) if card else ''
            if urlsplit(link).hostname!='eep.mitwork.kz' or not re.fullmatch(r'/ru/publics/lot/\d+',urlsplit(link).path): continue
            code=cells[1].first(cls='label')
            buyer=cells[4].first('a')
            row=normalize_tender({'title':card.text(),'url':link,'lot_number':cells[0].text(),
                'enstru':code.text() if code else '', 'raw_spec':cells[2].text()[:2400], 'budget':amount(cells[3].text()),
                'customer':buyer.attrs.get('title') or buyer.text() if buyer else cells[4].text(),'status':cells[5].text()},'MITWORK')
            if row:
                row.update(provider=source,listing_url=url,budget_vat='excluded',procurement_kind='goods')
                rows.append(row)
    elif source=='public_tenderplus':
        for node in tree.all():
            if not re.fullmatch(r'\d+',node.attrs.get('data-key','')):
                continue
            title=node.first('h2');card=title.first('a') if title else None
            if not card or not re.fullmatch(r'/zakupki/\d+',urlsplit(urljoin(url,card.attrs.get('href',''))).path):
                continue
            price=node.first(cls='amount');status=node.first(cls='status');details=node.first(cls='details')
            places=[n.text().split(':',1)[-1].strip() for n in node.all(cls='description-region') if n.text().startswith(('Регион:','Место поставки:'))]
            dates=re.findall(r'\b\d{2}\.\d{2}\.\d{4}\b',details.text() if details else '')
            deadline=datetime.strptime(dates[1],'%d.%m.%Y').strftime('%Y-%m-%d') if len(dates)>1 else ''
            row=normalize_tender({'title':card.text(),'url':urljoin(url,card.attrs['href']),'lot_number':node.attrs['data-key'],
               'budget':amount(price.text()) if price else None,'status':status.text().split(':',1)[-1].strip() if status else '',
               'city':'; '.join(p for p in places if p.casefold() not in VOID_VALUES),'deadline':deadline},'TenderPlus')
            row.update(provider=source,listing_url=url,deadline_precision='date' if deadline else '',budget_basis='Сумма открытого каталога; сверить с оригиналом')
            rows.append(row)
    if not rows and not any(t in tree.text().casefold() for t in ('ничего не найдено','не найдено ни','нет результатов','нет данных','0 лотов','по вашему запросу','ничего не найден','не найдено записей','из 0 записей','тендеров не найдено')):
        raise ValueError('Каталог не предоставил читаемые лоты. Возможны вход, изменение страницы или ограничение доступа')
    return rows,next_page(tree,url)

def enrich_goszakup(html, row):
    tree=Tree(html).root; fields={}
    for tr in tree.all('tr'):
        cells=[n for n in tr.children if isinstance(n,Element) and n.tag in ('th','td')]
        if len(cells)==2:
            fields[cells[0].text().strip().rstrip(':').casefold()]=cells[1].text()
    if not fields.get('наименование тру') or not fields.get('количество'):
        raise ValueError('Подробная карточка лота недоступна')
    result={**row}
    result['conditions']=list(row.get('conditions',[]))+field_restrictions(fields)
    mapping={'наименование тру':'title','наименование заказчика':'customer','код тру':'enstru','единица измерения':'unit',
             'дата окончания приема заявок':'deadline','способ закупки':'method','статус лота':'status','срок поставки тру':'delivery_terms','место поставки товара, като':'city'}
    for key,field in mapping.items():
        if fields.get(key):result[field]=fields[key]
    result['quantity']=amount(fields.get('количество',''))
    result['budget']=amount(fields.get('запланированная сумма','')) or row.get('budget')
    result['unit']=unit_name(result.get('unit'))
    lines=[('Наименование товара',result['title']),('Количество',result['quantity']),('Единица измерения',result.get('unit','')),('Сумма лота',result['budget'])]
    lines += [(k,fields.get(k,'')) for k in ('краткая характеристика','дополнительная характеристика','срок поставки тру','условия поставки инкотермс','размер авансового платежа %')]
    result['raw_spec']='\n'.join(f'{k}: {v}' for k,v in lines if v not in ('',None))
    result['delivery_term']=result.get('delivery_terms','')[:500]
    result['detail_checked_at']=now();result['observed_at']=now()
    result['attachments']=[{'url':urljoin(row['url'],a.attrs.get('href','')),'title':a.text()[:200]} for a in tree.all('a') if a.attrs.get('href') and (re.search(r'техническ\w+ спецификац|техникалық ерекшелік',a.text(),re.I) or re.search(r'\.(?:pdf|docx|xlsx)(?:\?|$)',a.attrs.get('href',''),re.I))][:20]
    result['content_hash']=digest({k:v for k,v in result.items() if k not in ('observed_at','detail_checked_at','content_hash')})
    return result

from .lot_rules import unit_name, priority_labels, field_restrictions

def enrich_mitwork(html,row):
    root=Tree(html).root
    table=next((n for n in root.all('table') if n.attrs.get('id')=='w0'),None)
    if not table: raise ValueError('Карточка MITWORK недоступна')
    fields={r.first('th').text():r.first('td').text() for r in table.all('tr') if r.first('th') and r.first('td')}
    meta=next((n.attrs.get('content','') for n in root.all('meta') if n.attrs.get('name')=='description'),'')
    ident=re.search(r'Лот\s*#(\d+)',meta)
    if ident and str(row['lot_number'])!=ident[1]: raise ValueError('Номер лота MITWORK изменился')
    result={**row}
    result['conditions']=list(row.get('conditions',[]))+field_restrictions(fields)
    for name,field in [('Описание на русском языке','raw_spec'),('Срок поставки на русском языке','delivery_term'),
                       ('Код КТРУ','enstru'),('Заказчик','customer'),('Наименование на русском языке','title')]:
        if fields.get(name): result[field]=fields[name][:500 if field!='raw_spec' else 8000]
    total=re.search(r'(?:KZT|₸|тг)\s*[xх×*]\s*([\d\s.,]+)\s+(.+?)\s*=\s*([\d\s.,]+)',fields.get('Расчет полной стоимости',''),re.I)
    if total:
        result.update(quantity=amount(total[1]),unit=unit_name(total[2]),budget=amount(total[3]) or row['budget'])
    elif fields.get('Количество'):result['quantity']=amount(fields['Количество'])
    extra=fields.get('Дополнительная характеристика на русском языке')
    if extra:result['raw_spec']+='\n'+extra[:2400]
    end=re.search(r'срок до\s*-\s*(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)',meta)
    if end: result['deadline']=end[1].replace(' ','T')+'+05:00'
    place=next((n for n in root.all('div') if n.attrs.get('id')=='w1'),None)
    if place:
        cities=[cells[1].text() for tr in place.all('tr') if len(cells:=list(tr.all('td')))==3]
        if cities: result['city']='; '.join(dict.fromkeys(cities))[:500]
    attachments=[]
    for tr in root.all('tr'):
        cells=list(tr.all('td'))
        label=next((c.text() for c in cells if re.search(r'\.(pdf|docx|xlsx)\s*$',c.text(),re.I)),'')
        if not label or not re.search(r'технич|техникалық|специфик|(?:^|\W|_)(?:тс|тз)(?:\W|_|$)',label,re.I):
            continue
        for a in tr.all('a'):
            target=urljoin(row['url'],a.attrs.get('href',''))
            if urlsplit(target).hostname=='eep.mitwork.kz' and '/files/download/' in target:
                attachments.append({'url':target,'title':label[:200]})
    result['attachments']=attachments[:10]
    return result

def samruk_url(query,active,page,lot=''):
    p={'tabs':'lot','q':query}
    if active: p.update(adst='PUBLISHED',lst='PUBLISHED')
    p['page']=page
    return 'https://zakup.sk.kz/#/ext'+(f'(popup:item/{lot}/lot)' if lot else '')+'?'+urlencode(p)

def samruk_data(url,network,lot=''):
    from .browser import render
    def read(page,url):
        path='/eprocsearch/api/external/lots/'+(lot or 'filter')
        def wanted(response):
            parsed=urlsplit(response.url)
            return parsed.hostname=='zakup.sk.kz' and parsed.path==path
        with page.expect_response(wanted,timeout=22000) as event:
            page.goto(url,wait_until='domcontentloaded',timeout=18000)
        response=event.value
        if response.status!=200: raise ValueError(f'Самрук-Қазына вернул HTTP {response.status}')
        if len(response.body())>6*1024*1024: raise ValueError('Ответ больше 6 МБ')
        return response.json()
    try:return render(url,network,collect=read)
    except Exception as exc:
        if not isinstance(exc.__cause__,TimeoutError) and type(exc.__cause__).__name__!='TimeoutError':raise
        return render(url,network,collect=read)
    
def samruk_attachments(data):
    result=[]
    for doc in (data.get('lotDocuments') or []):
        if not isinstance(doc,dict) or doc.get('documentCategory')!='LOT_TECHNICAL_SPECIFICATION':
            continue
        uid=str(doc.get('fileUid') or '')
        if re.fullmatch(r'[a-zA-Z0-9_-]{10,150}',uid):
            result.append({'url':'https://zakup.sk.kz/eprocfilestorage/open-api/files/download/'+uid,
                           'title':str(doc.get('fileName') or 'ТЗ')[:200]})
    return result[:10]

def samruk_listing(data,page,spec):
    if not isinstance(data,list): raise ValueError('Нет списка лотов Самрук-Қазына')
    rows=[]
    for item in data:
        lot=str(item.get('id',''))
        if not re.fullmatch(r'\d+',lot) or item.get('tenderSubjectType') not in (None,'GOODS'): continue
        row=normalize_tender({'lot_number':item.get('number') or lot,'title':item.get('nameRu') or item.get('nameKk'),
            'budget':item.get('sumTruNoNds'),'deadline':item.get('acceptanceEndDateTime'),
            'status':item.get('lotStatus'),'url':samruk_url(page['query'],spec['active_only'],page['page'],lot)},'Самрук-Қазына')
        if row:
            row.update(provider='public_samruk',remote_id=lot,conditions=priority_labels(item),budget_vat='excluded')
            rows.append(row)
    cursor=samruk_url(page['query'],spec['active_only'],page['page']+1) if len(data)>=10 else ''
    return rows,cursor

def enrich(row,network):
    if row.get('detail_checked_at'):return row
    source=row.get('provider')
    if source=='public_samruk':
        lot=row['remote_id']
        d=samruk_data(row['url'],network,lot)
        if not isinstance(d,dict) or str(d.get('id'))!=lot: raise ValueError('Не совпадает номер лота')
        tru=d.get('truHistory') or {}
        attrs=[(a.get('attribute') or {}).get('ru','')+': '+str(a['nameRu']) for a in (d.get('goodsAttributeList') or []) if a.get('nameRu')]
        row={**row,'title':d.get('nameRu') or row['title'],'quantity':d.get('count'),'unit':unit_name((d.get('mkei') or {}).get('ru')),
            'customer':(d.get('customer') or {}).get('nameRu','')[:500],'city':d.get('deliveryLocationRu') or (d.get('deliveryKato') or {}).get('fullRu',''),
            'enstru':tru.get('code',''),'raw_spec':'\n'.join(filter(None,[tru.get('briefRu'),d.get('addAttributeRu'),*attrs]))[:8000],
            'conditions':priority_labels(d) or row.get('conditions',[]),
            'attachments':samruk_attachments(d),
            'tender_number':str(d.get('advertId') or ''),'budget':d.get('sumTruNoNds') or row['budget'],
            'deadline':d.get('acceptanceEndDateTime') or row['deadline'],'status':d.get('lotStatus') or row['status'],
            'procurement_kind':str(d.get('tenderSubjectType') or '').lower()}
    elif source in ('public_mitwork','public_goszakup'):
        html,final=network.get(row['url'])
        row=(enrich_mitwork if source=='public_mitwork' else enrich_goszakup)(html,row)
    else: return row
    row['content_hash']=digest({k:v for k,v in row.items() if k not in ('observed_at','detail_checked_at','content_hash','search_reason','search_verdict','lot_id','feed_id','updated_at','listing_url')})
    return {**row,'detail_checked_at':now(),'observed_at':now()}

def match(row, spec):
    from .relevance import stem,words,subject
    title=str(row.get('title','')).casefold().replace('ё','е')
    text=' '.join(str(row.get(k,'')) for k in ('title','raw_spec','enstru')).casefold().replace('ё','е')
    if row.get('procurement_kind') in ('works','services') or re.match(r'^(работ[аы]|услуг[аи])\b',title):return 'excluded','Работы или услуги'
    terms=[s.strip().casefold() for s in spec.get('exclude','').split(',') if s.strip()]
    if any(t in text for t in terms):return 'excluded','Стоп-слово'
    category=CATEGORIES[spec['category']]
    if category.get('terms') and not any(t in text for t in category['terms']):return 'excluded','Другая категория'
    partial=False
    if spec.get('query'):
        tokens={stem(w) for w in words(spec['query'])}
        if not tokens.issubset({stem(w) for w in words(text)}):
            if not spec.get('broad') or stem(subject(words(spec['query']))) not in {stem(w) for w in words(title)}:
                return 'excluded','Не соответствует запросу'
            partial=True
        if len(tokens)==1 and not tokens.intersection(stem(w) for w in words(title)) and not spec.get('codes'):
            return 'excluded','Упоминание только в описании'
    price=amount(row.get('budget'))
    if price is not None and not spec['min_budget']<=price<=spec['max_budget']:return 'excluded','Вне бюджета'
    unknown=[]
    if partial:unknown.append('Совпадает вид товара. Сверьте характеристики')
    if price is None:unknown.append('Сумма лота не подтверждена')
    if row.get('conditions'):unknown.append('Уточните ограничения · '+', '.join(row['conditions']))
    if row.get('combined'):unknown.append('Часть объединённого предзаказа')
    if row.get('provider')=='public_goszakup' and not row.get('detail_checked_at'):
        unknown.append('Статус уточняется в карточке лота')
    if row.get('provider')=='public_samruk' and not row.get('detail_checked_at'):
        unknown.append('Вид закупки уточняется в карточке лота')
    if spec.get('region'):
        city=str(row.get('city','')).casefold()
        if not city or city in VOID_VALUES:unknown.append('Место поставки не указано')
        elif spec['region'].casefold() not in city:return 'excluded','Другой регион'
    if spec.get('codes'):
        if not row.get('enstru'):unknown.append('Код ЕНСТРУ не указан')
        elif not any(str(row['enstru']).startswith(c.strip()) for c in spec['codes'].split(',') if c.strip()):return 'excluded','Другой код ЕНСТРУ'
    if spec['active_only']:
        status=str(row.get('status','')).casefold()
        if any(s in status for s in ('отмен','заверш','итоги','состоялась','отказ','приостанов','рассмотрен','заключен','closed','cancel','awarded')):return 'excluded','Приём завершён или приостановлен'
        deadline=parse_date(row.get('deadline'))
        if deadline and deadline<=datetime.now(timezone.utc):return 'excluded','Срок подачи прошёл или время последнего дня не подтверждено'
        if not deadline and not any(s in status for s in ('прием','приём','подач','accept','open')):unknown.append('Актуальность закупки не подтверждена')
    return ('review','; '.join(unknown)) if unknown else ('match','Категория и бюджет соответствуют фильтру')

def create(work,data,rule=None,auto=False):
    spec=validate(data)
    if rule:spec['watch']=rule['id']
    if auto:spec['auto']=True
    allowed={s['id'] for s in PUBLIC_SOURCES}|{f['id'] for f in work.db.list('feed') if f.get('dataset')!='awards'}
    if any(s not in allowed for s in spec['sources']):raise ValueError('Неизвестный источник автопоиска')
    key='watch-'+rule['id'] if rule else str(data.get('id') or uuid.uuid4().hex)
    if data.get('id') and not rule and not work.db.get('hunt',key):raise ValueError('Поиск не найден')
    previous=work.db.get('hunt',key,{})
    if any(t['kind']=='hunt' and t['target']==key and t['state'] in ('queued','running') for t in work.db.list('task')):raise ValueError('Этот поиск уже выполняется')
    queries=[spec['query']] if spec['query'] else CATEGORIES[spec['category']]['queries']
    if rule:queries=[k.strip()[:250] for k in str(rule.get('keywords','')).split(',') if k.strip()][:4] or ['']
    from .relevance import words,subject
    tokens=words(spec['query'])
    if len(tokens)>1 and not any(c.isdigit() for c in spec['query']) and spec['category']!='custom':
        queries.append(subject(tokens))
        spec['broad']=True
    pages=[]
    for source in spec['sources']:
        if source.startswith('public_'):
            pages.extend({'source':source,'query':q,'url':listing_url(source,q,spec),'page':1} for q in ([''] if source=='public_omarket' else queries))
        else:pages.append({'source':source,'query':spec['query'] or ', '.join(queries),'cursor':'','page':1})
    run=work.db.put('hunt',{**previous,'id':key,'spec':spec,'state':'queued','pages':pages,'seen_pages':[], 'items':[], 'sources':{},
                          'detail_queue':[],'scanned':0,'excluded':0,'pages_read':0,'notices':[], 'started_at':now(),'last_run_epoch':time.time()})
    work.queue('hunt',key)
    return run

def preorders(payload,page):
    data=payload.get('data') if isinstance(payload,dict) else None
    if not isinstance(data,dict) or not isinstance(data.get('data'),list) or data.get('current_page')!=page:
        raise ValueError('Каталог предзаказов Tenderbot недоступен')
    rows=[]
    for order in data['data']:
        if not order.get('active'):continue
        number=str(order.get('external_id',''))
        if not number.isdecimal():continue
        city='; '.join(dict.fromkeys(d['name_ru'] for d in (order.get('deliveries') or []) if d.get('name_ru')))
        products=order.get('products') or []
        for item in products:
            title=item.get('name_ru') or order.get('name_ru')
            if not title:continue
            flags=[name for k,name in [('is_otp','ОТП'),('is_ooi','ООИ'),('is_distributor','Дистрибьютор'),('is_closed','Закрытая категория')] if item.get(k)]
            conditions=[item.get('enstru_desc_ru'),item.get('supply_date')]
            if flags:conditions.append('Проверить условия участия · '+', '.join(flags))
            if len(products)>1:conditions.append('Часть объединённого предзаказа. Сверьте все позиции.')
            raw={'title':title,'lot_number':number,'url':'https://sell.omarket.kz/preorders/'+number,
                 'customer':order.get('customer_name_ru'),'quantity':item.get('count'),'unit':unit_name(item.get('unit')),
                 'budget':item.get('amount'),'status':'Открыт','enstru':item.get('enstru'),'city':city,
                 'raw_spec':'\n'.join(filter(None,conditions)),'deadline':order.get('expires_at')}
            row=normalize_tender(raw,'OMarket · Tenderbot')
            row.update(method='Электронный магазин',published_at=str(order.get('created_at') or ''))
            row.update(id=digest(['public_omarket',number,item.get('id') or title])[:32],provider='public_omarket',
                delivery_term=str(item.get('supply_date') or '')[:500],conditions=flags,combined=len(products)>1)
            rows.append(row)
    return rows,('https://api.tenderbot.kz/api/preorders/list?page='+str(page+1)) if data.get('last_page',page)>page else ''

def read_page(work,page,spec):
    source=page['source']
    network=work.app.searcher.network
    if source=='public_omarket':
        return preorders(request_json('https://api.tenderbot.kz/api/preorders/list?page='+str(page['page']),timeout=14),page['page'])
    if source=='public_samruk':
        return samruk_listing(samruk_data(page['url'],network),page,spec)
    token=work.app.server_settings().get('goszakup_token') if source=='public_goszakup' else ''
    if token:
        from . import ows
        try:
            return ows.search(token,page['query'],spec['active_only'],int(page['url'][4:]) if page['url'].startswith('ows:') else 0)
        except Exception:
            if page['url'].startswith('ows:'):raise
            page['note']='Госзакуп · официальный API не ответил, лоты взяты с открытой страницы. Проверьте токен в «Подключениях».'
    if source.startswith('public_'):
        html,final=network.get(page['url'])
        return parse_listing(html,final,source)
    feed=copy.deepcopy(work.db.get('feed',source))
    if not feed:raise ValueError('Источник удалён')
    feed['query']=page['query']
    return feed_read(feed,work.db.secret('feed_'+source),network,page.get('cursor',''))

def save_progress(work,run,task):
    run['notices']=list(dict.fromkeys(run['notices']))[:20]
    with work.task_lock:
        current=work.db.get('hunt',run['id'],{})
        if current.get('state')=='cancelled':
            task['state']='cancelled'
            return False
        run['spec']['scheduled']=current.get('spec',run['spec'])['scheduled']
        work.db.put('hunt',run)
        return True

def wanted(work,row,spec):
    from .workspace import filtered
    rule=work.db.get('rule',spec['watch'])
    return bool(rule and filtered(row,rule))

def announce_run(work,run,rows):
    """A repeated search tells only about lots it has not shown before."""
    from .delivery import announce,remember
    spec=run['spec']
    if spec.get('watch'):
        rule=work.db.get('rule',spec['watch'])
        if rule and rule.get('enabled'):announce(work,'rule-'+rule['id'],rule['name'],rows)
    elif spec.get('scheduled'):
        if spec.get('auto'):announce(work,'hunt-'+run['id'],spec['name'],rows)
        else:remember(work,'hunt-'+run['id'],rows)

def watch(work,rule):
    """Run a saved search by itself, not only inside the searches made by hand."""
    spec={'category':'all','query':'','region':rule.get('region') or '','exclude':rule.get('exclude') or '','codes':rule.get('codes') or '',
          'min_budget':rule.get('min_budget'),'max_budget':rule.get('max_budget'),'active_only':rule.get('active_only',True),
          'pages_per_query':1,'max_details':10,'name':rule['name']}
    return create(work,spec,rule=rule,auto=True)

def step(work,task):
    run=work.db.get('hunt',task['target'])
    if not run:raise ValueError('Поиск удалён')
    if run.get('state')=='cancelled':task['state']='cancelled';return
    spec=run['spec'];run['state']='running'
    if run['pages']:
        batch={}
        for page in run['pages']:
            batch.setdefault(page['source'],page)
            if len(batch)>=5: break
        with ThreadPoolExecutor(max_workers=5) as pool:
          pending={pool.submit(read_page,work,page,spec):page for page in batch.values()}
          for future in as_completed(pending):
            page=pending[future]
            run['pages'].remove(page)
            source=page['source']
            status=run['sources'].setdefault(source,{'pages':0,'count':0,'errors':[]})
            marker=page.get('url') or source+'|'+page.get('cursor','')
            if marker in run['seen_pages']:continue
            run['seen_pages'].append(marker)
            try:
                rows,cursor=future.result()
                if page.get('note'):run['notices'].append(page['note'])
                if source=='public_omarket':
                    run['notices'].append('OMarket · фильтры применены к открытым страницам Tenderbot. Для полного списка используйте кабинет поставщика.')
                status['pages']+=1;status['count']+=len(rows);status['state']='ok';run['pages_read']+=1;run['scanned']+=len(rows)
                known={r['id']:r for r in run['items']}
                for row in rows:
                    verdict,reason=match(row,spec)
                    if verdict=='excluded':run['excluded']+=1;continue
                    if spec.get('watch') and not wanted(work,row,spec):run['excluded']+=1;continue
                    if row['id'] not in known and len(known)<500:
                        saved=work.db.get('tender',row['id'],{}) if spec.get('auto') and not row.get('detail_checked_at') else {}
                        if saved.get('detail_checked_at'):row=work.refreshed(saved,row)
                        row.update(search_verdict=verdict,search_reason=reason)
                        known[row['id']]=row
                        if not row.get('detail_checked_at') and row.get('provider') in ('public_mitwork','public_goszakup','public_samruk') and len(run['detail_queue'])+run.get('details_read',0)<spec['max_details']:
                            run['detail_queue'].append(row['id'])
                run['items']=list(known.values())
                if len(known)>=500:run['notices'].append('Сохранено не более 500 кандидатов. Уточните категорию, регион или запрос.')
                if cursor:
                    if page['page']<spec['pages_per_query']:
                        run['pages'].append({**page,'page':page['page']+1,**({'url':cursor} if source.startswith('public_') else {'cursor':cursor})})
                    else:
                        label=next((s['name'] for s in PUBLIC_SOURCES if s['id']==source),work.db.get('feed',source,{}).get('name',source))
                        run['notices'].append('Достигнут предел страниц: '+label+'. Увеличьте глубину поиска при необходимости.')
            except Exception as exc:
                message=str(exc)[:350]
                status['state']='error';status['errors'].append(message)
                # Do not retry the same unavailable provider for every category synonym.
                if not (spec.get('broad') and 'не предоставил читаемые лоты' in message):
                    run['pages']=[p for p in run['pages'] if p['source']!=source]
            if not save_progress(work,run,task):return
        task.update(message=f"Проверено страниц: {run['pages_read']}. Найдено кандидатов: {len(run['items'])}")
    elif run['detail_queue']:
        key=run['detail_queue'].pop(0)
        row=next((r for r in run['items'] if r['id']==key),None)
        if row:
            try:
                enriched=enrich(row,work.app.searcher.network)
                verdict,reason=match(enriched,spec)
                enriched.update(search_verdict=verdict,search_reason=reason)
                run['items']=[enriched if r['id']==key else r for r in run['items']]
            except Exception as exc:
                row['detail_error']=str(exc)[:300]
        run['details_read']=run.get('details_read',0)+1
        task.update(message=f"Уточняем условия лотов: {run['details_read']}. Осталось карточек: {len(run['detail_queue'])}")
    else:
        run['state']='done';run['completed_at']=now()
        kept=[r for r in run['items'] if r['search_verdict']!='excluded']
        run['items']=kept
        if kept:
            for i,item in enumerate(kept):
                saved=work.db.get('tender',item['id'],{})
                if saved.get('detail_checked_at','')>=run['started_at'] and not item.get('detail_checked_at'):
                    kept[i]=saved
            work.ingest(kept,'autosearch')
            announce_run(work,run,kept)
        matches=sum(r['search_verdict']=='match' for r in kept)
        run['match_count']=matches;run['review_count']=len(kept)-matches
        if not any(s.get('state')=='ok' for s in run['sources'].values()):
            run['state']='unavailable';message='Источники недоступны. Это не означает отсутствие тендеров.'
        else:message=f'Найдено подходящих лотов: {matches}. Требуют уточнения: {len(kept)-matches}.'
        task.update(state='done',message=message)
        if not spec.get('auto'):work.notify('hunt-'+run['id']+'-'+run['started_at'],'Автопоиск: '+spec['name'],message)
    save_progress(work,run,task)

def public_run(run):
    if not run:return {}
    return {k:v for k,v in run.items() if k not in ('pages','seen_pages','detail_queue')}
