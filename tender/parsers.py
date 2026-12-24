"""Parse public product metadata and supplier price lists, without invented prices."""
import csv
import hashlib
import io
import ipaddress
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from html import unescape
from urllib.parse import parse_qs, urljoin, urlsplit
from .matching import money, norm


def now():
    return datetime.now(timezone.utc).isoformat()


def plain(value):
    if isinstance(value, dict):
        return str(value.get("name", value.get("value", "")))
    return unescape(str(value if value is not None else ""))


def product_url(value, base):
    value = plain(value).strip()
    host = urlsplit(base).hostname or ""
    if value.startswith("www.") or (host and value.startswith(host + "/")):
        value = "https://" + value
    return urljoin(base, value or base)


def availability(value):
    tail = norm(value).rsplit("/", 1)[-1]
    if tail in ("instock", "limitedavailability", "true", "1", "да", "в наличии"):
        return True
    if tail in ("outofstock", "soldout", "discontinued", "false", "0", "нет", "нет в наличии", "preorder", "backorder"):
        return False
    return None


def safe_link(url):
    try:
        parsed = urlsplit(str(url))
        return str(url) if parsed.scheme in ("https", "http") and parsed.hostname and not parsed.username and not parsed.password else ""
    except ValueError:
        return ""


def image_url(value, base=""):
    """Accept public HTTPS image references, including schema.org ImageObject lists."""
    if isinstance(value, list):
        return next((url for item in value if (url := image_url(item, base))), "")
    if isinstance(value, dict):
        return image_url(value.get("contentUrl") or value.get("url"), base)
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        url = urljoin(base, value.strip())
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
            return ""
        if "." not in host or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid")):
            return ""
        try:
            ipaddress.ip_address(host)
            return ""  # Retailer images use domain names, not literal IP addresses.
        except ValueError:
            pass
        return url[:4000] if len(url) <= 4000 else ""
    except ValueError:
        return ""


def product_record(**values):
    record = {"title": "", "model": "", "price": None, "currency": "", "shipping": None, "available": None,
              "stock": None, "source": "", "seller": "", "url": "", "image_url": "", "specs": {}, "description": "",
              "price_kind": "exact", "min_quantity": 1, "max_quantity": None, "price_unit": "", "unit": "шт", "vat_basis": "unknown",
              "brand":"", "mpn":"", "gtin":"", "condition":"", "contents":"", "pack_qty":None,
              "fetched_at": now(), "origin": "web", "demo": False}
    from .lot_rules import unit_name
    from .vendor_data import inventory
    record.update(values)
    record["title"] = str(record["title"])[:500]
    record["url"] = safe_link(record["url"])
    record["image_url"] = image_url(record.get("image_url"), record["url"])
    record["price"] = money(record["price"])
    if record["price"] == 0:
        record["price"] = None
    record["shipping"] = money(record["shipping"])
    record['pack_qty'] = money(record.get('pack_qty'))
    record["currency"] = str(record.get("currency") or "").upper()
    code_unit={"C62":"шт","H87":"шт","KGM":"кг","MTR":"м","LTR":"л","MTK":"м²"}.get(record.get("price_unit", ""))
    if code_unit:record["unit"]=code_unit
    elif record.get("price_unit"):record["unit"]=record["price_unit"]
    record['seller']=unescape(str(record.get('seller') or '')).strip()[:250]
    record['unit']=unit_name(record.get('unit')) or 'шт'
    record['stock']=inventory(record.get('stock'),record['unit'])
    if record['stock'] is not None:
        if record.get('available') is None or not record['stock']:
            record['available']=record['stock']>0
        record.setdefault('stock_source',record['source'])
    identity = [record[k] for k in ("url", "title", "source", "price", "seller", "min_quantity", "max_quantity", "currency", "unit", "vat_basis", 'brand','mpn','gtin','condition','contents','pack_qty','specs')]
    if any(record.get(k) for k in ('warehouse','price_city','sku')):
        identity.extend(record.get(k) for k in ('warehouse','price_city','sku'))
    record["id"] = hashlib.sha256(json.dumps(identity,ensure_ascii=False).encode()).hexdigest()[:20]
    return record


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts, self.meta, self.links, self.rows = [], {}, [], []
        self.script = None
        self.cell = None
        self.row = None
        self.title, self.in_title = "", False
        self.term = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self.script = ""
        if tag == "meta":
            self.meta[a.get("property") or a.get("name") or a.get("itemprop", "")] = a.get("content", "")
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag == "title":
            self.in_title = True
        if tag == "tr":
            self.row = []
        if tag in ("td", "th", "dt", "dd"):
            self.cell = ""

    def handle_data(self, data):
        if self.script is not None:
            self.script += data
        if self.cell is not None:
            self.cell += data + " "
        if self.in_title:
            self.title += data

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            try:
                self.scripts.append(json.loads(self.script))
            except (ValueError, RecursionError):
                pass
            self.script = None
        if tag in ("td", "th", "dt", "dd") and self.cell is not None:
            if tag == "dt":
                self.term = self.cell.strip()
            elif tag == "dd" and self.term:
                self.rows.append([self.term, self.cell.strip()])
                self.term = None
            if self.row is not None:
                self.row.append(self.cell.strip())
            self.cell = None
        if tag == "tr" and self.row is not None:
            if len(self.row) == 2:
                self.rows.append(self.row)
            self.row = None
        if tag == "title":
            self.in_title = False


