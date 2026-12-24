import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch,Mock

from app import Application
from tender.autosearch import samruk_attachments,unit_name
from tender.browser_import import parse_browser_capture
from tender.bidpack import build_pack
from tender.lot_documents import signature
from tender.matching import rank,validate_request
from tender.parsers import product_record,parse_html,now
from tender.procurement import validate_lot,draft_from_text
from tender.readiness import assess
from tender.technical import selected_text
from tender.vendor_data import parse_feed,lookup,inventory
from tender.workspace_api import post

SPEC="""[Страница 3]
Техническая спецификация
Лот № 3 (116-1 Т, 4608254) Бумага для офисного оборудования
Бумага класса А, формат A-4, плотность не менее 80 г/м², пачка – 500 листов
Белизна не менее 146 CIE, толщина 106 мкн, вес пачки 2,49 кг.
Қалды = 8күн
Құны = 240 000 ₸"""


class SupplierFlow(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app=Application(Path(temp.name))
        self.w=self.app.workspace
        self.addCleanup(self.w.stop.set)
        self.lot=validate_lot(dict(title='Бумага',lot_number='4608254',unit='одна пачка',quantity=336,budget=840000))
        self.app.store.save_lot(self.lot)

    def test_spec_targets_one_lot(self):
        section=selected_text('Лот № 1 (ABC, 8888888)\nМощность: 80 Вт\n'+SPEC,'4608254')
        self.assertNotIn('Мощность',section)
        self.assertEqual(selected_text(SPEC,'8888888'),'')
        draft=draft_from_text(section)
        self.assertEqual(draft['fields']['lot_number'],'4608254')
        for key in ('Листов в пачке = 500','Толщина = 106 мкм','Белизна >= 146 CIE','Масса пачки = 2.49 кг'):
            self.assertIn(key,draft['requirements'])
            self.assertEqual(draft['technical_evidence'][key]['page'],'3')
        self.assertNotIn('Құны',draft['requirements'])
        self.assertNotIn('Қалды',draft['requirements'])

    def test_inline_download_before_first_search(self):
        key='tender'
        doc='https://example.org/file.txt'
        self.w.db.put('tender',dict(id=key,lot_number='4608254',title='Бумага',unit='одна пачка',quantity=336,
                                    attachments=[{'url':doc,'title':'Lot_4608254.txt'}]))
        with patch.object(self.app.searcher.network,'get_bytes',return_value=(SPEC.encode(),doc)):
            saved=self.w.adopt(key)
        self.assertIn('Масса пачки = 2.49 кг',saved['requirements'])
        self.assertEqual(saved['unit'],'пачка')
        self.assertEqual(saved['query'],'бумага А4')

    def test_explicit_pack_size_in_product_name(self):
        lot=dict(self.lot,requirements='Листов в пачке = 500')
        p=product_record(title='Бумага A4, 250 листов',unit='пачка',price=500,currency='KZT')
        self.assertIsNone(assess(lot,[p],{},{},{})['selected'])

    def test_automatic_attachment_analysis(self):
        ident=self.lot['id']
        for name,text in [('snapshot.txt','[Страница 1]\nМощность: 850 Вт'),('actual.txt',SPEC),('other.txt','Лот № 783045\nЦвет: черный')]:
            self.w.db.document(text.encode(),name,text,ident)
        task=self.w.queue('prepare',ident)
        for _ in range(2):
            self.w.task_step(task)
        lot=self.w.lot(ident)
        self.assertIn('Листов в пачке = 500',lot['requirements'])
        self.assertNotIn('Мощность',lot['requirements'])
        self.assertNotIn('Цвет',lot['requirements'])
        self.assertEqual(self.w.context(ident)['review']['sources'],['actual.txt'])

    def test_metal_workbench(self):
        lot=validate_lot(dict(title='Стол',raw_spec='металлический, для сборочных/ремонтных/радиомонтажных работ',quantity=2))
        req=validate_request(lot)
        self.assertIn('монтажный',req['query'])
        rows=[product_record(title='Стол '+s,price=12000,currency='KZT') for s in ('обеденный','компьютерный','складной, фанера','монтажный из стали')]
        result=rank(rows,req)
        self.assertEqual([r['title'] for r in result],['Стол монтажный из стали'])
        self.assertEqual(assess(lot,rows[:3],{},{},{})['selected'],None)
        self.assertEqual(len(rank(rows,validate_request({'query':'стол'}))),4)
        for name in ('Стол разделочный из нержавеющей стали','Стол монтажный','Стол металлический'):
            p=product_record(title=name,price=15000,currency='KZT')
            self.assertIsNone(assess(lot,[p],{},{},{})['selected'])

    def test_units_block_profit_and_exports(self):
        self.assertEqual(unit_name('пач.'),'пачка')
        for unit in ('шт','упаковка','комплект'):
            wrong=product_record(title='Бумага',unit=unit,price=670,currency='KZT')
            with patch('tender.readiness.calculate',side_effect=AssertionError('must not calculate')):
                report=assess(self.lot,[wrong],{},dict(product_id=wrong['id']),{})
            self.assertIsNone(report['selected'])
            self.assertFalse(report['offers'])
            context={**self.w.context(self.lot['id']),'report':report}
            package=zipfile.ZipFile(io.BytesIO(build_pack(context,{},self.w.db)))
            export=json.loads(package.read('04-exchange-1c-crm.json'))
            self.assertFalse(export['product'])
            self.assertIsNone(export['economics'].get('profit'))
        item=product_record(title='Бумага',price=670,unit='пач.',currency='KZT')
        self.assertEqual(assess(self.lot,[item],{},{},{})['selected']['economy']['purchase'],225120)

    def test_admission_before_search(self):
        self.lot['conditions']=['Приоритет производителей холдинга']
        self.app.store.save_lot(self.lot)
        key=self.lot['id']
        with patch.object(self.app.searcher,'search') as search:
            with self.assertRaisesRegex(ValueError,'приостановлен'):
                self.app.start(dict(self.lot,lot_id=key))
            search.assert_not_called()
        task=self.w.queue('prepare',key)
        for _ in range(2):self.w.task_step(task)
        self.assertEqual(task['state'],'needs_review')
        post(self.w,'company',dict(name='company',bin='123456789012',producer=True))
        self.assertTrue(self.w.access(self.lot)['blocked'])
        post(self.w,'case',dict(lot_id=key,company_reviewed=True,access_evidence='test document'))
        self.assertFalse(self.w.access(self.lot)['blocked'])
        post(self.w,'company',dict(name='different',bin='123456789013',producer=True))
        self.assertTrue(self.w.access(self.lot)['blocked'])

    def test_confirmation_inventory(self):
        p=product_record(title='Бумага',price=900,currency='KZT',unit='пачка')
        key=self.lot['id']
        self.app.store.save(dict(id='abc',state='done',request=self.lot,products=[p],created_at=now()))
        self.w.db.put('supplier',{'id':'one','name':'Тест'})
        self.w.db.put('case',dict(id=key,job_id='abc',product_id=p['id'],supplier_id='one'))
        answer=dict(stock='pass',stock_quantity=336,stock_unit='шт',delivery='unknown',payment='unknown',documents='unknown',valid_until='2099-12-01',evidence='test')
        def status():
            return next(r['status'] for r in self.w.context(key)['report']['checklist'] if r['id']=='availability')
        self.assertEqual(status(),'unknown')
        with self.assertRaises(ValueError):post(self.w,'case',dict(lot_id=key,confirmation=answer))
        for amount,expected in [(330,'fail'),(340,'pass')]:
            post(self.w,'case',dict(lot_id=key,confirmation=dict(answer,stock_unit='пачка',stock_quantity=amount)))
            self.assertEqual(status(),expected)
        post(self.w,'case',dict(lot_id=key,supplier_id='two'))
        self.assertEqual(status(),'unknown')

    def test_merchant_json_and_contacts(self):
        obj={'@type':'Product','name':'Монитор','offers':{'@type':'Offer','price':12000,'priceCurrency':'KZT','inventoryLevel':{'value':8,'unitCode':'C62'},
             'seller':{'name':'ABC','contactPoint':{'telephone':'+7 000 000 00 00','email':'sales@example.org'}}}}
        item=parse_html('<script type="application/ld+json">'+json.dumps(obj)+'</script>','https://example.org')[0][0]
        self.assertEqual(item['stock'],8)
        self.assertEqual(item['email'],'sales@example.org')
        for value in ('в наличии','от 3 до 100',-1,True,{'maxValue':5},{'value':5,'unitText':'пач.'}):
            self.assertIsNone(inventory(value,'шт'))
        obj=dict(name='Бумага',price=1200,currency='KZT',unit='пач.',stock=0)
        rows,_=parse_feed(json.dumps([obj]),'export')
        self.assertFalse(rows[0]['available'])
        with self.assertRaises(ValueError):
            parse_feed(json.dumps([dict(obj,stock_unit='шт')]),'export')

    def test_same_site_only(self):
        network=Mock()
        network.get.side_effect=[('<a href="https://external.example/contacts">Контакты</a><a href="/contact">Контакты</a>','https://test.example/'),
            ('<a href="mailto:sales@test.example">Эл. почта</a><a href="tel:+70000000000">Телефон</a>','https://test.example/contact')]
        result=lookup(network,'https://test.example/','Компания')
        self.assertEqual(network.get.call_args.args,('https://test.example/contact',))
        self.assertEqual(result['email'],'sales@test.example')
        self.assertEqual(result['phone'],'+70000000000')

    def test_browser_inventory_must_be_reviewed(self):
        row=dict(title='paper',url='https://ozon.kz/product/paper-123/',price=1500,currency='KZT',unit='пачка',stock_unit='пачка',stock=60)
        def imported():
            return parse_browser_capture(json.dumps(dict(format='tenderscout-browser-v1',captured_at=now(),source_url=row['url'],products=[row])))[0][0]
        self.assertIsNone(imported()['stock'])
        row.update(stock_reviewed=True)
        self.assertEqual(imported()['stock'],60)
        row.update(stock_unit='шт')
        with self.assertRaises(ValueError):imported()

    def test_samruk_attachment_and_stable_signature(self):
        data={'lotDocuments':[dict(fileUid='123456789-xyz',documentCategory='LOT_TECHNICAL_SPECIFICATION',fileName='Lot_4608254.pdf'),
                              dict(fileUid='other',documentCategory='OTHER')]}
        self.assertEqual(len(samruk_attachments(data)),1)
        self.assertEqual(signature(dict(text='Лот\nПросмотров - 65\nСтол')),signature(dict(text='Лот\nПросмотров - 68\nСтол')))
        self.assertNotEqual(signature(dict(text='Цена 65')),signature(dict(text='Цена 68')))
