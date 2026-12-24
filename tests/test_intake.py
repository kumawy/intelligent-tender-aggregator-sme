import io
import unittest
from unittest.mock import patch
from tender.procurement import draft_from_text, read_document, preview_url
from tender.matching import evaluate, validate_request
from tender.parsers import product_record


class IntakeTests(unittest.TestCase):
    def test_explicit_conditions_with_documents_and_ranges(self):
        draft=draft_from_text('Наименование товара: Стол\nКоличество: 2 шт.\nЕдиница измерения: Штука\nСумма лота: 163 000 тенге без НДС\nМесто поставки: Астана\nМатериал: нержавеющая сталь\nДлина не менее 600 мм; Ширина: 600 мм\nВысота от 800 до 900 мм\nТребуется сертификат соответствия\nСрок поставки: 15 дней')
        self.assertEqual(draft['fields']['quantity'],2)
        self.assertEqual(draft['fields']['budget'],163000)
        self.assertEqual(draft['fields']['budget_vat'],'excluded')
        self.assertIn('Длина >= 600 мм',draft['requirements'])
        self.assertIn('Ширина = 600 мм',draft['requirements'])
        self.assertIn('Высота <= 900 мм',draft['requirements'])
        self.assertIn('сертификат',draft['fields']['documents'])
        self.assertNotIn('сертификат',draft['requirements'])

    def test_multiple_lots_do_not_merge_quantities_or_specs(self):
        text='Заказчик: Школа\nНомер закупки: 500\nНомер лота: 111-ЗЦП1\nНаименование товара: Стол\nКоличество: 2\nДлина: 600 мм\nНомер лота: 222-ЗЦП1\nНаименование товара: Бумага\nКоличество: 40\nФормат: A4'
        draft=draft_from_text(text)
        self.assertEqual(draft['fields'],{})
        self.assertEqual(len(draft['lots']),2)
        self.assertEqual([lot['fields']['quantity'] for lot in draft['lots']],[2,40])
        self.assertEqual(draft['lots'][0]['fields']['customer'],'Школа')
        self.assertNotIn('Формат',draft['lots'][0]['requirements'])

    def test_conflicting_values_never_silently_use_first(self):
        draft=draft_from_text('Наименование товара: Стол\nКоличество: 2\nКоличество: 20')
        self.assertNotIn('quantity',draft['fields'])
        self.assertTrue(any('разные значения' in w for w in draft['warnings']))

    def test_aggregator_navigation_and_time_are_not_specs(self):
        class FakeNetwork:
            def get_bytes(self,url):
                return ('<nav>Заказчик</nav><div class="tend-card"><p>Заказчик</p><p>Лоты</p><p>Лот 1</p><p>Предмет контракта: Стол</p><p>Количество: 2 Штука</p><p>02.09.2026 07:59:17</p><p>Лот 2</p><p>Предмет контракта: Бумага</p><p>Количество: 40 Пачка</p></div><aside><p>Телефон: 555</p></aside><footer><a href="/policy.pdf">Политика персональных данных</a></footer>').encode(),url
        draft=preview_url('https://www.bicotender.ru/tender123.html',FakeNetwork())
        self.assertEqual(len(draft['lots']),2)
        self.assertEqual(draft['lots'][0]['fields']['unit'],'шт')
        self.assertNotIn('customer',draft['lots'][0]['fields'])
        self.assertNotIn('07',draft['lots'][0]['requirements'])
        self.assertEqual(draft['attachments'],[])

    def test_unparsed_prose_and_equivalents_remain_for_review(self):
        draft=draft_from_text('Наименование товара: Принтер\nМодель: HP 123 или эквивалент\nТовар должен быть новым и поставляться в заводской упаковке.')
        self.assertNotIn('model',draft['fields'])
        self.assertTrue(draft['unparsed'])
        self.assertTrue(any('аналогом' in w for w in draft['warnings']))

    def test_unit_price_is_not_lot_budget_and_next_label_not_a_value(self):
        draft=draft_from_text('Наименование товара: Бумага\nЦена за единицу: 1500\nКоличество\nМесто поставки: Алматы')
        self.assertNotIn('budget',draft['fields'])
        self.assertNotIn('quantity',draft['fields'])

    def test_wrapped_table_label(self):
        draft=draft_from_text('Наименование закупаемых\nтоваров (работ, услуг)\nСтол\nКоличество\t2\nЕдиница измерения\tШтука')
        self.assertEqual(draft['fields']['title'],'Стол')
        self.assertEqual(draft['fields']['quantity'],2)

    def test_public_tender_page_offers_attachments_without_executing_scripts(self):
        class FakeNetwork:
            def get_bytes(self,url):
                return ('<h1>Тендер</h1><p>Наименование товара: Стол</p><p>Количество: 2</p><p>Место поставки: Астана</p><p>Техническая спецификация и документация поставки для закупаемого товара. Подробные характеристики в файле.</p><a href="/spec.pdf">Техническая спецификация</a><script>Количество: 9999</script>').encode(),url
        draft=preview_url('https://goszakup.gov.kz/ru/announce/index/123',FakeNetwork())
        self.assertEqual(draft['fields']['quantity'],2)
        self.assertEqual(draft['attachments'][0]['url'],'https://goszakup.gov.kz/spec.pdf')

    def test_private_document_url_is_still_blocked(self):
        from tender.network import Network
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',443))]):
            with self.assertRaisesRegex(ValueError,'Локальные'):
                preview_url('https://example.org/spec.pdf',Network())

    def test_supplier_conditions_are_not_marked_automatically_confirmed(self):
        request=validate_request({'query':'Стол','quantity':1,'requirements':'Материал = сталь'})
        request['lot_context']={'delivery_term':'15 дней','documents':'Сертификат','has_spec':True}
        product=product_record(title='Стол',price=100,currency='KZT',shipping=0,available=True,stock=2,origin='catalog',specs={'Материал':'сталь'})
        result=evaluate(product,request)
        self.assertEqual(result['technical'],'pass')
        self.assertFalse(result['confirmed'])
        self.assertTrue(any('15 дней' in risk for risk in result['risks']))

    def test_invalid_image_is_a_readable_error(self):
        with self.assertRaisesRegex(ValueError,'изображение'):
            read_document(b'not an image','scan.png')


if __name__=='__main__':unittest.main()
