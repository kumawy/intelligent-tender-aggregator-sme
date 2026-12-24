"""Manual inspection of public store search forms and their visible rendered results."""
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from tender.network import Network
from tender.parsers import parse_html

sys.stdout.reconfigure(encoding="utf-8")
out=Path(__file__).resolve().parents[1]/"artifacts"/"source-debug"
out.mkdir(exist_ok=True)
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True)
    for source,url,selector in [('alser','https://alser.kz/','.filter-search__input'),('sulpak','https://www.sulpak.kz/','#evinent-search')]:
        try:
            network=Network();network.policy(url)
            page=browser.new_page(locale="ru-RU")
            responses=[]
            def observe(response):
                if response.request.resource_type in ("fetch","xhr") and source in (urlsplit(response.url).hostname or ''):
                    responses.append([response.status,response.url])
            page.on('response',observe)
            page.goto(url,wait_until='domcontentloaded',timeout=25000)
            page.locator(selector).first.fill('Samsung')
            page.locator(selector).first.press('Enter')
            page.wait_for_timeout(8000)
            body=page.content()
            (out/(source+'-rendered.html')).write_text(body,encoding='utf-8')
            found,links=parse_html(body,page.url,source)
            page.screenshot(path=str(out/(source+'.png')))
            print(json.dumps({'source':source,'url':page.url,'products':len(found),'responses':responses[-15:],'text':page.locator('body').inner_text()[:3500],'links':[u for u in links if '/p/' in u or '/g/' in u or '/product' in u][:5]},ensure_ascii=False),flush=True)
            page.close()
        except Exception as e:print(source,type(e).__name__,str(e),flush=True)
    browser.close()
