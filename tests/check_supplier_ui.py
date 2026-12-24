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
OUT=ROOT/'artifacts'/('ui41-'+uuid.uuid4().hex[:8])
server=make_server(0,OUT)
work=server.app.workspace
threading.Thread(target=server.serve_forever,daemon=True).start()
post(work,'settings',{'sources':[],'discover_suppliers':False})
lot=validate_lot(dict(title='Бумага',query='Бумага А4',budget=840000,quantity=336,unit='одна пачка',
                      conditions=['Приоритет производителей холдинга'],requirements='Формат = A4'))
work.app.store.save_lot(lot)
url=f'http://127.0.0.1:{server.server_port}/workspace'
errors=[]
try:
 with sync_playwright() as pw,patch.object(work.app.searcher.network,'get',return_value=('<a href="mailto:sales@company.example">Отдел продаж</a><a href="tel:+70000000000">Телефон</a>','https://company.example/')):
  b=pw.chromium.launch(channel='msedge',headless=True)
  p=b.new_page(viewport={'width':1460,'height':960})
  p.set_default_timeout(11000)
  p.on('pageerror',lambda e:errors.append(str(e)))
  p.goto(url,wait_until='networkidle')
  p.wait_for_selector('#hunt-form')
  p.evaluate('()=>{U.form.web=false;startLot(S.context.lot)}')
  p.wait_for_selector('#review-flags [name=access_evidence]')
  assert not work.app.jobs
  p.screenshot(path=str(OUT/'admission.png'))
  p.click('[data-tab=company]')
  p.fill('#company-form [name=name]','Example')
  p.fill('#company-form [name=bin]','123456789012')
  p.check('[name=producer]')
  p.click('#company-form .primary')
  p.wait_for_function('()=>!S.busy && S.data.company.producer')
  p.click('[data-tab=documents]')
  p.fill('#review-flags [name=access_evidence]','test evidence')
  p.check('#review-flags [name=company_reviewed]')
  p.click('#review-flags .primary')
  p.wait_for_function('()=>!S.busy && S.context.report.access.verified')
  p.click('[data-tab=hunt]')
  p.click('[data-u=prices]')
  records=[dict(title='Бумага A4',price=v,currency='KZT',unit=u,stock=400,seller='Example',specs={'Формат':'A4'}) for u,v in [('шт',670),('пач.',2200)]]
  p.locator('#editor input[type=file]').set_input_files(dict(name='feed.json',mimeType='application/json',buffer=json.dumps(records).encode()))
  p.click('#editor-form .primary')
  p.wait_for_selector('#editor[open]',state='hidden')
  p.evaluate('()=>{U.form.web=false;startLot(S.context.lot)}')
  p.wait_for_selector('.product4 [data-u=choose]')
  assert p.locator('.product4 [data-u=choose]').count()==1
  assert 'Другая единица' in p.locator('#right-lane').inner_text()
  p.screenshot(path=str(OUT/'prices.png'))
  p.click('.product4 [data-u=choose]')
  p.wait_for_function('()=>!S.busy && S.context.report.selected?.product.price===2200')
  p.click('[data-tab=suppliers]')
  p.click('[data-act=supplier][data-id=""]')
  p.fill('#editor [name=name]','Example')
  p.fill('#editor [name=url]','https://company.example/')
  p.click('#lookup-contact')
  p.wait_for_function("()=>document.querySelector('#editor [name=email]').value==='sales@company.example'")
  p.click('#editor-form .primary')
  p.click('[data-act=assign-supplier]')
  p.wait_for_function('()=>!S.busy && S.context.supplier?.name==="Example"')
  p.click('[data-tab=documents]')
  p.click('[data-act=confirmation]')
  p.fill('#editor [name=stock_quantity]','300')
  p.fill('#editor [name=valid_until]','2099-01-01T12:00')
  p.fill('#editor [name=evidence]','test quote')
  p.click('#editor-form .primary')
  p.wait_for_function("()=>S.context.report.checklist.some(x=>x.id==='availability'&&x.status==='fail')")
  assert not errors and not work.db.list('outbox'),errors
  print('UI 4.1 passed: admission, JSON, unit mismatch, public contact lookup, supplier stock, no messages')
  b.close()
finally:
 work.stop.set()
 server.shutdown()
 server.server_close()
