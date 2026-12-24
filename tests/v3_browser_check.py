"""Real Edge UI, bounded fixture source, isolated data; no supplier emails sent."""
import json
import sys
import threading
import time
import uuid
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from app import make_server
from test_v3 import GOV
from tender.parsers import product_record
from tender.workspace_api import post

out=ROOT/'artifacts'/'v3-ui';out.mkdir(exist_ok=True)
server=make_server(0,out/('data-'+uuid.uuid4().hex[:8]));work=server.app.workspace
threading.Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
post(work,'settings',{'sources':[],'discover_suppliers':False})
def fake_get(url):
    if '/search/lots' in url:return GOV,url
    if '/subpriceoffer/' in url:return '<table><tr><td>Наименование ТРУ</td><td>Стол</td></tr><tr><td>Количество</td><td>2</td></tr><tr><td>Единица измерения</td><td>Штука</td></tr><tr><td>Запланированная сумма</td><td>163000</td></tr></table>',url
    return '',url
errors=[]
try:
 with patch.object(server.app.searcher.network,'get',side_effect=fake_get),sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',headless=True);page=browser.new_page(viewport={'width':1500,'height':1050})
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_default_timeout(15000)
    page.goto(base+'/workspace',wait_until='networkidle');page.wait_for_selector('#hunt-form')
    page.locator('[name=max_budget]').fill('200000');page.locator('[name=query]').fill('стол')
    page.click('[data-u=filters]');page.locator('[name=hunt_source]').evaluate_all("rows=>rows.forEach(x=>x.checked=x.value==='public_goszakup')")
    page.locator('[name=pages_per_query]').fill('1');page.locator('[name=max_details]').fill('0');page.locator('#hunt-form button[type=submit]').click()
    page.wait_for_selector('[data-u=pick]',timeout=20000)
    assert page.locator('.lot4').count()==2
    page.screenshot(path=str(out/'autosearch.png'),full_page=True)
    page.locator('[data-u=pick]').first.click()
    # If source did not expose the unit, the UI must ask explicitly rather than guess.
    for _ in range(50):
        if page.locator('#editor[open]').count():
            page.locator('#editor [name=quantity]').fill('2');page.locator('#editor [name=unit]').select_option('шт');page.locator('#editor-form button[type=submit]').click();break
        if page.locator('[data-u=overview]').count():break
        page.wait_for_timeout(100)
    page.click('[data-u=overview]');page.wait_for_selector('.stats');lot=server.app.store.lots()[0]
    print('Adopted tender',flush=True)
    page.click('[data-tab=operations]');page.wait_for_selector('#basket-panel')
    page.click('[data-plus=basket-edit]');page.locator('#editor [name=lots]').first.check();page.locator('#editor-form button[type=submit]').click();page.wait_for_selector('#editor[open]',state='hidden')
    page.click('[data-plus=cash-capital]');page.locator('#editor [name=capital]').fill('50000');page.locator('#editor-form button[type=submit]').click();page.wait_for_selector('#editor[open]',state='hidden')
    page.click('[data-plus=cash-add]');page.locator('#editor [name=date]').fill('2099-01-01');page.locator('#editor [name=amount]').fill('60000');page.locator('#editor [name=label]').fill('Оплата заводу');page.locator('#editor-form button[type=submit]').click();page.wait_for_selector('#editor[open]',state='hidden')
    assert '10' in page.locator('#cash-panel').inner_text()
    page.click('[data-plus=position-add]');page.locator('#editor [name=title]').fill('Стул');page.locator('#editor [name=budget]').fill('50000');page.locator('#editor-form button[type=submit]').click();page.wait_for_selector('#editor[open]',state='hidden')
    assert len(work.db.get('basket','main')['lot_ids'])==2
    print('Basket and cash calendar passed',flush=True)
    supplier=post(work,'supplier',{'name':'Тестовый завод','kind':'manufacturer','email':'supplier@example.com'})
    page.click('[data-plus=ops-reload]');page.reload(wait_until='networkidle');page.wait_for_selector('#rfq-panel')
    page.click('[data-plus=rfq-create]');page.locator('#editor [name=supplier_id]').select_option(supplier['id']);page.locator('#editor-form button[type=submit]').click();page.wait_for_selector('#editor [name=recipient]')
    assert page.locator('#editor [name=recipient]').input_value()=='supplier@example.com'
    page.locator('#editor-form button[type=submit]').click();page.wait_for_selector('#editor[open]',state='hidden')
    assert work.db.list('outbox')==[]
    print('RFQ draft saved without sending',flush=True)
    page.click('[data-plus=rfq-import]');page.locator('#editor input[type=file]').set_input_files({'name':'reply.txt','mimeType':'text/plain','buffer':'Цена: 27000 KZT\nВ наличии: 8\nДоставка: 5 дней'.encode()});page.locator('#editor-form button[type=submit]').click();page.wait_for_selector('#editor[open]',state='hidden')
    page.click('[data-plus=reply-view]');page.wait_for_selector('#editor[open]');assert '27000' in page.locator('#editor').inner_text();page.locator('#editor-form button[type=submit]').click();page.wait_for_selector('#editor[open]',state='hidden')
    page.click('[data-plus=backup-create]');page.wait_for_function("()=>document.querySelector('#toast').textContent.includes('Полная копия создана')",timeout=20000)
    page.screenshot(path=str(out/'operations.png'),full_page=True)
    # Original rendering through the actual bundled PDFium code path.
    raw=(ROOT/'artifacts'/'qa-spec.pdf').read_bytes();from tender.procurement import read_document
    doc=work.db.document(raw,'spec.pdf',read_document(raw,'spec.pdf')['text'],lot['id'])
    ev=browser.new_page();ev.on('pageerror',lambda e:errors.append(str(e)));ev.goto(base+'/evidence?id='+doc['id']);ev.wait_for_selector('#image img',timeout=20000);ev.screenshot(path=str(out/'evidence.png'),full_page=True);ev.close()
    page.set_viewport_size({'width':390,'height':844});page.click('[data-tab=hunt]');page.wait_for_selector('#hunt-form');page.screenshot(path=str(out/'mobile.png'),full_page=True)
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
    assert not errors,errors
    browser.close();print(json.dumps({'ui':'passed','errors':errors,'screenshots':str(out),'lots':len(server.app.store.lots())}))
finally:server.shutdown();server.server_close()
