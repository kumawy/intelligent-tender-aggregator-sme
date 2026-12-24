"""Find verifiable product properties in prose; keep source quotes and page markers."""
import re
from .lot_rules import clean, clean_specs, JUNK

# Use the stable identifier, not the display index in "Лот № 3 (116-1 Т, 4608254)".
PORTAL_LOT = re.compile(r'(?im)^([ \t]*лот\s*№\s*)\d+\s*\([^)\n]{1,90},\s*(\d{4,})\s*\)')
NUM = r'(\d+(?:[.,]\d+)?)'
OP = r'\s*(?:[:=–—\-]\s*)?(не менее|не более|не ниже|не выше|>=|<=|≥|≤)?\s*'
SIGN = {'не менее':'>=', 'не ниже':'>=', '≥':'>=', 'не более':'<=','не выше':'<=','≤':'<='}
RULES = [
    ('Нагрузка',r'(?:(?:максимальная|допустимая|распределенная|допустимая равномерная) )?нагрузка(?: на (?:столешницу|стол|поверхность|полку|изделие))?'+OP+NUM+r'\s*кг\b','кг'),
    ('Разрешение печати',r'разрешение печати'+OP+NUM+r'\s*dpi\b','dpi'),
    ('Напряжение',r'напряжение(?: питания)?'+OP+NUM+r'\s*[вv]\b','В'),
    ('Гарантия',r'(?:гарантия|гарантийный срок|срок гарантии)(?: на товар)?'+OP+NUM+r'\s*мес(?:яц(?:а|ев)?)?\b','мес'),
    ('Плотность', r'плотность(?: бумаги)?'+OP+NUM+r'\s*г\s*/\s*м[²2]', 'г/м2'),
    ('Белизна',r'белизна(?: бумаги)?'+OP+NUM+r'\s*(?:cie|сiе)\b','CIE'),
    ('Толщина',r'толщина(?: бумаги)?'+OP+NUM+r'\s*мк[мн]\b','мкм'),
    ('Масса пачки',r'(?:масса|вес) пачки'+OP+NUM+r'\s*кг\b','кг'),
    ('Листов в пачке',r'(?:пачка|листов в пачке|в пачке|листов в упаковке|в упаковке)'+OP+NUM+r'\s*(?:лист(?:а|ов)?|шт)\b',''),
    ('Ширина ленты',r'ширина ленты'+OP+NUM+r'\s*мм\b','мм'),
    ('Мощность',r'мощность'+OP+NUM+r'\s*вт\b','Вт'),
    ('Оперативная память',r'(?:оперативная память|озу)'+OP+NUM+r'\s*(?:гб|gb)\b','ГБ'),
    ('Диагональ',r'диагональ(?: экрана)?'+OP+NUM+r'\s*(?:дюйм\w*|")','дюймов'),
    ('Архивное хранение',r'(?:срок )?архивного хранения'+OP+NUM+r'\s*лет\b','лет')
]


AXIS = {'д':'Длина','ш':'Ширина','в':'Высота','г':'Глубина','l':'Длина','w':'Ширина','h':'Высота','d':'Глубина'}
SEP=r'\s*[хx×*]\s*'
TRIPLE=re.compile(r'(?:(?:габарит(?:ные размеры|ы)?|размеры)(?: (?:стола|изделия|товара))?\s*[:–—-]?\s*)?'
                  r'(?:[(]?\s*([дшвгlwhd])'+SEP+r'([дшвгlwhd])'+SEP+r'([дшвгlwhd])\s*[)]?)?'
                  +OP+NUM+SEP+NUM+SEP+NUM+r'\s*(мм|см|м)\b',re.I)

def dimensions(line):
    for m in TRIPLE.finditer(line):
        op=SIGN.get(clean(m[4]),m[4] or '=')
        axes=[AXIS.get(clean(m[i])) for i in (1,2,3)]
        if len(set(axes))==3:
            for axis,n in zip(axes,(5,6,7)):
                yield axis,op,m[n].replace(',','.')+' '+m[8].lower(),m
        else:
            yield 'Габариты',op,'×'.join(m[i] for i in (5,6,7))+' '+m[8].lower(),m


