"""Real Edge UI and background preparation using isolated fixture catalog, never user data."""
import io
import json
import sys
import threading
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import make_server
from tender.parsers import product_record
from tender.procurement import validate_lot
from tender.workspace_api import post
from tender.excel import workbook

OUT = ROOT / "artifacts" / "workspace-qa"
OUT.mkdir(exist_ok=True)
server = make_server(0, OUT / ("data-" + uuid.uuid4().hex[:8]))
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
BASE = f"http://127.0.0.1:{server.server_port}"
work = server.app.workspace
post(work, "settings", {"sources": [], "discover_suppliers": False})
lot = validate_lot(dict(title="Стол производственный из нержавеющей стали", query="Стол производственный", quantity=2, unit="шт", budget=163000, city="Астана", budget_vat="included", requirements="Материал = нержавеющая сталь\nДлина >= 600 мм", raw_spec="Наименование товара: Стол производственный\nКоличество: 2\nМатериал: нержавеющая сталь\nДлина не менее 600 мм\nСрок поставки: 15 дней\nТребуется сертификат соответствия\nГарантия: 12 месяцев", deadline="2099-01-01T12:00:00+05:00"))
server.app.store.save_lot(lot)
server.app.store.import_products("QA", [product_record(title="Стол производственный 600 мм", source="Проверочный прайс", seller="Завод QA", price=27000, currency="KZT", shipping=6000, available=True, stock=10, vat_basis="included", origin="catalog", specs={"Материал":"нержавеющая сталь","Длина":"600 мм"})])
errors = []
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width":1440,"height":1050}, device_scale_factor=1)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(BASE+"/workspace", wait_until="networkidle")
        page.wait_for_selector("#hunt-form")
        page.click('[data-tab="overview"]')
        page.wait_for_selector(".stats")
        page.click("#prepare")
        page.wait_for_function("() => [...document.querySelectorAll('.task-msg')].some(e=>e.textContent.includes('Подготовлен черновик'))", timeout=90000)
        page.wait_for_selector(".offer")
        assert page.locator(".offer").count() == 1
        page.locator('.offer [data-act=choose]').first.click()
        page.wait_for_function("()=>S.context?.inputs?.product_id")
        page.screenshot(path=str(OUT/"overview.png"), full_page=True)
        page.click('[data-tab="company"]')
        page.locator('#company-form [name="name"]').fill("ТОО Проверка интерфейса")
        page.locator('#company-form [name="bin"]').fill("123456789012")
        page.locator('#company-form [name="available_capital"]').fill("500000")
        page.locator('#company-form button[type="submit"], #company-form .primary').click()
        page.wait_for_function("() => document.querySelector('#toast').textContent.includes('Профиль сохранён')")
        page.click('[data-tab="economy"]')
        page.locator('[name="bid_total"]').fill("100000")
        page.locator('[name="shipping"]').fill("6000")
        page.locator('[name="costs_confirmed"]').check()
        page.locator('#economy-form .primary').click()
        page.wait_for_function("() => document.querySelector('#toast').textContent.includes('Экономика пересчитана')")
        page.wait_for_function("() => document.querySelectorAll('.stat')[1]?.textContent.includes('40')")
        page.click('[data-act="scenario"][data-id="discount"]')
        page.wait_for_selector('dialog[open]')
        assert "35" in page.locator('#editor-content').inner_text()
        page.click('#close-editor')
        page.click('[data-tab="suppliers"]')
        page.click('[data-act="supplier"][data-id=""]')
        page.locator('#editor [name="name"]').fill("Завод QA")
        page.locator('#editor [name="kind"]').select_option("manufacturer")
        page.locator('#editor [name="url"]').fill("https://example.com/")
        page.locator('#editor-form .primary').click()
        page.wait_for_selector('dialog[open]', state='hidden')
        page.wait_for_selector('[data-act="assign-supplier"]')
        page.click('[data-act="assign-supplier"]')
        page.click('[data-tab="documents"]')
        page.click('[data-act="confirmation"]')
        for name in ("stock", "delivery", "payment", "documents"):
            page.locator(f'#editor [name="{name}"]').select_option("pass")
        page.locator('#editor [name="valid_until"]').fill("2099-01-01T12:00")
        page.locator('#editor [name="evidence"]').fill("КП QA-1, проверочный документ")
        page.locator('#editor-form .primary').click()
        page.wait_for_selector('dialog[open]', state='hidden')
        page.click('[data-act="upload-doc"]')
        raw = workbook([("ТЗ", [["Гарантия", "12 месяцев"], ["Документы", "Сертификат соответствия"]])])
        page.locator('#editor input[type="file"]').set_input_files({"name":"conditions.xlsx","mimeType":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","buffer":raw})
        page.locator('#editor-form .primary').click()
        page.wait_for_selector('dialog[open]', state='hidden')
        page.wait_for_selector('h3:text-is("conditions.xlsx")')
        with page.expect_download() as download:
            page.locator('a[href^="/api/work/pack"]').click()
        download.value.save_as(str(OUT/"draft.zip"))
        with zipfile.ZipFile(OUT/"draft.zip") as archive:
            assert any(n.endswith("conditions.xlsx") for n in archive.namelist())
            (OUT/"proposal.html").write_bytes(archive.read("01-commercial-proposal-DRAFT.html"))
        page.click('[data-tab="tenders"]')
        page.click('[data-act="import"][data-id="tenders"]')
        raw = json.dumps([{"title":"Стол <script>alert(1)</script>","quantity":3,"unit":"шт","budget":90000,"lot_number":"QA-2","city":"Астана"}], ensure_ascii=False).encode()
        page.locator('#editor input[type="file"]').set_input_files({"name":"lots.json","mimeType":"application/json","buffer":raw})
        page.locator('#editor-form .primary').click()
        page.wait_for_selector('dialog[open]', state='hidden')
        page.wait_for_selector('[data-act="adopt"]')
        assert "<script>" in page.locator('#content').inner_text()
        page.click('[data-act="rule"][data-id=""]', strict=False)
        page.locator('#editor [name="name"]').fill("Столы в Астане")
        page.locator('#editor [name="keywords"]').fill("стол")
        page.locator('#editor [name="exclude"]').fill("ремонт")
        page.locator('#editor [name="region"]').fill("Астана")
        page.locator('#editor-form .primary').click()
        page.wait_for_selector('dialog[open]', state='hidden')
        page.click('[data-tab="settings"]')
        page.locator('[name="search_key"]').fill("fixture-key-never-used")
        page.locator('#settings-form .primary').click()
        page.wait_for_function("() => document.querySelector('#toast').textContent.includes('Настройки сохранены')")
        assert page.locator('[name="search_key"]').input_value() == ""
        page.wait_for_function("() => document.querySelector('[name=search_key]')?.placeholder.startsWith('Сохранён')")
        page.click('[data-tab="overview"]')
        page.screenshot(path=str(OUT/"overview-complete.png"), full_page=True)
        page.set_viewport_size({"width":390,"height":844})
        page.screenshot(path=str(OUT/"mobile.png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        preview = browser.new_page(viewport={"width":1100,"height":1000})
        preview.goto(BASE+"/api/work/proposal?id="+lot["id"])
        preview.screenshot(path=str(OUT/"proposal.png"), full_page=True)
        assert not errors, errors
        browser.close()
    print(json.dumps({"ui":"passed","console_errors":errors,"workflow":"real local catalog, background queue, no marketplace fixtures presented as live","output":str(OUT)}, ensure_ascii=False))
finally:
    server.shutdown()
    server.server_close()
