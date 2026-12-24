"""Minimal, dependency-free XLSX exchange. All supplier text is stored as strings."""
import csv
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
from .parsers import parse_csv

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def column(index):
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def sheet_xml(rows):
    output = [f'<worksheet xmlns="{NS}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="1" width="48" customWidth="1"/><col min="2" max="20" width="24" customWidth="1"/></cols><sheetData>']
    for row_idx, row in enumerate(rows, 1):
        output.append(f'<row r="{row_idx}">')
        for col_idx, value in enumerate(row, 1):
            address = f"{column(col_idx)}{row_idx}"
            style = ' s="1"' if row_idx == 1 else ""
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                output.append(f'<c r="{address}"{style}><v>{value}</v></c>')
            else:
                text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value if value is not None else ""))[:32700]
                output.append(f'<c r="{address}" t="inlineStr"{style}><is><t xml:space="preserve">{escape(text)}</t></is></c>')
        output.append("</row>")
    output.append('</sheetData></worksheet>')
    return "".join(output)


def workbook(sheets):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>' + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(sheets) + 1)) + '</Types>')
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' + "".join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, (name, _) in enumerate(sheets, 1)) + '</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1)) + f'<Relationship Id="rId{len(sheets)+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", f'<styleSheet xmlns="{NS}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF185B4D"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="2"><xf fontId="0" fillId="0" borderId="0" xfId="0"/><xf fontId="1" fillId="2" borderId="0" xfId="0" applyFill="1" applyFont="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
        for i, (_, rows) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", sheet_xml(rows))
    return buffer.getvalue()


def export_job(job):
    labels = {"pass": "Соответствует", "fail": "Не соответствует", "unknown": "Нужно проверить"}
    rows = [["Товар", "Модель", "Источник", "Поставщик", "Цена за единицу", "Валюта", "Количество", "Доставка за заказ", "Стоимость товаров", "Итого с доставкой", "Характеристики", "Проверены цена и параметры", "Риски", "Ссылка", "Дата получения", "Демонстрационные данные", "Единица закупки", "Единица цены", "Основание цены по НДС", "Минимальный заказ для цены", "Состояние бюджета", "Остаток", "Склад", "Дата источника", "Свежесть", "Полнота ТЗ"]]
    checks = [["Товар", "Требование", "Ожидалось", "В карточке", "Статус", "Пояснение"]]
    for p in job.get("products", []):
        rows.append([p["title"], p["model"], p["source"], p["seller"], p["price"], p["currency"], job["request"]["quantity"], p["shipping"], p["subtotal"], p["total"], labels[p["technical"]], "Да" if p["confirmed"] else "Нет", "; ".join(p["risks"]), p["url"], p["fetched_at"], "ДА — ПРИМЕР" if p["demo"] else "Нет", job["request"].get("unit", "шт"), p.get("unit", "шт"), p.get("vat_basis", "unknown"), p.get("min_quantity", 1), {"above":"Выше лимита","within":"В пределах","partial":"Без доставки"}.get(p.get("budget_status"),"Сверить"), p.get("stock"),p.get("warehouse"),p.get("as_of"),{"pass":"До 24 ч","fail":"Устарело"}.get(p.get("freshness"),"Неизвестно"),"Загрузите ТЗ" if p.get("incomplete_spec") else "Сверить с оригиналом"])
        for c in p["checks"]:
            checks.append([p["title"], c["key"], c["expected"], c["actual"], labels[c["status"]], c["reason"]])
    r = job["request"]
    params = [["Параметр", "Значение"], ["Запрос", r["query"]], ["Модель", r["model"]], ["Город (для проверки доставки)", r["city"]], ["Количество", r["quantity"]], ["Бюджет на всю партию, KZT", r["budget"]], ["Требования", r["requirements"]], ["Дата поиска", job["created_at"]], ["Режим", "Демонстрация, вымышленные цены" if r["demo"] else "Реальные источники"], ["Доставка", "Стоимость за весь заказ. Пустое значение означает, что она неизвестна."], ["Город", "Цены и доступность источников могут относиться к их региону по умолчанию. Подтвердите для своего города."], ["Сравнение", "Сравниваются только найденные предложения. Налоги, документы и итоговая цена требуют подтверждения у поставщика."]]
    params.extend([["Единица закупки", r.get("unit", "шт")], ["Основание бюджета по НДС", r.get("budget_vat", "unspecified")]])
    if r.get("lot_context"):
        params.extend([["Лот: " + key, value] for key, value in r["lot_context"].items() if isinstance(value, (str, int, float))])
    return workbook([("Предложения", rows), ("Проверка требований", checks), ("Условия подбора", params)])


TEMPLATE_ROWS = [["название", "модель", "цена", "валюта", "доставка", "остаток", "наличие", "источник", "поставщик", "ссылка", "Формат", "Плотность", "Листов в пачке", "единица", "НДС","Дата выгрузки","Склад"], ["ПРИМЕР — замените: Бумага A4", "", 2500, "KZT", 0, 100, "да", "Мой прайс", "Мой поставщик", "", "A4", "80 г/м2", 500, "пачка", "не уточнён","",""]]


def import_xlsx(raw, filename):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > 25 * 1024 * 1024:
                raise ValueError("Распакованный XLSX превышает 25 МБ")
            ns = {"m": NS}
            def read_xml(path):
                data = z.read(path)
                if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
                    raise ValueError("XML с DTD не поддерживается")
                return ET.fromstring(data)
            shared = []
            if "xl/sharedStrings.xml" in z.namelist():
                shared = ["".join(s.itertext()) for s in read_xml("xl/sharedStrings.xml").findall("m:si", ns)]
            sheet_files = sorted(p for p in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", p))
            if not sheet_files:
                raise ValueError("В XLSX не найден первый лист")
            rows = []
            for row in read_xml(sheet_files[0]).findall("m:sheetData/m:row", ns):
                cells = {}
                for c in row.findall("m:c", ns):
                    letters = re.match(r"[A-Z]+", c.get("r", "A1"))[0]
                    index = 0
                    for char in letters:
                        index = index * 26 + ord(char) - 64
                    if index > 200:
                        raise ValueError("Поддерживается до 200 столбцов")
                    if c.find("m:f", ns) is not None:
                        raise ValueError("В прайс-листе есть формулы. Сохраните значения без формул или используйте CSV.")
                    value = c.findtext("m:v", default="", namespaces=ns)
                    if c.get("t") == "s":
                        value = shared[int(value)]
                    elif c.get("t") == "inlineStr":
                        value = "".join(c.find("m:is", ns).itertext())
                    cells[index - 1] = value
                if cells:
                    rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
                if len(rows) > 10001:
                    raise ValueError("Поддерживается до 10 000 товаров")
            text = io.StringIO()
            csv.writer(text, delimiter=";").writerows(rows)
            return parse_csv(text.getvalue(), filename)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, IndexError):
        raise ValueError("Не удалось прочитать XLSX; попробуйте сохранить прайс в CSV")
