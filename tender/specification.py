"""Extract explicit tender facts, with evidence and unresolved conditions for review."""
import re
from datetime import datetime
from .matching import money, norm

LOT_MARKER = re.compile(r'(?im)^\s*(?:номер лота\s*[:\t]|лот\s*№|№\s*лота\s*:?|лот\s+)\s*((?=[\w-]*\d)[\w-]{1,80})')
SECTIONS = {'техническая спецификация', 'технические характеристики', 'характеристики', 'описание', 'описание товара', 'требования к товару', 'техническое задание'}
ADMIN_FIELDS = {'цена за единицу','стоимость единицы','цена за единицу, тенге','способ закупки','статус закупки','статус лота','дата публикации','номер объявления'}
MENU_LABELS = {'лоты','описание','заказчик','документация','войти','регистрация','зарегистрироваться','источник','отрасль','тип','начало показа','окончание','тендер №','телефон','e-mail','email'}


def analyze(text, labels, units):
    if not isinstance(text, str) or not 1 <= len(text) <= 180000:
        raise ValueError('Вставьте текст нужного лота, до 180 000 символов')
    from .technical import PORTAL_LOT
    original=text
    text=PORTAL_LOT.sub(lambda m:m[1]+m[2],text)
    markers = list(LOT_MARKER.finditer(text))
    identifiers = list(dict.fromkeys(m[1] for m in markers))
    if len(identifiers) > 1:
        if len(identifiers) > 40:
            raise ValueError('В документе больше 40 лотов. Загрузите спецификацию нужного лота.')
        common = single(text[:markers[0].start()] or 'Закупка', labels, units)
        chunks = {key: [] for key in identifiers}
        for i, marker in enumerate(markers):
            chunks[marker[1]].append(text[marker.start():markers[i+1].start() if i+1 < len(markers) else len(text)])
        lots = []
        for key, parts in chunks.items():
            draft = single('\n'.join(parts), labels, units)
            for field in ('tender_number', 'customer'):
                if field not in draft['fields'] and field in common['fields']:
                    draft['fields'][field] = common['fields'][field]
                    draft['evidence'][field] = common['evidence'][field]
            lots.append(draft)
        return {'fields': {}, 'evidence': {}, 'requirements': '', 'text': text, 'lots': lots,
                'warnings': ['В документе несколько лотов. Выберите один: условия разных товаров не объединяются.'],
                'notice': 'Найдено лотов: '+str(len(lots))+'. Выберите нужный лот перед подбором.'}
    draft=single(text, labels, units)
    draft['text']=original
    return draft


