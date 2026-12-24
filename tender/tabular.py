"""Bounded spreadsheet reader for tender documents and interchange, never executes formulas."""
import csv
import io
import re
import zipfile
import xml.etree.ElementTree as ET


def sheets(raw):
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if len(archive.infolist()) > 5000 or sum(f.file_size for f in archive.infolist()) > 25 * 1024 * 1024:
                raise ValueError("Распакованный XLSX превышает допустимый размер")
            def xml(path):
                data = archive.read(path)
                if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
                    raise ValueError("XML с DTD не поддерживается")
                return ET.fromstring(data)
            shared = ["".join(s.itertext()) for s in xml("xl/sharedStrings.xml").findall("m:si", ns)] if "xl/sharedStrings.xml" in archive.namelist() else []
            paths = sorted(p for p in archive.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", p))
            if not paths or len(paths) > 40:
                raise ValueError("Поддерживается от 1 до 40 листов XLSX")
            result = []
            total = 0
            for path in paths:
                rows = []
                for row in xml(path).findall("m:sheetData/m:row", ns):
                    cells = {}
                    for cell in row.findall("m:c", ns):
                        match = re.match(r"[A-Z]+", cell.get("r", "A1"))
                        if not match:
                            raise ValueError("Некорректный адрес ячейки")
                        index = 0
                        for letter in match[0]:
                            index = index * 26 + ord(letter) - 64
                        if index > 200:
                            raise ValueError("В XLSX допускается до 200 столбцов")
                        if cell.find("m:f", ns) is not None:
                            raise ValueError("В XLSX есть формулы. Сохраните копию со значениями, чтобы избежать устаревших расчётов")
                        value = cell.findtext("m:v", "", ns)
                        if cell.get("t") == "s":
                            value = shared[int(value)]
                        elif cell.get("t") == "inlineStr":
                            value = "".join(cell.find("m:is", ns).itertext())
                        cells[index - 1] = value
                    if cells:
                        rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
                        total += 1
                    if total > 10000:
                        raise ValueError("В XLSX допускается до 10 000 строк")
                result.append(rows)
            return result
    except (zipfile.BadZipFile, KeyError, ET.ParseError, IndexError, AttributeError):
        raise ValueError("Не удалось прочитать XLSX") from None


def records(raw, filename):
    if len(raw) > 6 * 1024 * 1024:
        raise ValueError("Файл больше 6 МБ")
    if filename.lower().endswith(".xlsx"):
        rows = sheets(raw)[0]
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1251")
        try:
            dialect = csv.Sniffer().sniff(text[:10000], delimiters=";,\t")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows or len(rows) > 10001:
        raise ValueError("Нужны заголовок и до 10 000 строк")
    return [dict(zip(rows[0], row)) for row in rows[1:] if any(row)]
