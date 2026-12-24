"""Unified search on a clean workspace. Only fixture services."""
import threading,uuid,sys
from pathlib import Path
from unittest.mock import patch
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from app import make_server
from test_v3 import GOV
from tender.parsers import product_record
from tender.workspace_api import post
out=ROOT/'artifacts'/'v4-ui';out.mkdir(exist_ok=True)
server=make_server(0,out/('data-'+uuid.uuid4().hex[:8]))
work=server.app.workspace
threading.Thread(target=server.serve_forever,daemon=True).start()
post(work,'settings',{'sources':[],'discover_suppliers':False})
server.app.store.import_products('Каталог',[product_record(title='Стол письменный '+str(i),seller='Мебель',price=24000+i*2500,currency='KZT',source='Прайс-лист',url='https://example.org/'+str(i)) for i in range(5)])
def get_page(url):
 if '/search/lots' in url:return GOV,url
 if '/subpriceoffer/' in url:return '<table><tr><td>Наименование ТРУ</td><td>Стол</td></tr><tr><td>Количество</td><td>2</td></tr><tr><td>Единица измерения</td><td>Штука</td></tr><tr><td>Запланированная сумма</td><td>163000</td></tr></table>',url
 raise ValueError('Not a fixture')
errors=[]
try:
 with patch.object(server.app.searcher.network,'get',side_effect=get_page),sync_playwright() as pw:
  browser=pw.chromium.launch(channel='msedge',headless=True)
  page=browser.new_page(viewport={'width':1440,'height':960})
  page.set_default_timeout(8500)
  page.on('pageerror',lambda err:errors.append(str(err)))
  page.goto(f'http://127.0.0.1:{server.server_port}/workspace',wait_until='networkidle')
  def shot(name):
   page.screenshot(path=str(out/(name+'.png')))
   assert page.evaluate('document.body.scrollWidth <= innerWidth'),name
  try:
   shot('start')
   page.fill('#hunt-form [name=query]','стол')
   page.fill('[name=max_budget]','163000')
   page.click('[data-u=filters]')
   page.locator('[name=hunt_source]').evaluate_all("rows=>rows.forEach(x=>x.checked=x.value==='public_goszakup')")
   page.fill('[name=max_details]','0')
   page.click('.go')
   page.wait_for_selector('[data-u=pick]')
   page.wait_for_selector('.product4')
   page.wait_for_timeout(1400)
   shot('search')
   page.locator('[data-u=pick]').first.click()
   page.wait_for_selector('[data-u=choose]')
   page.click('[data-u=list]');assert page.locator('.as-list').count()
   page.locator('[data-u=choose]').first.click()
   page.wait_for_function('()=>U.lot?.selection?.product?.id')
   assert server.app.store.lots()[0]['selection']['product']['price']==24000
   page.click('[data-u=sellers]');page.wait_for_selector('.vendor')
   page.click('[data-u=offers]');page.click('[data-u=grid]')
   page.set_viewport_size({'width':390,'height':844});shot('mobile')
   page.set_viewport_size({'width':1440,'height':960})
   page.click('[data-u=omarket]')
   page.fill('#editor textarea','Номер предзаказа\tНаименование товара\tКоличество\tЕдиница измерения\tСумма\n123\tСтол\t2\tшт\t96000')
   page.click('#editor-form button[type=submit]');page.wait_for_function('()=>U.fromOrder')
   page.click('[data-u=pick]');page.wait_for_function("()=>U.lot?.lot_number==='123'")
   page.click('[data-u=import]');page.fill('#read4 textarea','Наименование товара: Стол\nКоличество: 2\nЕдиница измерения: Штука\nБюджет: 200000')
   page.click('#read4 [type=submit]');page.wait_for_selector('#editor-form [name=title]')
   print('Draft',page.input_value('#editor-form [name=title]'))
   assert not errors,errors
   print('OK: search, products, sellers, selection, mobile, OMarket, import')
  except Exception:
   print('Errors',errors,page.locator('body').inner_text()[-450:])
   page.screenshot(path=str(out/'error.png'));raise
  finally:browser.close()
finally:server.shutdown();server.server_close();work.stop.set()
