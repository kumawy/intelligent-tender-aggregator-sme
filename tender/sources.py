import concurrent.futures
import re
from urllib.parse import parse_qs, quote, urlsplit
from .matching import norm
from .network import FetchError, Network
from .parsers import PageParser, parse_html
from .relevance import relevant, select_candidates, query_variants

SOURCES = [
    {"id": "kaspi", "name": "Kaspi", "domain": "kaspi.kz", "color": "#ef4145", "search": "https://kaspi.kz/shop/search/?text={query}", "path": r"/shop/p/"},
    {"id": "satu", "name": "Satu", "domain": "satu.kz", "color": "#6f54d9", "search": "https://satu.kz/search?search_term={query}", "path": r"/p\d+"},
    {"id": "technodom", "name": "Technodom", "domain": "technodom.kz", "color": "#f07c23", "search": "https://www.technodom.kz/search?recommended_by=search&query={query}", "path": r"/p/"},
    {"id": "sulpak", "name": "Sulpak", "domain": "sulpak.kz", "color": "#e42e37", "search": "https://www.sulpak.kz/Search?query={query}", "path": r"/g/"},
    {"id": "mechta", "name": "Mechta", "domain": "mechta.kz", "color": "#b22e8a", "search": "https://www.mechta.kz/search/?q={query}", "path": r"/product/"},
    {"id": "alser", "name": "Alser", "domain": "alser.kz", "color": "#16865a", "search": "https://alser.kz/search?q={query}", "path": r"/p/"},
    {"id": "ozon", "name": "Ozon", "domain": "ozon.kz", "domains": ["ozon.kz", "ozon.ru"], "color": "#1769ff", "search": "https://ozon.kz/search/?text={query}", "path": r"/product/"},
    {"id": "wildberries", "name": "Wildberries", "domain": "wildberries.kz", "domains": ["wildberries.kz", "wildberries.ru"], "color": "#bd27bc", "search": "https://www.wildberries.kz/catalog/0/search.aspx?search={query}", "path": r"/catalog/\d+/detail"},
    {"id":"allbiz","name":"Allbiz","domain":"kz.all.biz","color":"#227f8b","search":"https://kz.all.biz/search/goods?q={query}","path":r"-g\d+"},
    {"id":"sadi","name":"SADI Shop","domain":"shop.sadi.kz","color":"#2456c8","search":"https://shop.sadi.kz/products/page/1?name={query}","path":r"/product/\d+"},
]


def belongs(url, source):
    try:
        host = (urlsplit(url).hostname or "").lower()
        return any(host == d or host.endswith("." + d) for d in source.get("domains", [source["domain"]]))
    except ValueError:
        return False


def search_url(source, query, city=""):
    url = source["search"].format(query=quote(query))
    city_code = {"астана": "710000000", "алматы": "750000000"}.get(norm(city))
    if source["id"] == "kaspi" and city_code:
        url += "&c=" + city_code
    return url


def candidate_links(source, products, raw_links):
    # Enrich the cheapest relevant cards first; duplicate review links used to waste the limit.
    priced = sorted(products, key=lambda p: (p.get("currency") != "KZT", p.get("price") is None, p.get("price") or float("inf")))
    urls = [p["url"] for p in priced] or raw_links
    seen, selected = set(), []
    for url in urls:
        if not belongs(url, source) or not re.search(source["path"], urlsplit(url).path):
            continue
        key = (urlsplit(url).hostname, urlsplit(url).path.rstrip("/"))
        if key not in seen:
            selected.append(url)
            seen.add(key)
    return selected[:6]


