"""Optional ordinary browser rendering, using installed Edge/Chrome. No stealth or CAPTCHA solving."""
import json
import threading
from urllib.parse import urlsplit
from .network import FetchError, MAX_BYTES, public_address

SLOTS = threading.BoundedSemaphore(2)


def render(url, network, *, tender=False, collect=None):
    network.policy(url)
    try:
        from playwright.sync_api import sync_playwright, Error, TimeoutError
    except ImportError:
        raise FetchError("Нужен JavaScript: установите playwright или используйте готовый EXE / прайс-лист")
    with SLOTS, sync_playwright() as pw:
        browser = None
        try:
            for channel in ("msedge", "chrome"):
                try:
                    browser = pw.chromium.launch(channel=channel, headless=True, timeout=12000)
                    break
                except Error:
                    continue
            if browser is None:
                raise FetchError("Для JavaScript-страниц нужен установленный Microsoft Edge или Google Chrome")
            context = browser.new_context(locale="ru-RU", accept_downloads=False, service_workers="block")
            checked = set()
            def route_handler(route):
                request = route.request
                target = request.url
                if request.resource_type in ("image", "media", "font"):
                    route.abort()
                    return
                try:
                    p = urlsplit(target)
                    origin = (p.scheme, p.netloc)
                    if origin not in checked:
                        public_address(target)
                        checked.add(origin)
                    if request.is_navigation_request():
                        network.policy(target)
                    route.continue_()
                except (FetchError, ValueError, Error):
                    route.abort()
            context.route("**/*", route_handler)
            context.route_web_socket("**/*", lambda ws: ws.close())
            page = context.new_page()
            page.set_default_timeout(12000)
            if collect:
                return collect(page, url)
            response = page.goto(url, wait_until="domcontentloaded", timeout=18000)
            if response and response.status in (401, 403, 429, 498):
                raise FetchError(f"Сайт ограничил доступ в браузере (HTTP {response.status})")
            try:
                host = urlsplit(page.url).hostname or ""
                if tender:
                    page.wait_for_function("""() => /наименование лота|наименование товара|количество|номер лота|техническая спецификация/i.test(document.body.innerText)""", timeout=10000)
                elif host.endswith("sulpak.kz") and "/search" in urlsplit(page.url).path.lower():
                    page.wait_for_function("""() => document.querySelector('#products .product__item .product__item-price') || /по запросу.{0,120}(?:ничего не найдено|найдено 0)/is.test(document.body.innerText)""", timeout=16000)
                elif host == "alser.kz" and "/search" in page.url:
                    page.wait_for_selector(".search-page-product-section .info-container-product-price", timeout=12000)
                else:
                    page.wait_for_function("""() => [...document.querySelectorAll('script[type="application/ld+json"]')].some(s=>s.textContent.includes('"Product"')) || document.querySelector('[itemscope][itemtype$="/Product"], .item-card__debet .item-card__prices-price, a[href*="/g/"], a[href*="/product/"], a[href*="/shop/p/"]')""", timeout=10000)
            except TimeoutError:
                pass
            body = page.content()
            text = page.locator("body").inner_text(timeout=3000)[:1000].lower()
            if any(s in text for s in ("подтвердите, что вы не робот", "проверка, что вы не робот", "verify you are human", "доступ ограничен")):
                raise FetchError("Сайт запросил проверку пользователя; откройте его вручную или импортируйте прайс")
            if tender:
                if len(body.encode('utf-8')) > MAX_BYTES:
                    raise FetchError('Страница больше допустимых 6 МБ')
                return body, page.url
            # Standard microdata is sometimes added by JavaScript instead of JSON-LD.
            microdata = page.evaluate("""() => [...document.querySelectorAll('[itemscope][itemtype$="/Product"]')].map(root=>{
              const val=(key)=>{const e=root.querySelector('[itemprop="'+key+'"]');return e?(e.getAttribute('content')||e.getAttribute('href')||e.currentSrc||e.getAttribute('src')||e.textContent.trim()):''};
              return {'@type':'Product',name:val('name'),model:val('model'),image:val('image'),description:val('description'),url:val('url'),offers:{'@type':'Offer',price:val('price'),priceCurrency:val('priceCurrency'),availability:val('availability'),inventoryLevel:val('inventoryLevel'),seller:val('seller')}};
            }).filter(p=>p.name)""")
            if not microdata and host.removeprefix('www.') in ('ozon.kz','ozon.ru','wildberries.kz','wildberries.ru','mechta.kz','technodom.kz','sulpak.kz'):
                from pathlib import Path
                collector=Path(__file__).resolve().parents[1]/'browser_helper'/'collector.js'
                page.evaluate('() => {'+collector.read_text('utf8')+'}')
                for p in page.evaluate('() => globalThis.tenderScoutCollect().products'):
                    if p.get('price') and p.get('currency') and len(p.get('price_options',[]))<=1:
                        microdata.append({'@type':'Product','name':p['title'],'url':p['url'],'image':p.get('image_url'),
                            'offers':{'@type':'Offer','price':p['price'],'priceCurrency':p['currency'],'inventoryLevel':p.get('stock'),
                                      'seller':{'name':p.get('seller'),'email':p.get('email'),'telephone':p.get('phone')},
                                      'eligibleQuantity':{'unitText':p.get('unit')}}})
            for product in microdata:
                body += '<script type="application/ld+json">' + json.dumps(product).replace("</", "<\\/") + '</script>'
            if len(body.encode("utf-8")) > MAX_BYTES:
                raise FetchError("Страница больше допустимых 6 МБ")
            return body, page.url
        except FetchError:
            raise
        except Error as exc:
            raise FetchError("Не удалось загрузить товары через браузер; добавьте карточку по ссылке или прайс") from exc
        finally:
            if browser:
                browser.close()
