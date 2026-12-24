import json
import unittest
from tender.parsers import image_url, parse_html, parse_csv, parse_yml, product_record
from tender.browser_import import parse_browser_capture


class PhotoTests(unittest.TestCase):
    def test_schema_images_stay_attached_to_their_product(self):
        nodes = [dict({'@type': 'Product'}, name='Стол А', url='/p1', image=[{'@type': 'ImageObject', 'contentUrl': '/photos/a.jpg'}], offers={'price': 10, 'priceCurrency': 'KZT'}),
                 dict({'@type': 'Product'}, name='Стол Б', url='/p2', offers={'price': 20, 'priceCurrency': 'KZT'})]
        markup = '<meta property="og:image" content="https://shop.kz/category.jpg"><script type="application/ld+json">' + json.dumps(nodes) + '</script>'
        products, _ = parse_html(markup, 'https://shop.kz/search')
        self.assertEqual(products[0]['image_url'], 'https://shop.kz/photos/a.jpg')
        self.assertEqual(products[1]['image_url'], '')

    def test_metadata_image_on_product_page(self):
        products, _ = parse_html('<meta property="og:title" content="Стол"><meta property="product:price:amount" content="100"><meta property="og:image" content="//shop.kz/table.jpg">', 'https://shop.kz/p1')
        self.assertEqual(products[0]['image_url'], 'https://shop.kz/table.jpg')

    def test_store_images_are_scoped_to_cards(self):
        markup = '<img src="https://alser.kz/logo.png"><a href="/p/table"><article class="product-card"><img src="data:image/gif;base64,R0" data-src="https://alser.kz/table.jpg"><div class="product-card__title">Стол</div><span class="info-container-product-price">27 000₸</span></article></a>'
        products, _ = parse_html(markup, 'https://alser.kz/search?q=table')
        self.assertEqual(products[0]['image_url'], 'https://alser.kz/table.jpg')
        self.assertEqual(products[0]['price'], 27000)

    def test_imports_preserve_photos_without_changing_offer_identity(self):
        csv, _ = parse_csv('название;цена;валюта;фото\nСтол;200;KZT;https://shop.kz/table.jpg')
        yml, _ = parse_yml('<yml_catalog><shop><offers><offer><name>Стол</name><picture>https://shop.kz/table.jpg</picture></offer></offers></shop></yml_catalog>')
        capture = {'format': 'tenderscout-browser-v1', 'source_url': 'https://ozon.kz/search/', 'captured_at': '2026-01-01T00:00:00Z', 'products': [{'title': 'Стол', 'price': 200, 'currency': 'KZT', 'url': 'https://ozon.kz/product/123/', 'image_url': 'https://ir.ozone.ru/table.jpg'}]}
        browser, _ = parse_browser_capture(json.dumps(capture))
        self.assertEqual(csv[0]['image_url'], yml[0]['image_url'])
        self.assertEqual(browser[0]['image_url'], 'https://ir.ozone.ru/table.jpg')
        self.assertEqual(product_record(title='Стол')['id'], product_record(title='Стол', image_url='https://shop.kz/table.jpg')['id'])

    def test_unsafe_images_are_ignored_and_offer_is_kept(self):
        for url in ['javascript:alert(1)', 'data:image/svg+xml,test', 'http://shop.kz/p.jpg', 'https://localhost/a', 'https://127.0.0.1/a', 'https://[::1]/a', 'https://user:password@shop.kz/a', 'https://shop.kz:8765/a', 'https://printer.local/a']:
            with self.subTest(url=url):
                self.assertEqual(image_url(url), '')
                self.assertEqual(product_record(title='Стол', image_url=url)['title'], 'Стол')


if __name__ == '__main__':
    unittest.main()
