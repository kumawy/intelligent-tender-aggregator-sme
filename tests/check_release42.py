"""Isolated Edge flow, synthetic data, no external requests."""
from pathlib import Path
from unittest.mock import patch
import threading,sys,uuid,json
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app import make_server
from tender.workspace_api import post
from tender.procurement import validate_lot
OUT=ROOT/'artifacts'/('ui42-'+uuid.uuid4().hex[:8])
server=make_server(0,OUT)
work=server.app.workspace
threading.Thread(target=server.serve_forever,daemon=True).start()
post(work,'settings',{'sources':[],'discover_suppliers':False})
from tender.parsers import product_record,now
from unittest.mock import patch
lot=validate_lot(dict(title='Стол монтажный металлический',budget=96000,quantity=2,unit='шт',lot_number='712182',
                      attachments=[dict(url='https://eep.mitwork.kz/ru/files/download/demo/',title='ТЗ.pdf')]))
lot['document_warnings']=['Вложение не прочитано']
work.app.store.save_lot(lot)
work.app.store.import_products('Каталог',[product_record(title=lot['title'],seller='Example',stock=2,price=55000,
    currency='KZT',unit='шт',source='Test',origin='catalog',reported_at=now(),
    specs={'Габариты (Д×Ш×В)':'120×75×80 см','Нагрузка':'180 кг'})])
url=f'http://127.0.0.1:{server.server_port}/workspace'
errors=[]
try:
 with sync_playwright() as pw,patch.object(work.app.searcher.network,'get_bytes',side_effect=AssertionError('unexpected request')):
  b=pw.chromium.launch(channel='msedge',headless=True)
  p=b.new_page(viewport={'width':1460,'height':960})
  p.set_default_timeout(22000)
  p.on('pageerror',lambda e:errors.append(str(e)))
  p.goto(url,wait_until='networkidle')
  p.wait_for_selector('#hunt-form')
  p.evaluate('()=>{U.form.web=false;startLot(S.context.lot)}')
  p.wait_for_selector('[data-u=attachSpec]')
  p.wait_for_function("()=>U.job?.state==='done'&&!U.batchBusy")
  assert 'Выше бюджета' in p.locator('#right-lane').inner_text()
  p.click('[data-u=attachSpec]')
  text='Лот № 712182\nГабариты стола (Д×Ш×В) не менее 1200×700×800 мм. Нагрузка на столешницу не менее 150 кг.'
  p.locator('#editor input[type=file]').set_input_files(dict(name='spec.txt',mimeType='text/plain',buffer=text.encode()))
  p.click('#editor-form .primary')
  p.wait_for_selector('#editor[open]',state='hidden')
  p.wait_for_function("()=>U.lot?.requirements.includes('150 кг')&&U.job?.state==='done'&&!U.batchBusy")
  assert not p.locator('[data-u=attachSpec]').count()
  p.wait_for_function("()=>S.context?.report?.decision?.state==='blocked' && document.querySelector('#right-lane').innerText.includes('Стоп')",timeout=6000)
  assert p.evaluate('()=>U.job.products[0].checks.length')>=5
  p.screenshot(path=str(OUT/'verified.png'))
  p.click('[data-u=overview]')
  p.wait_for_selector('#content [role=status]')
  body=p.locator('#content').inner_text()
  assert 'выше лимита' in body.lower() and 'Стоп' in body
  p.click('[data-tab=suppliers]')
  p.click('[data-act=supplier][data-id=""]')
  p.fill('#editor [name=name]','Тестовая компания')
  p.fill('#editor [name=price_url]','https://example.org/stock.json')
  p.fill('#editor [name=price_token]','synthetic-example-key')
  p.check('#editor [name=auto_prices]')
  p.click('#editor-form .primary')
  p.wait_for_selector('#editor[open]',state='hidden')
  s=work.db.list('supplier')[0]
  assert s['auto_prices'] and s['price_auth'] and 'synthetic-example-key' not in json.dumps(work.state())
  assert not errors and not work.db.list('outbox'),errors
  print('UI 4.2 passed: document fallback, sizing, total cost limit, decision, official feed form',OUT)
  b.close()
except Exception:
 print('UI errors',errors)
 print('trace',OUT)
 raise
finally:
 work.stop.set()
 server.shutdown()
 server.server_close()
