"""Persistent tender preparation, supplier research and scheduled ingestion."""
import base64
import copy
import io
import json
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from .connections import SUPPLIER_KINDS, RESOURCES, feed_read, normalize_tender, supplier_discovery, request_json
from .economics import calculate, competition, number, parse_date
from .intelligence import review_text
from .parsers import now, safe_link, parse_csv, parse_yml
from .procurement import read_document, preview_url, validate_lot, draft_from_text
from .lot_documents import collect, signature as source_signature, with_docs
from .lot_rules import admission, refine_query
from .technical import merge_specs
from .readiness import assess, lot_fingerprint
from .sources import SOURCES
from .tabular import records
from .workstore import WorkStore, digest
from . import autosearch

DEFAULTS = {"ai": {"enabled": False, "local": False, "url": "", "model": ""},
            "sources": [s["id"] for s in SOURCES], "discover_suppliers": True,
            "notifications": {"telegram": False, "email": False, "chat_id": "", "smtp_host": "", "smtp_port": 465, "smtp_user": "", "email_to": "", "email_from": "", "min_margin": 10},
            "crm": {"one_c_url": ""}}

PRESETS = [
    {"id": "goszakup", "name": "Госзакуп OWS", "kind": "goszakup", "url": "https://ows.goszakup.gov.kz/v3/lots", "help": "https://old.goszakup.gov.kz/ru/developer/ows_v3", "needs_key": True},
    {"id": "tenderbot", "name": "Tenderbot — несколько площадок", "kind": "tenderbot", "url": "", "help": "https://tenderbot.kz/pages/api", "needs_key": True},
    {"id": "tenderplus", "name": "TenderPlus API", "kind": "tenderplus", "url": "", "graphql": "", "help": "https://tenderplus.kz/api", "needs_key": True},
    {"id": "mitwork", "name": "MITWORK — публичные карточки", "kind": "html", "url": "https://eep.mitwork.kz/ru/publics/lots", "link_contains": "/publics/lot/", "help": "https://eep.mitwork.kz/ru/"},
    {"id": "bico", "name": "BicoTender — Казахстан", "kind": "html", "url": "https://www.bicotender.ru/catalog/by-region/kazahstan/", "link_contains": "/tender", "help": "https://www.bicotender.ru/catalog/by-region/kazahstan/"},
    {"id": "samruk", "name": "Самрук-Қазына", "kind": "json", "url": "", "help": "https://zakup.sk.kz/", "note": "Импорт ссылки/документов либо поток от подключённого агрегатора; прямой API настраивается по предоставленному доступу"},
    {"id": "adata", "name": "ADATA", "kind": "json", "url": "", "help": "https://tender.adata.kz/", "note": "Укажите разрешённый JSON-поток или импортируйте выгрузку"},
    {"id": "tendrix", "name": "Tendrix", "kind": "json", "url": "", "help": "https://tendrix.io/", "note": "Укажите разрешённый JSON-поток или импортируйте выгрузку"},
]


def filtered(row, rule):
    text = " ".join(str(row.get(k, "")) for k in ("title", "raw_spec", "customer", "enstru")).casefold()
    includes = [s.strip().casefold() for s in str(rule.get("keywords", "")).split(",") if s.strip()]
    excludes = [s.strip().casefold() for s in str(rule.get("exclude", "")).split(",") if s.strip()]
    codes = [s.strip() for s in str(rule.get("codes", "")).split(",") if s.strip()]
    if includes:
        # «бумага» also finds «бумаги» and «қағаз» finds «қағазы»: every word of a phrase in any form.
        from .ranking import tokens
        have = set(tokens(text))
        if not any(term in text or (need := set(tokens(term))) and need <= have for term in includes):
            return False
    if any(term in text for term in excludes):
        return False
    if codes and not any(str(row.get("enstru", "")).startswith(code) for code in codes):
        return False
    if rule.get("region") and str(rule["region"]).casefold() not in str(row.get("city", "")).casefold():
        return False
    amount = number(row.get("budget"))
    if rule.get("min_budget") not in (None, "") and amount < number(rule["min_budget"]):
        return False
    if rule.get("max_budget") not in (None, "") and amount > number(rule["max_budget"]):
        return False
    deadline = parse_date(row.get("deadline"))
    if rule.get("active_only", True):
        if deadline and deadline <= datetime.now(timezone.utc):
            return False
        if any(term in str(row.get("status", "")).casefold() for term in ("отмен", "заверш", "итоги", "cancelled", "canceled", "awarded", "closed")):
            return False
    return True


