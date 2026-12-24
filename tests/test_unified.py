import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import Application
from tender import autosearch as auto
from tender.workspace_api import post
from tender.connections import supplier_discovery,SUPPLIER_KINDS
from tender.directories import contacts,extract_tenderbot
from tender.parsers import parse_html,parse_yml
from tender.network import Network,FetchError

SATU='''<div data-qaid="product_block"><a href="/p123-stol.html" data-qaid="product_link"><span data-qaid="product_name">Стол кухонный</span><img src="https://images.satu.kz/test.jpg"></a>
<div data-qaid="product_price" data-qaprice="24000" data-qacurrency="₸/шт.">от 24 000 ₸</div>
<a href="/c345-seller.html"><span data-qaid="company_name">Компания А</span></a></div>'''
class PortalTests(unittest.TestCase):
 def test_mitwork_lot_isolated(self):
  rows,_=auto.parse_listing('<tr class="item"><td>123</td><td><a href="/ru/publics/lot/123">Стол</a><span class="label">31</span></td><td>Стальной</td><td>96 000,00 KZT</td><td><a title="Заказчик">000</a></td><td>Опубликован</td></tr>','https://eep.mitwork.kz/ru/publics/lots','public_mitwork')
  row=auto.enrich_mitwork('<meta name="description" content="Лот #123 срок до - 2099-12-22 18:00:16"><table id="w0"><tr><th>Расчет полной стоимости</th><td>48 000,00 KZT x 2 Штука = 96 000,00 KZT</td></tr></table><table><tr><th>Количество</th><td>18</td></tr></table>',rows[0])
  self.assertEqual((row['budget'],row['quantity'],row['unit']),(96000,2,'шт'))
  self.assertEqual(row['customer'],'Заказчик')
  self.assertEqual(row['deadline'],'2099-12-22T18:00:16+05:00')

 def test_samruk_individual_lot(self):
  rows,_=auto.samruk_listing([{'id':7,'nameRu':'Стол','sumTruNoNds':70000,'lotStatus':'PUBLISHED','acceptanceEndDateTime':'2099-01-01T00:00:00Z'}],{'page':1,'query':'стол'},auto.validate({}))
  with patch.object(auto,'samruk_data',return_value={'id':7,'mkei':{'ru':'Штука'},'count':2,'tenderSubjectType':'GOODS','truHistory':{'code':'31'}}):
   row=auto.enrich(rows[0],None)
  self.assertEqual((row['quantity'],row['unit'],row['budget'],row['enstru']),(2,'шт',70000,'31'))

 def test_omarket_combined_not_whole_budget(self):
  payload={'data':{'current_page':1,'last_page':2,'data':[{'external_id':305,'active':1,'amount':90000,'expires_at':'2099-01-01','products':[{'id':1,'name_ru':'Стол','amount':60000,'is_otp':1},{'id':2,'name_ru':'Стул','amount':30000}]}]}}
  rows,more=auto.preorders(payload,1)
  self.assertEqual(len(rows),2)
  self.assertNotEqual(rows[0]['id'],rows[1]['id'])
  self.assertEqual(rows[0]['budget'],60000)
  self.assertEqual(auto.match(rows[0],auto.validate({}))[0],'review')
  self.assertIn('page=2',more)
  self.assertIn('ОТП',rows[0]['conditions'])

 def test_saved_filters_and_paste(self):
  with tempfile.TemporaryDirectory() as tmp:
   w=Application(Path(tmp)).workspace
   rows=post(w,'omarket',{'text':'Наименование товара\tКоличество\tЕд. изм.\tСумма\nСтол\t2\tшт\t90 000'})['items']
   self.assertEqual(rows[0]['budget'],90000)
   self.assertEqual(post(w,'hunt/adopt',{'id':rows[0]['id']})['quantity'],2)
   self.assertEqual(post(w,'rule',{'name':'Фильтр','max_budget':'163000'})['max_budget'],163000)
 def test_related_terms_not_verified(self):
  spec={**auto.validate({'query':'стол кухонный'}),'broad':True}
  self.assertEqual(auto.match({'title':'Стол','budget':1500,'status':'Прием заявок'},spec)[0],'review')
  self.assertEqual(auto.match({'title':'Столовая ложка'},spec)[0],'excluded')

class DiscoveryTests(unittest.TestCase):
 def test_satu_prices(self):
  p=parse_html(SATU,'https://satu.kz/search?q=x')[0][0]
  self.assertEqual((p['seller'],p['price_kind'],p['unit'],p['price']),('Компания А','from','шт',24000))
  self.assertIn('/c345-',p['seller_url'])
 def test_open_catalog_without_search_key(self):
  def get(url):
   if 'satu.kz' in url:return SATU,url
   raise FetchError('Ограничение')
  net=Network()
  with patch.object(net,'get',side_effect=get):
   d=supplier_discovery('стол',list(SUPPLIER_KINDS),'',net)
  self.assertIn('Компания А',[x['name'] for x in d['results']])
  self.assertTrue(all(x['verification']=='unverified' for x in d['results']))
  self.assertNotIn('Подключите Serper',str(d))
 def test_tenderbot_contacts(self):
  row=extract_tenderbot('<article class="dist-card"><span class="dist-card__name">Завод</span><span class="dist-card__brands">Столы</span><a href="mailto:office@example.org">email</a><a href="tel:+100">tel</a></article>')[0]
  self.assertEqual((row['email'],row['phone']),('office@example.org','+100'))
 def test_directory_is_not_stock(self):
  self.assertEqual(len(contacts()),13)
  self.assertIn('Al-Style',[x['name'] for x in contacts('ноутбук')])
  self.assertNotIn('STN',[x['name'] for x in contacts('салфетки')])
  self.assertTrue(all('price' not in c for c in contacts()))
 def test_explicit_feed_stock(self):
  rows,_=parse_yml('<yml_catalog><shop><offers><offer available="true"><name>Стол</name><quantity_in_stock>12</quantity_in_stock><price>500</price></offer></offers></shop></yml_catalog>')
  self.assertEqual(rows[0]['stock'],12)
