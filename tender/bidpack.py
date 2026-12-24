"""Portable draft packets and safe filling of user-supplied DOCX templates."""
import csv
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from html import escape
from .excel import workbook
from .parsers import now

STATUS = {"pass": "Подтверждено", "unknown": "Не подтверждено", "fail": "Несоответствие"}


def rfq(context, company):
    lot = context["lot"]
    return (f"Запрос коммерческого предложения\n\n{company.get('name') or '[Компания]'} просит предложить товар для закупки: {lot['title']}.\n"
            f"Количество: {lot['quantity']} {lot['unit']}. Место поставки: {lot.get('city') or '[Уточнить]'}.\n"
            f"Модель: {lot.get('model') or 'По характеристикам ТЗ'}.\nХарактеристики:\n{lot.get('requirements') or '[См. приложенное ТЗ]'}\n"
            f"Срок поставки: {lot.get('delivery_term') or '[Уточнить]'}. Гарантия: {lot.get('warranty') or '[Уточнить]'}.\n"
            f"Необходимые документы: {lot.get('documents') or 'Уточните доступные документы качества и происхождения'}.\n\n"
            "Просим подтвердить точную модель и комплектацию, наличие всей партии, минимальный заказ, цену и основание НДС, стоимость и срок доставки, "
            "срок действия предложения, условия оплаты, гарантию и ответственность за срыв поставки. Приложите подтверждающие документы.\n"
              "Укажите адрес склада в Казахстане, доступный остаток, дату отгрузки и срок перевозки отдельно. "
              "Если товар ввозится под заказ, укажите дату прибытия. При наличии приложите подтверждение статуса дилера и условия доступа к прайсу XML или API. "
              "Если это предусмотрено технической спецификацией, приложите документы о происхождении, в том числе СТ-KZ или индустриальный сертификат.\n"
            f"Контакт: {company.get('contact') or '[Указать контакт]'}\n")


def values(context, company):
    chosen = context["report"].get("selected") or {}
    product = chosen.get("product", {})
    economy = chosen.get("economy", {})
    result = {"company." + k: str(v) for k, v in company.items() if isinstance(v, (str, int, float))}
    result.update({"lot." + k: str(v if v is not None else "") for k, v in context["lot"].items() if isinstance(v, (str, int, float))})
    result.update({"product." + k: str(v if v is not None else "") for k, v in product.items() if isinstance(v, (str, int, float))})
    result.update({"economy." + k: str(v if v is not None else "") for k, v in economy.items() if isinstance(v, (str, int, float))})
    result["date"] = now()[:10]
    return result