class Searcher:
    def __init__(self):
        self.network = Network()

    def discover(self, source, query):
        q = quote(f'{query} site:{source["domain"]}')
        warnings = []
        urls = []
        for engine, search_url in [("DuckDuckGo", f"https://html.duckduckgo.com/html/?q={q}")]:
            try:
                html, _ = self.network.get(search_url)
                if 'challenge-form' in html or 'anomaly-modal' in html:
                    raise FetchError("Поисковик запросил проверку пользователя")
                page = PageParser()
                page.feed(html)
                links = []
                for link in page.links:
                    target = parse_qs(urlsplit(link).query).get("uddg", [link])[0]
                    links.append(target)
                urls.extend(u for u in links if belongs(u, source) and re.search(source["path"], urlsplit(u).path))
                if urls:
                    break
            except (FetchError, ValueError) as exc:
                warnings.append(f"{engine}: {str(exc)}")
        return list(dict.fromkeys(urls))[:4], warnings

    def source(self, source, request, cancelled):
        products, notices, links = [], [], []
        variants = query_variants(request["query"], request.get("model", ""))
        first_url = search_url(source, variants[0], request.get("city", ""))
        if cancelled.is_set():
            return [], {"id": source["id"], "name": source["name"], "status": "cancelled", "message": "Поиск остановлен", "count": 0, "url": first_url}
        seen_cards, tried = 0, []
        for query in variants:
            if cancelled.is_set():
                break
            url = search_url(source, query, request.get("city", ""))
            tried.append(query)
            static_allowed = False
            found, raw_links = [], []
            try:
                if source['id'] in ('satu','allbiz'):
                    from .webcatalog import cached_listing
                    found,raw_links=cached_listing(self.network,url)
                else:
                    body, final = self.network.get(url)
                    found, raw_links = parse_html(body, final, source["name"])
                static_allowed = True
                if source['id']=='sadi':
                    for row in found:
                        if not row.get('price_unit'):row['unit']='уточнить'
            except (FetchError, ValueError, RecursionError) as exc:
                notices.append(str(exc))
                static_allowed = "переадресаций" in str(exc)
            # Rendering cannot improve a populated server-rendered listing with irrelevant goods.
            if not found and static_allowed and not cancelled.is_set() and source['id'] not in ('sadi','allbiz'):
                try:
                    from .browser import render
                    body, final = render(url, self.network)
                    found, raw_links = parse_html(body, final, source["name"])
                except (FetchError, ValueError) as exc:
                    notices.append(str(exc))
            seen_cards += len(found)
            selected = select_candidates(found, request["query"], request.get("model", ""))
            products.extend(selected)
            links = candidate_links(source, products, links + raw_links if not found else links)
            # Check one alternate wording even after a hit, to find cheaper suppliers too.
            if (products and len(tried) >= 2) or (links and not products) or not static_allowed:
                break
        if not products and not links and static_allowed and not cancelled.is_set() and source['id'] not in ('sadi','allbiz'):
            links, search_warnings = self.discover(source, variants[0])
            notices.extend(search_warnings)
        if source['id']=='sadi' or (len(products)>1 and (source['id']=='allbiz' or any(p.get('price') for p in products)) and not (request.get('requirements') or request.get('model'))):
            links=[]
        if source['id']=='allbiz':links=links[:2] if products else []
        for url in links:
            if cancelled.is_set():
                break
            try:
                body, final = self.network.get(url)
                found, _ = parse_html(body, final, source["name"])
                if not found:
                    from .browser import render
                    body, final = render(url, self.network)
                    found, _ = parse_html(body, final, source["name"])
                found = select_candidates(found, request["query"], request.get("model", ""))
                if found:
                    listing_images = {urlsplit(p["url"]).path.rstrip("/"): p.get("image_url", "") for p in products}
                    listing_sellers={urlsplit(p["url"]).path.rstrip("/"):p for p in products}
                    for product in found:
                        old=listing_sellers.get(urlsplit(product['url']).path.rstrip('/'),{})
                        for field in ('seller','seller_url','phone','seller_city'):
                            if not product.get(field) and old.get(field):product[field]=old[field]
                        if old.get('price_kind')=='from' and old.get('price')==product['price']:product['price_kind']='from'
                        if not product.get("image_url"):
                            product["image_url"] = listing_images.get(urlsplit(product["url"]).path.rstrip("/"), "")
                    paths = {urlsplit(p["url"]).path.rstrip("/") for p in found}
                    products = [p for p in products if urlsplit(p["url"]).path.rstrip("/") not in paths]
                    products.extend(found)
            except (FetchError, ValueError, RecursionError) as exc:
                notices.append(str(exc))
        unique = {(urlsplit(p["url"]).path or p["id"],p['seller'],p['price'],p['currency'],p['min_quantity'],p['unit']): p for p in products}
        status = "ok" if unique else "limited" if notices else "empty"
        message = f"Получено предложений: {len(unique)}" if unique else (notices[0] if notices else f"Прочитано карточек: {seen_cards}, близких к запросу не найдено" if seen_cards else "На доступных страницах не удалось прочитать товары")
        details = ["Проверены запросы: " + "; ".join(tried), f"Прочитано карточек в поисковой выдаче: {seen_cards}"] + notices
        return list(unique.values()), {"id": source["id"], "name": source["name"], "status": status, "count": len(unique), "message": message, "details": list(dict.fromkeys(details)), "url": first_url}

    def direct(self, url):
        body, final = self.network.get(url)
        source = next((s["name"] for s in SOURCES if belongs(final, s)), urlsplit(final).hostname)
        products, _ = parse_html(body, final, source)
        if not products:
            from .browser import render
            body, final = render(url, self.network)
            products, _ = parse_html(body, final, source)
        if not products:
            raise FetchError("В карточке не найдены доступные данные о товаре. Используйте импорт прайса.")
        return products

    def search(self, request, progress, cancelled, on_products=None):
        products = []
        sources = [s for s in SOURCES if s["id"] in request["sources"]]
        links = request.get("links", "").splitlines()
        with concurrent.futures.ThreadPoolExecutor(max_workers=9) as pool:
            tasks = {pool.submit(self.source, source, request, cancelled): ("source", source) for source in sources}
            for url in links:
                tasks[pool.submit(self.direct, url)] = ("link", url)
            for future in concurrent.futures.as_completed(tasks):
                kind, target = tasks[future]
                try:
                    if kind == "source":
                        found, status = future.result()
                    else:
                        found = future.result()
                        status = {"id": target, "name": urlsplit(target).hostname or "Ссылка", "status": "ok", "count": len(found), "message": "Карточка прочитана", "url": target}
                    if not cancelled.is_set():
                        products.extend(found)
                        if on_products:
                            on_products(found)
                except Exception as exc:
                    status = {"id": target["id"] if kind == "source" else target, "name": target["name"] if kind == "source" else "Ссылка", "status": "limited", "count": 0, "message": str(exc) if isinstance(exc, (FetchError, ValueError)) else "Не удалось прочитать источник"}
                progress(status)
        return products
