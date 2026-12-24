"""Conservative, explainable requirement matching. Unknown is never a pass."""
import math
import re
import unicodedata
from .lot_rules import unit_name, purpose_check
from .inventory import freshness,clock
from .consolidate import offers as distinct_offers

def norm(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value)).lower().replace("ё", "е")).strip()


def money(value):
    if value is None or value == "":
        return None
    text = re.sub(r"[^\d,.-]", "", str(value))
    if "," in text and "." in text:
        text = text.replace(",", "") if text.rfind(".") > text.rfind(",") else text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        number = float(text)
        return round(number, 2) if math.isfinite(number) and 0 <= number <= 1_000_000_000_000 else None
    except ValueError:
        return None


ALIASES = {
    "оперативная память": ["объем оперативной памяти", "оперативная память", "ram", "озу"],
    "накопитель": ["объем ssd", "объем накопителя", "емкость ssd", "накопитель", "ssd"],
    "диагональ": ["диагональ экрана", "размер экрана", "диагональ"],
    "мощность": ["потребляемая мощность", "номинальная мощность", "мощность"],
    "вес": ["масса", "вес"],
    "гарантия": ["гарантийный срок", "гарантия"],
    "цвет": ["цвет корпуса", "цвет"],
    "материал": ["материал корпуса", "материал"],
    "плотность": ["плотность бумаги", "плотность"],
    "формат": ["формат бумаги", "максимальный формат", "формат"],
    "нагрузка":["нагрузка","нагрузка на столешницу","максимальная нагрузка","максимальная нагрузка на столешницу","допустимая нагрузка","грузоподъемность"],
    "габариты":["размеры","габаритные размеры","габариты"],
    "листов в пачке": ["листов в пачке", "количество листов", "количество в упаковке", "количество листов в пачке", "листов в упаковке"],
    "скорость печати": ["скорость ч/б печати", "скорость черно-белой печати", "скорость печати"],
}

UNITS = {
    "гб": ("memory", 1), "gb": ("memory", 1), "тб": ("memory", 1024), "tb": ("memory", 1024),
    "мб": ("memory", 1 / 1024), "mb": ("memory", 1 / 1024),
    "вт": ("power", 1), "w": ("power", 1), "квт": ("power", 1000), "kw": ("power", 1000),
    "кг": ("weight", 1000), "kg": ("weight", 1000), "г": ("weight", 1),
    "мм": ("length", 1), "mm": ("length", 1), "см": ("length", 10), "cm": ("length", 10), "м": ("length", 1000),
    "мкн": ("length", .001), "мкм": ("length", .001),
    "дюйм": ("length", 25.4), "дюйма": ("length", 25.4), "дюймов": ("length", 25.4), '"': ("length", 25.4),
    "мес": ("time", 1), "месяц": ("time", 1), "месяцев": ("time", 1), "год": ("time", 12), "года": ("time", 12), "лет": ("time", 12),
    "г/м²": ("density", 1), "г/м2": ("density", 1), "г/м^2": ("density", 1),
    "шт": ("count", 1), "листов": ("count", 1), "л": ("volume", 1000), "мл": ("volume", 1),
    "гц": ("frequency", 1), "мгц": ("frequency", 1e6), "ггц": ("frequency", 1e9),
    "%": ("percent", 1), "стр/мин": ("speed", 1), "стр./мин": ("speed", 1),
}


def numeric(value):
    text = norm(value).replace(",", ".")
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([^\d\s].*|)\s*", text)
    if not m:
        return None
    number, unit = float(m[1]), m[2].strip().rstrip(".")
    kind, factor = UNITS.get(unit, (unit or "scalar", 1))
    return number * factor, kind


def canonical(key):
    key = norm(key).strip(": ")
    for standard, alternatives in ALIASES.items():
        if key in alternatives:
            return standard
    return key


def exact_model(expected, actual):
    # Ignore separators, but keep token boundaries: 2500 must not match 2500D.
    tokens = re.findall(r"[a-zа-я0-9]+", norm(expected))
    if not tokens:
        return False
    pattern = r"(?<![a-zа-я0-9])" + r"[\s\-_/]*".join(map(re.escape, tokens)) + r"(?![a-zа-я0-9])"
    return bool(re.search(pattern, norm(actual)))


def parse_requirements(text):
    result = []
    for line in str(text).splitlines():
        line = line.strip().lstrip("• ")
        if not line:
            continue
        m = re.match(r"^(.+?)\s*(>=|<=|≥|≤|!=|=|:|>|<|не менее|не более)\s*(.+)$", line, re.I)
        if not m:
            result.append({"key": "Наличие в описании", "op": "contains", "value": line, "raw": line})
        else:
            op = {":": "=", "≥": ">=", "≤": "<=", "не менее": ">=", "не более": "<="}.get(m[2].lower(), m[2])
            result.append({"key": m[1].strip(), "op": op, "value": m[3].strip(), "raw": line})
    return result


