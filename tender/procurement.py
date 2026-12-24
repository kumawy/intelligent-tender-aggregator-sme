"""Working lot cards and conservative extraction from public tender documents."""
import io
import re
import threading
import uuid
import zipfile
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote
from .matching import money, norm, validate_request
from .parsers import now, safe_link
from .excel import workbook

PORTALS = [
    {"id":"mitwork","name":"MITWORK · Евразийский портал","url":"https://eep.mitwork.kz/ru/","description":"Коммерческие и квазигосударственные закупки. Импортируйте конкретный лот и его документы.","kind":"Официальная площадка"},
    {"id":"tenderbot","name":"Тендербот","url":"https://tenderbot.kz/lots","description":"Лоты нескольких площадок. API-поток подключается в рабочем центре с вашим токеном.","kind":"Агрегатор"},
    {"id":"tendrix","name":"Tendrix","url":"https://tendrix.io/","description":"Поиск закупок и аналитика. Возможности доступа зависят от выбранного сервиса.","kind":"Агрегатор"},
    {"id":"goszakup","name":"Госзакуп · Единая платформа","url":"https://zakup.gov.kz/","description":"Государственные закупки. Сохраняйте ссылку на объявление и номер конкретного лота.","kind":"Официальная площадка"},
    {"id":"samruk","name":"Самрук-Қазына","url":"https://zakup.sk.kz/","description":"Квазигосударственные закупки. Учитывайте условия и документы каждого лота.","kind":"Официальная площадка"},
    {"id":"adata","name":"ADATA Тендеры","url":"https://tender.adata.kz/","description":"Поиск по словам, номеру или ТРУ; фильтры по площадке, статусу, датам и сумме.","kind":"Агрегатор"},
    {"id":"tenderplus","name":"TenderPlus","url":"https://tenderplus.kz/","description":"Поиск закупок и карточки лотов. Полная выгрузка API требует отдельного доступа и токена.","kind":"Агрегатор"},
    {"id":"bico","name":"BicoTender · Казахстан","url":"https://www.bicotender.ru/catalog/by-region/kazahstan/","description":"Карточки закупок, лоты и документация. Часть данных доступна только по подписке.","kind":"Агрегатор"},
]
UNITS = {"шт":"шт", "штука":"шт", "штук":"шт", "штуки":"шт", "пачка":"пачка", "одна пачка":"пачка", "пачек":"пачка", "упаковка":"упаковка", "комплект":"комплект", "кг":"кг", "килограмм":"кг", "м":"м", "метр":"м", "л":"л", "литр":"л", "м2":"м²", "м²":"м²", "рулон":"рулон"}
LOT_FIELDS = {
    "tender_number": ["номер объявления", "номер закупки", "номер тендера", "тендер №"],
    "lot_number": ["номер лота", "№ лота", "лот №"],
    "title": ["предмет контракта", "наименование лота", "наименование и краткая характеристика", "наименование товара", "наименование закупаемых товаров", "наименование закупаемых товаров (работ, услуг)", "наименование закупаемых товаров (работ/услуг)", "тауардың атауы", "лоттың атауы"],
    "customer": ["заказчик", "наименование заказчика"],
    "enstru": ["енстру", "енс тру", "код енстру", "код тру"],
    "quantity": ["количество", "кол-во", "количество, объем", "количество (объем)", "саны", "көлемі"],
    "unit": ["единица измерения", "ед. измерения", "өлшем бірлігі"],
    "budget": ["сумма лота", "сумма, выделенная по лоту, тенге", "запланированная сумма", "цена контракта"],
    "city": ["место поставки", "место поставки товаров", "регион поставки"],
    "delivery_term": ["срок поставки", "срок поставки товаров"],
    "payment_terms": ["условия оплаты", "условия платежа"],
    "warranty": ["гарантийный срок", "гарантийный срок (в месяцах)", "гарантия"],
    "model": ["модель", "точная модель", "марка и модель", "моделі"],
    "budget_vat": ["основание бюджета по ндс", "ндс", "налог на добавленную стоимость"],
    "deadline": ["дата окончания приема заявок", "дата окончания приёма заявок", "конец подачи заявок", "окончание приема заявок"],
}
UNITS.update({"дана":"шт", "бір дана":"шт", "кг.":"кг", "шт.":"шт", "штук (штука)":"шт"})
from .lot_rules import UNITS as LOT_UNITS, refine_query, clean_specs
UNITS.update(LOT_UNITS)
PDF_LOCK = threading.Lock()


