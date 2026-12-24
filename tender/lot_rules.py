"""Rules shared by imported lots, search, stored offers and draft generation."""
import re
import unicodedata


def clean(value):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', str(value or '')).casefold().replace('ё', 'е')).strip()


UNIT_LABELS = {
    'шт': 'шт штука штук штуки дана ед h87 c62 pcs pc'.split() + ['бір дана','одна штука','штук (штука)'],
    'пачка': ['пач','пачка','пачки','пачек','пч','одна пачка','бір бума','бума'],
    'упаковка': ['уп','упак','упаковка','упаковки','упаковок','одна упаковка','pack','pkg','pk'],
    'комплект': ['компл','комп','к-т','комплект','комплекта','комплектов','один комплект','set'],
    'м²': ['м2','квадратный метр','кв.м','mtk'], 'рулон':['рулон','рул','рулонов'],
    'кг':['кг','килограмм','kgm'], 'л':['л','литр','ltr'], 'м':['м','метр','mtr']
}
UNITS = {alias:unit for unit, aliases in UNIT_LABELS.items() for alias in aliases}


def unit_name(value):
    key = clean(value).rstrip('.')
    return UNITS.get(key, key)


# Service text from procurement sites and obsolete 4.0 drafts must not become product specs.
JUNK = re.compile(r'^(?:қалды|құны|санаттағы элементтер|skai[- ]contract|осталось|просмотров|до конца|'
                  r'тапсырыс беруші|жеткізу|төлем|өлшем бірлігі|сипаттама|сатып алу|количество просмотров)\b', re.I)


def clean_specs(value):
    return '\n'.join(line.strip() for line in str(value or '').splitlines() if line.strip() and not JUNK.search(line.strip()))


def mounting(text):
    return bool(re.search(r'\bстол(?:ы|а|ов)?\b', text) and re.search(r'\b(?:для (?:монтажа|сборки|ремонта)|радиомонтаж|монтажн|сборочн|ремонтн|слесарн)',text))


def refine_query(query, title, spec):
    text = clean(f'{title} {spec}')
    if clean(query) in ('стол','стол металлический','металлический стол') and mounting(text):
        return 'стол монтажный металлический' if re.search('металл|стал[ьи]',text) else 'стол монтажный'
    if clean(query) in ('принтер','принтер маркиратор') and 'ленточн' in text:
        return 'принтер маркиратор ленточный'
    if clean(query) in ('бумага','бумага для офисного оборудования') and re.search(r'\b[аa]-?4\b',text):
        return 'бумага А4'
    return query