def check_requirement(requirement, product):
    key, op, wanted = requirement["key"], requirement["op"], requirement["value"]
    specs = {canonical(k): str(v) for k, v in product.get("specs", {}).items()}
    for label,field in {'Бренд':'brand','Производитель':'brand','Артикул производителя':'mpn','GTIN':'gtin','Штрихкод':'gtin','Состояние':'condition','Комплектность':'contents','Количество в упаковке':'pack_qty'}.items():
        if product.get(field) not in (None,''):
            specs.setdefault(canonical(label),str(product[field]))
    actual = specs.get(canonical(key))
    if actual is None and canonical(key) in ('длина','ширина','высота','глубина','габариты','нагрузка'):
        from .technical import facts
        detail='\n'.join([product.get('title',''),*(f'{k} {v}' for k,v in specs.items())])
        extracted=[label.split(' ',2)[2] for label in facts(detail[:3500]) if canonical(label.split(' ')[0])==canonical(key) and ' = ' in label]
        if len(set(extracted))==1:
            actual=extracted[0]
    if actual is None and canonical(key) in ('листов в пачке','формат','класс бумаги','плотность'):
        title=norm(product.get('title',''))
        patterns={'формат':r'\b[аa]-?[0-6]\b','листов в пачке':r'\b(\d+)\s*(?:листов|листа|лист|лст|л(?=\.))\b',
                  'класс бумаги':r'\bкласс[а]?\s+["«]?([abcавс])\b',
                  'плотность':r'\b(\d+(?:[.,]\d+)?)\s*г(?:р\.?)?/\s*м2\b'}
        values=set(re.findall(patterns[canonical(key)],title))
        if len(values)==1:
            value=values.pop()
            actual=value.replace('-','')+(' г/м2' if canonical(key)=='плотность' else '')
    result = {"key": key, "expected": f"{op} {wanted}", "actual": actual, "status": "unknown", "reason": "Характеристика не указана"}
    if op == "contains":
        text = " ".join([product.get("title", ""), product.get("description", ""), *specs.values()])
        if exact_model(wanted, text):
            result.update(status="pass", actual=wanted, reason="Найдено в описании товара")
        return result
    if actual is None:
        return result
    if canonical(key)=='класс бумаги':
        actual, wanted = (norm(v).translate(str.maketrans('авс','abc')) for v in (actual,wanted))
    if canonical(key)=='листов в пачке':
        actual, wanted = (re.sub(r'\s*(?:шт\.?|л\.|лист(?:а|ов)?)$', '', norm(v)) for v in (actual,wanted))
    left, right = numeric(actual), numeric(wanted)
    if op in [">=", "<=", ">", "<"] or (left and right):
        if not left or not right or left[1] != right[1]:
            result["reason"] = "Нельзя однозначно сравнить числа или единицы измерения"
            return result
        a, b = left[0], right[0]
        passed = {">=": a >= b, "<=": a <= b, ">": a > b, "<": a < b, "=": math.isclose(a, b), "!=": not math.isclose(a, b)}[op]
    else:
        actual_text, wanted_text = norm(actual), norm(wanted)
        if canonical(key) == "формат":
            actual_text, wanted_text = actual_text.replace("а", "a"), wanted_text.replace("а", "a")
        passed = actual_text == wanted_text
        if op == "!=":
            passed = not passed
    result.update(status="pass" if passed else "fail", reason="Соответствует" if passed else "Не соответствует требованию")
    return result


def validate_request(data):
    query = str(data.get("query", "")).strip()
    if not query or len(query) > 250:
        raise ValueError("Введите название товара (до 250 символов)")
    try:
        quantity = float(str(data.get("quantity", 1)).replace(",", "."))
    except (ValueError, TypeError):
        raise ValueError("Количество должно быть целым числом")
    unit = unit_name(data.get("unit","шт"))
    if unit not in ("шт","пачка","упаковка","комплект","кг","м","л","м²","рулон"):
        raise ValueError("Выберите единицу измерения")
    if not math.isfinite(quantity) or not 0.001 <= quantity <= 1_000_000:
        raise ValueError("Количество: от 0,001 до 1 000 000")
    if unit in ("шт","пачка","упаковка","комплект","рулон") and not quantity.is_integer():
        raise ValueError("Для этой единицы требуется целое количество")
    quantity = int(quantity) if quantity.is_integer() else quantity
    budget_vat = str(data.get("budget_vat", "unspecified"))
    if budget_vat not in ("unspecified","included","excluded"):
        raise ValueError("Укажите основание бюджета по НДС")
    budget = money(data.get("budget"))
    if data.get("budget") not in (None, "") and (budget is None or budget <= 0):
        raise ValueError("Бюджет должен быть положительным числом")
    sources = data.get("sources", [])
    if not isinstance(sources, list) or len(sources) > 20:
        raise ValueError("Некорректный список источников")
    links = str(data.get("links", "")).strip().splitlines()
    if len(links) > 12:
        raise ValueError("За один поиск можно обработать до 12 ссылок")
    requirements = str(data.get("requirements", ""))
    if len(requirements) > 8000 or len(requirements.splitlines()) > 50:
        raise ValueError("Укажите до 50 требований")
    return {"query": query, "model": str(data.get("model", ""))[:150].strip(), "quantity": quantity, "unit": unit, "budget_vat": budget_vat,
            "budget": budget, "city": str(data.get("city", "Алматы"))[:1000], "currency": "KZT",
            "requirements": requirements, "sources": [str(s) for s in sources],
            "links": "\n".join(x.strip() for x in links if x.strip()),
            "use_catalog": bool(data.get("use_catalog", True)), "demo": bool(data.get("demo", False))}


