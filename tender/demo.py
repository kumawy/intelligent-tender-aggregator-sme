from .parsers import product_record

DEMO_REQUEST = {"query": "Бумага A4", "model": "", "quantity": 20, "unit": "пачка", "budget_vat": "unspecified", "budget": 60000, "city": "Алматы", "currency": "KZT",
                "requirements": "Формат = A4\nПлотность >= 80 г/м2\nЛистов в пачке >= 500", "sources": [], "links": "", "use_catalog": False, "demo": True}


def products():
    # Deliberately fictional suppliers and prices: demo data never enters the live catalog.
    variants = [
        ("Бумага A4 Office Standard, 500 листов", "Учебный поставщик А", 2290, 1500, 80, 500, 120, "KZT"),
        ("Бумага A4 Copy Premium, 500 листов", "Учебный поставщик Б", 2150, None, 80, 500, None, "KZT"),
        ("Бумага A4 Economy, 500 листов", "Учебный поставщик В", 1790, 0, 70, 500, 100, "KZT"),
        ("Бумага A4 Bright White, 500 листов", "Учебный поставщик Г", 2490, 0, 80, 500, 50, "KZT"),
        ("Бумага A4 Office, 100 листов", "Учебный поставщик Д", 890, 900, 80, 100, 300, "KZT"),
        ("Бумага A4 Standard, 500 листов", "Учебный поставщик Е", 320, None, 80, 500, 80, "RUB"),
    ]
    records = []
    for title, supplier, price, shipping, density, sheets, stock, currency in variants:
        records.append(product_record(title=title, source=supplier, seller=supplier, price=price, shipping=shipping,
            currency=currency, unit="пачка", available=True, stock=stock, demo=True, origin="demo", specs={"Формат": "A4", "Плотность": f"{density} г/м2", "Листов в пачке": str(sheets)}))
    return records