def single(text, labels, units):
    lines = [line.strip().strip('| ') for line in text.splitlines() if line.strip()]
    signed = sorted(((key, label) for key, values in labels.items() for label in values), key=lambda pair: -len(pair[1]))
    fields, evidence, conflicts, used = {}, {}, set(), set()
    warnings, suggestions, documents, unparsed = [], [], [], []

    def is_label(value):
        return any(re.match('^'+re.escape(label)+r'(?:\s*[:|\t=]|\s*$)', value, re.I) for _, label in signed)

    for index, line in enumerate(lines):
        for key, label in signed:
            consumed = {index}
            match = re.match('^'+re.escape(label)+r'(?:\s*[:|\t=]\s*|\s{2,})(.*)$', line, re.I)
            value = match[1].strip() if match else ''
            if not value and norm(line).rstrip(': ') == label:
                if index+1 < len(lines) and not is_label(lines[index+1]) and not lines[index+1].startswith('['):
                    value = lines[index+1]; consumed.add(index+1)
            if not value:
                # Wrapped label, common in narrow portal tables and PDFs.
                if index+2 < len(lines) and norm(line+' '+lines[index+1]).rstrip(': ') == label:
                    value = lines[index+2]; consumed.update((index+1, index+2))
            if not value: continue
            if norm(value).rstrip(':') in MENU_LABELS: continue
            proof = ' '.join(lines[i] for i in sorted(consumed))[:500]
            if key in ('quantity', 'budget'):
                number = re.fullmatch(r'([\d\s\u00a0]+(?:[.,]\d+)?)\s*(тенге|₸|KZT|шт\.?|штук[аи]?|дана|кг|м|л|пач(?:ка|ек))?\s*(?:(?:с|без)\s+НДС)?', value, re.I)
                amount = money(number[1]) if number else None
                if amount is None or amount <= 0:
                    warnings.append(f'Не удалось однозначно прочитать число: {proof}');used.update(consumed);break
                if key == 'budget' and re.search(r'\b(с|без)\s+НДС', value, re.I):
                    fields['budget_vat'] = 'excluded' if re.search(r'\bбез\s+НДС', value, re.I) else 'included'
                    evidence['budget_vat'] = proof
                if key == 'quantity' and number[2] and norm(number[2]) in units and 'unit' not in fields:
                    fields['unit'] = units[norm(number[2])];evidence['unit'] = proof
                value = amount
            elif key == 'unit':
                value = units.get(norm(value).rstrip('.'))
                if not value:
                    warnings.append(f'Проверьте единицу измерения: {proof}');used.update(consumed);break
            elif key == 'model' and re.search(r'эквивалент|аналог', value, re.I):
                warnings.append('Указана модель с допустимым аналогом: точная модель не установлена автоматически. '+value)
                used.update(consumed);break
            elif key == 'budget_vat':
                value = {'с ндс': 'included', 'включен': 'included', 'включён': 'included', 'без ндс': 'excluded'}.get(norm(value))
                if not value: continue
            elif key == 'deadline':
                try: value = datetime.strptime(value, '%d.%m.%Y %H:%M').isoformat(timespec='minutes')
                except ValueError:
                    warnings.append('Проверьте срок подачи заявок: '+proof);used.update(consumed);break
            if key=='city' and index+1<len(lines) and re.search(r'(?i)(?:улица|ул\.|проспект|переулок|дом|пр\.)\s*$',value):
                continuation=lines[index+1]
                if not is_label(continuation) and not re.search(r'[:\t\[\]]',continuation) and len(continuation)<300:
                    value+=' '+continuation
                    proof+=' '+continuation
                    used.add(index+1)
            if key not in conflicts:
                if key in fields and norm(fields[key]) != norm(value):
                    warnings.append(f'В тексте разные значения «{label}»: {fields[key]} / {value}. Поле оставлено пустым — выберите нужный лот или значение.')
                    fields.pop(key, None);evidence.pop(key, None);conflicts.add(key)
                else:
                    fields[key] = value;evidence[key] = proof
            used.update(consumed)
            break

    for index, line in enumerate(lines):
        if index in used or line.startswith('[') or norm(line).strip(': ') in SECTIONS:
            continue
        if re.search(r'сертификат|деклараци[яию]|паспорт (?:изделия|товара|качества)|документ[а-я]*[\s\S]{0,30}(?:качество|происхождени)', line, re.I):
            documents.append(line);continue
        extracted = False
        for fragment in re.split(r';|,\s+(?=(?i:длина|ширина|высота|глубина|нагрузка|гарантия)\b)|(?<=[.!?])\s+(?=[А-ЯӘҒҚҢӨҰҮҺІ])', line):
            clean = re.sub(r'^\s*(?:\d+[.)]|[•·—–])\s*', '', fragment).strip(' .;')
            if not clean: continue
            match = re.fullmatch(r'([\w\s()/%.,-]{2,70}?)\s*(>=|<=|≥|≤|=|:|\t|не менее|не более|не ниже|не выше)\s*([^;\n]{1,180})', clean, re.I)
            if match:
                key, op, value = match.groups();key=key.strip(' :-')
                if not re.match(r'[^\W\d_]',key) or norm(key) in SECTIONS|ADMIN_FIELDS|MENU_LABELS or any(norm(key)==label for _,label in signed) or re.search('объявляет тендер',key,re.I): continue
                op = {'не менее': '>=', 'не ниже': '>=', 'не более': '<=', 'не выше': '<=', '≥': '>=', '≤': '<=', ':': '=', '\t': '='}.get(op.lower(),op)
                suggestions.append(f'{key} {op} {value.strip()}');extracted=True
            else:
                # "Мощность от 500 до 700 Вт" is an interval, not equality to 500.
                interval = re.fullmatch(r'([\w\s()-]{2,60})\s+от\s+(\d+(?:[.,]\d+)?)\s+до\s+(\d+(?:[.,]\d+)?)\s*([^\d]{0,18})', clean, re.I)
                if interval:
                    key, lower, upper, unit = interval.groups()
                    suggestions.extend([f'{key.strip()} >= {lower} {unit}'.strip(), f'{key.strip()} <= {upper} {unit}'.strip()]);extracted=True
                elif len(clean)>15 and not clean.isupper():
                    unparsed.append(clean)
        if not extracted and not any(line in s for s in unparsed) and len(line)>15 and not line.isupper(): unparsed.append(line)

    if 'lot_number' not in fields and 'lot_number' not in conflicts:
        marker = LOT_MARKER.search(text)
        if marker: fields['lot_number']=marker[1];evidence['lot_number']=marker[0].strip()
    if fields.get('warranty'):
        warranty = str(fields['warranty'])
        match = re.match(r'^(не менее|не более)\s+(.+)$', warranty, re.I)
        suggestions.append('Гарантия '+(('>= ' if match[1].lower()=='не менее' else '<= ')+match[2] if match else '= '+warranty))
    if fields.get('lot_number') and re.search(r'техническая спецификация',text,re.I):
        if 'tender_number' not in fields:
            number=re.search(r'(?im)^\s*по закупке\s+(\d+)',text)
            if number:
                fields['tender_number']=number[1]
                evidence['tender_number']=number[0].strip()
        if 'title' not in fields:
            title=re.search(r'(?im)^\s*лот\s*№\s*'+re.escape(fields['lot_number'])+r'[ \t]+([^\n]{3,250})\n[ \t]*(?:[^\n]*\n){0,4}[ \t]*1\.\s*Краткое описание',text)
            if title:
                fields['title']=title[1].strip()
                evidence['title']=title[1].strip()
    from .technical import requirements as extract_specs
    technical = extract_specs(text, suggestions)
    if 'warranty' not in fields and 'warranty' not in conflicts:
        warranty=[v.get('quote') for k,v in technical.items() if k.startswith('Гарантия ') and v.get('quote')]
        if len(warranty)==1:
            fields['warranty']=evidence['warranty']=warranty[0]
    suggestions = list(technical)
    if len(suggestions)>50:
        warnings.append('Больше 50 характеристик: в проверку включены первые 50, остальные сохранены в исходном тексте.')
    requirements = '\n'.join(suggestions[:50])
    if len(requirements)>8000:
        warnings.append('Характеристики превышают лимит: сократите их перед поиском.')
    if unparsed:
        warnings.append('Есть условия, не переведённые в автоматическую проверку. Они показаны ниже; исходный текст сохранён целиком.')
    if documents: fields['documents'] = '\n'.join(dict.fromkeys(documents))[:8000]
    if fields.get('title'): fields['query'] = fields['title']
    missing = [key for key in ('title','quantity','unit','budget','city') if key not in fields]
    if not requirements: warnings.append('Проверяемые характеристики не извлечены. Добавьте их из ТЗ, чтобы проверять соответствие товаров.')
    return {'technical_evidence':{k:v for k,v in technical.items() if v},'fields':fields, 'evidence':evidence, 'requirements':requirements, 'text':text,
            'missing': missing, 'warnings': list(dict.fromkeys(warnings)), 'unparsed': list(dict.fromkeys(unparsed))[:50],
            'notice':'Проверьте извлечённые поля и характеристики по оригиналу. Неподписанные и неоднозначные условия требуют вашей проверки.'}