def evaluate(product, request):
    checks = [check_requirement(r, product) for r in parse_requirements(request.get("requirements", ""))]
    purpose = purpose_check(request.get('query',''), request.get('purpose_text','')+' '+request.get('requirements',''), product)
    if purpose:
        checks.insert(0,purpose)
    model = request.get("model", "")
    if model:
        actual = product.get("model") or product.get("title", "")
        passed = exact_model(model, actual)
        checks.insert(0, {"key": "Модель", "expected": model, "actual": actual,
                          "status": "pass" if passed else ("fail" if product.get("model") else "unknown"),
                          "reason": "Модель совпадает" if passed else "Точная модель не подтверждена"})
    technical = "fail" if any(c["status"] == "fail" for c in checks) else "unknown" if any(c["status"] == "unknown" for c in checks) else "pass"
    if not checks:
        technical = "unknown"
    price = money(product.get("price"))
    if price == 0:
        price = None
    shipping = money(product.get("shipping"))
    subtotal = round(price * request["quantity"], 2) if price is not None else None
    total = round(subtotal + shipping, 2) if subtotal is not None and shipping is not None else None
    risks = []
    age_status=freshness(product)
    observed=clock(product)
    if age_status!='pass':
        risks.append('Цена и остаток старше 24 часов' if age_status=='fail' else 'Нет достоверной даты поставщика. Сверьте цену и остаток.')
    if product.get('preorder'):
        risks.append('Товар доступен по предзаказу')
    if product.get('stock_conflict'):
        risks.append('Источники сообщают разные остатки. Запросите подтверждение.')
    if product.get('warehouse'):
        risks.append('Склад · '+str(product['warehouse'])+' · уточните отгрузку')
    if product.get('price_city') and product.get('origin')=='catalog':
        risks.append('Регион цены · '+str(product['price_city'])+' · сверьте город поставки')
    if product.get("price_note"):
        risks.append(product["price_note"])
    if product.get("search_match", {}).get("note"):
        risks.append(product["search_match"]["note"])
    if product.get("origin") == "web" and not product.get("demo") and request.get("city"):
        price_city = product.get("price_city", "")
        if price_city and norm(price_city) != norm(request["city"]):
            risks.append(f"Источник показал цену для города {price_city}; цену и поставку в {request['city']} нужно уточнить")
        elif not price_city:
            risks.append(f"Регион цены не указан; поставка в {request['city']} не подтверждена")
    currency_ok = product.get("currency") == request["currency"]
    if not currency_ok:
        risks.append("Валюта отличается от тенге или не указана")
    if price is None:
        risks.append("Цена не подтверждена")
    if shipping is None:
        risks.append("Доставка не указана; итоговая сумма неизвестна")
    if product.get("price_kind") == "from":
        risks.append("Указана цена «от»; конкретное предложение нужно уточнить")
    min_qty, max_qty = product.get("min_quantity", 1), product.get("max_quantity")
    quantity_ok = request["quantity"] >= min_qty and (max_qty is None or request["quantity"] <= max_qty)
    if request["quantity"] < min_qty:
        risks.append(f"Эта цена действует при заказе от {min_qty:g} шт.")
    if max_qty is not None and request["quantity"] > max_qty:
        risks.append(f"Эта цена действует при заказе до {max_qty:g} шт.")
    unit_ok = unit_name(product.get('unit','шт')) == unit_name(request.get('unit','шт'))
    if not unit_ok:
        risks.append(f"Единица цены «{product.get('unit','шт')}» не совпадает с единицей закупки «{request.get('unit','шт')}»")
    if product.get("available") is None:
        risks.append("Наличие не подтверждено")
    elif product.get("available") is False:
        risks.append("Нет в наличии")
    stock = product.get("stock")
    if stock is None:
        risks.append("Не подтверждено наличие всего количества")
    elif stock is not None and stock < request["quantity"]:
        risks.append("Недостаточное количество на складе")
    if not checks:
        risks.append("Укажите модель или характеристики для проверки соответствия")
    context = request.get('lot_context') or {}
    incomplete=bool(context.get('document_warnings') or request.get('document_warnings'))
    if incomplete:
        risks.append('ТЗ неполное. Загрузите и проверьте приложение выбранного лота.')
    for key, label in (('delivery_term','Срок поставки по тендеру'), ('payment_terms','Условия оплаты'), ('documents','Документы по ТЗ')):
        if context.get(key):
            risks.append(f'{label}: {str(context[key])[:500]}. Требует подтверждения поставщика')
    if context.get('has_spec') or context.get('source_file') or context.get('source_url'):
        risks.append('Сверьте полноту требований с исходным ТЗ: автоматически проверены только перечисленные характеристики')
    if not quantity_ok or not unit_ok:
        subtotal, total = None, None
    budget = request.get("budget")
    tax_comparable = request.get("budget_vat", "unspecified") == "unspecified" or product.get("vat_basis", "unknown") == request["budget_vat"]
    if budget and not tax_comparable:
        risks.append("Основание цены по НДС не совпадает с бюджетом или неизвестно; бюджет не проверен")
    nominal_over=bool(currency_ok and budget and subtotal is not None and (total if total is not None else subtotal)>budget)
    over=nominal_over and tax_comparable
    budget_status=('above' if nominal_over else 'unknown' if not budget or subtotal is None or not currency_ok or not tax_comparable else 'partial' if total is None else 'within')
    if nominal_over and not tax_comparable:
        risks.append('Сумма по указанным ценам выше лимита. Сверьте основание НДС.')
    if over:
        risks.append("Превышен бюджет на всю закупку")
    reason = ''
    if not unit_ok:
        reason = f"Цена за «{product.get('unit','шт')}», в лоте «{request.get('unit','шт')}». Нужна цена за единицу закупки."
    elif not quantity_ok:
        reason = 'Количество вне диапазона цены поставщика'
    elif purpose and purpose['status']=='unknown' and purpose['key']=='Назначение и материал':
        reason = 'Назначение или материал не подтверждены. Сверьте спецификацию производителя.'
    elif purpose and purpose.get('soft'):
        reason = purpose['reason'].replace(' · ',': ')
    elif technical=='fail':
        reason = 'Товар противоречит требованиям лота'
    elif product.get('preorder'):
        reason='Предзаказ. Запросите фактическое наличие и срок отгрузки'
    elif any(canonical(c['key'])=='листов в пачке' and c['status']=='unknown' for c in checks) and re.search(r'\b\d+\s*л\b',norm(product.get('title',''))):
        reason='Уточните число листов в пачке'
    elif product.get('available') is False or stock is not None and stock < request['quantity']:
        reason = 'Нет в наличии или недостаточно товара'
    elif price is None:
        reason = 'Нет цены за единицу'
    eligible = not reason and not incomplete and age_status=='pass' and not nominal_over and tax_comparable and not product.get('stock_conflict') and technical == "pass" and currency_ok and quantity_ok and unit_ok and price is not None and product.get("available") is not False and not over and (stock is not None and stock >= request["quantity"])
    score = round(sum(c["status"] == "pass" for c in checks) / len(checks) * 100) if checks else 0
    return {**product, "price": price, "shipping": shipping, "checks": checks, "technical": technical, "score": score,
            "blocked_reason":reason, "unit_ok":unit_ok, "purpose_conflict":bool(purpose and purpose['status']=='fail' and not purpose.get('soft')),
            "freshness":age_status,"as_of":observed,"budget_status":budget_status,"incomplete_spec":incomplete,
            "subtotal": subtotal, "total": total, "risks": risks, "eligible": eligible,
            "confirmed": eligible and not risks, "over_budget": over, "currency_ok": currency_ok}


def rank(products, request):
    results = [p for product in distinct_offers(products) if not (p:=evaluate(product, request))['purpose_conflict']]
    # Confirmed total prices lead. Incomplete costs are never called the cheapest final offer.
    results.sort(key=lambda p: (bool(p.get("blocked_reason")), p["budget_status"]=="above", not p["confirmed"], not p["eligible"], {"pass": 0, "unknown": 1, "fail": 2}[p["technical"]],
                               -round((p.get("match") or {}).get("score", 0) / 25),
                               not p["currency_ok"], p["total"] is None, p["total"] if p["total"] is not None else p["subtotal"] if p["subtotal"] is not None else math.inf))
    return results