def extract_document(raw, filename):
    return read_document(raw, filename)["text"]


def read_document(raw, filename):
    if len(raw) > 6 * 1024 * 1024:
        raise ValueError("Документ должен быть не больше 6 МБ")
    suffix = Path(filename).suffix.lower()
    report = {"pages": 1, "ocr_pages": [], "warnings": []}
    if suffix in (".txt", ".csv"):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1251")
    elif suffix == ".xlsx":
        from .tabular import sheets
        parts = sheets(raw)
        text = "\n\n".join(f"[Лист {i}]\n" + "\n".join("\t".join(row) for row in rows) for i, rows in enumerate(parts, 1))
        report["pages"] = len(parts)
    elif suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if sum(f.file_size for f in z.infolist()) > 25 * 1024 * 1024:
                    raise ValueError("Распакованный DOCX превышает 25 МБ")
                data = z.read("word/document.xml")
                if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
                    raise ValueError("Документы с DTD не поддерживаются")
                root = ET.fromstring(data)
                ns = {"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                text = "\n".join("".join(p.itertext()) for p in root.findall(".//w:p",ns))
        except (zipfile.BadZipFile, KeyError, ET.ParseError):
            raise ValueError("Не удалось прочитать DOCX")
    elif suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError("Для чтения PDF установите pypdf или запустите готовый EXE")
        try:
            reader = PdfReader(io.BytesIO(raw))
            if reader.is_encrypted:
                raise ValueError("PDF защищён паролем. Загрузите доступную текстовую копию.")
            if len(reader.pages) > 80:
                raise ValueError("Загрузите техническую спецификацию до 80 страниц")
            parts = []
            for i, page in enumerate(reader.pages, 1):
                extracted = page.extract_text(extraction_mode="layout") or ""
                # A text header does not mean the scanned specification underneath has a text layer.
                resources = page.get('/Resources', {})
                if hasattr(resources, 'get_object'): resources = resources.get_object()
                objects = resources.get('/XObject', {})
                if hasattr(objects, 'get_object'): objects = objects.get_object()
                has_image = any(obj.get_object().get('/Subtype') in ('/Image', '/Form') for obj in objects.values())
                needs_ocr = len(re.sub(r'\s', '', extracted)) < 30 or has_image
                parts.append([i, extracted, needs_ocr])
            if sum(item[2] for item in parts) > 30:
                raise ValueError('В одном PDF допускается до 30 страниц для распознавания. Загрузите ТЗ нужного лота отдельно.')
            if any(item[2] for item in parts):
                from .ocr import recognize
                import pypdfium2 as pdfium
                # PDFium is not thread-safe; close every native resource deterministically.
                with PDF_LOCK, pdfium.PdfDocument(raw) as pdf:
                    for item in parts:
                        if not item[2]: continue
                        i, native, _ = item
                        with closing(pdf[i-1]) as page:
                            width, height = page.get_size()
                            if width <= 0 or height <= 0: raise ValueError('Некорректный размер страницы PDF')
                            with closing(page.render(scale=min(2.3, 2600/max(width,height)))) as bitmap:
                                try:
                                    recognized, warnings = recognize(bitmap.to_pil())
                                except ValueError as exc:
                                    if 'Текст не распознан' not in str(exc): raise
                                    recognized, warnings = '', [f'Страница {i}: текст не распознан; проверьте оригинал.']
                        report['ocr_pages'].append(i)
                        report['warnings'].extend(warnings)
                        # Keep text-only content that OCR missed, without duplicating identical lines.
                        seen = {norm(line) for line in recognized.splitlines()}
                        extra = [line for line in native.splitlines() if line.strip() and norm(line) not in seen]
                        item[1] = recognized + ('\n'+'\n'.join(extra) if extra else '')
            report['pages'] = len(parts)
            text = '\n\n'.join(f'[Страница {i}]\n{part}' for i, part, _ in parts)
        except ValueError:
            raise
        except Exception:
            raise ValueError("Не удалось прочитать PDF. Проверьте файл или загрузите страницы скриншотами.")
        if len(re.sub(r"\[Страница \d+\]|\s", "", text)) < 20:
            raise ValueError("В PDF не найден читаемый текст. Загрузите более чёткую копию или вставьте текст.")
    elif suffix in ('.png', '.jpg', '.jpeg', '.webp', '.bmp'):
        from .ocr import read_image
        text, report['warnings'] = read_image(raw)
        report['ocr_pages'] = [1]
    else:
        raise ValueError("Для ТЗ поддерживаются PDF, PNG, JPG, WEBP, BMP, DOCX, XLSX и TXT. Старый DOC сохраните как DOCX.")
    if len(text) > 180000:
        raise ValueError("Текст документа слишком большой; загрузите отдельную спецификацию нужного лота")
    if report['ocr_pages']:
        report['warnings'].insert(0, 'Использовано распознавание изображения: проверьте числа, единицы, модель и полноту текста по оригиналу.')
    return {**report, 'text': text, 'filename': Path(filename).name[:180]}


class TenderPage(HTMLParser):
    VOID = set('area base br col embed hr img input link meta param source track wbr'.split())
    BREAKS = set('p div tr td th dt dd br li h1 h2 h3'.split())
    IGNORE = set('head script style noscript svg nav header footer aside form button'.split())

    def __init__(self, scope=None):
        super().__init__(convert_charrefs=True)
        self.parts=[];self.title='';self.links=[];self.link=None;self.stack=[];self.scope=scope

    def active(self):
        return bool(self.stack and self.stack[-1][1] and not self.stack[-1][2])

    def handle_starttag(self,tag,attrs):
        a=dict(attrs);classes=set(a.get('class','').split())
        parent=self.stack[-1] if self.stack else ('',not self.scope,False)
        capture=parent[1] or bool(self.scope and self.scope in classes)
        skip=parent[2] or tag in self.IGNORE or a.get('role')=='navigation' or bool(classes & {'related','similar','recommendations'})
        if tag not in self.VOID:self.stack.append((tag,capture,skip))
        if not capture or skip:return
        if tag in self.BREAKS:self.parts.append('\n')
        if tag=='a':self.link={'url':a.get('href',''),'title':''}

    def handle_endtag(self,tag):
        if self.active():
            if tag=='a' and self.link:self.links.append(self.link);self.link=None
            if tag in self.BREAKS:self.parts.append('\n')
        index=next((i for i in range(len(self.stack)-1,-1,-1) if self.stack[i][0]==tag),None)
        if index is not None:del self.stack[index:]

    def handle_data(self,data):
        if not self.active():return
        self.parts.append(data)
        if any(tag=='h1' for tag,_,_ in self.stack):self.title+=data
        if self.link:self.link['title']+=data

    def text(self):
        return "\n".join(s.strip() for s in "".join(self.parts).splitlines() if s.strip())


def draft_from_text(text):
    from .specification import analyze
    return analyze(text, LOT_FIELDS, UNITS)


def preview_url(url,network):
    from .network import FetchError
    if not safe_link(url): raise ValueError("Укажите ссылку на публичную карточку тендера или файл ТЗ")
    host=(urlsplit(url).hostname or "").lower()
    suffix=Path(unquote(urlsplit(url).path)).suffix.lower()
    extensions=('.pdf','.docx','.xlsx','.txt','.png','.jpg','.jpeg','.webp','.bmp')
    domains=["goszakup.gov.kz","zakup.gov.kz","procurement.gov.kz","zakup.sk.kz","tender.adata.kz","tenderplus.kz","bicotender.ru","mitwork.kz","tenderbot.kz","tendrix.io"]
    if not any(host==d or host.endswith("."+d) for d in domains) and suffix not in extensions:
        raise ValueError("Поддерживаются ссылки на Госзакуп, Самрук, ADATA, TenderPlus, BicoTender и прямые ссылки на PDF/изображения/ТЗ. Другие документы загрузите файлом.")
    try:
        sk=re.search(r'popup:item/(\d+)/lot',unquote(url)) if host=='zakup.sk.kz' else None
        mit=re.fullmatch(r'/(?:ru|kk|kz)/publics/lot/(\d+)/?',urlsplit(url).path) if host=='eep.mitwork.kz' else None
        if sk or mit:
            from .autosearch import enrich
            ident=(sk or mit)[1]
            row=enrich(dict(provider='public_samruk' if sk else 'public_mitwork',remote_id=ident,lot_number=ident,
                            url=url,title='',quantity=None,unit='',budget=None,deadline='',status='',raw_spec=''),network)
            raw=row['raw_spec'] or row['title']
            draft=draft_from_text(raw)
            fields=draft['fields']
            fields.update({k:row[k] for k in ('lot_number','title','customer','quantity','budget','deadline','unit','city','enstru','tender_number','delivery_term','conditions') if row.get(k)})
            fields.update(source_url=url,query=refine_query(row['title'],row['title'],raw),attachments=row.get('attachments',[]))
            draft['attachments']=fields['attachments']
            return draft
        raw,final=network.get_bytes(url)
        if raw.startswith(b'%PDF-') or suffix in extensions:
            filename=unquote(urlsplit(final).path).rsplit('/',1)[-1] or 'spec.pdf'
            if raw.startswith(b'%PDF-') and not filename.lower().endswith('.pdf'): filename+='.pdf'
            report=read_document(raw,filename)
            draft=draft_from_text(report['text'])
            draft['extraction']={k:v for k,v in report.items() if k!='text'}
        else:
            try: body=raw.decode('utf-8-sig')
            except UnicodeDecodeError: body=raw.decode('cp1251',errors='replace')
            parser=TenderPage(scope="tend-card" if host.endswith("bicotender.ru") else None);parser.feed(body)
            text=parser.text()
            if len(text)<80 or not any(label in norm(text) for label in ('наименование','количество','номер лота')):
                from .browser import render
                body,final=render(url,network,tender=True)
                parser=TenderPage(scope="tend-card" if host.endswith("bicotender.ru") else None);parser.feed(body);text=parser.text()
            if len(text)>180000:
                raise ValueError('Страница слишком большая. Откройте конкретный лот или загрузите его ТЗ.')
            if len(text)<50 or 'авторизац' in norm(parser.title):
                raise ValueError('Площадка не открыла условия без входа. Загрузите PDF или скриншоты страницы из своего браузера.')
            draft=draft_from_text(text)
            attachments=[]
            for link in parser.links:
                target=safe_link(urljoin(final,link['url']))
                if re.search('policy|privacy|политик[аи]|персональн|пользовательск|cookie', target+' '+link['title'], re.I): continue
                ext=Path(urlsplit(target).path).suffix.lower()
                if target and (ext in extensions or re.search('техническ.*спецификац|техникалық.*ерекшелік',link['title'],re.I)):
                    if target not in [a['url'] for a in attachments]: attachments.append({'url':target,'title':link['title'].strip()[:180] or unquote(urlsplit(target).path).rsplit('/',1)[-1]})
            draft['attachments']=attachments[:20]
            if attachments:
                draft['warnings'].append('На странице есть отдельные документы. Прочитайте техническую спецификацию: краткая карточка может не содержать все требования.')
            if not draft['fields'] and not draft.get('lots') and not attachments:
                raise ValueError('В странице не найдены условия нужного лота. Загрузите ТЗ или скриншоты; доступ может требовать входа.')
    except FetchError as exc:
        raise ValueError(str(exc)+'. Откройте тендер в браузере и загрузите PDF или скриншоты условий.') from exc
    draft['fields']['source_url']=final
    for lot in draft.get('lots',[]): lot['fields']['source_url']=final
    return draft


def validate_lot(data):
    if not isinstance(data,dict):raise ValueError("Некорректная карточка лота")
    title=str(data.get("title","")).strip()
    if not title or len(title)>250:raise ValueError("Введите название лота, до 250 символов")
    query=str(data.get("query") or title).strip()
    request=validate_request({**data,"query":query,"sources":[],"links":"","use_catalog":True,"demo":False})
    url=str(data.get("source_url","")).strip()
    if url and not safe_link(url):raise ValueError("Ссылка на тендер должна начинаться с http:// или https://")
    deadline=str(data.get("deadline","")).strip()
    if deadline:
        try:
            parsed=datetime.fromisoformat(deadline)
            if parsed.tzinfo is None:parsed=parsed.replace(tzinfo=timezone(timedelta(hours=5)))
            deadline=parsed.isoformat()
        except ValueError:raise ValueError("Неверная дата окончания подачи заявок")
    status=str(data.get("status","draft"))
    if status not in ("draft","research","ready","archive"):raise ValueError("Некорректный статус лота")
    record={k:request[k] for k in ("query","model","quantity","unit","budget","budget_vat","city","requirements")}
    record['requirements']=clean_specs(record['requirements'])
    for name in ('conditions','auto_specs'):
        values=data.get(name) or []
        if isinstance(values,list):
            record[name]=[str(x)[:500] for x in values[:50] if isinstance(x,str) and x.strip()]
    record['attachments']=[{'url':safe_link(x['url']),'title':str(x.get('title',''))[:200]}
                           for x in (data.get('attachments') or [])[:20] if isinstance(x,dict) and safe_link(x.get('url',''))]
    for field in ["tender_number","lot_number","customer","enstru","delivery_term","payment_terms","warranty","documents","notes","raw_spec","source_file"]:
        limit=180000 if field=="raw_spec" else 8000 if field in ("documents","notes") else 500
        value=str(data.get(field,"")).strip()
        if len(value)>limit:raise ValueError(f"Поле {field} слишком длинное")
        record[field]=value
    record["query"]=refine_query(query,title,record['raw_spec']+' '+record['requirements'])
    record.update(id=str(data.get("id") or uuid.uuid4().hex),title=title,source_url=url,deadline=deadline,status=status,updated_at=now())
    if not re.fullmatch(r"[a-f0-9]{32}",record["id"]):raise ValueError("Некорректный ID лота")
    return record


def lot_report(lot):
    labels={"tender_number":"Номер объявления / закупки","lot_number":"Номер лота","title":"Название лота","query":"Поисковый запрос","customer":"Заказчик","enstru":"ЕНС ТРУ","quantity":"Количество","unit":"Единица измерения","budget":"Бюджет лота, KZT","budget_vat":"Основание бюджета по НДС","city":"Место поставки","deadline":"Конец подачи заявок, с часовым поясом","delivery_term":"Срок поставки","payment_terms":"Условия оплаты","warranty":"Гарантия","source_url":"Первоисточник","source_file":"Файл ТЗ","requirements":"Проверяемые характеристики","documents":"Необходимые документы по ТЗ","notes":"Заметки"}
    card=[["Поле","Значение"]]+[[label,lot.get(key,"")] for key,label in labels.items()]
    card.append(["Назначение","Рабочий отчёт для проверки поставщиком. Не является официальной заявкой или формой портала."])
    chosen=lot.get("selection")
    selection=[["Поле","Значение"]]
    checks=[["Параметр","Требуется","Предложено","Статус","Пояснение"]]
    if chosen:
        p=chosen["product"]
        selection += [["Товар",p["title"]],["Источник",p["source"]],["Поставщик",p["seller"]],["Цена за единицу",p["price"]],["Валюта",p["currency"]],["Единица цены",p.get("unit","шт")],["Доставка",p["shipping"]],["Стоимость партии",p["subtotal"]],["Итого",p["total"]],["Что уточнить","; ".join(p["risks"])],["Ссылка",p["url"]],["Дата получения",p["fetched_at"]],["Дата выбора",chosen["chosen_at"]]]
        checks.extend([c["key"],c["expected"],c["actual"],{"pass":"Соответствует","fail":"Не соответствует","unknown":"Нужно проверить"}[c["status"]],c["reason"]] for c in p["checks"])
    else:selection.append(["Результат","Предложение ещё не выбрано"])
    documents=[["Условие / документ","Проверка"]]+[[x.strip(),"Проверить у поставщика по исходному ТЗ"] for x in lot.get("documents","").splitlines() if x.strip()]
    return workbook([("Карточка лота",card),("Выбранный товар",selection),("Соответствие ТЗ",checks),("Документы",documents)])
