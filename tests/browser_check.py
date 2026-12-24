"""End-to-end UI checks with the installed Edge browser; no browser download required."""
import json
import sys
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"artifacts"
OUT.mkdir(exist_ok=True)
sys.path.insert(0,str(ROOT))
from app import make_server
server=make_server(0,OUT/"ui-data")
threading.Thread(target=server.serve_forever,daemon=True).start()
BASE=f"http://127.0.0.1:{server.server_port}"

with sync_playwright() as p:
    browser=p.chromium.launch(channel="msedge",headless=True)
    page=browser.new_page(viewport={"width":1440,"height":1100},device_scale_factor=1)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(BASE,wait_until="networkidle")
    page.wait_for_selector("input[name=source]")
    assert page.locator("input[name=source]").count()==10
    page.screenshot(path=str(OUT/"desktop-start.png"),full_page=True)
    page.click("#demo-btn")
    page.wait_for_selector(".product-card",timeout=15000)
    assert page.locator(".product-card").count()==6
    assert "47" in page.locator(".stat.highlight strong").inner_text()
    assert page.locator("#demo-banner").is_visible()
    assert page.locator(".photo-card").count()==6
    assert page.locator(".photo-placeholder").count()==6
    page.locator("[data-compare]").nth(0).check()
    page.locator("[data-compare]").nth(1).check()
    page.click('[data-layout="list"]')
    assert page.locator('.photo-card').count()==0
    assert page.locator('[data-compare]:checked').count()==2
    page.click('[data-filter="confirmed"]')
    page.click('[data-layout="cards"]')
    assert page.locator('.photo-card').count()==2
    page.click('[data-filter="all"]')
    assert page.locator('[data-compare]:checked').count()==2
    page.click("#compare-open")
    assert page.locator("#compare-dialog").is_visible()
    assert "Доставка" in page.locator("#comparison").inner_text()
    page.click("#compare-close")
    page.click('[data-layout="list"]')
    page.reload()
    page.wait_for_selector('.product-card')
    assert page.locator('[data-layout="list"]').get_attribute('aria-pressed')=='true'
    assert page.locator('.photo-card').count()==0
    page.click('[data-layout="cards"]')
    page.reload()
    page.wait_for_selector('.photo-card')
    # Successful and failed photos both leave usable product cards.
    page.route('https://images.shop.kz/ok.svg',lambda route: route.fulfill(content_type='image/svg+xml',body=(ROOT/'static/favicon.svg').read_text(encoding='utf-8')))
    page.route('https://images.shop.kz/missing.jpg',lambda route: route.fulfill(status=404,body=''))
    page.evaluate("() => { state.job.products[0].image_url='https://images.shop.kz/ok.svg'; state.job.products[1].image_url='https://images.shop.kz/missing.jpg'; renderResults(); }")
    page.locator('.product-photo').first.scroll_into_view_if_needed()
    page.wait_for_selector('.photo-loaded')
    page.locator('.product-photo').nth(1).scroll_into_view_if_needed()
    page.wait_for_function("() => document.querySelectorAll('.photo-placeholder')[1].textContent.includes('Фото недоступно')")
    assert page.locator('.product-card').count()==6
    page.click("[data-filter=confirmed]")
    assert page.locator(".product-card").count()==2
    page.click("[data-filter=all]")
    with page.expect_download() as download:
        page.click("#export-btn")
    download.value.save_as(str(OUT/"browser-report.xlsx"))
    page.screenshot(path=str(OUT/"desktop-results.png"),full_page=True)
    page.click("[data-view=catalog]")
    template=page.request.get(BASE+"/api/template").body()
    page.set_input_files("#file-input",{"name":"qa-price.xlsx","mimeType":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","buffer":template})
    page.wait_for_selector(".catalog-card")
    assert "qa-price.xlsx" in page.locator("#catalog-list").inner_text()
    page.click("[data-view=lots]")
    page.click("#new-lot-btn")
    # Real PDF text extraction through the same upload path used by a tender specification.
    document=browser.new_page()
    document.set_content('<html lang="ru"><meta charset="utf-8"><body><p>Наименование лота: Бумага A4</p><p>Количество: 2</p><p>Единица измерения: Одна пачка</p><p>Сумма лота: 10000</p><p>Место поставки: Алматы</p><p>Формат = A4</p><p>Плотность не менее 80 г/м2</p></body></html>')
    pdf=document.pdf()
    (OUT/"qa-spec.pdf").write_bytes(pdf)
    document.close()
    page.set_input_files("#spec-file",{"name":"technical-spec.pdf","mimeType":"application/pdf","buffer":pdf})
    page.wait_for_selector("#extraction-notice:not([hidden])",timeout=15000)
    assert page.locator("#lot-title").input_value()=="Бумага A4"
    assert page.locator("#lot-unit").input_value()=="пачка"
    page.fill("#lot-tender-number","QA-2026")
    page.fill("#lot-documents","Подтвердить сертификат, указанный в ТЗ")
    page.click("#save-lot-btn")
    page.wait_for_selector(".lot-card")
    page.locator("[data-lot-search]").first.click()
    assert page.locator("#active-lot-banner").is_visible()
    page.click("#select-none")
    page.click("#search-btn")
    page.wait_for_selector("[data-choose-product]",timeout=15000)
    page.locator("[data-choose-product]").first.click()
    page.wait_for_function("() => document.querySelector('#toast').textContent.includes('Предложение сохранено')")
    page.click("[data-view=lots]")
    page.wait_for_selector(".lot-selection")
    with page.expect_download() as lot_download:
        page.locator('a[href^="/api/lot-export"]').first.click()
    lot_download.value.save_as(str(OUT/"lot-report.xlsx"))
    page.screenshot(path=str(OUT/"desktop-lots.png"),full_page=True)
    page.click("[data-view=history]")
    page.wait_for_selector(".history-card")
    page.locator("#history-list [data-history]").first.click()
    page.wait_for_selector(".product-card")
    assert page.locator("#app-version").inner_text()=="v4.2.0"
    # Upgrades must not silently present an old empty/saved search as a new search.
    previous_id=page.evaluate("() => state.job.id")
    with server.app.lock:
        if previous_id in server.app.jobs:
            server.app.jobs[previous_id]["app_version"]="1.1.0"
        else:
            old_job=server.app.store.get(previous_id)
            old_job["app_version"]="1.1.0"
            server.app.store.save(old_job)
    page.reload()
    page.wait_for_selector("#previous-search-banner:not([hidden])")
    page.click("#repeat-updated-search")
    page.wait_for_function("() => state.job?.state === 'done' && state.job?.app_version === '4.2.0'")
    assert not page.locator("#previous-search-banner").is_visible()
    assert page.locator(".product-card").count()>0
    page.set_viewport_size({"width":390,"height":844})
    page.screenshot(path=str(OUT/"mobile.png"),full_page=True)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),"Horizontal overflow"
    assert not errors,errors
    browser.close()
    server.shutdown()
    server.server_close()
    print(json.dumps({"ui":"passed","console_errors":errors,"screenshots":["desktop-start.png","desktop-results.png","mobile.png"]}))
