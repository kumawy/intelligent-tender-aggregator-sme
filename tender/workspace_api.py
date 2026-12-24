"""Local API boundary for the procurement workspace."""
import base64
import json
import re
import uuid
from pathlib import Path
from .bidpack import build_pack, rfq, proposal_html
from .connections import normalize_tender, SUPPLIER_KINDS, request_json
from .economics import calculate, competition, number, parse_date
from .excel import workbook, import_xlsx
from .intelligence import review_text
from .matching import money
from .parsers import now, safe_link, parse_csv, parse_yml
from .procurement import read_document
from .readiness import lot_fingerprint
from .tabular import records
from .workstore import digest
from . import autosearch, board


def upload(payload):
    try:
        raw = base64.b64decode(payload.get("data", ""), validate=True)
    except (ValueError, TypeError):
        raise ValueError("Некорректный файл") from None
    if not raw or len(raw) > 6 * 1024 * 1024:
        raise ValueError("Файл должен быть от 1 байта до 6 МБ")
    filename = Path(str(payload.get("filename", "file.txt")).replace("\\", "/")).name[:180]
    return raw, filename


def text(data, key, limit=2000):
    result = str(data.get(key, "")).strip()
    if len(result) > limit:
        raise ValueError(f"Поле {key}: максимум {limit} символов")
    return result


def save_supplier(work, data):
    row = {k: text(data, k, 8000 if k in ("notes", "categories", "brands") else 1000) for k in ("name", "bin", "url", "email", "phone", "categories", "brands", "notes", "dealer_proof", "price_url")}
    if not row["name"]:
        raise ValueError("Укажите название поставщика")
    if row["bin"] and not re.fullmatch(r"\d{12}", row["bin"]):
        raise ValueError("БИН должен содержать 12 цифр")
    for key in ("url", "dealer_proof", "price_url"):
        if row[key] and not safe_link(row[key]):
            raise ValueError("Укажите http/https ссылку")
    kind = data.get("kind", "wholesale")
    if kind not in SUPPLIER_KINDS:
        raise ValueError("Выберите тип поставщика")
    key = str(data.get("id") or uuid.uuid4().hex)
    old = work.db.get("supplier", key, {})
    checks = old.get("checks", {})
    for check_id, value in data.get("checks", {}).items():
        if check_id not in ("rnu", "tax", "court", "bankruptcy") or not isinstance(value, dict):
            continue
        status = value.get("status", "unknown")
        if status not in ("pass", "fail", "unknown"):
            raise ValueError("Некорректный статус проверки")
        evidence = text(value, "evidence", 2000)
        if status != "unknown" and not evidence:
            raise ValueError("Для результата проверки укажите источник или документ")
        previous = checks.get(check_id, {})
        if status != previous.get("status") or evidence != previous.get("evidence"):
            checks[check_id] = {"status": status, "evidence": evidence, "checked_at": now(), "method": "user"}

    token=text(data,'price_token',4000)
    if token and (not row['price_url'].startswith('https://') or not token.isascii() or not token.isprintable()):
        raise ValueError('Для ключа выгрузки требуется HTTPS и корректный токен')
    secret_id='prices_'+key
    # Bind the encrypted secret to this exact address even across edits.
    if old.get('price_url')!=row['price_url'] or data.get('clear_price_token'):
        work.db.secret(secret_id,'')
    if token:
        work.db.secret(secret_id,json.dumps([digest(row['price_url']),token]))
    row['price_auth']=bool(work.db.secret(secret_id))
    row['auto_prices']=bool(data.get('auto_prices',old.get('auto_prices'))) and bool(row['price_url'])
    if row['price_url']!=old.get('price_url'):
        row.update(last_prices_at=0,prices_status='')
    return work.db.put("supplier", {**old, **row, "id": key, "kind": kind, "checks": checks, "dealer_confirmed": bool(data.get("dealer_confirmed")) and bool(row["dealer_proof"])})


