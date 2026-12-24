"""Real OCR + complete UI workflow. Marketplace responses use isolated test offers."""
import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from playwright.sync_api import sync_playwright
from app import make_server
from tender.procurement import read_document
from tender.parsers import product_record

OUT=ROOT/'artifacts';OUT.mkdir(exist_ok=True)
lines=['ТЕХНИЧЕСКАЯ СПЕЦИФИКАЦИЯ','Наименование товара: Стол металлический кухонный','Номер лота: 12345678-ЗЦП1','Количество: 2','Единица измерения: Штука','Сумма лота: 163 000 тенге','Место поставки: Астана','Материал: нержавеющая сталь','Длина не менее 600 мм','Ширина: 600 мм','Высота: 850 мм','Срок поставки: 15 календарных дней','Гарантия: 12 месяцев','Требуется сертификат соответствия.']
im=Image.new('RGB',(1500,1050),'white');draw=ImageDraw.Draw(im);font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',36)
for i,line in enumerate(lines):draw.text((50,35+i*65),line,font=font,fill='#142924')
im.save(OUT/'tender-ocr-example.png');im.save(OUT/'tender-scan-example.pdf',resolution=110)
png=(OUT/'tender-ocr-example.png').read_bytes();scan=(OUT/'tender-scan-example.pdf').read_bytes()
# Model initialization and inference must work with all outgoing socket connections disabled.
with patch('socket.create_connection',side_effect=AssertionError('OCR tried to use the network')):
    for raw,name in ((png,'spec.png'),(scan,'spec.pdf')):
        report=read_document(raw,name)
        assert report['ocr_pages']==[1]
        assert '163 000' in report['text'] and '600' in report['text']

with tempfile.TemporaryDirectory() as folder:
    server=make_server(0,Path(folder));threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f'http://127.0.0.1:{server.server_port}'
    calls=[]
    offers=[product_record(title='Стол металлический кухонный',price=30000,currency='KZT',source='Тестовый поставщик',shipping=0,available=True,stock=10,origin='catalog',specs={'Материал':'нержавеющая сталь','Длина':'600 мм','Ширина':'600 мм','Высота':'850 мм','Гарантия':'12 месяцев'})]
    def search(request,progress,cancelled,received):
        calls.append(request);received(offers)
        return offers
    server.app.searcher.search=search
    page_html='<h1>Закупка</h1><p>Наименование товара: Стол металлический кухонный</p><p>Количество: 2</p><p>Единица измерения: Штука</p><p>Сумма лота: 163 000 тенге</p><p>Место поставки: Астана</p><a href="/spec.pdf">Техническая спецификация</a>'
    server.app.searcher.network.get_bytes=lambda url:(scan if url.endswith('.pdf') else page_html.encode(),url)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge',headless=True)
            page=browser.new_page(viewport={'width':1440,'height':1050})
            errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.goto(base);page.wait_for_selector('input[name=source]')
            page.screenshot(path=str(OUT/'intake-start.png'))
            page.click('#intake-open')
            page.set_input_files('#spec-file',{'name':'ТЗ.png','mimeType':'image/png','buffer':png})
            page.wait_for_function('() => !intake.busy && intake.parts.length===1',timeout=60000)
            assert page.locator('#lot-quantity').input_value()=='2'
            assert page.locator('#lot-budget').input_value()=='163000'
            assert 'Длина >= 600 мм' in page.locator('#lot-requirements').input_value()
            assert 'сертификат' in page.locator('#lot-documents').input_value()
            page.screenshot(path=str(OUT/'intake-recognized.png'))
            page.locator('#lot-requirements').scroll_into_view_if_needed()
            page.screenshot(path=str(OUT/'intake-requirements.png'))
            page.click('#save-search-lot-btn')
            page.wait_for_selector('.product-card',timeout=15000)
            assert calls[-1]['quantity']==2 and calls[-1]['budget']==163000
            assert 'Длина >= 600 мм' in calls[-1]['requirements']
            assert calls[-1]['lot_id']
            assert page.evaluate("() => state.job.products[0].technical")=='pass'
            assert page.evaluate("() => state.job.products[0].confirmed") is False
            assert page.locator('#active-lot-banner').is_visible()
            # Read a portal page, then its scanned PDF attachment through the same UI.
            page.click('#intake-open');page.fill('#lot-source-url','https://goszakup.gov.kz/ru/announce/index/123')
            page.click('#preview-tender');page.wait_for_selector('[data-read-attachment]')
            page.locator('[data-read-attachment]').first.click()
            page.wait_for_function('() => !intake.busy && intake.parts.length===2',timeout=60000)
            assert 'Материал = нержавеющая сталь' in page.locator('#lot-requirements').input_value()
            assert page.locator('#lot-quantity').input_value()=='2'
            page.click('#lot-cancel')
            # Multiple lots require a choice; changing choice must replace the previous fields.
            page.click('#intake-open');page.locator('#raw-spec-details summary').click()
            page.fill('#lot-raw-spec','Номер лота: 111-ЗЦП1\nНаименование товара: Стол\nКоличество: 2\nЕдиница измерения: Штука\nДлина: 600 мм\nНомер лота: 222-ЗЦП1\nНаименование товара: Бумага\nКоличество: 40\nЕдиница измерения: Пачка\nФормат: A4')
            page.click('#extract-text-btn');page.wait_for_selector('#intake-lot-picker:not([hidden])')
            assert page.locator('#lot-quantity').input_value()==''
            page.select_option('#intake-lot-choice','0');assert page.locator('#lot-quantity').input_value()=='2'
            page.select_option('#intake-lot-choice','1');assert page.locator('#lot-quantity').input_value()=='40'
            assert page.locator('#lot-unit').input_value()=='пачка'
            assert 'Длина' not in page.locator('#lot-requirements').input_value()
            page.click('#lot-cancel')
            # Pasting screenshots runs real OCR; broken extra files cannot be silently omitted.
            page.click('#intake-open')
            page.evaluate("""encoded=>{const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));const dt=new DataTransfer();dt.items.add(new File([bytes],'clipboard.png',{type:'image/png'}));document.querySelector('#lot-dialog').dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true}));}""",base64.b64encode(png).decode())
            page.wait_for_function('() => !intake.busy && intake.parts.length===1',timeout=60000)
            assert page.locator('#lot-budget').input_value()=='163000'
            page.set_input_files('#spec-file',{'name':'broken.png','mimeType':'image/png','buffer':b'bad'})
            page.wait_for_function('() => !intake.busy && intake.parts.length===2')
            page.click('#save-search-lot-btn')
            assert page.locator('#lot-dialog').is_visible()
            assert 'Не все документы' in page.locator('#toast').inner_text()
            page.locator('[data-remove-spec]').last.click()
            page.wait_for_function('() => !intake.busy && intake.parts.length===1')
            page.set_viewport_size({'width':390,'height':844})
            page.locator('#spec-dropzone').scroll_into_view_if_needed()
            page.screenshot(path=str(OUT/'intake-mobile.png'))
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert not errors,errors
            browser.close()
    finally:
        server.shutdown();server.server_close()
print(json.dumps({'offline_ocr':'PNG and scanned PDF passed','ui':'upload, paste, portal link, PDF attachment, multiple lots, error recovery, save and search passed','console_errors':errors}))