class Workspace:
    def __init__(self, app):
        self.app = app
        self.db = WorkStore(app.store, app.data_dir)
        self.stop = threading.Event()
        from .ranking import Matcher
        self.matcher = Matcher(self)
        self.task_lock = threading.RLock()
        self.maintenance_pause = threading.Event()
        self.worker = None
        if not self.db.get("settings", "main"):
            self.db.put("settings", {"id": "main", **copy.deepcopy(DEFAULTS)})
        saved=self.settings()
        if set(saved.get('sources',[]))==set(DEFAULTS['sources'])-{'allbiz','sadi'} and not self.db.get('settings','catalog_v4'):
            self.db.put('settings',{**saved,'sources':DEFAULTS['sources']})
        if not self.db.get('settings','catalog_v4'):
            self.db.put('settings',{'id':'catalog_v4'})
        mit=self.db.get('feed','mitwork',{})
        if mit.get('url')=='https://eep.mitwork.kz/ru/publics/buy':
            self.db.put('feed',{**mit,'url':'https://eep.mitwork.kz/ru/publics/lots','link_contains':'/publics/lot/'})
        if not self.db.get("settings", "presets_initialized"):
            for feed in PRESETS:
                self.db.put("feed", {**feed, "enabled": False, "interval_minutes": 30, "status": "not_configured"})
            self.db.put("settings", {"id": "presets_initialized"})
        if not self.db.get("settings", "interval_30"):
            # The old default was an hour and the screen never let anyone choose it.
            for run in self.db.list("hunt"):
                if run.get("spec", {}).get("interval_minutes") == 60:
                    self.db.put("hunt", {**run, "spec": {**run["spec"], "interval_minutes": autosearch.INTERVAL}})
            self.db.put("settings", {"id": "interval_30"})
        for task in self.db.list("task"):
            if task.get("state") == "running":
                task.update(state="queued", next_at=0, message="Продолжение после перезапуска")
                self.db.put("task", task)
        for item in self.db.list("outbox"):
            if item.get("state") == "sending":
                item.update(state="uncertain", error="Программа закрылась во время отправки. Проверьте получателя перед повторной отправкой")
                self.db.put("outbox", item)

    def start_worker(self):
        self.worker = threading.Thread(target=self.loop, daemon=True, name="TenderWorkspace")
        self.worker.start()

    def settings(self):
        return self.db.get("settings", "main")

    def profile(self):
        return self.db.get("company", "main", {})

    def state(self):
        from .directories import contacts
        documents = [{k: v for k, v in d.items() if k != "text"} for d in self.db.list("document")]
        return {"settings": self.settings(), "secret_names": self.db.secret_names(), "company": self.profile(),
                "lots": self.app.store.lots(), "suppliers": self.db.list("supplier"), "feeds": self.db.list("feed"),
                "rules": self.db.list("rule"), "tenders": self.db.list("tender"), "tasks": self.db.list("task", 60),
                "notifications": self.db.list("notification", 80), "outbox": self.db.list("outbox", 80), "documents": documents,
                "alerts": self.alerts(), "supplier_kinds": SUPPLIER_KINDS, "resources": RESOURCES, "events": self.db.events(), "sources": SOURCES,
                "categories": autosearch.CATEGORIES, "hunt_sources": autosearch.PUBLIC_SOURCES,"directory":contacts(),
                "hunts": [{k:v for k,v in r.items() if k not in ('items','pages','seen_pages','detail_queue')} for r in self.db.list('hunt',60) if not r['spec'].get('watch')][:30]}

    def alerts(self):
        """What the notification screen needs: no keys and no chat numbers."""
        from . import server
        ready, own = server.features(self.app.root_dir), self.settings().get("notifications", {})
        return {"can": {"telegram": ready["telegram"], "email": ready["mail"]}, "api": ready["goszakup"], "owner": self.app.owner, "account": self.app.email,
                "telegram": own.get("telegram_name") or "Подключён" if own.get("telegram") and own.get("chat_id") else "",
                "email": own.get("email_to", "") if own.get("email") else "", "error": server.TELEGRAM.error}

    def lot(self, key):
        lot = self.app.store.lot(key)
        if not lot:
            raise ValueError("Сначала выберите сохранённый лот")
        return lot

    def access(self,lot):
        rules=with_docs(self,lot)['conditions']
        for item in self.db.get('review',lot['id'],{}).get('conditions',[]):
            if item.get('method')=='ai' and item.get('category')=='eligibility':
                rules.append(item['quote'][:300])
        return admission(lot,self.profile(),self.db.get('case',lot['id'],{}),list(dict.fromkeys(rules)))

    def check_access(self,lot):
        gate=self.access(lot)
        if gate['blocked']:
            raise ValueError('Подбор приостановлен. '+gate['message'])

    def context(self, key):
        lot = self.lot(key)
        inputs = self.db.get("case", key, {"id": key, "economy": {}})
        review = self.db.get("review", key, {})
        from .evidence import bind
        review=bind(review,[d for d in self.db.list('document') if d.get('lot_id')==key])
        job_id = inputs.get("job_id") or lot.get("last_job_id") or lot.get("selection", {}).get("job_id")
        job = self.app.get(job_id) if job_id else None
        products = job.get("products", []) if job else []
        if not products and lot.get("selection"):
            products = [lot["selection"]["product"]]
        if not inputs.get("product_id") and lot.get("selection"):
            inputs = {**inputs, "product_id": lot["selection"]["product"]["id"]}
        supplier = self.db.get("supplier", inputs.get("supplier_id", ""))
        report = assess(lot, products, review, inputs, self.profile(), supplier,self.access(lot))
        recheck=self.db.get('preflight',key,{})
        if recheck and recheck.get('lot_hash')==lot_fingerprint(lot):
            unresolved=bool(recheck.get('changes')) and not recheck.get('applied_at')
            status='fail' if unresolved else 'unknown' if recheck.get('offer_status')!='checked' or recheck.get('source_status')!='checked' else 'pass'
            report['checklist'].append({'id':'preflight','title':'Перепроверка перед заявкой','status':status,'detail':'Обнаружены изменения; проверьте новое предложение' if unresolved else '; '.join(recheck.get('warnings',[])) or recheck.get('checked_at','')})
            report['total']+=1
            if status=='fail':report['failures']+=1;report['state']='blocked'
            elif status=='unknown':report['unknown']+=1;report['state']='needs_review' if report['state']=='prepared' else report['state']
            else:report['passed']+=1
        if inputs.get("source_changed"):
            report["checklist"].append({"id": "source_changed", "title": "Площадка изменила документы или условия", "status": "fail", "detail": "Сверьте текущую карточку с источником, внесите изменения и повторите подготовку"})
            report.update(state="blocked", failures=report["failures"] + 1, total=report["total"] + 1)
        if job and any(job["request"].get(k) != lot.get(k) for k in ("query", "model", "quantity", "unit", "budget", "budget_vat", "city", "requirements")):
            report["checklist"].append({"id": "stale_search", "title": "Подбор соответствует текущим условиям", "status": "fail", "detail": "Условия изменились. Повторите подготовку"})
            report.update(state="blocked", failures=report["failures"] + 1, total=report["total"] + 1)
        from .readiness import decision
        report['decision']=decision(report)
        from .identity import history
        selected_product=(report.get('selected') or {}).get('product')
        return {"lot": lot, "inputs": inputs, "review": review, "report": report, "supplier": supplier,
                "price_history":history(self,selected_product) if selected_product else {},
                'preflight':recheck,
                "products": products[:100], "documents": [{k: v for k, v in d.items() if k != "text"} for d in self.db.list("document") if d.get("lot_id") == key],
                "discovery": self.db.get("discovery", key, {}), "competition": competition(self.db.list("award", 10000), code=lot.get("enstru", ""), query="" if lot.get("enstru") else lot["title"])}

    def attach_documents(self, lot):
        # Existing intake uploads retain their originals even before a lot exists.
        for document in self.db.list("document"):
            from .technical import selected_text
            if not document.get("lot_id") and document.get("text") and (document["text"].strip() in lot.get("raw_spec", "") or
                    selected_text(document['text'],lot.get('lot_number'))==lot.get('raw_spec') and lot.get('raw_spec')):
                self.db.put("document", {**document, "id": digest([document["id"], lot["id"]]), "lot_id": lot["id"]})

    def notify(self, key, title, detail, lot_id=""):
        if self.db.get("notification", key):
            return
        self.db.put("notification", {"id": key, "title": title, "detail": detail, "lot_id": lot_id, "read": False})

    def queue(self, kind, target="", payload=None):
        with self.task_lock:
            if self.maintenance_pause.is_set():raise ValueError('Подготовлено восстановление или обновление: завершите его перед запуском задач')
            if kind == "prepare":
                self.lot(target)
            active = [t for t in self.db.list("task") if t.get("state") in ("queued", "running")]
            existing = next((t for t in active if t["kind"] == kind and t.get("target") == target), None)
            if existing:
                return existing
            if len(active) >= 30:
                raise ValueError("В очереди уже 30 задач")
            task = self.db.put("task", {"kind": kind, "target": target, "payload": payload or {}, "state": "queued", "stage": "documents" if kind == "prepare" else kind,
                                         "attempts": 0, "next_at": 0, "message": "В очереди", "lot_hash": lot_fingerprint(self.lot(target)) if kind == "prepare" else ""})
            self.db.event("task", task["id"], "Задача поставлена в очередь: " + kind)
            return task

    @staticmethod
    def refreshed(saved, row):
        """A known card with the values the public list shows now."""
        new = {}
        status, budget = str(row.get("status") or ""), row.get("budget")
        # The card may say «Опубликован (прием заявок)» where the list says only «Опубликован».
        if status and not str(saved.get("status") or "").casefold().startswith(status.casefold()):
            new["status"] = status
        if budget not in (None, "") and number(budget) != number(saved.get("budget")):
            new["budget"] = budget
        if new:
            merged = {**saved, **new}
            merged["content_hash"] = digest([saved.get("content_hash"), new])
            return merged
        return dict(saved)

    def push(self, event, title, row):
        from .delivery import push
        push(self, event, title + "\n\n" + "\n".join(filter(None, [row.get("title", ""), row.get("url") or row.get("source_url") or ""])), title + ": " + row.get("title", "")[:120])

    def ingest(self, rows, feed_id):
        changes, changed = 0, []
        for row in rows:
            previous = self.db.get("tender", row["id"])
            if previous and previous.get("content_hash") == row.get("content_hash"):
                continue
            if previous and previous.get("detail_checked_at") and not row.get("detail_checked_at"):
                # A line of the public list is shorter than the card opened earlier: this is not a change of terms.
                row = self.refreshed(previous, row)
                if row["content_hash"] == previous.get("content_hash"):
                    continue
            elif previous and row.get("detail_checked_at") and not previous.get("detail_checked_at"):
                self.db.put("tender", {**row, "lot_id": previous.get("lot_id", ""), "feed_id": feed_id})
                changes += 1
                changed.append(row)
                continue
            if previous:
                self.db.put("revision", {"id": digest([row["id"], previous.get("content_hash")]), "tender_id": row["id"], "previous": previous})
                self.notify("change-" + row["id"] + row["content_hash"], "Условия закупки изменились", row["title"], previous.get("lot_id", ""))
                if previous.get("lot_id"):
                    self.push(["change", row["id"], row["content_hash"]], "Условия закупки изменились", row)
                row["lot_id"] = previous.get("lot_id", "")
            row["feed_id"] = feed_id
            self.db.put("tender", row)
            changes += 1
            changed.append(row)
        from .delivery import announce
        for rule in self.db.list("rule"):
            if not rule.get("enabled"):
                continue
            for row in announce(self, "rule-" + rule["id"], rule["name"], [r for r in changed if filtered(r, rule)]):
                if rule.get("auto_prepare"):
                    try:
                        lot = self.adopt(row["id"])
                        self.queue("prepare", lot["id"])
                    except ValueError as exc:
                        self.notify("incomplete-" + row["id"], "Лот требует уточнения полей", str(exc))
        return changes

    def sync_feed(self, key, more=False):
        feed = self.db.get("feed", key)
        if not feed:
            raise ValueError("Источник не найден")
        try:
            rows, cursor = feed_read(feed, self.db.secret("feed_" + key), self.app.searcher.network, feed.get("cursor", "") if more else "")
            if feed.get("dataset") == "awards":
                if any(not number(r.get("award_price")) or not number(r.get("budget")) for r in rows):
                    raise ValueError("В потоке итогов нужны начальная сумма и цена победителя; настройте сопоставление полей")
                changed = 0
                for row in rows:
                    previous = self.db.get("award", row["id"])
                    if not previous or previous.get("content_hash") != row["content_hash"]:
                        self.db.put("award", row); changed += 1
            else:
                changed = self.ingest(rows, key)
            feed.update(status="ok" if rows else "empty", message=f"Получено {len(rows)}, новых/изменённых {changed}", cursor=cursor, last_run=now(), last_run_epoch=time.time())
            self.db.put("feed", feed)
            return {"count": len(rows), "changed": changed, "has_more": bool(cursor)}
        except Exception as exc:
            feed.update(status="error", message=str(exc)[:500] if isinstance(exc, (ValueError, Exception)) else "Ошибка подключения", last_run=now(), last_run_epoch=time.time())
            self.db.put("feed", feed)
            raise

    def analyze(self,source,lot):
        ai=self.settings().get('ai') or {}
        text=source['text']
        try:
            result=review_text(text,lot.get('lot_number',''),ai,self.db.secret('ai_key') if ai.get('enabled') else '')
        except (ValueError,TimeoutError,OSError):
            if not ai.get('enabled'):
                raise
            result=review_text(text,lot.get('lot_number',''))
            result['warnings'].append('ИИ недоступен. Выполнен локальный разбор, проверьте полноту условий.')
        result['warnings'].extend(source.get('notices',[]))
        result['sources']=source.get('sources',[])
        return result

    def apply_attachments(self,lot,force=False):
        from .lot_documents import active_docs
        if lot.get('attachments') or force or next(active_docs(self,lot),None) or lot.get('raw_spec'):
            source=collect(self,lot)
            review=self.analyze(source,lot)
            draft=review['draft']
            if not review.get('needs_lot'):
                lot.update(merge_specs(lot,draft.get('requirements','')))
                for field in ('model','delivery_term','payment_terms','warranty','documents'):
                    if not lot.get(field) and draft['fields'].get(field):
                        lot[field]=draft['fields'][field]
                lot['query']=refine_query(lot['query'],lot['title'],source['text'])
            else:
                source['notices'].append('Выберите один лот из документа.')
            lot['document_warnings']=source['notices']
            self.db.put('review',{'id':lot['id'],**review})
        elif lot.get('source_url'):
            lot['document_warnings']=['Отдельное ТЗ не получено. Добавьте оригинал в «Документы».']
        else:
            self.db.delete('review',lot['id'])

    def refresh_documents(self,key):
        lot=self.lot(key)
        self.apply_attachments(lot,force=True)
        for field in ('last_job_id','selection'):
            lot.pop(field,None)
        prev=self.db.get('case',key,{'id':key})
        self.db.put('case',{**prev,'job_id':'','product_id':'','confirmation':{},'company_reviewed':False,
                            'spec_reviewed':False,'condition_answers':{}})
        self.app.store.save_lot(lot)
        return lot

    def adopt(self, key, overrides=None):
        row = self.db.get("tender", key)
        if not row:
            raise ValueError("Тендер не найден")
        if row.get("lot_id") and self.app.store.lot(row["lot_id"]) and not overrides:
            current=self.lot(row['lot_id'])
            if row.get('conditions',[])==current.get('conditions',[]) and row.get('attachments',[])==current.get('attachments',[]):
                return current
        data = {**row, **(overrides or {})}
        if data.get("quantity") in (None, "") or not data.get("unit"):
            raise ValueError("Источник не указал количество или единицу. Откройте карточку и заполните их перед автоматическим подбором")
        data.update(id=row.get("lot_id") or uuid.uuid4().hex, query=data.get("query") or str(data["title"])[:250], title=str(data["title"])[:250], source_url=row.get("url", ""), status="draft")
        lot = validate_lot(data)
        self.apply_attachments(lot)
        self.app.store.save_lot(lot)
        self.db.put("tender", {**row, "lot_id": lot["id"]})
        return lot

    def task_step(self, task):
        kind, key = task["kind"], task["target"]
        if kind=='preflight':
            from .preflight import run
            task['result']=run(self,key)
            task.update(state='done',message='Актуальность проверена. Изменения и недоступные данные показаны в карточке.')
        elif kind=='supplier_prices':
            from .workspace_api import post
            task['result']=post(self,'supplier/prices',{'id':key})
            task.update(state='done',message='Прайс поставщика обновлён')
        elif kind == "hunt":
            autosearch.step(self, task)
        elif kind == "feed":
            task["result"] = self.sync_feed(key, bool(task["payload"].get("more")))
            feed = self.db.get('feed',key,{})
            cursor = feed.get('cursor','')
            visited = task['payload'].setdefault('visited',[])
            if cursor and cursor not in visited and len(visited)<int(feed.get('max_pages',10))-1 and feed.get('auto_pages',True):
                visited.append(cursor);task['payload']['more']=True
                task['message']=f'Источник обновляется: прочитано страниц {len(visited)}'
            else:
                task.update(state="done", message="Источник обновлён" + ('; достигнут предел страниц, продолжите загрузку' if cursor else ''))
        elif kind == "discover":
            if key and key!='general':
                self.check_access(self.lot(key))
            p = task["payload"]
            result = supplier_discovery(p.get("query", ""), p.get("kinds", list(SUPPLIER_KINDS)), self.db.secret("search_key"), self.app.searcher.network, self.db.list("supplier"), self.db.list("award", 10000))
            self.db.put("discovery", {"id": key or "general", **result})
            task.update(state="done", message=f"Найдено кандидатов: {len(result['results'])}")
        elif kind == "monitor":
            lot = self.lot(key)
            inputs = self.db.get("case", key, {"id": key})
            inputs["last_monitor"] = time.time()
            self.db.put("case", inputs)
            draft = preview_url(lot["source_url"], self.app.searcher.network)
            signature = source_signature(draft)
            previous = self.db.get("source_snapshot", key)
            if previous and signature != previous.get("signature"):
                self.notify("source-" + key + signature, "В источнике изменились условия", lot["title"], key)
                self.db.put("case", {**inputs, "source_changed": True, "spec_reviewed": False, "condition_answers": {}, "confirmation": {}})
                self.db.document(draft.get("text", "").encode(), "changed-source.txt", draft.get("text", ""), key, lot["source_url"])
            self.db.put("source_snapshot", {"id": key, "signature": signature})
            task.update(state="done", message="Источник проверен; изменения отражены в уведомлениях")
        elif kind == "prepare":
            lot = self.lot(key)
            if task["lot_hash"] != lot_fingerprint(lot):
                task.update(state="needs_review", message="Условия лота изменились. Запустите подготовку заново")
                return
            stage = task["stage"]
            if stage == "documents":
                self.attach_documents(lot)
                self.db.put('worktext',collect(self,lot,refresh=True))
                task.update(stage="analysis", message="Оригиналы собраны. Разбираем условия")
            elif stage == "analysis":
                source = self.db.get("worktext", key, {})
                result = self.analyze(source,lot)
                from .evidence import bind
                result=bind(result,[d for d in self.db.list('document') if d.get('lot_id')==key])
                self.db.put("review", {"id": key, **result})
                if result.get("needs_lot"):
                    task.update(state="needs_review", message="Выберите один лот в документах")
                else:
                    fields = result.get("draft", {}).get("fields", {})
                    conflicts = []
                    for field in ("quantity", "budget", "model", "unit"):
                        if fields.get(field) not in (None, "") and lot.get(field) not in (None, "") and str(fields[field]) != str(lot[field]):
                            if field in ("quantity", "budget") and number(fields[field]) == number(lot[field]):
                                continue
                            conflicts.append(field)
                    if conflicts:
                        result["warnings"].append("Поля документа отличаются от карточки лота: " + ", ".join(conflicts))
                        self.db.put("review", {"id": key, **result})
                        task.update(state="needs_review", message="Сверьте расхождения между документом и карточкой: " + ", ".join(conflicts))
                    else:
                        changes = {field: fields[field] for field in ("model", "delivery_term", "payment_terms", "warranty", "documents", "enstru", "customer", "tender_number", "lot_number", "deadline", "city", "budget") if fields.get(field) not in (None, "") and lot.get(field) in (None, "")}
                        merged=merge_specs(lot,result.get('draft',{}).get('requirements',''))
                        if source.get('notices',[])!=lot.get('document_warnings',[]):
                            changes['document_warnings']=source.get('notices',[])
                        for field,value in merged.items():
                            if lot.get(field)!=value:
                                changes[field]=value
                        query=refine_query(lot['query'],lot['title'],source['text'])
                        if query!=lot['query']:
                            changes['query']=query
                        if changes:
                            lot = {**lot, **validate_lot({**lot, **changes})}
                            if 'document_warnings' in changes:
                                lot['document_warnings']=changes['document_warnings']
                            self.app.store.save_lot(lot)
                            task["lot_hash"] = lot_fingerprint(lot)
                            self.db.event("lot", key, "Заполнены пустые поля по явным подписям документа: " + ", ".join(changes))
                        access=self.access(lot)
                        if access['blocked']:
                            task.update(state='needs_review',message=access['message'])
                        else:
                            task.update(stage="suppliers", message="Требования извлечены. Ищем поставщиков")
            elif stage == "suppliers":
                self.check_access(lot)
                if self.settings().get("discover_suppliers"):
                    review = self.db.get("review", key, {})
                    query = (review.get("search_queries") or [lot.get("model") or lot["query"]])[0]
                    result = supplier_discovery(query, list(SUPPLIER_KINDS), self.db.secret("search_key"), self.app.searcher.network, self.db.list("supplier"), self.db.list("award", 10000))
                    # Structured product cards on manufacturer/dealer sites join the same strict matcher.
                    from .parsers import parse_html
                    from .relevance import select_candidates
                    found_products = []
                    for candidate in [x for x in result["results"] if x.get("origin") in ('Веб-поиск','Ваша база')][:3]:
                        if not candidate.get("url") or self.stop.is_set():
                            continue
                        try:
                            body, final = self.app.searcher.network.get(candidate["url"])
                            cards, _ = parse_html(body, final, candidate["name"])
                            found_products.extend(select_candidates(cards, lot["query"], lot.get("model", "")))
                        except Exception:
                            continue
                    self.app.store.import_products("Поставщики лота " + key, found_products)
                    result["product_count"] = len(found_products)
                    self.db.put("discovery", {"id": key, **result})
                task.update(stage="search", message="Ищем товары и проверяем характеристики")
            elif stage == "search":
                job = self.app.get(task.get("job_id", "")) if task.get("job_id") else None
                # Old running jobs have no live worker after an application restart.
                if not job or (job["state"] == "running" and job["id"] not in self.app.jobs):
                    inputs = self.db.get("case", key, {"id": key})
                    links = inputs.get("product_links", "")
                    job = self.app.start({**lot, "lot_id": key, "sources": self.settings().get("sources", []), "links": links, "use_catalog": True, "demo": False})
                    task["job_id"] = job["id"]
                    self.db.put("case", {**inputs, "job_id": job["id"]})
                elif job["state"] == "done":
                    task.update(stage="evaluation", message="Подбор завершён. Рассчитываем экономику и готовим документы")
                elif job["state"] in ("error", "cancelled"):
                    task.pop("job_id", None)
                    raise ValueError("Поиск не завершён. Можно повторить подготовку")
                task["next_at"] = time.time() + 3
            elif stage == "evaluation":
                context = self.context(key)
                if not context["inputs"].get("product_id") and context["report"]["selected"] and context["report"]["selected"]["product"]["eligible"] and not context["report"]["failures"]:
                    self.db.put("case", {**context["inputs"], "product_id": context["report"]["selected"]["product"]["id"]})
                    context = self.context(key)
                self.db.put("assessment", {"id": key, **context["report"]})
                from .bidpack import build_pack
                raw = build_pack(context, self.profile(), self.db)
                record = self.db.document(raw, "TenderScout-draft.zip", "", key, generated=True)
                task.update(stage="complete", state="done", message="Подготовлен черновик. Проверьте нерешённые вопросы и подпишите заявку на площадке", pack_id=record["id"])
                self.notify("prepared-" + task["id"], "Подготовка лота завершена", lot["title"], key)
                self.queue_notifications(context)
        elif kind == "send":
            from .delivery import send_outbox
            result = send_outbox(self, key)
            task.update(state="done" if result else "needs_review", message="Отправка завершена" if result else "Проверьте результат отправки")
        else:
            raise ValueError("Неизвестная задача")

    def loop(self):
        last_schedule = 0
        while not self.stop.is_set():
            try:
                if self.maintenance_pause.is_set():
                    self.stop.wait(1)
                    continue
                if time.time() - last_schedule > 30:
                    last_schedule = time.time()
                    if (Path(self.app.data_dir)/'pending-restore.json').exists():
                        self.stop.wait(1)
                        continue
                    for supplier in self.db.list('supplier'):
                        if supplier.get('auto_prices') and supplier.get('price_url') and time.time()-supplier.get('last_prices_at',0)>3600:
                            self.db.put('supplier',{**supplier,'last_prices_at':time.time()})
                            self.queue('supplier_prices',supplier['id'])
                    backup=self.db.get('maintenance','backup',{})
                    if time.time()-backup.get('last_at',0)>86400 and not any(t.get('state') in ('queued','running') for t in self.db.list('task')):
                        from .maintenance import create
                        try:create(self,automatic=True)
                        except Exception as exc:self.db.put('maintenance',{'id':'backup','last_at':time.time()-82800,'error':str(exc)[:250]})
                    for run in self.db.list('hunt',100):
                        spec=run.get('spec',{})
                        if spec.get('scheduled') and run.get('state') not in ('queued','running') and not spec.get('watch') and time.time()-run.get('last_run_epoch',0)>=max(15,spec.get('interval_minutes',autosearch.INTERVAL))*60:
                            autosearch.create(self,{**spec,'id':run['id']},auto=True)
                    for rule in self.db.list('rule'):
                        last=self.db.get('hunt','watch-'+rule['id'],{})
                        if rule.get('enabled') and last.get('state') not in ('queued','running') and time.time()-last.get('last_run_epoch',0)>=autosearch.INTERVAL*60:
                            autosearch.watch(self,rule)
                    for message in self.db.list('outbox'):
                        if message.get('state')=='pending':
                            self.queue('send',message['id'])
                    for feed in self.db.list("feed"):
                        if feed.get("enabled") and time.time() - float(feed.get("last_run_epoch", 0)) >= max(5, int(feed.get("interval_minutes", 30))) * 60:
                            self.queue("feed", feed["id"])
                    for lot in self.app.store.lots():
                        inputs = self.db.get("case", lot["id"], {})
                        if inputs.get("monitor") and lot.get("source_url") and time.time() - inputs.get("last_monitor", 0) > 1800:
                            self.queue("monitor", lot["id"])
                        end = parse_date(lot.get("deadline"))
                        if end and 0 < (end - datetime.now(timezone.utc)).total_seconds() <= 24 * 3600 and lot.get("status") != "archive":
                            self.notify("deadline-" + lot["id"] + str(lot["deadline"]), "До окончания приёма заявок меньше суток", lot["title"], lot["id"])
                            self.push(["deadline", lot["id"], lot["deadline"]], "До окончания приёма заявок меньше суток", lot)
                tasks = [t for t in self.db.list("task") if t.get("state") in ("queued", "running") and t.get("next_at", 0) <= time.time()]
                # A search the person is waiting for goes before the ones that repeat by themselves.
                tasks.sort(key=lambda t: (str(t.get("target", "")).startswith("watch-"), t["created_at"]))
                if tasks:
                    task = tasks[0]
                    task["state"] = "running"
                    self.db.put("task", task)
                    try:
                        previous_stage = task["stage"]
                        self.task_step(task)
                        if previous_stage != task["stage"]:
                            task["attempts"] = 0
                            self.db.event("task", task["id"], task["message"])
                    except Exception as exc:
                        task["attempts"] += 1
                        task.update(state="error" if task["attempts"] >= 3 else "queued", next_at=time.time() + 30 * task["attempts"], message=str(exc)[:500] if isinstance(exc, ValueError) else "Ошибка обработки; проверьте подключение и исходные данные")
                        self.db.event("task", task["id"], task["message"])
                        if task['kind']=='hunt' and task['state']=='error':
                            run=self.db.get('hunt',task['target'])
                            if run:self.db.put('hunt',{**run,'state':'error'})
                    current = self.db.get("task", task["id"], {})
                    if current.get("state") != "cancelled":
                        self.db.put("task", task)
            except Exception:
                # Keep the scheduler alive; never write credentials or remote response bodies to logs.
                if self.stop.is_set():
                    return
                try:
                    self.db.event("worker", "main", "Фоновая операция не выполнена; проверьте очередь и настройки")
                except Exception:
                    return
            self.stop.wait(1)

    def queue_notifications(self, context):
        from .delivery import enqueue_notifications
        enqueue_notifications(self, context)
