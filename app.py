"""Local app. The EXE bundles the optional browser and PDF extraction dependencies."""
import argparse
import base64
import copy
import csv
import io
import json
import logging
import mimetypes
import secrets
import socket
import sys
import threading
import uuid
import webbrowser
import zipfile
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from tender import demo
from tender.excel import TEMPLATE_ROWS, export_job, import_xlsx, workbook
from tender.matching import rank, validate_request
from tender.parsers import now, parse_csv, parse_html, parse_yml
from tender.sources import SOURCES, Searcher, relevant
from tender.relevance import select_candidates
from tender.ranking import annotate, similar
from tender.storage import Store
from tender.procurement import PORTALS, draft_from_text, read_document, lot_report, preview_url, validate_lot
from tender.runtime import APP_ID, VERSION, clear_runtime, existing_url, health, save_runtime
from tender.browser_import import parse_browser_capture
from tender.workspace import Workspace
from tender import workspace_api
from tender.accounts import Accounts, TooMany, COOKIE, OAUTH_COOKIE, SESSION_DAYS

LOT_SEARCH_KEYS = ("query", "model", "quantity", "unit", "budget", "budget_vat", "city", "requirements")

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
RUN_ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else ROOT


class Application:
    def __init__(self, data_dir):
        self.data_dir = data_dir.resolve()
        self.root_dir = self.data_dir  # differs only for a second and later account
        self.email = ""
        self.instance = uuid.uuid4().hex
        self.startup_notice = ""
        data_dir.mkdir(parents=True, exist_ok=True)
        self.store = Store(data_dir / "tenders.sqlite3")
        self.token = secrets.token_urlsafe(32)
        self.jobs = {}
        self.events = {}
        self.lock = threading.Lock()
        self.searcher = Searcher()
        self.workspace = Workspace(self)

    @property
    def owner(self):
        """The first account opened the server and keeps its connections."""
        return self.data_dir == self.root_dir

    def server_settings(self):
        from tender import server
        return server.settings(self.root_dir)

    def start(self, payload):
        if self.workspace.maintenance_pause.is_set():raise ValueError('Сначала завершите восстановление или обновление программы')
        request = validate_request(payload)
        if request["demo"]:
            request = dict(demo.DEMO_REQUEST)
        elif payload.get("lot_id"):
            lot = self.store.lot(str(payload["lot_id"]))
            if not lot:
                raise ValueError("Карточка лота не найдена")
            self.workspace.check_access(lot)
            request["purpose_text"]=lot.get("raw_spec","")[:8000]
            request["lot_id"] = lot["id"]
            request["lot_title"] = lot["title"]
            request["lot_context"] = {k: v for k, v in lot.items() if k not in ("selection", "raw_spec")}
            request['lot_context']['has_spec'] = bool(lot.get('raw_spec'))
        if not request["sources"] and not request["links"] and not request["use_catalog"] and not request["demo"]:
            raise ValueError("Выберите источник, добавьте ссылки или включите прайс-листы")
        known = {s["id"] for s in SOURCES}
        if any(s not in known for s in request["sources"]):
            raise ValueError("Неизвестный источник поиска")
        if payload.get('merge_job_id') and request['use_catalog'] and not request['sources'] and not request['demo']:
            previous=self.get(str(payload['merge_job_id']))
            if not previous or previous['state']!='done' or previous['request'].get('demo') or any(request.get(k)!=previous['request'].get(k) for k in (*LOT_SEARCH_KEYS,'lot_id')):
                raise ValueError('Поиск изменился. Повторите подбор с новым прайсом.')
            request['merge_job_id']=previous['id']
        job_id = uuid.uuid4().hex
        with self.lock:
            if (sum(j["state"] == "running" and not self.events[j["id"]].is_set() for j in self.jobs.values()) >= 2
                    or sum(j["state"] == "running" for j in self.jobs.values()) >= 4):
                raise ValueError("Уже выполняются два поиска. Дождитесь завершения.")
            job = {"id": job_id, "app_version": VERSION, "state": "running", "created_at": now(), "request": request, "products": [], "sources": [], "error": None,
                   "total_sources": len(request["sources"]) + len(request["links"].splitlines())}
            self.jobs[job_id] = job
            self.events[job_id] = threading.Event()
            self.store.save(copy.deepcopy(job))
        threading.Thread(target=self.run, args=(job_id,), daemon=True).start()
        return {"id": job_id}

    def run(self, job_id):
        with self.lock:
            job = self.jobs[job_id]
            request = job["request"]
            event = self.events[job_id]
        try:
            records = []
            if request["demo"]:
                records = demo.products()
            else:
                if request["use_catalog"]:
                    if request.get('merge_job_id'):
                        base=self.get(request['merge_job_id'])
                        if base:
                            records.extend(p for p in base['products'] if p.get('origin')=='web')
                            job['sources']=base['sources']
                            job['total_sources']=base['total_sources']
                            request['previous_sources']=base['request'].get('previous_sources') or base['request'].get('sources',[])
                    catalog = self.store.catalog()
                    own = select_candidates(catalog, request["query"], request["model"])
                    if not request["model"]:
                        chosen = {p["id"] for p in own}
                        own += similar([p for p in catalog if p["id"] not in chosen], request["query"], self.workspace.matcher.vectors)
                    records.extend(own)
                def progress(status):
                    with self.lock:
                        job["sources"].append(status)
                def received(found):
                    records.extend(found)
                    partial = rank(annotate(list({p["id"]: p for p in records}.values()), request, self.workspace.matcher.vectors), request)
                    with self.lock:
                        job["products"] = partial
                if records:
                    received([])
                self.searcher.search(request, progress, event, received)
            products = rank(annotate(list({p["id"]: p for p in records}.values()), request, self.workspace.matcher.vectors), request)
            with self.lock:
                saved=copy.deepcopy(job)
                saved.update(products=products,state="cancelled" if event.is_set() else "done",finished_at=now())
            self.store.save(saved)
            from tender.identity import observe
            observe(self.workspace, products, job_id)
            if request.get("lot_id") and saved['state']=='done':
                lot = self.store.lot(request["lot_id"])
                if lot and all(lot.get(k) == request.get(k) for k in LOT_SEARCH_KEYS):
                    saved_case=self.workspace.db.get('case',lot['id'])
                    if saved_case and saved_case.get('job_id') and saved_case.get('job_id')!=job_id:
                        self.workspace.db.put('case',{**saved_case,'job_id':job_id,'confirmation':{},'condition_answers':{}})
                    lot["last_job_id"] = job_id
                    self.store.save_lot(lot)
            # Publish completion only after the lot, history and its decision inputs agree.
            with self.lock:
                job.update(saved)
        except Exception:
            logging.exception("Search job failed")
            with self.lock:
                job.update(state="error", error="Не удалось завершить поиск. Подробности в data/app.log.")
                saved = copy.deepcopy(job)
            self.store.save(saved)
        finally:
            with self.lock:
                self.events.pop(job_id, None)
                completed = [k for k, j in self.jobs.items() if j["state"] != "running"]
                for key in completed[:-30]:
                    self.jobs.pop(key, None)

    def get(self, job_id):
        with self.lock:
            job = copy.deepcopy(self.jobs.get(job_id))
        job=job or self.store.get(job_id)
        if job and job.get('state')=='done' and job.get('products'):
            job['products']=rank(job['products'],{'currency':'KZT',**job['request']})
        return job


