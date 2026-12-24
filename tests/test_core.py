import base64
import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

from app import make_server
from tender.demo import DEMO_REQUEST, products
from tender.excel import TEMPLATE_ROWS, export_job, import_xlsx, workbook
from tender.matching import check_requirement, evaluate, exact_model, numeric, parse_requirements, rank, validate_request
from tender.network import FetchError, public_address
from tender.parsers import parse_csv, parse_html, parse_yml, product_record
from tender.sources import belongs, relevant
from tender.storage import Store
from tender.procurement import draft_from_text, extract_document, validate_lot, lot_report


class MatchingTests(unittest.TestCase):
    def test_model_suffix_is_significant(self):
        self.assertTrue(exact_model("GBH 2-26 DRE", "Перфоратор Bosch GBH 2 26 DRE"))
        self.assertFalse(exact_model("GBH 2-26", "GBH 2-260"))
        self.assertFalse(exact_model("M2500", "M2500D"))

    def test_photo_paper_goes_below_office_paper(self):
        request=validate_request({"query":"бумага А4","quantity":10,"unit":"шт","sources":["satu"]})
        plain={"id":"a","title":"Бумага А4 SvetoCopy","price":900,"currency":"KZT","unit":"шт"}
        photo={"id":"b","title":"Фото бумага А4 глянцевая самоклеящаяся","price":480,"currency":"KZT","unit":"шт"}
        found=rank([photo,plain],request)
        self.assertEqual([p["id"] for p in found],["a","b"])
        self.assertIn("Другой вид бумаги",found[1]["blocked_reason"])
        self.assertEqual(evaluate(photo,{**request,"query":"фотобумага А4"})["blocked_reason"],"")
        for title,other in (("Бумага копировальная А4 фиолетовая",True),("Этикетки А4 на бумаге",True),
                            ("Бумага А4 для копировальной техники",False),("Бумага А4 для копировальных аппаратов",False)):
            self.assertEqual("Другой вид бумаги" in evaluate({**plain,"title":title},request)["blocked_reason"],other,title)

    def test_convert_units_without_assuming_missing_units(self):
        r = parse_requirements("Мощность >= 0.5 кВт")[0]
        self.assertEqual(check_requirement(r, {"specs":{"Мощность":"750 Вт"}})["status"], "pass")
        self.assertEqual(check_requirement(r, {"specs":{"Мощность":"450 Вт"}})["status"], "fail")
        self.assertEqual(check_requirement(r, {"specs":{"Мощность":"750"}})["status"], "unknown")
        self.assertEqual(check_requirement(r, {"specs":{"Мощность":"500–750 Вт"}})["status"], "unknown")

    def test_unknown_and_wrong_do_not_pass(self):
        request = dict(DEMO_REQUEST, requirements="Цвет = черный")
        self.assertEqual(evaluate(products()[0],request)["technical"],"unknown")
        request["requirements"]="Плотность >= 100 г/м2"
        self.assertFalse(evaluate(products()[0],request)["eligible"])

    def test_shipping_budget_currency_and_stock(self):
        p = products()[0]
        self.assertEqual(evaluate(p,DEMO_REQUEST)["total"],47300)
        self.assertFalse(evaluate(dict(p,shipping=None),DEMO_REQUEST)["confirmed"])
        self.assertIsNone(evaluate(dict(p,shipping=None),DEMO_REQUEST)["total"])
        self.assertFalse(evaluate(dict(p,currency="RUB"),DEMO_REQUEST)["eligible"])
        self.assertFalse(evaluate(dict(p,stock=19),DEMO_REQUEST)["eligible"])
        self.assertFalse(evaluate(dict(p,available=False),DEMO_REQUEST)["eligible"])
        self.assertFalse(evaluate(p,dict(DEMO_REQUEST,budget=47000))["eligible"])
        self.assertTrue(evaluate(dict(p,shipping=0),DEMO_REQUEST)["confirmed"])

    def test_ranking_does_not_recommend_cheapest_noncompliant_product(self):
        result=rank(products(),DEMO_REQUEST)
        self.assertTrue(result[0]["confirmed"])
        self.assertEqual(result[0]["total"],47300)
        self.assertEqual(result[-1]["technical"],"fail")

    def test_no_requirements_cannot_confirm(self):
        self.assertFalse(evaluate(products()[0],dict(DEMO_REQUEST,requirements="",model=""))["confirmed"])

    def test_bulk_price_not_used_for_smaller_orders(self):
        p=dict(products()[0],min_quantity=25)
        self.assertFalse(evaluate(p,DEMO_REQUEST)["eligible"])
        self.assertTrue(evaluate(p,dict(DEMO_REQUEST,quantity=25,budget=100000))["eligible"])
        self.assertFalse(evaluate(dict(p,price_unit="KGM",unit="кг"),dict(DEMO_REQUEST,quantity=25,budget=100000))["eligible"])

    def test_lot_units_and_vat_are_not_silently_mixed(self):
        self.assertFalse(evaluate(products()[0],dict(DEMO_REQUEST,unit="комплект"))["eligible"])
        self.assertIsNone(evaluate(products()[0],dict(DEMO_REQUEST,unit="комплект"))["total"])
        result=evaluate(products()[0],dict(DEMO_REQUEST,budget=10000,budget_vat="excluded"))
        self.assertFalse(result["over_budget"])
        self.assertFalse(result["confirmed"])
        self.assertTrue(any("НДС" in r for r in result["risks"]))
        self.assertEqual(validate_request(dict(DEMO_REQUEST,quantity="1,5",unit="кг"))["quantity"],1.5)

    def test_malformed_quantity_and_budget(self):
        for q in [-1,0,1.5,"1.5","nan",1000001]:
            with self.assertRaises(ValueError):validate_request(dict(DEMO_REQUEST,quantity=q))
        for b in [-1,0,"nan"]:
            with self.assertRaises(ValueError):validate_request(dict(DEMO_REQUEST,budget=b))


