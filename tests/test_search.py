import json
import threading
import unittest
from unittest.mock import patch
from urllib.parse import quote
from tender.parsers import parse_html, product_record
from tender.relevance import assess, relevant, select_candidates, query_variants
from tender.sources import SOURCES, Searcher, candidate_links, search_url
from tender.matching import evaluate, validate_request

QUERY = "стол металлический кухонный"


class RelevanceTests(unittest.TestCase):
    def test_kitchen_table_alternate_title_is_kept_but_not_certified(self):
        p = product_record(title="Стол производственный из нержавеющей стали 1500×600×850 мм",
                           price=52000, currency="KZT", available=True, stock=2, shipping=0)
        matches = select_candidates([p], QUERY)
        self.assertEqual(len(matches), 1)
        request = validate_request({"query": QUERY, "quantity": 2, "budget": 163000, "city": "Астана"})
        result = evaluate(matches[0], request)
        self.assertEqual(result["subtotal"], 104000)
        self.assertEqual(result["technical"], "unknown")
        self.assertFalse(result["confirmed"])
        self.assertIn("Близкие термины", " ".join(result["risks"]))

    def test_inflections_and_word_order_for_different_categories(self):
        for query, title in [("стол кухонный", "Кухонные столы"),
                             ("салфетка бумажная", "Бумажные салфетки белые"),
                             ("бумага офисная A4", "Офисная бумага A4, 500 листов"),
                             ("принтер лазерный", "Лазерные принтеры ABC")]:
            with self.subTest(query=query):
                self.assertTrue(relevant({"title":title}, query))

    def test_accessories_and_other_categories_are_not_the_target(self):
        for title in ("Ножки для кухонного металлического стола", "Столешница металлическая кухонная",
                      "Кухонная мойка из нержавеющей стали", "Чехол на металлический кухонный стол",
                      "Стул металлический кухонный", "Производственная ванна моечная"):
            with self.subTest(title=title):
                self.assertFalse(relevant({"title":title}, QUERY))
        self.assertFalse(relevant({"title":"Картридж для принтера HP"}, "принтер HP"))

    def test_model_and_numeric_codes_remain_exact(self):
        self.assertFalse(relevant({"title":"Бумага офисная A3"}, "бумага офисная A4"))
        self.assertFalse(relevant({"title":"Принтер Pantum M2500D"}, "принтер", "M2500"))
        self.assertTrue(relevant({"title":"Принтер Pantum M2500"}, "принтер", "M2500"))

    def test_partial_candidate_names_missing_word(self):
        result = assess({"title":"Стол разделочный 120×60"}, QUERY)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["missing"], ["металлический"])
        self.assertFalse(relevant({"title":"Стол обеденный деревянный"}, QUERY))


class SearchTests(unittest.TestCase):
    def test_kaspi_full_price_not_monthly_payment(self):
        body = '''<div class="item-card"><a class="item-card__name-link" href="/shop/p/table-123/?c=710000000">Стол <b>разделочный</b></a>
          <div class="item-card__prices"><div class="item-card__debet"><span class="item-card__prices-title">Цена</span><span class="item-card__prices-price">75 200 ₸</span></div>
          <div class="item-card__instalment"><span class="item-card__prices-price">3 134 ₸</span></div></div></div>'''
        records, _ = parse_html(body, "https://kaspi.kz/shop/search/?text=table", "Kaspi")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["price"], 75200)
        self.assertEqual(records[0]["currency"], "KZT")
        self.assertEqual(records[0]["price_kind"], "from")
        self.assertIsNone(records[0]["shipping"])
        self.assertIsNone(records[0]["available"])
        self.assertEqual(records[0]["price_city"], "Астана")
        self.assertFalse(parse_html(body.replace("₸", ""), "https://kaspi.kz/shop/search")[0])

    def test_alternate_query_is_used_and_details_enrich_listing(self):
        searcher = Searcher()
        source = next(s for s in SOURCES if s["id"] == "satu")
        def get(url):
            if "/p123" in url:
                node = {"@type":"Product", "name":"Стол производственный из нержавеющей стали", "url":url,
                        "material":"Нержавеющая сталь", "offers":{"price":52000,"priceCurrency":"KZT"}}
            elif "search_term=" + quote("стол производственный") in url:
                node = {"@type":"Product","name":"Стол производственный из нержавеющей стали","url":"https://satu.kz/p123-stol.html","offers":{"price":52000,"priceCurrency":"KZT"}}
            else:
                node = {"@type":"Product","name":"Ванна моечная","offers":{"price":100000,"priceCurrency":"KZT"}}
            return '<script type="application/ld+json">'+json.dumps(node)+'</script>', url
        with patch.object(searcher.network, "get", side_effect=get), patch.object(searcher, "discover") as discover:
            products, status = searcher.source(source, {"query":QUERY, "city":"Астана"}, threading.Event())
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0]["specs"]["Материал"], "Нержавеющая сталь")
        self.assertEqual(status["status"], "ok")
        self.assertIn("стол производственный", status["details"][0])
        discover.assert_not_called()

    def test_links_deduplicate_reviews_and_enrich_cheapest(self):
        source = SOURCES[0]
        cheap = "https://kaspi.kz/shop/p/cheap/?c=710000000"
        expensive = "https://kaspi.kz/shop/p/expensive/"
        products = [product_record(url=expensive,price=100000,currency="KZT"),
                    product_record(url=cheap,price=50000,currency="KZT")]
        self.assertEqual(candidate_links(source, products, []), [cheap,expensive])
        self.assertEqual(candidate_links(source, [], [cheap,cheap+"&tab=reviews",expensive]), [cheap,expensive])
        self.assertIn("&c=710000000", search_url(source, QUERY, "Астана"))
        self.assertIn("стол производственный", query_variants(QUERY))

    def test_region_mismatch_does_not_imply_availability_in_astana(self):
        p = product_record(title="Стол",price=41000,currency="KZT",price_city="Алматы")
        request = validate_request({"query":"стол", "quantity":2, "city":"Астана"})
        result = evaluate(p, request)
        self.assertIn("цену для города Алматы", " ".join(result["risks"]))
        self.assertFalse(result["confirmed"])


if __name__ == "__main__":
    unittest.main()