def purpose_check(query, specs, product):
    text = clean(f'{query} {specs}')
    goods = clean(str(product.get('title',''))+' '+' '.join(str(v) for v in (product.get('specs') or {}).values()))
    # Reject accessory-only listings, not a complete item supplied with accessories.
    title=clean(product.get('title'))
    detail=goods+' '+clean(product.get('contents'))+' '+clean(product.get('description'))[:1400]
    part=r'(?:полк[аиу]|комплект (?:ножек|опор|крепежа)|ножк[аи]|чехол|подставк[аи]|крышк[аи]|каркас|столешниц[аы]|кассет[аы]|кабель|блок питания|запчаст\w*|картридж|аксессуар\w*|лента|кронштейн|зарядн\w+ устройств\w*)'
    missing=re.search(r'\b(?:без столешниц\w*|без (?:каркаса|ножек|опор)|столешниц\w* (?:не входит|отдельно|приобретается отдельно)|некомплект\w*|только (?:каркас|корпус|подставка))\b',detail)
    accessory=re.search(r'^(?:\w{1,18} )?'+part+r'\b.{0,80}\bдля\b',title) or re.match(part+r'\b',title)
    if (mounting(text) or re.search(r'\b(?:стол|принтер|монитор|ноутбук|телефон|смартфон|планшет|сканер|компьютер|телевизор)\b',clean(query))) and not re.match(part+r'\b',clean(query)):
        if accessory or missing and not re.search(r'без столешниц|без ножек|без каркаса',clean(query)):
            return dict(key='Комплектность',expected='Полное изделие',actual=product.get('title',''),status='fail',
                        reason='Отдельная деталь или неполная комплектация · '+(accessory or missing)[0])
    if 'принтер' in text and re.search('маркиратор|ленточн',text):
        bad=re.search(r'\b(?:струйн|лазерн|картридж|сканер|термобумаг)\w*',goods)
        is_printer=re.search(r'\bпринтер\w*',goods) and not re.search(r'\bдля принтер',goods)
        label=re.search(r'маркиратор|ленточн|принтер этикет|letra\s*tag|label\s*manager',goods)
        return dict(key='Назначение',expected='Ленточный принтер-маркиратор',actual=product.get('title',''),
                    status='fail' if bad or not is_printer else 'pass' if label and 'лент' in goods else 'unknown',
                    reason='Сверьте модель, тип печати и совместимость с лентой')
    if 'бумаг' in text and re.search(r'\b[аa]-?4\b',text):
        if re.search(r'\b(?:туалетн|диаграммн|чеков|кассов|абразивн|упаковочн)\w*',goods):
            return dict(key='Назначение',expected='Бумага А4',actual=product.get('title',''),status='fail',
                        reason='Назначение бумаги отличается')
        # Another kind of paper stays in the list, below everything that may fit.
        kind=re.search(r'\b(?:фото|глянц|самокле|сублимац|термо|калька|крафт|этикет|наклейк|копирк|копировальн\w*\b(?! (?:техник|аппарат|машин)))\w*',title)
        if kind and kind[0][:5] not in text:
            return dict(key='Вид бумаги',expected='Офисная бумага А4',actual=product.get('title',''),status='fail',soft=True,
                        reason='Другой вид бумаги · '+kind[0])
    if not mounting(text):
        return None
    metal = bool(re.search('металл|стал[ьи]', text))
    conflicting = re.search(r'\b(?:разделочн|обеден|кухон|офисн|компьютер|письмен|журнальн|маникюр|массаж|пикник|туристич|для дачи|для кафе|для сада)\w*',goods)
    if not conflicting and metal:
        conflicting = re.search(r'\b(?:фанер|лдсп|дсп|мдф|деревян|пластиков)\w*', goods)
    purpose = re.search(r'\b(?:радиомонтаж|монтажн|сборочн|ремонтн|слесарн|верстак|для ремонта|для монтажа|для сборки)', goods)
    material = re.search(r'\b(?:металл|стали\b|сталь|стальн|из стали|нержаве)',goods)
    status = 'fail' if conflicting else 'pass' if purpose and (not metal or material) else 'unknown'
    return dict(key='Назначение и материал',expected=('Металлический ' if metal else '')+'стол для монтажных работ',
                actual=product.get('title',''),status=status,
                reason='Противоречие в карточке товара · '+conflicting[0] if conflicting else
                       'Назначение и материал указаны' if status=='pass' else 'Уточните назначение и материал по описанию изготовителя')


def field_restrictions(fields):
    return [f'{key} · {value}'[:300] for key,value in fields.items()
            if re.search(r'ограничени[ея] (?:участия|по участию)|квалификационные требования|приоритет закупки|требования к (?:потенциальному )?(?:поставщику|участнику)|предварительный квалификационный отбор',key,re.I)
            and clean(value) not in ('','нет','не установлены','не установлено','не предусмотрено','отсутствуют','-')]