class ParserTests(unittest.TestCase):
    def test_nested_jsonld_offer_list_and_units(self):
        content='<script type="application/ld+json">'+json.dumps({"@graph":[{"@type":"Product","name":"Дрель","model":"D1","additionalProperty":[{"name":"Мощность","value":750,"unitText":"Вт"}],"offers":[{"@type":"Offer","price":"12 500,50","priceCurrency":"KZT","availability":"https://schema.org/InStock","url":"/p/one"},{"price":14000,"priceCurrency":"KZT","seller":{"name":"Другой"}}]}]})+'</script>'
        p,_=parse_html(content,"https://shop.kz/catalog")
        self.assertEqual(len(p),2)
        self.assertEqual(p[0]["price"],12500.5)
        self.assertEqual(p[0]["specs"]["Мощность"],"750 Вт")
        self.assertEqual(p[0]["url"],"https://shop.kz/p/one")
        self.assertIsNone(p[0]["shipping"])
        self.assertEqual(p[1]["seller"],"Другой")

    def test_aggregate_price_is_not_confirmed(self):
        data={"@type":"Product","name":"Бумага A4","offers":{"@type":"AggregateOffer","lowPrice":2000,"priceCurrency":"KZT"}}
        p,_=parse_html('<script type="application/ld+json">'+json.dumps(data)+'</script>',"https://shop.kz/p")
        self.assertEqual(p[0]["price_kind"],"from")

    def test_metadata_and_table(self):
        p,_=parse_html('<title>Дрель</title><meta property="product:price:amount" content="1000"><meta property="product:price:currency" content="KZT"><table><tr><td>Вес</td><td>2 кг</td></tr></table>',"https://shop.kz/p")
        self.assertEqual(p[0]["specs"]["Вес"],"2 кг")

    def test_schemeless_url_quantity_tiers_and_explicit_description_table(self):
        node={"@type":"Product","name":"Бумага A4","url":"www.store.kz/g/paper","description":"\tПлотность, г/м2\t\t280\n\tКоличество в упаковке, листов\t125","offers":{"price":100,"priceCurrency":"KZT","eligibleQuantity":{"value":"25","unitCode":"C62"}}}
        p,_=parse_html('<script type="application/ld+json">'+json.dumps(node)+'</script>',"https://www.store.kz/g/paper")
        self.assertEqual(p[0]["url"],"https://www.store.kz/g/paper")
        self.assertEqual(p[0]["min_quantity"],25)
        self.assertEqual(p[0]["specs"]["Плотность"],"280 г/м2")
        self.assertEqual(p[0]["specs"]["Количество в упаковке"],"125")

    def test_unknown_currency_not_assumed(self):
        records,_=parse_csv("название;цена\nТовар;100\n")
        self.assertEqual(records[0]["currency"],"")

    def test_csv_zero_delivery_unknown_delivery_and_validation(self):
        records,_=parse_csv('название;цена;валюта;доставка;Мощность\nДрель;1000;KZT;0;500 Вт\nДрель 2;2000;KZT;;750 Вт\n')
        self.assertEqual(records[0]["shipping"],0)
        self.assertIsNone(records[1]["shipping"])
        self.assertEqual(records[1]["specs"]["Мощность"],"750 Вт")
        with self.assertRaises(ValueError):parse_csv("название;цена\nДрель;-100\n")
        with self.assertRaises(ValueError):parse_csv("название;остаток\nДрель;-1\n")

    def test_yml_safety_and_units(self):
        text='<yml_catalog><shop><name>Поставщик</name><offers><offer available="true"><name>Дрель</name><price>5000</price><currencyId>KZT</currencyId><param name="Мощность" unit="Вт">750</param></offer></offers></shop></yml_catalog>'
        p,_=parse_yml(text)
        self.assertEqual(p[0]["specs"]["Мощность"],"750 Вт")
        with self.assertRaises(ValueError):parse_yml('<!DOCTYPE test [<!ENTITY e "x">]><root/>')

    def test_xlsx_roundtrip_and_report(self):
        raw=workbook([("Прайс",TEMPLATE_ROWS)])
        records,_=import_xlsx(raw,"test.xlsx")
        self.assertEqual(records[0]["price"],2500)
        self.assertEqual(records[0]["specs"]["Плотность"],"80 г/м2")
        job={"request":DEMO_REQUEST,"products":rank(products(),DEMO_REQUEST),"created_at":"2026-11-26T10:00:00+00:00"}
        with zipfile.ZipFile(io.BytesIO(export_job(job))) as z:
            self.assertIn("xl/worksheets/sheet3.xml",z.namelist())
            self.assertIn("47300",z.read("xl/worksheets/sheet1.xml").decode())
            self.assertNotIn("<f>",z.read("xl/worksheets/sheet1.xml").decode())

    def test_text_never_becomes_excel_formula(self):
        data=workbook([("Прайс",[["Название"],["=HYPERLINK(\"https://bad.invalid\")"]])])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            text=z.read("xl/worksheets/sheet1.xml").decode()
            self.assertIn('t="inlineStr"',text)
            self.assertNotIn("<f>",text)

    def test_malicious_links_are_removed(self):
        self.assertEqual(product_record(title="x",url="javascript:alert(1)")["url"],"")


