import json
import unittest
from datetime import datetime, timezone
from tender.browser_import import parse_browser_capture
from tender.matching import evaluate, validate_request
from tender.parsers import parse_html


class BrowserImportTests(unittest.TestCase):
    def data(self):
        return {"format":"tenderscout-browser-v1","source":"Ozon","source_url":"https://ozon.kz/search/?text=стол",
                "captured_at":datetime.now(timezone.utc).isoformat(),
                "products":[{"title":"Стол кухонный","price":25000,"currency":"KZT","url":"https://ozon.kz/product/stol-123/","stock":100,"shipping":0}]}

    def test_capture_preserves_currency_and_time_but_not_unverified_conditions(self):
        data=self.data()
        products,warnings=parse_browser_capture(json.dumps(data))
        p=products[0]
        self.assertEqual(p['source'],'Ozon')
        self.assertEqual(p['origin'],'browser')
        self.assertEqual(p['fetched_at'],data['captured_at'])
        self.assertIsNone(p['stock']);self.assertIsNone(p['shipping'])
        self.assertTrue(warnings)
        result=evaluate(p,validate_request({'query':'стол','quantity':2,'requirements':'стол'}))
        self.assertFalse(result['confirmed'])
        self.assertIn('способ оплаты',' '.join(result['risks']))

    def test_invalid_or_spoofed_captures_are_rejected(self):
        for field,value in [('currency',''),('price',0),('price',-5),('url','javascript:alert(1)'),('url','https://ozon.kz.evil.invalid/product/123'),('url','https://ozon.kz/my/order/123')]:
            with self.subTest(field=field,value=value):
                data=self.data();data['products'][0][field]=value
                with self.assertRaises(ValueError):parse_browser_capture(json.dumps(data))
        data=self.data();data['captured_at']='2099-01-01T00:00:00Z'
        with self.assertRaises(ValueError):parse_browser_capture(json.dumps(data))

    def test_alser_price_excludes_credit_and_old_price(self):
        html='''<a href="https://alser.kz/p/monitor-samsung"><article class="product-card"><div class="product-card__title">Монитор Samsung</div><div class="installment">2 707₸ x 24</div><span class="info-container-product-price">64 990₸</span><span class="product-card__old-price">99 990₸</span></article></a>'''
        products,_=parse_html(html,'https://alser.kz/search?q=Samsung','Alser')
        self.assertEqual(len(products),1)
        self.assertEqual(products[0]['price'],64990)
        self.assertEqual(products[0]['url'],'https://alser.kz/p/monitor-samsung')

    def test_sulpak_actual_price_and_display_condition(self):
        html='''<div class="product__item" data-name="Смартфон Samsung"><a href="/g/samsung">Фото</a><div class="product__item-price-old">899 990 ₸</div><div class="product__item-price">649 890 <span>₸</span></div><div class="product__item-showcase">На витрине</div></div>'''
        products,_=parse_html(html,'https://www.sulpak.kz/Search?query=Samsung','Sulpak')
        self.assertEqual(products[0]['price'],649890)
        self.assertIn('Витринный',products[0]['price_note'])
        self.assertIsNone(products[0]['available'])


if __name__=='__main__':unittest.main()
