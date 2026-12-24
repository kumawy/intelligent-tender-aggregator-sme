"""Explicit, bounded integrations. Credentials never follow redirects."""
import csv
import http.client
import io
import json
import re
import socket
import ssl
import xml.etree.ElementTree as ET
from urllib.parse import quote, urlencode, urljoin, urlsplit, urlunsplit, parse_qs
from .network import public_address, FetchError, Network
from .parsers import safe_link, now
from .procurement import TenderPage
from .workstore import digest
from . import directories


def request_json(url, payload=None, token="", headers=None, local_ai=False, timeout=30, allow_not_found=False, raw_file=False):
    p = urlsplit(url)
    if p.username or p.password or p.fragment:
        raise ValueError("В адресе подключения не должно быть логина, пароля или фрагмента")
    if local_ai and p.hostname in ("127.0.0.1", "localhost") and p.scheme == "http" and p.port in (11434, 1234, 8000):
        host, port, ip = p.hostname, p.port, "127.0.0.1"
    else:
        if p.scheme != "https":
            raise ValueError("Для внешнего подключения нужен HTTPS")
        host, port, ip = public_address(url)
    connection = (http.client.HTTPSConnection if p.scheme == "https" else http.client.HTTPConnection)(host, port, timeout=timeout)
    connection._create_connection = lambda address, timeout=timeout, source_address=None, **kw: socket.create_connection((ip, port), timeout, source_address)
    path = urlunsplit(("", "", quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~"), quote(p.query, safe="%=&/:?+@,;-._~"), ""))
    h = {"Accept": "application/json", "Accept-Encoding": "identity", "User-Agent": "TenderScoutKZ/2.0"}
    if token:
        h["Authorization"] = "Bearer " + token
    if headers:
        h.update(headers)
    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        h["Content-Type"] = "application/json; charset=utf-8"
    try:
        connection.request("POST" if body is not None else "GET", path, body=body, headers=h)
        response = connection.getresponse()
        if response.status >= 300 and not (allow_not_found and response.status == 404):
            # Do not include remote bodies or URLs: they can contain secrets.
            raise ValueError(f"Подключение вернуло HTTP {response.status}; проверьте адрес, доступ и лимиты")
        raw = response.read(6 * 1024 * 1024 + 1)
        if len(raw) > 6 * 1024 * 1024:
            raise ValueError("Ответ подключения больше 6 МБ")
        if raw_file:
            return raw
        result = json.loads(raw)
        if response.status == 404:
            if not isinstance(result, dict):
                raise ValueError("Сервис вернул неожиданный ответ")
            result["_http_status"] = 404
        return result
    except (OSError, http.client.HTTPException, ssl.SSLError):
        raise ValueError("Подключение не ответило. Проверьте сеть и настройки сервиса") from None
    except (UnicodeError, json.JSONDecodeError):
        raise ValueError("Подключение вернуло не JSON") from None
    finally:
        connection.close()


def _search_web(query, key="", network=None):
    query = str(query).strip()[:400]
    if not query:
        return [], []
    if key:
        data = request_json("https://google.serper.dev/search", {"q": query, "gl": "kz", "hl": "ru", "num": 10}, headers={"X-API-KEY": key})
        results = [{"title": str(r.get("title", ""))[:300], "url": safe_link(r.get("link", "")), "snippet": str(r.get("snippet", ""))[:1200]} for r in data.get("organic", [])[:10] if safe_link(r.get("link", ""))]
        return relevant_pages(query, results), []
    network = network or Network()
    errors = []
    try:
        body, final = network.get("https://www.bing.com/search?format=rss&setlang=ru&cc=kz&q=" + quote(query))
        if "<!DOCTYPE" in body.upper() or "<!ENTITY" in body.upper():
            raise ValueError("Поисковик вернул страницу вместо RSS")
        root = ET.fromstring(body)
        results = [{"title": item.findtext("title", ""), "url": safe_link(item.findtext("link", "")), "snippet": item.findtext("description", "")[:1200]} for item in root.findall(".//item")[:10]]
        results = relevant_pages(query, [r for r in results if r["url"]])
        if results:
            return results, []
    except (FetchError, ValueError, ET.ParseError):
        errors.append("Bing: открытая выдача недоступна")
    try:
        body, final = network.get("https://html.duckduckgo.com/html/?q=" + quote(query))
        if "challenge-form" in body or "anomaly-modal" in body:
            raise ValueError("Проверка пользователя")
        parser = TenderPage()
        parser.feed(body)
        results = []
        for row in parser.links:
            url = urljoin(final, row["url"])
            redirect = parse_qs(urlsplit(url).query).get("uddg")
            if redirect:
                url = redirect[0]
            if safe_link(url) and "duckduckgo.com" not in (urlsplit(url).hostname or "") and row["title"].strip():
                results.append({"title": row["title"].strip()[:300], "url": url, "snippet": ""})
        results = relevant_pages(query, results)
        if results:
            return list({r["url"]: r for r in results}.values())[:10], errors
    except (FetchError, ValueError):
        pass
    return [], errors + ["DuckDuckGo не вернул подходящих открытых страниц"]


def search_web(query,key="",network=None):
    if key:
        try:
            rows,issues=_search_web(query,key,network)
            if rows:return rows,issues
        except (FetchError,ValueError,AttributeError):
            rows,issues=_search_web(query,"",network)
            return rows,["Serper не ответил. Выполнен резервный поиск."]+issues
    return _search_web(query,"",network)


def relevant_pages(query, rows):
    from .relevance import words, stem
    generic = {stem(w) for w in "производитель завод Казахстан официальный дилер дистрибьютор оптом поставщик отраслевая ассоциация выставка каталог участник победитель закупка".split()}
    wanted = [stem(w) for w in words(query) if stem(w) not in generic]
    if not wanted:
        return rows
    result = []
    for row in rows:
        found = {stem(w) for w in words(row["title"] + " " + row.get("snippet", ""))}
        if wanted[0] in found and len(set(wanted) & found) >= min(2, len(set(wanted))):
            result.append(row)
    return result


SUPPLIER_KINDS = {"manufacturer": "Производители и заводы", "dealer": "Дилеры и дистрибьюторы", "wholesale": "Оптовики и B2B", "association": "Ассоциации и выставки", "history": "Участники прошлых закупок"}
SUPPLIER_QUERIES = {"manufacturer": "производитель завод Казахстан", "dealer": "официальный дилер дистрибьютор Казахстан", "wholesale": "оптом поставщик Казахстан", "association": "отраслевая ассоциация выставка каталог участников Казахстан", "history": "поставщик победитель закупки Казахстан"}
RESOURCES = directories.RESOURCES + [
    {"name": "TenderPlus — контрагенты и договоры", "url": "https://tenderplus.kz/", "kind": "history"},
    {"name": "Тендербот — лоты и итоги", "url": "https://tenderbot.kz/lots", "kind": "history"},
    {"name": "Tendrix", "url": "https://tendrix.io/", "kind": "history"},
    {"name": "Satu — магазины и оптовики", "url": "https://satu.kz/", "kind": "wholesale"},
    {"name": "MITWORK GetContract — предложения компаний", "url": "https://getcontract.kz/", "kind": "wholesale"},
    {"name": "Госзакуп — участники и договоры", "url": "https://goszakup.gov.kz/", "kind": "history"},
]


def supplier_discovery(query, kinds, key, network, existing=(), awards=()):
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from .sources import SOURCES
    from .webcatalog import seller_candidates
    kinds=list(dict.fromkeys(k for k in kinds if k in SUPPLIER_KINDS))
    results, notices = [], []
    for row in existing:
        text = " ".join(str(row.get(k, "")) for k in ("name", "categories", "brands", "notes"))
        if not query or any(w.casefold() in text.casefold() for w in query.split()):
            results.append({**row, "origin": "Ваша база", "verification": "saved"})
    checks=[]
    if query.strip() and kinds:
        local=directories.contacts(query,kinds)
        results.extend(local)
        checks.append({'source':'Справочник РК','state':'ok','count':len(local)})
        with ThreadPoolExecutor(max_workers=6) as pool:
            jobs={}
            if set(kinds)&{'manufacturer','dealer','wholesale'}:
                jobs[pool.submit(directories.tenderbot,network,query,kinds)]=('Tenderbot',None)
            if 'wholesale' in kinds:
                jobs[pool.submit(directories.optoviki,network,query)]=('Optoviki.kz',None)
                for source in SOURCES:
                    if source['id'] in ('satu','allbiz'):
                        jobs[pool.submit(seller_candidates,network,source,query)]=(source['name'],None)
            for kind in (kinds if key else ['wholesale' if 'wholesale' in kinds else kinds[0]]):
                search=query+' '+(SUPPLIER_QUERIES[kind] if key or len(kinds)==1 else 'Казахстан поставщик')
                jobs[pool.submit(search_web,search,key,network)]=('Веб-поиск',kind)
            for future in as_completed(jobs):
                name,kind=jobs[future]
                try:
                    if kind:
                        found,errors=future.result()
                        notices.extend(errors)
                        for row in found:
                            results.append({"id": digest(row["url"])[:32], "name": row["title"], "url": row["url"], "notes": row["snippet"],
                                "kind": kind, "verification": "unverified", "origin": name, "found_at": now()})
                    else:
                        found=future.result()
                        results.extend(found)
                    checks.append({'source':name,'count':len(found),'state':'limited' if kind and errors and not found else 'ok'})
                except (ValueError,FetchError,TimeoutError,RecursionError) as exc:
                    notices.append(name+' · '+str(exc)[:180])
                    checks.append({'source':name,'state':'limited','count':0})
    if "history" in kinds:
        for row in awards:
            if row.get("winner") and (not query or any(w.casefold() in str(row.get("title", "")).casefold() for w in query.split())):
                results.append(dict(id=digest([row['winner'],row.get('winner_bin')])[:32],name=row['winner'],
                    bin=row.get('winner_bin',''),url=row.get('url',''),kind='history',verification='unverified',
                    origin='Загруженные итоги',notes=row.get('title','')[:400],found_at=now()))
    from .consolidate import companies
    from .vendor_data import enrich_contacts
    unique=companies(results)
    count=enrich_contacts(network,unique)
    checks.append(dict(source='Открытые контакты',count=count,state='ok' if count else 'empty'))
    return {"results": sorted(unique,key=lambda r:(bool(r.get('broad')),r.get('origin')=='Справочник РК',r['name'].casefold())), "notices": list(dict.fromkeys(notices)),
            "resources": RESOURCES, "query": query, "checks": checks, "note": "Статус производителя, наличие и документы нужно подтвердить у продавца."}


def get_path(data, path):
    for part in str(path).split("."):
        if not part:
            continue
        if not isinstance(data, dict):
            return None
        data = data.get(part)
    return data


def normalize_tender(row, source, mapping=None):
    mapping = mapping or {}
    aliases = {"title": ("title", "name_ru", "name", "Наименование"), "budget": ("budget", "amount", "lot_sum", "sum", "Сумма"),
               "quantity": ("quantity", "count", "Количество"), "unit": ("unit", "Единица"), "enstru": ("enstru", "ktru", "enstru_code", "ЕНСТРУ"),
               "city": ("city", "delivery_place", "region", "Место поставки"), "deadline": ("deadline", "close_date", "end_date", "Окончание"),
               "url": ("url", "source_url", "link", "Ссылка"), "lot_number": ("lot_number", "number_lot", "source_id", "id", "Номер лота"),
               "tender_number": ("tender_number", "number_anno", "trd_buy_number_anno"), "customer": ("customer", "customer_name_ru", "customer_name"),
               "status": ("status", "status_name"), "raw_spec": ("raw_spec", "description", "description_ru")}
    aliases.update({"award_price": ("award_price", "Цена победителя"), "winner": ("winner", "Победитель"), "winner_bin": ("winner_bin", "БИН победителя"), "date": ("date", "Дата")})
    result = {}
    for key, options in aliases.items():
        value = get_path(row, mapping[key]) if mapping.get(key) else next((row[k] for k in options if row.get(k) not in (None, "")), "")
        result[key] = value if isinstance(value, (str, int, float)) else ""
    if not str(result["title"]).strip():
        return None
    result["title"] = str(result["title"])[:500]
    result["url"] = safe_link(str(result["url"]))
    result["source"] = source
    result["id"] = digest([source, str(result["lot_number"]) or result["url"] or result["title"]])[:32]
    result["observed_at"] = now()
    result["attachments"] = [x for x in row.get("attachments", []) if isinstance(x, dict) and safe_link(x.get("url", ""))][:20] if isinstance(row.get("attachments"), list) else []
    from .lot_rules import priority_labels
    flags=row.get('conditions') or []
    if isinstance(flags,str):
        flags=[flags]
    if isinstance(flags,list):
        result['conditions']=[x[:300] for x in flags if isinstance(x,str) and x.strip()][:20]+priority_labels(row)
    result["content_hash"] = digest({k: v for k, v in result.items() if k not in ("observed_at", "id")})
    return result


def feed_read(config, key="", network=None, cursor=""):
    network = network or Network()
    kind = config.get("kind", "json")
    url = str(config.get("url", ""))
    query = str(config.get("query", ""))[:300]
    if kind == "goszakup":
        if not key:
            raise ValueError("Для Госзакуп OWS нужен токен")
        url = url or "https://ows.goszakup.gov.kz/v3/lots"
    elif kind == "tenderbot":
        if not key:
            raise ValueError("Для Tenderbot нужен токен")
        url = "https://api.tenderbot.kz/api/external/v1/lots?" + urlencode({"search": query, "limit": 50})
    elif kind == "tenderplus":
        if not url or not config.get("graphql"):
            raise ValueError("Укажите endpoint и GraphQL-запрос из документации вашего доступа TenderPlus")
    if cursor:
        next_url = urljoin(url, cursor)
        if urlsplit(next_url).netloc != urlsplit(url).netloc:
            raise ValueError("Пагинация ведёт на другой сервер")
        url = next_url
    next_page = ""
    if kind in ("json", "goszakup", "tenderbot", "tenderplus"):
        data = request_json(url, {"query": config["graphql"]} if kind == "tenderplus" else None, token=key)
        if isinstance(data, dict) and (data.get("errors") or data.get("error")):
            raise ValueError("Источник сообщил об ошибке запроса или доступа")
        rows = get_path(data, config.get("items_path")) if config.get("items_path") else data
        if isinstance(rows, dict):
            rows = next((rows[k] for k in ("items", "data", "results", "content", "lots") if isinstance(rows.get(k), list)), None)
        if not isinstance(rows, list):
            raise ValueError("Не найден список лотов. Укажите путь к массиву в настройках источника")
        if isinstance(data, dict):
            next_page = data.get("next_page") or (data.get("links", {}).get("next") if isinstance(data.get("links"), dict) else "") or ""
    else:
        body, final = network.get(url)
        if kind == "rss":
            if "<!DOCTYPE" in body.upper() or "<!ENTITY" in body.upper():
                raise ValueError("Недопустимый XML")
            try:
                root = ET.fromstring(body)
            except ET.ParseError:
                raise ValueError("Источник вернул не RSS") from None
            rows = [{"title": item.findtext("title", ""), "url": item.findtext("link", ""), "description": item.findtext("description", "")} for item in root.findall(".//item")]
        elif kind == "html":
            parser = TenderPage(); parser.feed(body)
            rows = []
            pattern = config.get("link_contains", "")
            if not pattern:
                raise ValueError("Для HTML укажите часть адреса карточки лота, например /announce/index/")
            for link in parser.links:
                address = urljoin(final, link["url"])
                path = urlsplit(address).path
                is_bico = (urlsplit(address).hostname or "").endswith("bicotender.ru")
                is_card = bool(re.search(r"tender-?\d+", path)) if is_bico else bool(re.search(r"\d", path))
                if is_card and pattern in path and len(link["title"].strip()) > 3 and urlsplit(address).netloc == urlsplit(final).netloc:
                    rows.append({"title": link["title"].strip(), "url": address})
            if not rows:
                raise ValueError("На открытой странице не удалось прочитать карточки закупок. Используйте API, выгрузку или ссылку на конкретный лот")
        else:
            raise ValueError("Неизвестный формат источника")
    if len(rows) > 2000:
        raise ValueError("В ответе больше 2000 лотов; ограничьте страницу источника")
    normalized = [normalize_tender(row, config.get("name", kind), config.get("mapping")) for row in rows if isinstance(row, dict)]
    return [r for r in normalized if r], next_page