def post(work, action, data):
    if action.startswith('board/'):
        return board.post(work, action[6:], data)
    if action.startswith('ops/'):
        from .operations_api import post as operation
        return operation(work,action[4:],data)
    if action.startswith('server/'):
        from .server import post as connect
        return connect(work,action[7:],data)
    if action=='access':
        return work.access(work.lot(text(data,'lot_id',32)))
    if action == 'hunt/start':
        return autosearch.public_run(autosearch.create(work,data))
    if action == 'hunt/schedule':
        run=work.db.get('hunt',str(data.get('id','')))
        if not run:raise ValueError('Поиск не найден')
        run['spec']['scheduled']=bool(data.get('enabled'))
        run['last_run_epoch']=__import__('time').time()
        if run['spec']['scheduled']:
            from .delivery import remember
            remember(work,'hunt-'+run['id'],run.get('items',[]))
        return autosearch.public_run(work.db.put('hunt',run))
    if action=='web-search':
        from .connections import supplier_discovery
        query=text(data,'query',250)
        if not query:raise ValueError('Введите товар или модель')
        key=text(data,'lot_id',32) or 'general'
        if key!='general':work.check_access(work.lot(key))
        result=supplier_discovery(query,list(SUPPLIER_KINDS),work.db.secret('search_key'),work.app.searcher.network,work.db.list('supplier'),work.db.list('award',10000))
        return work.db.put('discovery',{'id':key,**result})
    if action=='omarket':
        from datetime import datetime
        raw,filename=upload(data) if data.get('data') else (text(data,'text',200000).encode(),'orders.csv')
        items=[]
        for record in records(raw,filename)[:500]:
            fields={re.sub(r'\s+',' ',k.strip().casefold().replace('ё','е')):v for k,v in record.items()}
            def value(*names):
                return next((fields[n] for n in names if fields.get(n)),'')
            title=value('наименование','товар','наименование товара','название товара','наименование позиции','наименование тру','название','title')
            order_number=value('№ предзаказа','номер предзаказа','номер','№ заказа','номер заказа','№','lot_number')
            if not title:continue
            deadline=value('срок окончания','окончание','дата окончания приема заявок','дата окончания','deadline')
            if deadline and not parse_date(deadline):
                for fmt in ('%d.%m.%Y %H:%M:%S','%d.%m.%Y %H:%M','%d.%m.%Y'):
                    try:deadline=datetime.strptime(deadline,fmt).isoformat();break
                    except ValueError:continue
                else: deadline=''
            row=normalize_tender({'title':title,'lot_number':order_number,'status':value('статус','status'),
                'budget':autosearch.amount(value('бюджет','сумма','сумма, ₸','общая сумма','сумма предзаказа','budget')),
                'quantity':autosearch.amount(value('количество','кол-во','quantity')),
                'unit':autosearch.unit_name(value('ед. изм.','ед. изм','единица измерения','единица','unit')),
                'customer':value('заказчик','customer'),'city':value('адрес доставки','место поставки','город','city'),
                'deadline':deadline,'url':value('ссылка','url'),'raw_spec':value('описание','характеристики','raw_spec')},'OMarket')
            row.update(id=digest(['omarket',order_number,title,row['city']])[:32],provider='omarket')
            items.append(row)
        if not items:raise ValueError('Добавьте строку заголовков с колонкой «Наименование товара» и хотя бы один товар.')
        work.ingest(items,'omarket')
        return {'items':items}
    if action in ('hunt/adopt','hunt/detail'):
        key=text(data,'id',64)
        run=work.db.get('hunt',text(data,'run_id',64),{})
        saved=work.db.get('tender',key,{})
        row=next((r for r in run.get('items',[]) if r['id']==key),None)
        if not row:
            # Opened from the general list, not from this search: its filters do not apply.
            run,row={},saved
        if not row:raise ValueError('Лот не найден. Обновите результаты поиска.')
        if saved.get('detail_checked_at','') and saved['detail_checked_at']>=run.get('started_at','') and action=='hunt/adopt':
            row=saved
        if action=='hunt/detail' and row.get('provider') in ('public_goszakup','public_mitwork','public_samruk'):
            row={**row,'detail_checked_at':''}
        if saved.get('lot_id'):row['lot_id']=saved['lot_id']
        if row.get('provider') in ('public_goszakup','public_mitwork','public_samruk') and not row.get('detail_checked_at'):
            try:
                row=autosearch.enrich(row,work.app.searcher.network)
            except Exception:
                row['detail_error']='Подробности недоступны. Уточните обязательные поля по оригиналу.'
        verdict,reason=autosearch.match(row,run.get('spec') or autosearch.validate({}))
        if verdict=='excluded':
            raise ValueError('Лот исключён после проверки. '+reason)
        if row.get('raw_spec') and not row.get('requirements'):
            from .procurement import draft_from_text
            draft=draft_from_text(row['raw_spec'][:180000])
            if draft.get('requirements'):row['requirements']=draft['requirements'][:8000]
            for field in ('warranty','documents','model'):
                if draft.get('fields',{}).get(field):row[field]=draft['fields'][field]
        from .lot_rules import restrictions,refine_query
        row['conditions']=restrictions(row)
        row['query']=refine_query(row.get('query') or row.get('title',''),row.get('title',''),row.get('raw_spec',''))
        work.db.put('tender',row)
        if action=='hunt/detail':return row
        return work.adopt(row['id'],data.get('overrides'))
    if action == "settings":
        old = work.settings()
        for section in ("ai", "notifications", "crm"):
            if section in data:
                if not isinstance(data[section], dict):
                    raise ValueError("Некорректные настройки")
                # A confirmed chat or address is written only by the server itself (server.py).
                old[section] = {**old.get(section, {}), **{k: v for k, v in data[section].items() if k not in ("chat_linked", "email_confirmed", "telegram_name")}}
        if "sources" in data:
            known = {s["id"] for s in __import__("tender.sources", fromlist=["SOURCES"]).SOURCES}
            if not isinstance(data["sources"], list) or any(x not in known for x in data["sources"]):
                raise ValueError("Некорректные источники товаров")
            old["sources"] = data["sources"]
        if "discover_suppliers" in data:
            old["discover_suppliers"] = bool(data["discover_suppliers"])
        if old.get("ai", {}).get("enabled") and (not old["ai"].get("url") or not old["ai"].get("model")):
            raise ValueError("Для ИИ укажите адрес сервера и название модели")
        allowed = {"ai_key", "search_key", "telegram_token", "smtp_password", "bitrix_webhook", "one_c_key"}
        for key, value in data.get("secrets", {}).items():
            if key not in allowed or not isinstance(value, str) or len(value) > 5000:
                raise ValueError("Некорректный ключ подключения")
            if value:
                work.db.secret(key, value)
        for key in data.get("clear_secrets", []):
            if key in allowed:
                work.db.secret(key, "")
        result = work.db.put("settings", old)
        work.db.event("settings", "main", "Настройки подключений изменены")
        return result
    if action == "company":
        row = {k: text(data, k, 12000 if k in ("documents", "licenses", "notes", "offers") else 1000) for k in ("offers", "name", "bin", "address", "contact", "bank", "documents", "licenses", "notes")}
        row["producer"]=data.get("producer") is True
        if row["bin"] and not re.fullmatch(r"\d{12}", row["bin"]):
            raise ValueError("БИН должен содержать 12 цифр")
        for key in ("available_capital", "target_margin_pct"):
            row[key] = float(number(data.get(key), 0, 99 if key == "target_margin_pct" else 10**12)) if data.get(key) not in (None, "") else None
        return work.db.put("company", {"id": "main", **row})
    if action=='supplier/contacts':
        from .vendor_data import lookup
        return lookup(work.app.searcher.network,text(data,'url'),text(data,'name',500))
    if action == "supplier":
        return save_supplier(work, data)
    if action == "supplier/delete":
        work.db.secret('prices_'+str(data.get('id','')),'')
        work.db.delete("supplier", str(data.get("id", "")))
        return {"ok": True}
    if action == "supplier/rnu":
        supplier = work.db.get("supplier", str(data.get("id", "")))
        if not supplier or not re.fullmatch(r"\d{12}", supplier.get("bin", "")):
            raise ValueError("Укажите БИН поставщика")
        token = work.db.secret("feed_goszakup")
        if not token:
            raise ValueError("Для автоматической проверки РНУ сохраните токен в источнике Госзакуп OWS")
        url = "https://ows.goszakup.gov.kz/v3/rnu/" + supplier["bin"]
        result = request_json(url, token=token, allow_not_found=True)
        status, detail = "unknown", "Ответ требует проверки"
        if result.get("_http_status") == 404 and result.get("message") == "Поставщик не найден в реестре":
            status, detail = "pass", "Сервис сообщил: поставщик не найден в реестре"
        elif isinstance(result.get("items"), list):
            from datetime import datetime, timezone
            current = datetime.now(timezone.utc)
            rows = result["items"]
            correct = all(str(r.get("supplier_biin", "")) == supplier["bin"] for r in rows if isinstance(r, dict))
            active = [r for r in rows if isinstance(r, dict) and parse_date(r.get("start_date")) and parse_date(r.get("end_date")) and parse_date(r["start_date"]) <= current <= parse_date(r["end_date"])]
            unknown_dates = any(not isinstance(r, dict) or not parse_date(r.get("start_date")) or not parse_date(r.get("end_date")) for r in rows)
            if correct and active:
                status, detail = "fail", "В РНУ есть запись с действующим сроком включения"
            elif correct and not unknown_dates and not result.get("next_page"):
                status, detail = "pass", "В полученном ответе действующих сроков включения не найдено"
        checks = {**supplier.get("checks", {}), "rnu": {"status": status, "evidence": detail + ". " + url, "checked_at": now(), "method": "goszakup_ows"}}
        work.db.put("supplier", {**supplier, "checks": checks})
        return {"status": status, "message": detail}
    if action == "supplier/prices":
        supplier = work.db.get("supplier", str(data.get("id", "")))
        if not supplier or not supplier.get("price_url"):
            raise ValueError("Укажите ссылку на доступный прайс поставщика")
        auth=work.db.secret('prices_'+supplier['id'])
        final=supplier['price_url']
        if auth:

            address_hash,token=json.loads(auth)
            if digest(final)!=address_hash:
                raise ValueError('Адрес выгрузки изменился. Обновите подключение.')
            raw=request_json(final,token=token,raw_file=True)
        elif supplier.get('price_auth'):
            raise ValueError('Введите ключ поставщика повторно')
        else:
            raw,final=work.app.searcher.network.get_bytes(final)
        filename = Path(final.split("?", 1)[0]).name
        if filename.lower().endswith(".xlsx") or raw.startswith(b'PK\x03\x04'):
            products, warnings = import_xlsx(raw, filename)
        else:
            try:
                decoded = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                decoded = raw.decode("cp1251")
            if filename.lower().endswith('.json') or decoded.lstrip().startswith(('{','[')):
                from .vendor_data import parse_feed
                products,warnings=parse_feed(decoded,supplier['name'])
            else:
                products, warnings = parse_yml(decoded, supplier["name"]) if filename.lower().endswith((".xml", ".yml")) or decoded.lstrip().startswith('<') else parse_csv(decoded, supplier["name"])
        for product in products:
            if not product.get('seller'):
                from .parsers import product_record
                product.update(product_record(**{**product,'seller':supplier['name'],'phone':supplier.get('phone',''),'email':supplier.get('email','')}))
        from .inventory import warnings_for, freshness
        warnings=list(dict.fromkeys(warnings+warnings_for(products)))
        counted=sum(p.get('stock') is not None and freshness(p)=='pass' for p in products)
        work.app.store.import_products("Поставщик: " + supplier["name"], products)
        from .identity import observe
        observe(work,products,'supplier-'+supplier['id'])
        work.db.put('supplier',{**supplier,'last_prices_at':__import__('time').time(),'prices_status':f'Товаров · {len(products)}. С актуальным остатком · {counted}'})
        return {"count": len(products), "warnings": warnings}
    if action == "discover":
        return work.queue("discover", str(data.get("lot_id") or "general"), {"query": text(data, "query", 250), "kinds": data.get("kinds", list(SUPPLIER_KINDS))})
    if action == "prepare":
        return work.queue("prepare", str(data.get("lot_id", "")))
    if action == "task/cancel":
        key = str(data.get("id", ""))
        with work.task_lock:
            task = work.db.get("task", key)
            if not task:
                raise ValueError("Задача не найдена")
            task.update(state="cancelled", message="Остановлено пользователем; выполняющийся запрос может завершиться")
            if task['kind']=='hunt':
                run=work.db.get('hunt',task['target'])
                if run:work.db.put('hunt',{**run,'state':'cancelled'})
            work.db.put("task", task)
            event = work.app.events.get(task.get("job_id"))
            if event:
                event.set()
        return task
    if action == "task/retry":
        task = work.db.get("task", str(data.get("id", "")))
        if not task:
            raise ValueError("Задача не найдена")
        if task["kind"] == "send":
            raise ValueError("Повтор отправки выполняется отдельно в журнале доставки")
        if task["kind"] == "prepare" and task["lot_hash"] != lot_fingerprint(work.lot(task["target"])):
            task.update(stage="documents", lot_hash=lot_fingerprint(work.lot(task["target"])))
            task.pop("job_id", None)
        return work.db.put("task", {**task, "state": "queued", "attempts": 0, "next_at": 0})
    if action == "case":
        lot = work.lot(str(data.get("lot_id", "")))
        old = work.db.get("case", lot["id"], {"id": lot["id"], "economy": {}})
        if data.get('product_id'):
            work.check_access(lot)
            context=work.context(lot['id'])
            product=next((p for p in context['products'] if p['id']==data['product_id']),None)
            if not product:
                raise ValueError('Обновите подбор. Карточка товара недоступна.')
            from .matching import evaluate,validate_request
            problem=evaluate(product,{**validate_request(lot),'purpose_text':lot.get('raw_spec','')})['blocked_reason']
            if problem:
                raise ValueError(problem)
        if any(k in data and data[k]!=old.get(k) for k in ('product_id','supplier_id')):
            old['confirmation']={}
        for key in ("product_id", "supplier_id", "product_links", "delivery_days_limit", "buffer_days"):
            if key in data:
                old[key] = text(data, key, 6000)
        if "economy" in data:
            if not isinstance(data["economy"], dict):
                raise ValueError("Некорректный расчёт")
            calculate({**data["economy"], "quantity": lot["quantity"]})
            old["economy"] = data["economy"]
        if "spec_reviewed" in data or "company_reviewed" in data:
            old['access_evidence']=text(data,'access_evidence',1200)
            old.update(spec_reviewed=bool(data.get("spec_reviewed")), company_reviewed=bool(data.get("company_reviewed")), lot_hash=lot_fingerprint(lot), company_hash=digest(work.profile()))
            old['access_hash']=digest(work.access(lot)['rules'])
        if "confirmation" in data:
            c = data["confirmation"]
            if not isinstance(c, dict) or not old.get("product_id"):
                raise ValueError("Сначала выберите предложение")
            if not parse_date(c.get("valid_until")) or not c.get("evidence"):
                raise ValueError("Укажите источник подтверждения и срок действия предложения")
            for key in ("stock", "delivery", "payment", "documents"):
                if c.get(key) not in ("unknown", "pass", "fail"):
                    raise ValueError("Некорректный результат подтверждения")
            c=dict(c)
            if c.get('stock_quantity') not in ('',None):
                amount=float(number(c['stock_quantity'],maximum=10**9))
                if not old.get('supplier_id') or not work.db.get('supplier',old['supplier_id']):
                    raise ValueError('Для фиксации остатка выберите поставщика')
                if c.get('stock_unit')!=lot['unit'] or lot['unit'] not in ('м','м²','кг','л') and not amount.is_integer():
                    raise ValueError('Количество должно быть в единицах лота')
                c.update(stock_quantity=amount,stock='pass' if amount>=lot['quantity'] else 'fail')
            else:
                c.pop('stock_quantity',None)
            if c.get("delivery_days") not in (None, ""):
                number(c["delivery_days"], maximum=36500)
            old["confirmation"] = {**c, "product_id": old["product_id"], "supplier_id": old.get("supplier_id"), "lot_hash": lot_fingerprint(lot), "recorded_at": now()}
        if "monitor" in data:
            old["monitor"] = bool(data["monitor"])
        if data.get("source_reviewed") is True:
            old["source_changed"] = False
        if "condition_answers" in data:
            if not isinstance(data["condition_answers"], dict):
                raise ValueError("Некорректные ответы по условиям")
            old["condition_answers"] = data["condition_answers"]
            old["lot_hash"] = lot_fingerprint(lot)
            old["review_hash"] = work.db.get("review", lot["id"], {}).get("source_hash")
            old["answers_product_id"] = old.get("product_id")
        result = work.db.put("case", old)
        work.db.event("case", lot["id"], "Условия подбора или подтверждения обновлены")
        return result
    if action == "document":
        raw, filename = upload(data)
        lot_id = str(data.get("lot_id", ""))
        if lot_id:
            work.lot(lot_id)
        report = read_document(raw, filename)
        link=''
        if lot_id and not data.get('template'):
            active=work.lot(lot_id)
            from .technical import selected_text
            if not selected_text(report['text'],active.get('lot_number')):
                raise ValueError('В файле указан другой номер лота. Проверьте приложение.')
            link=data.get('original_link','')
            if link and link not in {r['url'] for r in active.get('attachments',[])}:
                raise ValueError('Ссылка не относится к приложениям выбранного лота')
        doc = work.db.document(raw, filename, report["text"], lot_id)
        if link:
            doc=work.db.put('document',{**doc,'original_link':link,'purpose':'technical'})
        if lot_id and not data.get('template'):
            work.refresh_documents(lot_id)
        if data.get("template"):
            if not filename.lower().endswith(".docx"):
                raise ValueError("Шаблон должен быть в формате DOCX")
            work.db.put("template", {"document_id": doc["id"], "lot_id": lot_id, "filename": filename})
            doc = work.db.put("document", {**doc, "purpose": "template"})
        return {"document": {k: v for k, v in doc.items() if k != "text"}, "draft": __import__("tender.procurement", fromlist=["draft_from_text"]).draft_from_text(report["text"])}
    if action == "document/unlink":
        document = work.db.get("document", str(data.get("id", "")))
        if not document:
            raise ValueError("Документ не найден")
        work.db.delete("document", document["id"])
        if document.get("lot_id") and document.get("purpose") != "template":
            case = work.db.get("case", document["lot_id"], {"id": document["lot_id"]})
            work.db.put("case", {**case, "spec_reviewed": False, "company_reviewed":False, "condition_answers": {}, "confirmation": {}})
            work.refresh_documents(document['lot_id'])
        for template in work.db.list("template"):
            if template.get("document_id") == document["id"]:
                work.db.delete("template", template["id"])
        return {"ok": True}
    if action == "feed":
        key = str(data.get("id") or uuid.uuid4().hex)
        old = work.db.get("feed", key, {})
        row = {k: text(data, k, 12000 if k == "graphql" else 1000) for k in ("name", "kind", "url", "query", "items_path", "link_contains", "graphql")}
        if not row["name"] or row["kind"] not in ("goszakup", "tenderbot", "tenderplus", "json", "rss", "html"):
            raise ValueError("Укажите название и формат источника")
        mapping = data.get("mapping", {})
        if not isinstance(mapping, dict) or len(mapping) > 30:
            raise ValueError("Сопоставление полей должно быть JSON-объектом")
        if row["url"] and not safe_link(row["url"]):
            raise ValueError("Укажите ссылку источника")
        interval = int(number(data.get("interval_minutes"), 30, 10080))
        if interval < 5:
            raise ValueError("Интервал обновления не менее 5 минут")
        if data.get("token"):
            work.db.secret("feed_" + key, text(data, "token", 5000))
        if data.get("clear_token"):
            work.db.secret("feed_" + key, "")
        dataset = data.get("dataset", "tenders")
        if dataset not in ("tenders", "awards"):
            raise ValueError("Выберите лоты или итоги торгов")
        return work.db.put("feed", {**old, **row, "id": key, "dataset": dataset, "mapping": mapping, "enabled": bool(data.get("enabled")), "interval_minutes": interval,
            'max_pages':max(1,int(number(data.get('max_pages'),10,100))), 'auto_pages':data.get('auto_pages',True) is not False})
    if action == "feed/sync":
        return work.queue("feed", str(data.get("id", "")), {"more": bool(data.get("more"))})
    if action == "feed/delete":
        work.db.delete("feed", str(data.get("id", "")))
        work.db.secret("feed_" + str(data.get("id", "")), "")
        return {"ok": True}
    if action == "rule":
        row = {k: text(data, k, 3000) for k in ("name", "keywords", "exclude", "codes", "region")}
        if not row["name"]:
            raise ValueError("Назовите фильтр")
        for key in ("min_budget", "max_budget"):
            row[key] = float(number(data[key])) if data.get(key) not in (None, "") else None
        if row["min_budget"] and row["max_budget"] and row["min_budget"] > row["max_budget"]:
            raise ValueError("Минимальный бюджет больше максимального")
        key = str(data.get("id") or uuid.uuid4().hex)
        if work.db.get("hunt", "watch-" + key, {}).get("state") not in ("queued", "running"):
            work.db.delete("hunt", "watch-" + key)  # new terms are checked at once, not in half an hour
        return work.db.put("rule", {**row, "id": key, "enabled": bool(data.get("enabled")), "auto_prepare": bool(data.get("auto_prepare")), "active_only": bool(data.get("active_only", True))})
    if action == "rule/delete":
        work.db.delete("rule", str(data.get("id", "")))
        work.db.delete("hunt", "watch-" + str(data.get("id", "")))
        return {"ok": True}
    if action == "adopt":
        return work.adopt(str(data.get("id", "")), data.get("overrides"))
    if action == "tender/details":
        row = work.db.get("tender", str(data.get("id", "")))
        if not row or not row.get("url"):
            raise ValueError("В записи нет ссылки на карточку")
        from .procurement import preview_url
        draft = preview_url(row["url"], work.app.searcher.network)
        if draft.get("lots"):
            raise ValueError("В карточке несколько лотов. Откройте импорт тендера в основном разделе и выберите один лот")
        fields = draft.get("fields", {})
        allowed = ("title", "quantity", "unit", "budget", "city", "deadline", "enstru", "customer", "lot_number", "tender_number")
        row.update({k: fields[k] for k in allowed if fields.get(k) not in (None, "")})
        row["raw_spec"] = draft.get("text", "")
        row["requirements"] = draft.get("requirements", "")
        row["attachments"] = draft.get("attachments", [])
        row["content_hash"] = digest({k: v for k, v in row.items() if k not in ("id", "content_hash", "updated_at", "created_at", "observed_at")})
        work.db.put("tender", row)
        return row
    if action == "import":
        raw, filename = upload(data)
        kind = data.get("kind", "tenders")
        if filename.lower().endswith(".json"):
            rows = json.loads(raw)
            if isinstance(rows, dict):
                rows = rows.get("items", rows.get("data"))
            if not isinstance(rows, list) or len(rows) > 10000:
                raise ValueError("JSON должен содержать массив до 10 000 записей")
        else:
            rows = records(raw, filename)
        if kind == "suppliers":
            count = 0
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("Каждый поставщик должен быть объектом")
                row = {**row, "name": row.get("name") or row.get("Название", ""), "bin": row.get("bin") or row.get("БИН", ""), "url": row.get("url") or row.get("Сайт", "")}
                save_supplier(work, row); count += 1
            return {"count": count}
        if kind == "awards":
            count = 0
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("Каждый результат должен быть объектом")
                normalized = {key: row.get(key, row.get(label, "")) for key, label in (("title", "Наименование"), ("enstru", "ЕНСТРУ"), ("budget", "Начальная сумма"), ("award_price", "Цена победителя"), ("winner", "Победитель"), ("winner_bin", "БИН победителя"), ("date", "Дата"), ("url", "Ссылка"))}
                if not normalized["title"] or not number(normalized["budget"]) or not number(normalized["award_price"]):
                    raise ValueError("Для итогов нужны название, начальная сумма и цена победителя")
                normalized.update(id=digest(normalized)[:32], source=filename)
                work.db.put("award", normalized); count += 1
            return {"count": count}
        if kind != "tenders":
            raise ValueError("Неизвестный тип импорта")
        normalized = [normalize_tender(row, filename) for row in rows if isinstance(row, dict)]
        normalized = [row for row in normalized if row]
        return {"count": len(normalized), "changed": work.ingest(normalized, "import")}
    if action == "calculate":
        return calculate(data)
    if action == "competition":
        return competition(work.db.list("award", 10000), text(data, "query", 250), text(data, "code", 100))
    if action == "notification/read":
        row = work.db.get("notification", str(data.get("id", "")))
        if row:
            work.db.put("notification", {**row, "read": True})
        return {"ok": True}
    if action == "send/test":
        channel = data.get("channel")
        if channel not in ("email", "telegram"):
            raise ValueError("Выберите Telegram или email")
        row = work.db.put("outbox", {"channel": channel, "text": "TenderScout: тестовое уведомление. Подключение работает.", "state": "pending"})
        return work.queue("send", row["id"])
    if action == "send/crm":
        context = work.context(str(data.get("lot_id", "")))
        channel = data.get("channel")
        if channel not in ("bitrix", "one_c"):
            raise ValueError("Выберите CRM")
        report = context["report"]
        product = (report.get("selected") or {}).get("product", {})
        eco = (report.get("selected") or {}).get("economy", {})
        key = digest([channel, context["lot"]["id"], report["lot_hash"], product.get("id"), eco])[:32]
        existing = work.db.get("outbox", key)
        if existing:
            return existing
        payload = {"TITLE": context["lot"]["title"], "CURRENCY_ID": "KZT", "OPPORTUNITY": eco.get("revenue", 0), "COMMENTS": f"Черновик TenderScout. Товар: {product.get('title', '')}. Сценарная прибыль: {eco.get('profit')}. Проверок без подтверждения: {report['unknown']}."} if channel == "bitrix" else {"schema": "TenderScout.Exchange.v1", "idempotency_key": key, "lot": context["lot"], "product": product, "economics": eco, "status": report["state"]}
        work.db.put("outbox", {"id": key, "channel": channel, "payload": payload, "state": "pending", "lot_id": context["lot"]["id"]})
        return work.queue("send", key)
    if action == "send/retry":
        row = work.db.get("outbox", str(data.get("id", "")))
        if not row or row.get("state") != "uncertain" or data.get("confirmed_not_delivered") is not True:
            raise ValueError("Сначала убедитесь, что сообщение или сделка не были доставлены")
        work.db.put("outbox", {**row, "state": "pending", "error": ""})
        for task in work.db.list("task"):
            if task["kind"] == "send" and task["target"] == row["id"]:
                work.db.delete("task", task["id"])
        return work.queue("send", row["id"])
    raise ValueError("Неизвестное действие рабочего пространства")