def restrictions(lot):
    lines = [str(x)[:300] for x in lot.get('conditions',[]) if isinstance(x,str) and x.strip()]
    text = '\n'.join(str(lot.get(k) or '') for k in ('raw_spec','requirements','documents','notes'))
    pattern = re.compile(r'отечественн\w*\s+(?:товаро)?производ|среди\s+(?:товаро)?производ|только\s+(?:для\s+)?(?:производ|дилер|поставщик|субъект)|'
                         r'\bотп\b|ст[- ]?kz|индустриальн\w* сертификат|предквалификац|предварительн\w+ квалификац|'
                         r'участник\w*.{0,50}(?:долж|обязан|опыт|квалификац)|опыт работы.{0,30}(?:не менее|от \d)|'
                         r'наличие лицензии|требуется лицензия|лицензи[яи] на |ота[нң]дық тауар өндіруш|'
                         r'организац\w*.{0,32}инвалид|обществ\w*.{0,18}инвалид|мүгедек\w*.{0,22}ұйым|'
                         r'субъект\w*.{0,32}(?:малого|среднего|предпринимательств|мсп|мсб)|шағын кәсіпкерлік|'
                         r'\b(?:мсп|мсб|смп)\b|(?:участи\w*|допускаются|закупка|закупки).{0,50}(?:только|исключительно|ограничен|среди)|'
                         r'закупк\w*.{0,40}изъяти\w* из национального режима|квалификационные требования к поставщик|'
                         r'обязательн\w* (?:лицензи|аккредитац)|поставщик\w*.{0,40}(?:обязан|должен иметь|состоит в реестр)',re.I)
    for line in re.split(r'[\n;!?]+|(?<!\d)\.\s+|,\s+(?=(?:постав|достав|лиценз|участи|гарант|оплат))',text,flags=re.I):
        for found in pattern.finditer(line):
            phrase=line[max(0,found.start()-14):found.end()+30]
            if re.search(r'лицензи\w*\s+(?:не нужна|не требу\w+|не предусмотрен\w*)|не требуется (?:наличие )?лицензи|без ограничений|ограничения (?:по участию )?отсутствуют',phrase,re.I):
                continue
            lines.append(line[max(0,found.start()-70):found.end()+130].strip())
    return list(dict.fromkeys(lines))[:30]


def priority_labels(data):
    priority = data.get('tenderPriority')
    if isinstance(priority,dict):
        priority = priority.get('code') or priority.get('ru')
    values = []
    if priority and str(priority).upper() not in ('NONE','NO_PRIORITY','WITHOUT_PRIORITY','NO','FALSE'):
        values.append({'HOLDING_PRODUCER':'Приоритет производителей холдинга (HOLDING_PRODUCER)',
                       'PRODUCER':'Приоритет производителей (PRODUCER)'}.get(priority,'Приоритет закупки · '+str(priority)[:120]))
    if data.get('flagPrequalification') is True:
        values.append('Предварительный квалификационный отбор')
    return values


def admission(lot,company,inputs,rules=None):
    from .readiness import lot_fingerprint
    from .workstore import digest
    rules=restrictions(lot) if rules is None else rules
    verified = (inputs.get('lot_hash')==lot_fingerprint(lot) and inputs.get('company_hash')==digest(company)
                and (not rules or inputs.get('access_hash')==digest(rules))
                and bool(inputs.get('company_reviewed')) and not inputs.get('source_changed'))
    reasons=[]
    if rules:
        description=clean(' '.join(rules))
        if not company.get('name') or not company.get('bin'):
            reasons.append('Заполните название и БИН в разделе «Моя компания».')
        if re.search(r'производител|производств|товаропроизвод|\bотп\b|тауар өндіруш',description) and not company.get('producer'):
            reasons.append('Проверьте статус производителя и условия приоритета в профиле.')
        if 'лицензи' in description and not company.get('licenses'):
            reasons.append('Укажите требуемую лицензию в профиле.')
        if not verified or not str(inputs.get('access_evidence','')).strip():
            reasons.append('В «Документах» укажите основание допуска и подтвердите право участия.')
    return dict(rules=rules,blocked=bool(reasons),verified=bool(verified and not reasons),
                message=' '.join(reasons), evidence=inputs.get('access_evidence','') if verified else '')
