"""Supplier leads. A directory entry never establishes price, stock or authorization."""
from urllib.parse import urljoin,urlsplit,quote
import re
import time
from .htmltree import Tree
from .parsers import safe_link, now
from .relevance import words,stem,subject
from .workstore import digest

# Search terms from the supplied supplier list. No inferred stock, lead time or price.
COMPANIES=[
 ('STN','https://stn.kz/partners','dealer','Компьютеры ноутбуки принтеры оргтехника электроника мониторы Lenovo Acer Samsung TP-Link Panasonic'),
 ('Al-Style','https://al-style.com/','dealer','Компьютеры ноутбуки сети роутеры коммутаторы серверы оборудование видеонаблюдение комплектующие кабели'),
 ('ELCO.KZ','https://elco.kz/','dealer','Комплектующие процессоры накопители память компьютеры AMD Gigabyte Kingston WD Seagate'),
 ('Астро БТ','https://astrobt.kz/','wholesale','Бытовая техника холодильники плиты стиральные машины телевизоры кондиционеры LG Midea Philips Hansa Polaris Qwatt'),
 ('Darmart Astana','https://www.darmart.kz/','wholesale','Бытовая техника холодильники плиты телевизоры стиральные машины Artel Shivaki Royal Астана'),
 ('Офис Эксперт','https://oe.kz/','wholesale','Офисная мебель столы стулья кресла шкафы бумага картриджи канцтовары канцелярия ручки хозтовары'),
 ('B2Bcompany.kz','https://www.b2bcompany.kz/','wholesale','Бумага А4 канцелярия канцтовары тетради упаковка бытовая химия хозтовары инвентарь'),
 ('Sunpaper','https://www.sunpaper.kz/','manufacturer','Бумажные полотенца туалетная бумага салфетки диспенсеры гигиена'),
 ('Маолин','https://maolin.kz/','manufacturer','Бумажные полотенца туалетная бумага салфетки диспенсеры гигиена'),
 ('МК-Металл Казахстан','https://mk-metall.kz/','wholesale','Металлопрокат листы металл сталь трубы арматура уголки стройматериалы'),
 ('Металлинвест','https://metallinvest.kz/','wholesale','Металлопрокат листы металл сталь трубы арматура уголки стройматериалы'),
 ('Шин Line','https://shinline.kz/landings/kupit-shiny-optom-v-kazakhstane/','wholesale','Шины автошины спецшины легковые грузовые колеса диски Michelin Continental Кама Белшина'),
 ('EMI Company','https://emicompany.kz/','wholesale','Шины автошины спецшины грузовые легковые карьерные колеса Michelin Continental Кама Белшина'),
]
RESOURCES=[
 {'name':'Tenderbot · дистрибьюторы','url':'https://tenderbot.kz/distributors','kind':'dealer'},
 {'name':'Optoviki.kz','url':'https://www.optoviki.kz/','kind':'wholesale'},
 {'name':'SADI Shop','url':'https://shop.sadi.kz/','kind':'wholesale'},
 {'name':'SADI · реестр компаний','url':'https://sadi.kz/provider/provider','kind':'wholesale'},
 {'name':'Allbiz','url':'https://kz.all.biz/','kind':'wholesale'}]

def lead(name,url,kind,profile,origin,**data):
    return dict(name=name[:220],url=safe_link(url),kind=kind,notes=profile[:700],origin=origin,
        verification='unverified',id=digest([origin,name.casefold()])[:32],found_at=now(),**data)

def fits(query,description):
    tokens=words(query)
    if not tokens:return False
    stems={stem(w) for w in words(description)}
    return stem(subject(tokens)) in stems or (len(tokens)>1 and sum(stem(w) in stems for w in tokens)>=2)

def contacts(query='',kinds=None):
    return [lead(name,url,kind,profile,'Справочник РК') for name,url,kind,profile in COMPANIES
            if (not kinds or kind in kinds) and (not query or fits(query,name+' '+profile))]

def extract_tenderbot(body):
    root=Tree(body).root
    rows=[]
    for item in root.all('article',cls='dist-card'):
        name=item.first(cls='dist-card__name')
        if not name:continue
        tags=item.first(cls='dist-card__tags')
        tags=tags.text() if tags else ''
        profile=item.first(cls='dist-card__brands')
        if not profile:continue
        hrefs=[a.attrs.get('href','') for a in item.all('a')]
        url=next((u for u in hrefs if safe_link(u)),'')
        tel=next((u[4:] for u in hrefs if u.startswith('tel:')),'')
        email=next((u[7:] for u in hrefs if u.startswith('mailto:') and '?' not in u),'')
        prices=item.first(cls='dist-card__price')
        price=next((safe_link(a.attrs.get('href','')) for a in prices.all('a')), '') if prices else ''
        kind='manufacturer' if re.search('завод|производител',tags,re.I) else 'dealer' if re.search('дилер|дистриб',tags,re.I) else 'wholesale'
        rows.append(lead(name.text(),url or RESOURCES[0]['url'],kind,profile.text(),'Tenderbot',
            email=email[:120],phone=tel[:40],partner_url=price,classification=tags[:80]))
    if not rows:raise ValueError('Не удалось прочитать карточки дистрибьюторов')
    return rows

def tenderbot(network,query,kinds):
    ts,rows=getattr(network,'directory_cache',(0,None))
    if rows is None or time.monotonic()-ts>3600:
        rows=extract_tenderbot(network.get(RESOURCES[0]['url'])[0])
        network.directory_cache=(time.monotonic(),rows)
    return [r for r in rows if r['kind'] in kinds and fits(query,r['name']+' '+r['notes'])][:24]

def optoviki(network,query):
    from .autosearch import CATEGORIES
    from .relevance import relevant
    base=RESOURCES[1]['url']
    groups={'furniture':'mebel','appliances':'bytovaya-tehnika','cleaning':'bytovaya-himiya',
        'textile':'tekstil','office':'kanctovary','computers':'kompyutery','auto':'avtozapchasti','electric':'elektrika'}
    category=next((slug for key,slug in groups.items() if any(w.startswith(t) for w in words(query) for t in CATEGORIES[key]['terms'])),None)
    path='optom-'+category if category else 'search?q='+quote(query)
    root=Tree(network.get(base+path)[0]).root
    found={}
    for div in root.all(cls='c-c-text'):
        name=div.first(cls='c-c-name')
        link=name.first('a') if name else None
        if not link:continue
        url=urljoin(base,link.attrs.get('href',''))
        if urlsplit(url).hostname not in ('www.optoviki.kz','optoviki.kz'):continue
        profile=div.text()[:450]
        if fits(query,profile) or len(found)<6:
            row=lead(name.text(),url,'wholesale',profile,'Optoviki.kz',broad=not fits(query,profile))
            found[url]=row
    for block in root.all(cls='searchResultBlock'):
        for a in block.all('a'):
            title=a.first(cls='searchResultText')
            info=a.first(cls='addedStrName')
            if not title or not info or not relevant({'title':title.text()},query):continue
            url=urljoin(base,a.attrs.get('href',''))
            if not re.fullmatch(r'/\d+/goods/\d+',urlsplit(url).path) or urlsplit(url).hostname!='www.optoviki.kz':continue
            found[info.text()]=lead(info.text().split(' (Казахстан')[0],url,'wholesale',a.text(),'Optoviki.kz')
    return sorted(found.values(),key=lambda x:x.get('broad',False))[:16]