def get(work, action, args):
    if action.startswith('board/'):
        return board.get(work, action[6:], args), None, None
    key = args.get("id", [""])[0]
    if action.startswith('ops/'):
        from .operations_api import get as operation
        return operation(work,action[4:],args)
    if action=='evidence':
        from .evidence import view
        return view(work,key,int(args.get('page',['1'])[0]),args.get('condition',[''])[0]),None,None
    if action == "state":
        return work.state(), None, None
    if action == "match":
        return work.matcher.state(), None, None
    if action == "server/connections":
        if not work.app.owner:
            raise ValueError("Подключения видит владелец сайта")
        from .server import public
        return public(work.app.root_dir), None, None
    if action == 'hunt':
        return autosearch.public_run(work.db.get('hunt',key,{})),None,None
    if action == "case":
        return work.context(key), None, None
    if action == "discovery":
        return work.db.get("discovery", key or "general", {}), None, None
    if action == "pack":
        return build_pack(work.context(key), work.profile(), work.db), "application/zip", "TenderScout-draft.zip"
    if action == "proposal":
        raw = proposal_html(work.context(key), work.profile()).decode("utf-8")
        raw = re.sub(r"<style>.*?</style>", '<link rel="stylesheet" href="/proposal.css">', raw, flags=re.S)
        return raw.encode("utf-8"), "text/html; charset=utf-8", None
    if action == "rfq":
        return rfq(work.context(key), work.profile()).encode("utf-8-sig"), "text/plain; charset=utf-8", "TenderScout-supplier-request.txt"
    if action == "file":
        raw, record = work.db.original(key)
        return raw, "application/octet-stream", "original" + Path(record["filename"]).suffix
    if action == "template":
        kind = args.get("kind", ["tenders"])[0]
        headers = {"tenders": ["title", "lot_number", "quantity", "unit", "budget", "enstru", "city", "deadline", "url", "raw_spec"],
                   "suppliers": ["name", "kind", "bin", "url", "email", "phone", "categories", "brands", "price_url", "notes"],
                   "awards": ["title", "enstru", "budget", "award_price", "winner", "winner_bin", "date", "url"]}
        if kind not in headers:
            raise ValueError("Неизвестный шаблон")
        return workbook([("Данные", [headers[kind]])]), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "TenderScout-" + kind + "-template.xlsx"
    raise ValueError("Неизвестный адрес рабочего пространства")