class NetworkTests(unittest.TestCase):
    def test_private_ips_and_embedded_credentials_blocked(self):
        with patch("socket.getaddrinfo",return_value=[(2,1,6,"",("127.0.0.1",80))]):
            with self.assertRaises(FetchError):public_address("http://example.org/")
        with self.assertRaises(FetchError):public_address("https://user:password@example.org")
        with self.assertRaises(FetchError):public_address("file:///etc/passwd")
        with self.assertRaises(FetchError):public_address("https://example.org:8080")

    def test_source_domains_do_not_accept_lookalikes(self):
        source={"domain":"kaspi.kz"}
        self.assertTrue(belongs("https://kaspi.kz/shop/p/1",source))
        self.assertFalse(belongs("https://kaspi.kz.bad.invalid/shop/p/1",source))


class ProcurementTests(unittest.TestCase):
    def test_signed_fields_and_text_requirements(self):
        text="Наименование лота: Бумага A4\nКоличество\n110.000\nЕдиница измерения\nОдна пачка\nСумма лота: 250 000\nМесто поставки: Алматы\nПлотность не менее 80 г/м2\nЛистов в пачке = 500"
        draft=draft_from_text(text)
        self.assertEqual(draft["fields"]["quantity"],110)
        self.assertEqual(draft["fields"]["unit"],"пачка")
        self.assertEqual(draft["fields"]["budget"],250000)
        self.assertIn("Плотность >= 80 г/м2",draft["requirements"])
        self.assertIn("quantity",draft["evidence"])

    def test_docx_reading_and_prohibition_of_entities(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            z.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Количество: 10</w:t></w:r></w:p><w:p><w:r><w:t>Формат = A4</w:t></w:r></w:p></w:body></w:document>')
        self.assertEqual(extract_document(buf.getvalue(),"spec.docx"),"Количество: 10\nФормат = A4")
        with self.assertRaises(ValueError):extract_document(b"anything","legacy.doc")

    def test_deadline_timezone_and_lot_report(self):
        lot=validate_lot({"title":"Бумага A4","quantity":20,"unit":"пачка","deadline":"2026-12-10T12:00","requirements":"Формат = A4"})
        self.assertTrue(lot["deadline"].endswith("+05:00"))
        self.assertTrue(lot_report(lot).startswith(b"PK"))
        with self.assertRaises(ValueError):validate_lot({"title":"Test","quantity":1,"deadline":"not-a-date"})


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.server=make_server(0,Path(cls.tmp.name))
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.base=f"http://127.0.0.1:{cls.server.server_port}"
        cls.token=cls.request("/api/config")["token"]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.tmp.cleanup()

    @classmethod
    def request(cls,path,data=None,token=True):
        headers={"X-App-Token":getattr(cls,"token","")} if token else {}
        req=urllib.request.Request(cls.base+path,data=json.dumps(data).encode() if data is not None else None,headers=headers)
        with urllib.request.urlopen(req,timeout=5) as response:
            raw=response.read()
            return json.loads(raw) if "json" in response.headers.get("Content-Type","") else raw

    def test_import_search_export_history(self):
        from tender.parsers import now
        csv='название;цена;валюта;доставка;остаток;наличие;Формат;Плотность;Листов в пачке;единица;Дата выгрузки\nБумага A4;2000;KZT;1000;100;да;A4;80 г/м2;500;пачка;'+now()+'\n'
        imported=self.request("/api/import",{"filename":"supplier.csv","data":base64.b64encode(csv.encode()).decode()})
        self.assertEqual(imported["count"],1)
        req=dict(DEMO_REQUEST,demo=False,use_catalog=True)
        result=self.request("/api/search",req)
        for _ in range(30):
            job=self.request("/api/jobs/"+result["id"])
            if job["state"]!="running":break
            time.sleep(.05)
        self.assertEqual(job["state"],"done")
        self.assertEqual(job["products"][0]["total"],41000)
        self.assertTrue(job["products"][0]["confirmed"])
        self.assertTrue(self.request("/api/export?id="+job["id"]).startswith(b"PK"))
        self.assertTrue(any(j["id"]==job["id"] for j in self.request("/api/history")))

    def test_write_requires_token(self):
        with self.assertRaises(urllib.error.HTTPError) as error:self.request("/api/search",DEMO_REQUEST,token=False)
        self.assertEqual(error.exception.code,403)

    def test_demo_data_is_separate(self):
        self.assertFalse(any(p["demo"] for p in self.server.app.store.catalog()))

    def test_browser_helper_download_and_json_import(self):
        from datetime import datetime, timezone
        raw=self.request("/api/browser-helper")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            manifest=json.loads(archive.read("BrowserHelper/manifest.json"))
            self.assertEqual(set(manifest["permissions"]),{"activeTab","scripting","downloads"})
        self.assertEqual(set(manifest['host_permissions']),{'http://127.0.0.1/*','http://localhost/*'})
        data={"format":"tenderscout-browser-v1","source_url":"https://wildberries.kz/catalog/0/search.aspx",
              "captured_at":datetime.now(timezone.utc).isoformat(),
              "products":[{"title":"TEST Стол","url":"https://wildberries.kz/catalog/123/detail.aspx","price":25000,"currency":"KZT"}]}
        payload={"filename":"browser-check.json","data":base64.b64encode(json.dumps(data).encode()).decode()}
        result=self.request("/api/import",payload)
        self.assertEqual(result["count"],1)
        self.assertTrue(any(p["origin"]=="browser" for p in self.server.app.store.catalog()))
        self.request("/api/catalog/delete",{"name":"browser-check.json"})

    def test_lot_roundtrip_search_choose_report_and_stale_conditions(self):
        record={"title":"Бумага A4","query":"Бумага A4","quantity":1,"unit":"шт","budget":10000,"city":"Алматы","requirements":"Формат = A4","documents":"Подтвердить сертификат по ТЗ"}
        lot=self.request("/api/lots/save",record)
        csv='название;цена;валюта;доставка;остаток;наличие;Формат\nБумага A4;2000;KZT;0;100;да;A4\n'
        self.request("/api/import",{"filename":"lot-supplier.csv","data":base64.b64encode(csv.encode()).decode()})
        req={**record,"sources":[],"use_catalog":True,"lot_id":lot["id"]}
        job_id=self.request("/api/search",req)["id"]
        for _ in range(30):
            job=self.request("/api/jobs/"+job_id)
            if job["state"]!="running":break
            time.sleep(.05)
        chosen=self.request("/api/lots/choose",{"lot_id":lot["id"],"job_id":job_id,"product_id":job["products"][0]["id"]})
        self.assertFalse(chosen["selection"]["product"]["confirmed"])
        self.assertTrue(any('Требует подтверждения поставщика' in risk for risk in chosen['selection']['product']['risks']))
        self.assertTrue(self.request("/api/lot-export?id="+lot["id"]).startswith(b"PK"))
        changed=self.request("/api/lots/save",{**lot,"requirements":"Формат = A3"})
        self.assertNotIn("selection",changed)
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request("/api/lots/choose",{"lot_id":lot["id"],"job_id":job_id,"product_id":job["products"][0]["id"]})
        self.assertEqual(error.exception.code,400)
        self.request("/api/lots/delete",{"id":lot["id"]})


if __name__=="__main__":unittest.main()
