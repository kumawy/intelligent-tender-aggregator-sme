"""Validate a user-reviewed browser capture; never infer stock, delivery or currency."""
from datetime import datetime, timezone, timedelta
import json
import re
from urllib.parse import urlsplit
from .matching import money
from .parsers import product_record, safe_link
from .sources import SOURCES, belongs


def parse_browser_capture(text):
    data = json.loads(text)
    if not isinstance(data, dict) or data.get("format") != "tenderscout-browser-v1":
        raise ValueError("Нужен JSON, сохранённый браузерным помощником TenderScout")
    page = safe_link(data.get("source_url", ""))
    source = next((s for s in SOURCES if belongs(page, s)), None)
    if not source:
        raise ValueError("Неизвестный магазин в файле браузера")
    try:
        captured = datetime.fromisoformat(str(data.get("captured_at", "")).replace("Z", "+00:00"))
        if captured.tzinfo is None or captured > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError("В файле браузера неверная дата получения цен")
    rows = data.get("products")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise ValueError("В файле браузера должно быть от 1 до 200 товаров")
    products = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Товар {index}: некорректная запись")
        title = str(row.get("title", "")).strip()
        url = safe_link(row.get("url", ""))
        currency = row.get("currency")
        try:
            price = money(row.get("price"))
        except (ValueError, TypeError):
            price = None
        if not title or len(title) > 500 or not url or not belongs(url, source) or not re.search(source['path'], urlsplit(url).path):
            raise ValueError(f"Товар {index}: нужны название и ссылка на карточку этого магазина")
        if not price or currency not in ("KZT", "RUB"):
            raise ValueError(f"Товар {index}: проверьте цену и валюту в помощнике")
        from .vendor_data import inventory, public_contact
        from .lot_rules import unit_name, UNIT_LABELS
        unit=unit_name(row.get('unit','шт'))
        if unit not in UNIT_LABELS:
            raise ValueError(f'Товар {index} · проверьте единицу цены')
        count=None
        if row.get('stock_reviewed') is True:
            count=inventory(row.get('stock'),unit)
            if count is None or unit_name(row.get('stock_unit'))!=unit:
                raise ValueError(f'Товар {index} · укажите явный остаток в единицах цены')
        products.append(product_record(title=title, price=price, currency=currency, source=source["name"], url=url,
            unit=unit,stock=count,stock_source='Прочитано в браузере и сверено пользователем',
            seller=str(row.get('seller') or '')[:200],phone=public_contact(row.get('phone'),'phone'),
            email=public_contact(row.get('email'),'email'),
            origin="browser", fetched_at=captured.isoformat(), image_url=row.get("image_url", ""),
            price_note="Цена перенесена из браузера: проверьте скидки, способ оплаты и регион. Уточните доставку и наличие у продавца"))
    return products, ["Перенесены проверенные вами строки. Цены не обновляются автоматически; повторите перенос для актуализации."]