def facts(text):
    evidence={}
    page=''
    for line in text.splitlines():
        m=re.search(r'\[Страница (\d+)\]',line)
        if m:
            page=m[1]
        if JUNK.match(line.strip()):
            continue
        def remember(label,match):
            evidence.setdefault(label,{'quote':match[0].strip(),'page':page})
        for axis,op,value,match in dimensions(line):
            remember(f'{axis} {op} {value}',match)
        for match in re.finditer(r'\b(длина|ширина|высота|глубина)(?: стола| столешницы| изделия)?'+OP+NUM+r'\s*(мм|см|м)\b',line,re.I):
            op=clean(match[2]) or '='
            remember(f'{match[1].capitalize()} {SIGN.get(op,op)} {match[3].replace(",",".")} {match[4].lower()}',match)
        for key,pattern,suffix in RULES:
            for match in re.finditer(r'\b'+pattern,line,re.I):
                op=clean(match[1]) or '='
                remember(f'{key} {SIGN.get(op,op)} {match[2].replace(",",".")} {suffix}'.strip(),match)
        for match in re.finditer(r'\bформат(?: бумаги)?\s*[:=–-]?\s*[аa]-?([0-6])\b',line,re.I):
            remember('Формат = A'+match[1],match)
        for match in re.finditer(r'бумаг\w*\s+класс[а]?\s+["«]?([а-вabcс])\b',line,re.I):
            remember('Класс бумаги = '+match[1].upper().translate(str.maketrans('АВС','ABC')),match)
    return evidence


def requirements(text,suggestions):
    found=facts(text)
    seen={clean(s) for s in found}
    is_portal=bool(re.search(r'(?i)техническая спецификация',text) and re.search(r'(?i)лот\s*№',text))
    for spec in clean_specs('\n'.join(suggestions)).splitlines():
        key=spec.split(' = ')[0]
        # Replace a concatenated line only where the individual attributes are captured.
        if any(k.startswith(('Габариты ','Длина ','Ширина ','Высота ','Глубина ')) for k in found):
            if TRIPLE.search(spec) or re.match(r'(?i)^(?:длина|ширина|высота|глубина)\b.*[,;]\s*(?:длина|ширина|высота|глубина)\b',spec):
                continue
        if re.match(r'(?i)^гарантия\b',spec) and any(k.startswith('Гарантия ') for k in found):
            continue
        if re.search('нагрузк',clean(key)) and any(k.startswith('Нагрузка ') for k in found):
            continue
        if (is_portal and ('\t' in spec or not re.match(
                r'(?i)^(формат|плотность|материал|цвет|размер|гарантия|мощность|ширина|длина|высота|память|емкость|объем|скорость|тип|процессор|частота|масса|вес|толщина|класс|степень|количество листов|диагональ|напряжение|ресурс|производительность|температура|состав|разрешение)\b',key))):
            continue
        if is_portal and any(letter in spec for letter in ('₸','\t')):
            continue
        if clean(spec) in seen:
            continue
        if len(spec)>200 or (' = ' in spec and len(key)>55):
            continue
        if is_portal and any(spec.startswith(s.split(' ')[0]+' ') for s in found) and len(spec)>70:
            continue
        found[spec]={}
        seen.add(clean(spec))
    return found


def selected_text(text,number):
    """Isolate the requested lot before combining documents, retaining page numbers."""
    from .specification import LOT_MARKER
    text=PORTAL_LOT.sub(lambda m:m[1]+m[2],text)
    markers=list(LOT_MARKER.finditer(text))
    if not markers or not number:
        return text
    parts=[]
    for i,marker in enumerate(markers):
        if clean(marker[1])!=clean(number):
            continue
        pages=re.findall(r'\[Страница \d+\]',text[:marker.start()])
        prefix=(pages[-1]+'\n') if pages else ''
        parts.append(prefix+text[marker.start():markers[i+1].start() if i+1<len(markers) else len(text)])
    if not parts:
        return ''
    if all(clean(m[1])==clean(number) for m in markers):
        return text
    return '\n'.join(parts)


def merge_specs(lot, extracted):
    previous=set(lot.get('auto_specs',[]))
    manual=[s for s in clean_specs(lot.get('requirements')).splitlines() if s not in previous]
    known={clean(s) for s in manual}
    extra=[s for s in clean_specs(extracted).splitlines() if clean(s) not in known]
    all_lines=manual+extra
    if len(all_lines)>50 or len('\n'.join(all_lines))>8000:
        raise ValueError('В ТЗ больше требований, чем можно проверить автоматически. Сверьте список вручную.')
    return {'requirements':'\n'.join(all_lines),'auto_specs':extra}