class SignInRequired(Exception):
    pass


class Handler(BaseHTTPRequestHandler):
    server_version = "TenderScoutKZ/" + VERSION

    def log_message(self, fmt, *args):
        # Do not log links, queries, product data or tokens.
        pass

    @property
    def app(self):
        """The workspace of this request: the only one in classic mode, otherwise the signed-in account's."""
        accounts = self.server.accounts
        if not accounts:
            return self.server.app
        if self.__dict__.get("account_app") is None:
            user = accounts.user(self.cookie(COOKIE))
            if not user:
                raise SignInRequired
            self.account_app = accounts.app(user)
        return self.account_app

    def cookie_name(self, name):
        # Cookies ignore the port, so two copies with different data folders must not share one.
        return name + "_" + self.server.accounts.mark

    def cookie(self, name):
        try:
            found = SimpleCookie(self.headers.get("Cookie", "")).get(self.cookie_name(name))
        except CookieError:
            return ""
        return found.value if found else ""

    def set_cookie(self, name, value, seconds):
        return ("Set-Cookie", f"{self.cookie_name(name)}={value}; Path=/; Max-Age={seconds}; HttpOnly; SameSite=Lax")

    def redirect(self, url, *headers):
        self.send(b"", 302, "text/plain; charset=utf-8", headers=(("Location", url), *headers))

    def auth_get(self, path, args):
        accounts = self.server.accounts
        if path == "/api/auth/state":
            user = accounts.user(self.cookie(COOKIE))
            self.send({"token": accounts.token, "version": VERSION, "startup_notice": accounts.startup_notice,
                       "user": {"email": user["email"], "id": user["id"][:12]} if user else None, **accounts.features()})
        elif path == "/api/auth/google":
            url, state = accounts.google_start(self.headers["Host"])
            self.redirect(url, self.set_cookie(OAUTH_COOKIE, state, 600))
        elif path == "/api/auth/google/callback":
            try:
                user = accounts.google_finish(args.get("state", [""])[0], self.cookie(OAUTH_COOKIE), args.get("code", [""])[0])
            except (ValueError, KeyError, IndexError, TypeError, OSError) as exc:
                if not type(exc) is ValueError:
                    logging.exception("Google sign-in failed")
                accounts.last_error = str(exc) if type(exc) is ValueError else "Google сейчас не отвечает. Попробуйте ещё раз или войдите по почте"
                self.redirect("/#login?google=error", self.set_cookie(OAUTH_COOKIE, "", 0))
                return
            self.redirect("/#lots", self.set_cookie(COOKIE, accounts.open_session(user), SESSION_DAYS * 86400), self.set_cookie(OAUTH_COOKIE, "", 0))
        elif path == "/api/auth/error":
            message, accounts.last_error = accounts.last_error, ""
            self.send({"error": message})
        else:
            self.send({"error": "Не найдено"}, 404)

    def auth_post(self, path, payload):
        accounts = self.server.accounts
        action = path[len("/api/auth/"):]
        if action == "logout":
            accounts.close_session(self.cookie(COOKIE))
            self.send({"ok": True}, headers=(self.set_cookie(COOKIE, "", 0),))
        elif action in ("login", "register", "reset"):
            user = getattr(accounts, action)(payload)
            accounts.app(user)
            accounts.close_session(self.cookie(COOKIE))
            self.send({"user": {"email": user["email"]}}, headers=(self.set_cookie(COOKIE, accounts.open_session(user), SESSION_DAYS * 86400),))
        elif action == "forgot":
            self.send(accounts.forgot(payload))
        else:
            self.send({"error": "Не найдено"}, 404)

    def send(self, payload, status=200, content_type="application/json; charset=utf-8", filename=None, headers=(), cache="no-store"):
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8") if isinstance(payload, (dict, list)) else payload
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: https:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def check_host(self):
        allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if self.headers.get("Host") not in allowed:
            self.send({"error": "Недопустимый адрес сервера"}, 403)
            return False
        return True

    def do_GET(self):
        if not self.check_host():
            return
        try:
            path = urlsplit(self.path).path
            args = parse_qs(urlsplit(self.path).query)
            if path == "/api/health":
                active = 0
                for app in self.server.apps():
                    with app.lock:
                        active += sum(j["state"] == "running" for j in app.jobs.values())
                self.send({"app": APP_ID, "version": VERSION, "instance": self.server.owner.instance,
                           "data_dir": str(self.server.owner.data_dir), "active_jobs": active})
            elif self.server.accounts and path.startswith("/api/auth/"):
                self.auth_get(path, args)
            elif path == "/api/config" and self.server.accounts and not self.server.accounts.user(self.cookie(COOKIE)):
                # Enough to sign in or to close the program, no workspace data.
                accounts = self.server.accounts
                self.send({"token": accounts.token, "version": VERSION, "startup_notice": accounts.startup_notice, "account": False})
            elif path.startswith("/api/work/"):
                result, content_type, filename = workspace_api.get(self.app.workspace, path[len("/api/work/"):], args)
                self.send(result, content_type=content_type or "application/json; charset=utf-8", filename=filename)
            elif path == "/api/config":
                self.send({"token": self.app.token, "version": VERSION, "startup_notice": self.server.owner.startup_notice,
                           "sources": SOURCES, "catalog": self.app.store.batches(), "demo": demo.DEMO_REQUEST, "portals": PORTALS})
            elif path == "/api/history":
                self.send(self.app.store.history())
            elif path == "/api/catalog":
                self.send(self.app.store.batches())
            elif path == "/api/lots":
                self.send(self.app.store.lots())
            elif path == "/api/lot-export":
                lot = self.app.store.lot(args.get("id", [""])[0])
                if not lot:
                    self.send({"error": "Лот не найден"}, 404)
                    return
                self.send(lot_report(lot), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename="TenderScout-lot.xlsx")
            elif path.startswith("/api/jobs/"):
                job = self.app.get(path.rsplit("/", 1)[-1])
                self.send(job if job else {"error": "Поиск не найден"}, 200 if job else 404)
            elif path == "/api/export":
                job = self.app.get(args.get("id", [""])[0])
                if not job:
                    self.send({"error": "Поиск не найден"}, 404)
                    return
                self.send(export_job(job), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename="TenderScout-report.xlsx")
            elif path == "/api/template":
                self.send(workbook([("Прайс", TEMPLATE_ROWS)]), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename="TenderScout-price-template.xlsx")
            elif path == "/api/browser-helper":
                buffer = io.BytesIO()
                with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                    for name in ("manifest.json", "collector.js", "popup.html", "popup.css", "popup.js", "README.txt"):
                        archive.write(ROOT / "browser_helper" / name, "BrowserHelper/" + name)
                self.send(buffer.getvalue(), content_type="application/zip", filename="TenderScout-BrowserHelper.zip")
            else:
                files = {"/": "index.html", "/index.html": "index.html", "/app.js": "app.js", "/intake.js": "intake.js", "/styles.css": "styles.css", "/favicon.svg": "favicon.svg", "/workspace": "workspace.html", "/workspace.js": "workspace.js", "/workspace.css": "workspace.css", "/proposal.css": "proposal.css"}
                files.update({'/workspace_plus.js':'workspace_plus.js','/workspace_plus.css':'workspace_plus.css'})
                files.update({'/unified.js':'unified.js','/unified.css':'unified.css'})
                files.update({'/evidence':'evidence.html','/evidence.js':'evidence.js'})
                if self.server.accounts:
                    files.update({name: "ui/index.html" for name in ("/", "/index.html", "/workspace")})
                if path.startswith("/ui/"):
                    files.update({"/ui/" + p.relative_to(ROOT / "static" / "ui").as_posix(): p.relative_to(ROOT / "static").as_posix()
                                  for p in (ROOT / "static" / "ui").rglob("*") if p.is_file()})
                if path not in files:
                    self.send({"error": "Не найдено"}, 404)
                    return
                file = ROOT / "static" / files[path]
                mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                if file.suffix == ".js":
                    mime = "text/javascript"
                if file.suffix in (".woff2", ".png"):
                    self.send(file.read_bytes(), content_type="font/woff2" if file.suffix == ".woff2" else mime, cache="private, max-age=604800")
                    return
                self.send(file.read_bytes(), content_type=mime + ("; charset=utf-8" if file.suffix != ".svg" else ""))
        except SignInRequired:
            self.send({"error": "Войдите в аккаунт", "auth": True}, 401)
        except ValueError as exc:
            self.send({"error": str(exc)}, 400)
        except Exception:
            logging.exception("GET failed")
            self.send({"error": "Ошибка чтения данных"}, 500)

    def do_POST(self):
        if not self.check_host():
            return
        origin = self.headers.get("Origin")
        allowed = {f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"}
        accounts = self.server.accounts
        path = urlsplit(self.path).path
        signed_out = False
        try:
            auth_route = bool(accounts) and path.startswith("/api/auth/")
            tokens = [accounts.token] if accounts and (auth_route or path == "/api/shutdown") else []
            if not auth_route and (not accounts or accounts.user(self.cookie(COOKIE))):
                tokens.append(self.app.token)
            elif not tokens:
                signed_out = True
        except Exception:
            logging.exception("Workspace did not open")
            tokens = []
        sent = self.headers.get("X-App-Token", "").encode("utf-8", "replace")
        if (origin and origin not in allowed) or not any(secrets.compare_digest(sent, t.encode()) for t in tokens):
            # Drain a bounded request before replying: closing with unread bytes can
            # reset the connection on Windows and hide the useful 403 response.
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if 0 < length <= 10 * 1024 * 1024:
                    self.connection.settimeout(2)
                    self.rfile.read(length)
            except (ValueError, OSError):
                pass
            self.send({"error": "Войдите в аккаунт", "auth": True} if signed_out else {"error": "Обновите страницу программы"}, 401 if signed_out else 403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 10 * 1024 * 1024:
                raise ValueError("Размер запроса должен быть не более 10 МБ")
            self.connection.settimeout(15)
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Ожидался объект JSON")
            if auth_route:
                self.auth_post(path, payload)
                return
            if path!='/api/shutdown' and (self.app.data_dir/'pending-restore.json').exists():
                raise ValueError('Подготовлено восстановление. Закройте программу кнопкой «Выход» и запустите её снова.')
            if path.startswith("/api/work/"):
                self.send(workspace_api.post(self.app.workspace, path[len("/api/work/"):], payload))
            elif path == "/api/search":
                self.send(self.app.start(payload), 202)
            elif path == "/api/lots/save":
                lot = validate_lot(payload)
                previous = self.app.store.lot(lot["id"])
                if previous and previous.get('source_url')==lot.get('source_url'):
                    for key in ('conditions','attachments','auto_specs'):
                        if key not in payload and key in previous:
                            lot[key]=previous[key]
                self.app.workspace.apply_attachments(lot)
                if previous and all(previous.get(k) == lot.get(k) for k in LOT_SEARCH_KEYS):
                    for key in ("selection", "last_job_id"):
                        if key in previous:
                            lot[key] = previous[key]
                lot["created_at"] = previous.get("created_at", now()) if previous else now()
                self.app.store.save_lot(lot)
                self.app.workspace.attach_documents(lot)
                self.send(lot)
            elif path == "/api/lots/delete":
                self.app.store.delete_lot(str(payload.get("id", "")))
                self.send({"ok": True})
            elif path == "/api/lots/choose":
                lot = self.app.store.lot(str(payload.get("lot_id", "")))
                job = self.app.get(str(payload.get("job_id", "")))
                if not lot or not job or job["request"].get("lot_id") != lot["id"]:
                    raise ValueError("Этот поиск не относится к выбранному лоту")
                if not all(lot.get(k) == job["request"].get(k) for k in LOT_SEARCH_KEYS):
                    raise ValueError("Условия поиска отличаются от карточки лота. Сохраните новые условия в лоте и повторите поиск.")
                self.app.workspace.check_access(lot)
                product = next((p for p in job["products"] if p["id"] == payload.get("product_id")), None)
                if not product or product.get("demo"):
                    raise ValueError("Предложение не найдено")
                from tender.matching import evaluate
                problem=evaluate(product,job['request'])['blocked_reason']
                if problem:
                    raise ValueError(problem)
                lot["selection"] = {"job_id": job["id"], "product": product, "chosen_at": now()}
                work=self.app.workspace
                case=work.db.get('case',lot['id'],{'id':lot['id']})
                work.db.put('case',{**case,'job_id':job['id'],'product_id':product['id']})
                lot["updated_at"] = now()
                self.app.store.save_lot(lot)
                self.send(lot)
            elif path == "/api/spec/extract":
                if payload.get("data"):
                    raw = base64.b64decode(payload["data"], validate=True)
                    report = read_document(raw, str(payload.get("filename", "spec.txt")))
                    draft = draft_from_text(report['text'])
                    draft['extraction'] = {k:v for k,v in report.items() if k != 'text'}
                    original = self.app.workspace.db.document(raw, str(payload.get("filename", "spec.txt")), report["text"])
                    draft["document_id"] = original["id"]
                else:
                    draft = draft_from_text(payload.get('text', ''))
                self.send(draft)
            elif path == "/api/tender/preview":
                self.send(preview_url(str(payload.get("url", "")), self.app.searcher.network))
            elif path == "/api/cancel":
                with self.app.lock:
                    event = self.app.events.get(str(payload.get("id", "")))
                    if event:
                        event.set()
                self.send({"ok": True})
            elif path == "/api/import":
                filename = Path(str(payload.get("filename", "prices.csv"))).name[:180]
                try:
                    raw = base64.b64decode(payload.get("data", ""), validate=True)
                except ValueError:
                    raise ValueError("Не удалось прочитать загруженный файл")
                if len(raw) > 6 * 1024 * 1024:
                    raise ValueError("Прайс-лист должен быть не больше 6 МБ")
                suffix = Path(filename).suffix.lower()
                if suffix == ".xlsx":
                    records, warnings = import_xlsx(raw, filename)
                else:
                    try:
                        text = raw.decode("utf-8-sig")
                    except UnicodeDecodeError:
                        text = raw.decode("cp1251")
                    if suffix in (".xml", ".yml"):
                        records, warnings = parse_yml(text, filename)
                    elif suffix in (".html", ".htm"):
                        records, _ = parse_html(text, "", filename)
                        warnings = ["Карточки из сохранённой страницы: подтвердите актуальность цены и наличие."]
                        for p in records:
                            p["origin"] = "catalog"
                        if not records:
                            raise ValueError("В HTML не найдены структурированные данные товара")
                    elif suffix in (".csv", ".tsv"):
                        records, warnings = parse_csv(text, filename)
                    elif suffix == ".json":
                        from tender.vendor_data import parse_feed
                        data=json.loads(text)
                        if isinstance(data,dict) and str(data.get("format","")).startswith("tenderscout-browser"):
                            records,warnings=parse_browser_capture(text)
                        else:
                            records,warnings=parse_feed(text,filename)
                    else:
                        raise ValueError("Поддерживаются XLSX, CSV, TSV, XML/YML, HTML и JSON браузерного помощника")
                from tender.inventory import warnings_for
                warnings=list(dict.fromkeys(warnings+warnings_for(records)))
                self.app.store.import_products(filename, records)
                from tender.identity import observe
                observe(self.app.workspace,records,'import-'+filename)
                self.send({"count": len(records), "warnings": warnings, "batches": self.app.store.batches()})
            elif path == "/api/catalog/delete":
                self.app.store.delete_batch(str(payload.get("name", "")))
                self.send({"ok": True, "batches": self.app.store.batches()})
            elif path == "/api/shutdown":
                self.send({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                self.send({"error": "Не найдено"}, 404)
        except TooMany as exc:
            self.send({"error": str(exc)}, 429)
        except (ValueError, TypeError, UnicodeError) as exc:
            self.send({"error": str(exc)}, 400)
        except Exception:
            logging.exception("POST failed")
            self.send({"error": "Не удалось выполнить действие. Подробности в data/app.log."}, 500)


class LocalHTTPServer(ThreadingHTTPServer):
    # On Windows reuse would let another program share the port; elsewhere it only skips the wait after a restart.
    allow_reuse_address = sys.platform != "win32"

    accounts = None
    app = None

    @property
    def owner(self):
        return self.accounts or self.app

    def apps(self):
        return self.accounts.running() if self.accounts else [self.app] if self.app else []

    def server_close(self):
        for app in self.apps():
            app.workspace.stop.set()
        for app in self.apps():
            worker = app.workspace.worker
            if worker and worker is not threading.current_thread():
                worker.join(timeout=3)
        super().server_close()

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(port, data_dir, accounts=False):
    """accounts=False keeps the single classic workspace that the original checks and tools use."""
    server = LocalHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    if accounts:
        server.accounts = Accounts(data_dir, Application)
        server.accounts.start_all()
        return server
    server.app = Application(Path(data_dir))
    server.app.workspace.start_worker()
    return server


def main():
    parser = argparse.ArgumentParser(description="TenderScout KZ — подбор товаров для тендеров")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--data-dir", type=Path, default=RUN_ROOT / "data")
    parser.add_argument("--classic", action="store_true", help="прежний интерфейс без аккаунтов, для старых проверок")
    args = parser.parse_args()
    args.data_dir = args.data_dir.resolve()
    args.data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=args.data_dir / "app.log", level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
    if args.classic and Accounts.registered(args.data_dir):
        parser.error("В этой папке уже есть аккаунты. Прежний интерфейс открыл бы данные без пароля, запустите программу без --classic")
    existing = existing_url(args.data_dir, args.port)
    if existing:
        if not args.no_browser:
            webbrowser.open(existing.rstrip("/") + "/workspace")
        return
    from tender.maintenance import apply_pending
    if (args.data_dir/'pending-restore.json').exists():
        runtime=args.data_dir/'runtime.json'
        if runtime.exists():
            saved=json.loads(runtime.read_text(encoding='utf-8'))
            other=health(saved.get('port'))
            if other and Path(other.get('data_dir','')).resolve()==args.data_dir:
                raise ValueError('Закройте другую копию программы перед восстановлением данных')
    apply_pending(args.data_dir)
    try:
        server = make_server(args.port, args.data_dir, accounts=not args.classic)
    except OSError:
        # A different version or a different portable data folder must get its own server.
        existing = existing_url(args.data_dir, args.port)
        if existing:
            if not args.no_browser:
                webbrowser.open(existing.rstrip("/") + "/workspace")
            return
        previous = health(args.port)
        server = make_server(0, args.data_dir, accounts=not args.classic)
        if previous:
            server.owner.startup_notice = f"Открыта версия {VERSION}. Другая копия программы ({previous.get('version', 'неизвестная версия')}) уже работает; эта версия запущена отдельно."
    save_runtime(args.data_dir, server.server_port, server.owner.instance)
    url = f"http://127.0.0.1:{server.server_port}"
    if sys.stdout:
        print(f"TenderScout KZ: {url}\nStop: Ctrl+C or the Exit button in the app.", flush=True)
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url + "/workspace")).start()
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        for app in server.apps():
            app.workspace.stop.set()
            with app.lock:
                for event in app.events.values():
                    event.set()
        server.server_close()
        clear_runtime(args.data_dir, server.owner.instance)


if __name__ == "__main__":
    main()