def walk(data):
    if isinstance(data, list):
        for item in data:
            yield from walk(item)
    elif isinstance(data, dict):
        yield data
        for value in data.values():
            if isinstance(value, (dict, list)):
                yield from walk(value)


class StoreCards(HTMLParser):
    """Read visible search cards, specifically the full price, never a monthly payment."""
    VOID = set("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self, url, source):
        super().__init__(convert_charrefs=True)
        self.url, self.source = url, source
        self.kind = (urlsplit(url).hostname or "").removeprefix("www.")
        self.root_class, self.title_class, self.price_class = {
            "kaspi.kz": ("item-card", "item-card__name-link", "item-card__prices-price"),
            "alser.kz": ("product-card", "product-card__title", "info-container-product-price"),
            "sulpak.kz": ("product__item", "product__item-name", "product__item-price"),
        }[self.kind]
        self.stack, self.products = [], []
        self.card = None
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = set(a.get("class", "").split())
        if tag not in self.VOID:
            self.stack.append((tag, classes, a))
        if self.root_class in classes and self.card is None:
            parent_url = next((attrs.get("href", "") for t, _, attrs in reversed(self.stack[:-1]) if t == "a"), "")
            self.card = {"title": "", "data_title": a.get("data-name", ""), "price_text": "", "stock_text": "", "url": product_url(parent_url, self.url) if parent_url else ""}
            self.depth = len(self.stack)
        if self.card is not None and tag == "a" and a.get("href"):
            if self.title_class in classes or (self.kind == "sulpak.kz" and "/g/" in a["href"]):
                self.card["url"] = product_url(a["href"], self.url)
        if self.card is not None and tag == "img" and not self.card.get("image_url"):
            self.card["image_url"] = image_url(a.get("data-src") or a.get("src"), self.url)

    def handle_data(self, data):
        if self.card is None:
            return
        classes = set().union(*(c for _, c, _ in self.stack[self.depth:]))
        if self.title_class in classes:
            self.card["title"] += data
        if self.price_class in classes and (self.kind != "kaspi.kz" or "item-card__debet" in classes):
            self.card["price_text"] += data
        if "product__item-showcase" in classes:
            self.card["stock_text"] += data

    def handle_endtag(self, tag):
        index = next((i for i in range(len(self.stack)-1, -1, -1) if self.stack[i][0] == tag), None)
        if index is None:
            return
        del self.stack[index:]
        if self.card is not None and len(self.stack) < self.depth:
            p = self.card
            p["title"] = p["data_title"] or p["title"]
            if p["title"].strip() and p["url"] and re.search(r"₸|KZT|тенге", p["price_text"], re.I):
                price = money(p["price_text"])
                if price:
                    self.products.append(product_record(title=p["title"].strip(), price=price, currency="KZT",
                        url=p["url"], image_url=p.get("image_url", ""), source=self.source or self.kind, price_kind="from" if self.kind == "kaspi.kz" else "exact",
                        available=True if norm(p["stock_text"]) == "есть в наличии" else None,
                        price_note="Витринный образец; подтвердите состояние товара" if "витрине" in norm(p["stock_text"]) else ""))
            self.card = None


def parse_html(html, url, source=""):
    page = PageParser()
    page.feed(html)
    products = []
    nodes = []
    for document in page.scripts:
        for node in walk(document):
            types = node.get("@type", [])
            if isinstance(types, str):
                types = [types]
            if any(str(t).rsplit("/", 1)[-1] == "Product" for t in types) and node.get("name"):
                nodes.append(node)
    for node in nodes:
        specs = {}
        description = plain(node.get("description"))
        # Read explicit key/value tabular rows embedded in descriptions, never guess from prose.
        for line in description.splitlines():
            parts = [part.strip() for part in re.split(r"\t+", line) if part.strip()]
            if len(parts) == 2 and len(parts[0]) < 100 and len(parts[1]) < 150:
                key, value = parts
                unit_match = re.fullmatch(r"(.+?),\s*(г/м2|г/м²|Вт|кВт|кг|ГБ|мм|см|мес|листов)", key, re.I)
                if unit_match:
                    key = unit_match[1]
                    if unit_match[2] != "листов":
                        value += " " + unit_match[2]
                specs[key] = value
        properties = node.get("additionalProperty", [])
        if isinstance(properties, dict):
            properties = [properties]
        for prop in properties:
            if isinstance(prop, dict) and prop.get("name") and prop.get("value") is not None:
                specs[str(prop["name"])] = (plain(prop["value"]) + " " + plain(prop.get("unitText"))).strip()
        for field, label in [("color", "Цвет"), ("material", "Материал"), ("weight", "Вес"), ("brand", "Бренд")]:
            if node.get(field):
                specs[label] = plain(node[field])
        node_url = product_url(node.get("url", ""), url)
        photo = image_url(node.get("image"), url)
        if not photo and len(nodes) == 1 and urlsplit(node_url).path.rstrip("/") == urlsplit(url).path.rstrip("/"):
            photo = image_url(page.meta.get("og:image") or page.meta.get("twitter:image"), url)
        if len(nodes) == 1 or (node.get("url") and urlsplit(node_url).path.rstrip("/") == urlsplit(url).path.rstrip("/")):
            specs = {**dict(page.rows), **specs}
        offers = node.get("offers") or [{}]
        if isinstance(offers, dict):
            offers = offers.get("offers") or [offers]
        if not isinstance(offers, list):
            offers = [offers]
        for offer in offers[:20]:
            if not isinstance(offer, dict):
                continue
            price_spec = offer.get("priceSpecification") or {}
            if not isinstance(price_spec, dict):
                price_spec = {}
            price = offer.get("price", price_spec.get("price", offer.get("lowPrice")))
            qty = offer.get("eligibleQuantity") or {}
            if not isinstance(qty, dict):
                qty = {}
            from .vendor_data import seller_details
            stock=offer.get('inventoryLevel')
            if stock is None and len(offers)==1:
                stock=node.get('inventoryLevel')
            if str(offer.get('@type','')).lower()=='aggregateoffer':
                stock=None
            products.append(product_record(title=plain(node["name"]), model=plain(node.get("model")) or specs.get("Модель", ""),
                brand=plain(node.get('brand')), mpn=plain(node.get('mpn')), gtin=plain(node.get('gtin') or node.get('gtin13') or node.get('gtin14') or node.get('gtin12') or node.get('gtin8')),
                condition=plain(offer.get('itemCondition') or node.get('itemCondition')),
                description=re.sub(r"<[^>]*>", " ", description)[:8000], specs=specs, image_url=photo,
                price=price, currency=offer.get("priceCurrency", price_spec.get("priceCurrency", "")),
                min_quantity=money(qty.get("minValue", qty.get("value"))) or 1,
                max_quantity=money(qty.get("maxValue")), price_unit=plain(qty.get("unitCode") or qty.get("unitText") or price_spec.get("unitText")),
                price_kind="from" if "lowPrice" in offer and "price" not in offer else "exact",
                available=availability(offer.get("availability", "")),
                stock=stock,stock_source='Остаток из карточки продавца',**seller_details(offer),
                seller=plain(offer.get("seller")), source=source or urlsplit(url).hostname,
                url=product_url(offer.get("url") or node.get("url") or url, url)))
    if urlsplit(url).hostname in ('satu.kz','www.satu.kz','kz.all.biz') and urlsplit(url).path.startswith('/search'):
        from .webcatalog import parse_catalog
        listings=parse_catalog(html,url)
        if listings:
            paths={urlsplit(p['url']).path for p in listings}
            products=listings+[p for p in products if urlsplit(p['url']).path not in paths]
    if not products and (urlsplit(url).hostname or "").removeprefix("www.") in ("kaspi.kz", "alser.kz", "sulpak.kz"):
        cards = StoreCards(url, source)
        cards.feed(html)
        products.extend(cards.products)
    if not products:
        meta = page.meta
        price = meta.get("product:price:amount") or meta.get("og:price:amount") or meta.get("price")
        title = meta.get("og:title") or meta.get("twitter:title") or page.title
        if price and title:
            products.append(product_record(title=title, price=price,
                currency=meta.get("product:price:currency") or meta.get("og:price:currency") or meta.get("priceCurrency", ""),
                specs=dict(page.rows), source=source or urlsplit(url).hostname, url=url,
                image_url=image_url(meta.get("og:image") or meta.get("twitter:image"), url),
                description=meta.get("description", ""), available=availability(meta.get("product:availability", ""))))
    # Some pages publish both incomplete JSON-LD and complete microdata for the same offer.
    priced = {(p["title"], p["url"]) for p in products if p["price"] is not None}
    photos = {(p["title"], p["url"]): p["image_url"] for p in products if p["image_url"]}
    products = [p for p in products if p["price"] is not None or (p["title"], p["url"]) not in priced]
    for product in products:
        product["image_url"] = product["image_url"] or photos.get((product["title"], product["url"]), "")
        parsed = urlsplit(product["url"])
        if parsed.hostname == "kaspi.kz":
            code = parse_qs(parsed.query).get("c", [""])[0]
            product["price_city"] = {"710000000": "Астана", "750000000": "Алматы"}.get(code, "")
    return products, [urljoin(url, link) for link in page.links]


COLUMNS = {
    "название": "title", "наименование": "title", "товар": "title", "name": "title", "title": "title",
    "модель": "model", "model": "model", "цена": "price", "price": "price", "валюта": "currency", "currency": "currency",
    "доставка": "shipping", "shipping": "shipping", "остаток": "stock", "stock": "stock",
    "наличие": "available", "available": "available", "источник": "source", "source": "source",
    "поставщик": "seller", "seller": "seller", "ссылка": "url", "url": "url",
    "фото": "image_url", "изображение": "image_url", "image": "image_url", "image_url": "image_url",
    "характеристики": "specs", "specs": "specs", "описание": "description", "description": "description",
    "мин. количество": "min_quantity", "min_quantity": "min_quantity", "max_quantity": "max_quantity",
    "единица": "unit", "единица измерения": "unit", "unit": "unit", "ндс": "vat_basis", "vat_basis": "vat_basis",
    "бренд":"brand", "производитель":"brand", "brand":"brand", "артикул производителя":"mpn", "mpn":"mpn", "gtin":"gtin", "штрихкод":"gtin",
    "состояние":"condition", "condition":"condition", "комплектность":"contents", "contents":"contents", "в упаковке":"pack_qty", "pack_qty":"pack_qty",
    "склад":"warehouse", "warehouse":"warehouse", "sku":"sku", "телефон":"phone", "email":"email",
}
from .inventory import DATE_KEYS, supplier_date, warnings_for
COLUMNS.update({k:k for k in DATE_KEYS})


def parse_csv(text, filename="Прайс-лист"):
    text = text.lstrip("\ufeff")
    try:
        dialect = csv.Sniffer().sniff(text[:8000], delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";"
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames or not any(COLUMNS.get(norm(k)) == "title" for k in reader.fieldnames):
        raise ValueError("В CSV нужен столбец «название» или title. Скачайте шаблон импорта.")
    records, warnings = [], []
    for index, row in enumerate(reader, 2):
        if index > 10001:
            raise ValueError("В одном прайс-листе допускается до 10 000 товаров")
        fields, specs = {}, {}
        for key, value in row.items():
            if key is None:
                raise ValueError(f"Строка {index}: лишние столбцы; проверьте разделители и кавычки")
            value = str(value or "").strip()
            canonical = COLUMNS.get(norm(key))
            if canonical:
                fields[canonical] = value
            elif value:
                specs[key] = value
        if not fields.get("title"):
            continue
        if fields.get("specs"):
            try:
                extra = json.loads(fields["specs"])
                if not isinstance(extra, dict):
                    raise ValueError()
                specs.update({str(k): str(v) for k, v in extra.items()})
            except ValueError:
                raise ValueError(f"Строка {index}: характеристики должны быть JSON-объектом или отдельными столбцами")
        fields["specs"] = specs
        fields["available"] = availability(fields.get("available", ""))
        if fields.get("stock"):
            try:
                stock = int(fields["stock"])
                if stock < 0:
                    raise ValueError()
                fields["stock"] = stock
            except ValueError:
                raise ValueError(f"Строка {index}: остаток должен быть целым неотрицательным числом")
        else:
            fields["stock"] = None
        fields["source"] = fields.get("source") or filename
        fields["origin"] = "catalog"
        if "unit" in fields:
            from .procurement import UNITS
            fields["unit"]=UNITS.get(norm(fields["unit"]),fields["unit"] or "шт")
        if "vat_basis" in fields:
            fields["vat_basis"]={"с ндс":"included","без ндс":"excluded","included":"included","excluded":"excluded"}.get(norm(fields["vat_basis"]),"unknown")
        for field in ("min_quantity", "max_quantity"):
            if field in fields:
                if not fields[field]:
                    fields[field] = 1 if field == "min_quantity" else None
                else:
                    number = money(fields[field])
                    if number is None or number < 1 or not number.is_integer():
                        raise ValueError(f"Строка {index}: количество для цены должно быть положительным целым числом")
                    fields[field] = int(number)
        for field in ("price", "shipping"):
            if fields.get(field) and money(fields[field]) is None:
                raise ValueError(f"Строка {index}: некорректное число в столбце {field}")
        if not fields.get("currency"):
            warnings.append(f"Строка {index}: валюта не указана")
        from .vendor_data import public_contact
        for field in ('phone','email'):
            if field in fields:
                fields[field]=public_contact(fields[field],field)
        fields['reported_at']=supplier_date(fields)
        for k in DATE_KEYS:
            fields.pop(k,None)
        records.append(product_record(**fields))
    if not records:
        raise ValueError("В прайс-листе нет товаров")
    return records, warnings[:20]


def parse_yml(text, filename="YML"):
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, re.I):
        raise ValueError("XML с DTD или внешними сущностями не поддерживается")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise ValueError("Не удалось прочитать XML/YML")
    if root.tag.split('}')[-1]=='kaspi_catalog':
        from .inventory import kaspi_xml
        return kaspi_xml(root,filename)
    shop = root.find("shop")
    if shop is None:
        shop = root
    name = shop.findtext("name") or filename
    records = []
    for offer in shop.findall(".//offer"):
        title = offer.findtext("name") or " ".join(filter(None, [offer.findtext("typePrefix"), offer.findtext("vendor"), offer.findtext("model")]))
        if not title:
            continue
        records.append(product_record(title=title, model=offer.findtext("model") or "", price=offer.findtext("price"),
            unit=offer.findtext('unit') or offer.findtext('sales_unit') or 'шт',
            reported_at=supplier_date(root.attrib,offer.attrib,{k:offer.findtext(k) for k in DATE_KEYS}),
            warehouse=offer.findtext('warehouse') or '',sku=offer.get('id',''),
            stock=offer.findtext('quantity_in_stock') or offer.findtext('stock_quantity') or offer.findtext('stock'),
            currency=offer.findtext("currencyId") or "", available=availability(offer.get("available", "")),
            source=name, seller=name, url=offer.findtext("url") or "", image_url=offer.findtext("picture") or "", origin="catalog",
            specs={p.get("name", ""): ((p.text or "") + " " + p.get("unit", "")).strip() for p in offer.findall("param")},
            description=re.sub(r"<[^>]*>", " ", offer.findtext("description") or "")))
        if len(records) > 10000:
            raise ValueError("В одном прайс-листе допускается до 10 000 товаров")
    if not records:
        raise ValueError("В XML/YML не найдены предложения offer")
    return records, []
