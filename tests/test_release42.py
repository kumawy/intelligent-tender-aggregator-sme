"""Regression tests for the second audit, with isolated data and synthetic partner exports."""
import base64
import threading
import time
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,Mock
from app import Application
from tender.procurement import validate_lot,draft_from_text
from tender.parsers import now,parse_csv,parse_yml,product_record
from tender.vendor_data import parse_feed,lookup
from tender.matching import validate_request,evaluate,rank
from tender.readiness import assess
from tender.intelligence import review_text
from tender.lot_rules import admission
from tender.workspace_api import post
from tender.consolidate import companies

STALE='2020-01-01T00:00:00Z'
DOC='Габариты стола (Д×Ш×В) не менее 1200×700×800 мм. Нагрузка на столешницу не менее 150 кг.'
XML="""<kaspi_catalog date="{date}" xmlns="kaspiShopping"><company>Тест</company><offers><offer sku="12">
<model>Стол монтажный металлический</model><availabilities>
<availability available="yes" storeId="A" stockCount="20"/>
<availability available="yes" storeId="B" stockCount="1"/>
<availability available="yes" storeId="C" stockCount="21" preOrder="2"/>
</availabilities><price>30000</price></offer></offers></kaspi_catalog>"""


class Audit(unittest.TestCase):
    def setUp(self):
        self.lot=validate_lot(dict(title='Стол монтажный металлический',quantity=2,budget=96000,unit='шт'))
        self.req=validate_request(self.lot)

    def row(self,**kwargs):
        return product_record(**dict(dict(title=self.lot['title'],price=30000,currency='KZT',shipping=0,stock=2,
                               url='https://satu.kz/p1234.html',seller='Сталь'),**kwargs))

    def workspace(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        app=Application(Path(folder.name))
        self.addCleanup(app.workspace.stop.set)
        app.store.save_lot(self.lot)
        return app.workspace

    def test_inventory_dates(self):
        for stamp,expected in [(STALE,'fail'),('','unknown'),('broken','unknown'),('2099-03-04T15:00:00Z','unknown'),(now(),'pass')]:
            with self.subTest(stamp=stamp):
                offer=dict(title=self.lot['title'],price=30000,currency='KZT',unit='шт',fetched_at=stamp,stock=3)
                item=parse_feed(json.dumps([offer]),'price.json')[0][0]
                checked=evaluate(item,self.req)
                self.assertEqual(checked['freshness'],expected)
                report=assess(self.lot,[item],{},{},{})
                if expected!='pass':
                    self.assertFalse(checked['eligible'])
                    self.assertFalse(any(r['id']=='availability' and r['status']=='pass' for r in report['checklist']))

    def test_csv_and_yml(self):
        a=parse_csv('Название;Цена;Валюта;Остаток;Дата выгрузки;Склад\nСтол;30000;KZT;10;23.11.2020 11:00;Астана')[0][0]
        b=parse_yml('<yml_catalog date="2020-01-01 12:00"><shop><offers><offer><name>Стол</name><price>100</price><stock>3</stock></offer></offers></shop></yml_catalog>')[0][0]
        self.assertEqual(a['warehouse'],'Астана')
        for item in (a,b):
            self.assertEqual(evaluate(item,self.req)['freshness'],'fail')

    def test_kaspi_stocks_are_separate(self):
        products=parse_yml(XML.format(date=now()))[0]
        result=rank(products,self.req)
        self.assertEqual(len(result),3)
        self.assertEqual([r['warehouse'] for r in result if r['eligible']],['A'])
        self.assertIsNone(next(r['stock'] for r in result if r['warehouse']=='C'))
        xml=XML.replace('<price>30000</price>','<cityprices><cityprice cityId="100">30000</cityprice></cityprices>')
        item=parse_yml(xml.format(date=now()))[0][0]
        self.assertIsNone(item['stock'])
        self.assertEqual(item['price_city'],'100')

    def test_supplier_secret_and_download(self):
        w=self.workspace()
        supplier=post(w,'supplier',dict(name='Тест',price_url='https://vendor.example/stock',price_token='sample-private-key',auto_prices=True))
        self.assertNotIn('sample-private-key',json.dumps(w.state()))
        self.assertTrue(supplier['auto_prices'])
        with patch('tender.workspace_api.request_json',return_value=XML.format(date=now()).encode()) as req:
            self.assertEqual(post(w,'supplier/prices',{'id':supplier['id']})['count'],3)
            req.assert_called_once_with(supplier['price_url'],token='sample-private-key',raw_file=True)
        self.assertFalse(post(w,'supplier',dict(supplier,price_url='https://new.example/stock'))['price_auth'])

    def test_complete_items(self):
        rows=[self.row(title=x) for x in ('Полка для монтажного стола металлическая','Комплект ножек для стола монтажный металлический',
            'Стол металлический монтажный без столешницы','Стол компьютерный из стали','Стол обеденный','Стол монтажный из фанеры')]
        self.assertFalse(rank(rows,self.req))
        self.assertTrue(rank([self.row()],self.req)[0]['eligible'])
        self.assertFalse(assess(self.lot,rows,{},{},{})['offers'])

    def test_pack(self):
        l=validate_lot(dict(title='Бумага А4',unit='пачка',quantity=20,requirements='Листов в пачке = 500'))
        for t in ('Бумага А4 250 л.','Бумага А4 250 листов'):
            self.assertFalse(assess(l,[self.row(title=t,unit='пачка',stock=100)],{},{},{})['offers'])

    def test_completion_waits_for_lot(self):
        w=self.workspace()
        started,finish=threading.Event(),threading.Event()
        save=w.app.store.save_lot
        def delay(row):
            started.set()
            finish.wait(4)
            save(row)
        with patch.object(w.app.store,'save_lot',side_effect=delay):
            job=w.app.start(dict(self.lot,lot_id=self.lot['id'],sources=[],use_catalog=True))
            try:
                self.assertTrue(started.wait(3))
                self.assertEqual(w.app.get(job['id'])['state'],'running')
            finally:
                finish.set()
            for _ in range(80):
                if w.app.get(job['id'])['state']!='running':
                    break
                time.sleep(.05)
            self.assertEqual(w.app.get(job['id'])['state'],'done')
            self.assertEqual(w.lot(self.lot['id'])['last_job_id'],job['id'])

    def test_dimensions(self):
        draft=draft_from_text('[Страница 4]\n'+DOC)
        self.assertEqual(set(draft['requirements'].splitlines()),{'Длина >= 1200 мм','Ширина >= 700 мм','Высота >= 800 мм','Нагрузка >= 150 кг'})
        self.assertEqual(draft['technical_evidence']['Длина >= 1200 мм']['page'],'4')
        p=self.row(specs={'Габариты (Д×Ш×В)':'120×75×80 см','Максимальная нагрузка':'155 кг'})
        self.assertTrue(evaluate(p,dict(self.req,requirements=draft['requirements']))['eligible'])
        self.assertEqual(evaluate(dict(p,specs={'Нагрузка':'100 кг'}),dict(self.req,requirements=draft['requirements']))['technical'],'fail')
        self.assertIn('Ширина >= 700 мм',draft_from_text('Длина не менее 1200 мм, ширина не менее 700 мм, высота 800 мм.')['requirements'].splitlines())

    def test_admission(self):
        for rule in ('Требуется наличие лицензии на поставку. Доставка не требуется.',
                     'Закупка проводится среди организаций инвалидов',
                     'Участие разрешено исключительно субъектам малого предпринимательства'):
            self.assertTrue(admission(dict(self.lot,raw_spec=rule),{}, {})['blocked'])
        self.assertFalse(admission(dict(self.lot,raw_spec='Лицензия не требуется.'),{}, {})['blocked'])

    def test_budget_and_duplicates(self):
        p=self.row(price=55000)
        blank=self.row(price=55000,seller='',url=p['url']+'?utm_source=test')
        rows=rank([blank,p],dict(self.req,budget_vat='excluded'))
        self.assertEqual(len(rows),1)
        self.assertFalse(rows[0]['eligible'])
        self.assertEqual(rows[0]['budget_status'],'above')
        self.assertEqual(rows[0]['seller'],'Сталь')
        report=assess(self.lot,[blank,p],{},{},{})
        self.assertEqual(len(report['offers']),1)
        self.assertEqual(report['decision']['state'],'blocked')
        self.assertIn('budget_limit',[r['id'] for r in report['decision']['reasons']])
        self.assertEqual(len(rank([p,self.row(price=55000,seller='Другой')],self.req)),2)
        self.assertEqual(len(companies([{'name':'ТОО «Сталь»'},{'name':'Сталь'}])),1)

    def test_real_audit_shape_for_contacts(self):
        net=Mock()
        data=[{'@type':'Organization','name':'Площадка','telephone':'+70000000001'},
              {'@type':'Organization','name':'ТОО «Пример»','telephone':'+70000000002','contactPoint':{'email':'test@example.org'}}]
        url='https://satu.kz/c1234.html'
        net.get.return_value=('<script type="application/ld+json">'+json.dumps(data)+'</script>',url)
        r=lookup(net,url,'Пример')
        self.assertEqual((r['phone'],r['email']),('+70000000002','test@example.org'))
        self.assertEqual(r['sources']['phone'],url)

    def test_controlled_ai(self):
        quote='Яркость не менее 300 кд/м²'
        response={'conditions':[{'category':'technical','quote':quote,'requirement':quote,'check':'Яркость >= 300 кд/м²'},
                                {'category':'technical','quote':quote,'requirement':'Масса 5 кг','check':'Масса = 5 кг'}]}
        with patch('tender.intelligence.request_json',return_value={'choices':[{'message':{'content':json.dumps(response)}}]}):
            review=review_text('[Страница 2]\nИзделие. '+quote,ai=dict(enabled=True,url='https://example.org',model='sample'))
        self.assertIn('Яркость >= 300 кд/м²',review['draft']['requirements'])
        self.assertNotIn('Масса',review['draft']['requirements'])
        self.assertTrue(any(c.get('page')=='2' for c in review['conditions'] if c['method']=='ai'))

    def test_lot_upload(self):
        w=self.workspace()
        link='https://eep.mitwork.kz/ru/files/download/example/'
        lot=dict(self.lot,source_url='https://eep.mitwork.kz/ru/publics/lot/712182',lot_number='712182',
                 attachments=[dict(url=link,title='ТЗ.pdf')])
        w.app.store.save_lot(lot)
        payload=dict(lot_id=lot['id'],filename='test.txt',original_link=link)
        with self.assertRaises(ValueError):
            post(w,'document',dict(payload,data=base64.b64encode(('Лот № 712174\n'+DOC).encode()).decode()))
        with patch.object(w.app.searcher.network,'get_bytes',side_effect=AssertionError('cannot fetch')):
            post(w,'document',dict(payload,data=base64.b64encode(('Лот № 712182\n'+DOC).encode()).decode()))
        saved=w.lot(lot['id'])
        self.assertFalse(saved['document_warnings'])
        self.assertIn('Нагрузка >= 150 кг',saved['requirements'])