def fill_docx(raw, fields):
    out = io.BytesIO()
    missing = set()
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
            if sum(x.file_size for x in source.infolist()) > 25 * 1024 * 1024:
                raise ValueError("Шаблон слишком большой")
            if any("vbaProject" in n for n in source.namelist()):
                raise ValueError("Шаблоны с макросами не поддерживаются")
            for member in source.infolist():
                content = source.read(member.filename)
                if re.fullmatch(r"word/(document|header\d+|footer\d+)\.xml", member.filename):
                    if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
                        raise ValueError("Шаблон с DTD не поддерживается")
                    root = ET.fromstring(content)
                    for paragraph in root.findall(".//w:p", ns):
                        nodes = paragraph.findall(".//w:t", ns)
                        text = "".join(n.text or "" for n in nodes)
                        matches = list(re.finditer(r"\{\{\s*([\w.]+)\s*\}\}", text))
                        if not matches:
                            continue
                        def replace(match):
                            key = match[1]
                            if not fields.get(key):
                                missing.add(key)
                                return "[ЗАПОЛНИТЬ: " + key + "]"
                            return fields[key]
                        text = re.sub(r"\{\{\s*([\w.]+)\s*\}\}", replace, text)
                        if nodes:
                            nodes[0].text = text
                            nodes[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                            for node in nodes[1:]:
                                node.text = ""
                    content = ET.tostring(root, encoding="utf-8", xml_declaration=True)
                target.writestr(member, content)
    except (zipfile.BadZipFile, ET.ParseError, KeyError):
        raise ValueError("Не удалось заполнить DOCX-шаблон") from None
    return out.getvalue(), sorted(missing)


def proposal_html(context, company):
    lot, report = context["lot"], context["report"]
    chosen = report.get("selected") or {}
    p, e = chosen.get("product", {}), chosen.get("economy", {})
    def h(value):
        return escape(str(value if value not in (None, "") else "Не указано"))
    rows = [("Участник", company.get("name")), ("БИН", company.get("bin")), ("Заказчик", lot.get("customer")),
            ("Закупка / лот", f"{lot.get('tender_number', '')} / {lot.get('lot_number', '')}"), ("Предмет", lot["title"]),
            ("Предлагаемый товар", p.get("title")), ("Модель", p.get("model")), ("Количество", f"{lot['quantity']} {lot['unit']}"),
            ("Цена предложения за партию, ₸", e.get("revenue")), ("Основание НДС", {"included": "С НДС", "excluded": "Без НДС"}.get(lot.get("budget_vat"), "Требует уточнения")),
            ("Место поставки", lot.get("city")), ("Требуемый срок", lot.get("delivery_term")), ("Требуемая гарантия", lot.get("warranty")), ("Контакт", company.get("contact"))]
    table = "".join(f"<tr><th>{h(k)}</th><td>{h(v)}</td></tr>" for k, v in rows)
    technical = "".join(f"<tr><td>{h(c['key'])}</td><td>{h(c['expected'])}</td><td>{h(c['actual'])}</td><td>{h(STATUS[c['status']])}</td></tr>" for c in p.get("checks", []))
    problems = "".join(f"<li>{h(c['title'])}: {h(c['detail'])}</li>" for c in report["checklist"] if c["status"] != "pass")
    return ("<!doctype html><html lang='ru'><meta charset='utf-8'><title>Черновик коммерческого предложения</title>"
            "<style>body{font:15px/1.5 Arial,sans-serif;color:#162b32;max-width:900px;margin:40px auto;padding:0 24px}h1{font-size:27px;color:#000}h2{font-size:20px}table{border-collapse:collapse;width:100%;margin:20px 0}th,td{border:1px solid #ced8d8;padding:9px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{width:32%;background:#f0f5f5}.notice{padding:16px;background:#fff3d4}li{margin:8px 0}@media print{body{margin:0}tr{break-inside:avoid}h2{break-after:avoid}}</style>"
            f"<h1>Черновик коммерческого предложения</h1><p>Подбор для закупки {h(lot['title'])}. Документ подготовлен {h(now()[:10])} для проверки уполномоченным участником.</p>"
            "<p class='notice'>Черновик не подписан. Условия ниже отражают требования заказчика и доступные данные товара. Подтвердите обязательства поставщика и перенесите сведения в актуальную форму площадки.</p>"
            f"<table>{table}</table><h2>Сопоставление характеристик</h2><table><tr><th>Параметр</th><td>Требуется</td><td>Предлагается</td><td>Проверка</td></tr>{technical}</table>"
            f"<h2>Вопросы перед подачей</h2><ul>{problems or '<li>Автоматический список закрыт. Проверьте форму, актуальность документов и подпишите заявку самостоятельно.</li>'}</ul>"
            "<p>Подпись уполномоченного лица ____________________</p></html>").encode("utf-8")


def build_pack(context, company, store):
    out = io.BytesIO()
    lot, report = context["lot"], context["report"]
    chosen = report.get("selected") or {}
    p, e = chosen.get("product", {}), chosen.get("economy", {})
    checks = [["Проверка", "Статус", "Основание"]] + [[r["title"], STATUS[r["status"]], r["detail"]] for r in report["checklist"]]
    cost_rows = [["Показатель", "Значение", "Основание"], ["Товар", p.get("title"), p.get("url")], ["Цена закупки за единицу", p.get("price"), p.get("currency")]]
    names = {"purchase": "Закупка", "expenses": "Все расходы", "revenue": "Цена предложения", "profit": "Сценарная прибыль", "margin_pct": "Маржа, %", "capital_required": "Капитал с запасом", "refundable_security": "Возвратные обеспечения", "finance": "Финансирование", "commission": "Комиссии", "tax": "Налог по заданным параметрам", "reserve": "Резерв", "break_even": "Безубыточность при текущих расходах", "target_price": "Цена для целевой маржи при текущих расходах"}
    cost_rows += [[label, e.get(key), "Расчёт по введённым параметрам"] for key, label in names.items()]
    assumptions = [["Параметр", "Значение"]] + [[k, v] for k, v in context["inputs"].get("economy", {}).items()]
    requirements = [["Условие", "Цитата из документа", "Категория", "Метод"]] + [[r["requirement"], r["quote"], r["category"], r["method"]] for r in context["review"].get("conditions", [])]
    missing = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("01-commercial-proposal-DRAFT.html", proposal_html(context, company))
        archive.writestr("02-checklist-and-economics.xlsx", workbook([("Проверки", checks), ("Экономика", cost_rows), ("Допущения", assumptions), ("Требования", requirements)]))
        archive.writestr("03-supplier-request.txt", rfq(context, company).encode("utf-8-sig"))
        exchange = {"schema": "TenderScout.Exchange.v1", "generated_at": now(), "company": company, "lot": lot, "product": p, "economics": e, "readiness": report["state"], "checklist": report["checklist"], "decision":report.get("decision",{})}
        archive.writestr("04-exchange-1c-crm.json", json.dumps(exchange, ensure_ascii=False, indent=2).encode())
        csvfile = io.StringIO()
        writer = csv.writer(csvfile, delimiter=";")
        def safe(value):
            value = str(value if value is not None else "")
            return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
        writer.writerow(["Лот", "Товар", "Количество", "Единица", "Цена закупки", "Цена предложения", "Сценарная прибыль", "Ссылка"])
        writer.writerow([safe(v) for v in (lot["title"], p.get("title"), lot["quantity"], lot["unit"], p.get("price"), e.get("revenue"), e.get("profit"), p.get("url"))])
        archive.writestr("05-price-list.csv", csvfile.getvalue().encode("utf-8-sig"))
        total_size = 0
        for doc in store.list("document"):
            if doc.get("lot_id") != lot["id"] or not doc.get("active", True) or PathSuffix(doc["filename"]) not in (".pdf", ".docx", ".xlsx", ".png", ".jpg", ".jpeg", ".txt", ".webp", ".bmp"):
                continue
            total_size += doc["size"]
            if total_size > 40 * 1024 * 1024:
                missing.append("Оригиналы свыше 40 МБ оставлены в хранилище приложения")
                break
            raw, record = store.original(doc["id"])
            archive.writestr("originals/" + doc["sha256"][:10] + "-" + doc["filename"], raw)
        for template in store.list("template"):
            if template.get("lot_id") not in ("", lot["id"]):
                continue
            raw, record = store.original(template["document_id"])
            filled, unfilled = fill_docx(raw, values(context, company))
            archive.writestr("templates/" + template["id"][:8] + "-" + record["filename"], filled)
            missing.extend(unfilled)
        archive.writestr("READ-ME.txt", ("ПАКЕТ ЧЕРНОВИКОВ TENDERSCOUT\n\nПроверьте условия выбранного лота, форму площадки, подтверждения поставщика и сроки. HTML можно открыть в браузере и сохранить в PDF через печать. "
                         "Excel содержит расчётный снимок, параметры меняются в программе. JSON и CSV предназначены для импорта в 1С/CRM по настройке вашей системы. "
                         "Приложение не подаёт и не подписывает заявку.\n\nНезаполненные поля и ограничения шаблонов:\n" + "\n".join(missing or ["Не обнаружены"]) +
                         "\nDOCX: поддерживаются {{company.name}}, {{company.bin}}, {{lot.title}}, {{lot.quantity}}, {{product.title}}, {{economy.revenue}} и другие поля обмена. Абзац с подстановкой сохраняет формат первого текстового фрагмента.\n").encode("utf-8-sig"))
    return out.getvalue()


def PathSuffix(name):
    return "." + name.lower().rsplit(".", 1)[-1] if "." in name else ""
