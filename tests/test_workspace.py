import base64
import io
import json
import tempfile
import time
import unittest
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch

from app import Application
from tender.bidpack import build_pack, fill_docx
from tender.connections import feed_read, normalize_tender, request_json, relevant_pages
from tender.economics import calculate, competition
from tender.excel import workbook
from tender.intelligence import review_text
from tender.parsers import product_record
from tender.procurement import validate_lot, read_document
from tender.readiness import assess, lot_fingerprint
from tender.tabular import records
from tender.workspace import filtered
from tender.workspace_api import post
from tender.workstore import digest


class EconomicsTests(unittest.TestCase):
    def test_deposits_affect_capital_but_not_profit(self):
        base = dict(quantity=2, unit_price=27000, bid_total=100000, shipping=6000, costs_confirmed=True)
        a, b = calculate(base), calculate({**base, "bid_security_pct": 1, "contract_security_pct": 3})
        self.assertEqual(a["profit"], 40000)
        self.assertEqual(a["profit"], b["profit"])
        self.assertEqual(b["capital_required"]-a["capital_required"], 4000)
        self.assertEqual(b["refundable_security"], 4000)

    def test_tax_basis_profit_does_not_tax_loss(self):
        self.assertEqual(calculate(dict(unit_price=100, bid_total=50, tax_basis="profit", tax_pct=20))["tax"], 0)
        self.assertEqual(calculate(dict(unit_price=60, bid_total=100, tax_basis="profit", tax_pct=20))["profit"], 32)

    def test_floors_target_margin_and_exchange(self):
        r = calculate(dict(unit_price=100, fx=5, currency="RUB", bid_total=1000, shipping=0, commission_pct=10, tax_pct=5, target_margin_pct=20))
        self.assertEqual(r["purchase"], 500)
        self.assertEqual(r["profit"], 350)
        self.assertAlmostEqual(r["target_price"], 769.23, 2)
        self.assertAlmostEqual(r["break_even"], 588.24, 2)

    def test_unknown_shipping_currency_and_costs_not_zero_proof(self):
        r = calculate(dict(unit_price=100, currency="USD", bid_total=1000))
        self.assertIn("Доставка", r["unknown"])
        self.assertIn("Курс валюты", r["unknown"])
        self.assertTrue(r["unknown"])

    def test_invalid_money_rejected(self):
        for value in ("NaN", "Infinity", -1, "abc"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                calculate({"unit_price": value})
        with self.assertRaises(ValueError):
            calculate({"quantity": 0})

    def test_finance_and_capital_gap(self):
        r = calculate(dict(unit_price=100000, bid_total=150000, annual_finance_pct=36.5, cash_days=10, available_capital=100000))
        self.assertEqual(r["finance"], 1000)
        self.assertEqual(r["capital_gap"], 1000)

    def test_competition_explicit_sample(self):
        r = competition([dict(title="Стол", budget=100, award_price=80, winner="A", enstru="12"), dict(title="Стол", budget=100, award_price=70, winner="A", enstru="12"), dict(title="Бумага", budget=100, award_price=50, winner="B", enstru="99")], code="12")
        self.assertEqual(r["count"], 2)
        self.assertEqual(r["median_discount_pct"], 25)
        self.assertEqual(r["winners"][0]["count"], 2)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = Application(Path(self.tmp.name))
        self.work = self.app.workspace
        self.lot = validate_lot(dict(title="Стол производственный", query="Стол производственный", quantity=2, unit="шт", budget=163000, city="Астана", budget_vat="included", requirements="Материал = нержавеющая сталь\nДлина >= 600 мм", raw_spec="Наименование товара: Стол производственный\nКоличество: 2\nМатериал: нержавеющая сталь\nДлина не менее 600 мм\nСрок поставки: 15 дней\nТребуется сертификат соответствия\nГарантия: 12 месяцев", deadline="2099-01-01T12:00:00+05:00"))
        self.app.store.save_lot(self.lot)
        self.product = product_record(title="Стол производственный 600 мм", source="Проверочный прайс", seller="Тестовый поставщик", price=27000, currency="KZT", shipping=6000, available=True, stock=10, vat_basis="included", origin="catalog", reported_at=datetime.now(timezone.utc).isoformat(), specs={"Материал": "нержавеющая сталь", "Длина": "600 мм"})
        self.app.store.import_products("QA", [self.product])
        post(self.work, "settings", {"sources": [], "discover_suppliers": False})

    def tearDown(self):
        self.work.stop.set()
        self.tmp.cleanup()

    def workflow(self):
        task = self.work.queue("prepare", self.lot["id"])
        for _ in range(25):
            self.work.task_step(task)
            self.work.db.put("task", task)
            if task["state"] == "done":
                break
            time.sleep(.03)
        return task

    def test_complete_pipeline_generates_real_draft_with_gaps(self):
        task = self.workflow()
        self.assertEqual(task["state"], "done")
        c = self.work.context(self.lot["id"])
        self.assertTrue(c["report"]["offers"])
        self.assertEqual(c["report"]["state"], "needs_review")
        self.assertGreater(c["report"]["unknown"], 0)
        raw, _ = self.work.db.original(task["pack_id"])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            self.assertIn("02-checklist-and-economics.xlsx", z.namelist())
            self.assertIn("Подтвердите", z.read("01-commercial-proposal-DRAFT.html").decode())
            exchange = json.loads(z.read("04-exchange-1c-crm.json"))
            self.assertEqual(exchange["economics"]["purchase"], 54000)
            self.assertNotIn("secrets", exchange)

    def test_restart_requeues_running_task(self):
        task = self.work.queue("prepare", self.lot["id"])
        self.work.db.put("task", {**task, "state": "running", "stage": "analysis"})
        other = Application(Path(self.tmp.name))
        restored = other.workspace.db.get("task", task["id"])
        self.assertEqual(restored["state"], "queued")
        self.assertEqual(restored["stage"], "analysis")

    def test_edited_lot_stops_old_task(self):
        task = self.work.queue("prepare", self.lot["id"])
        self.app.store.save_lot({**self.lot, "quantity": 3})
        self.work.task_step(task)
        self.assertEqual(task["state"], "needs_review")

    def test_criteria_and_evidence(self):
        result = review_text(self.lot["raw_spec"])
        self.assertTrue(any(c["category"] == "documents" for c in result["conditions"]))
        self.assertTrue(all(c["quote"] in self.lot["raw_spec"] for c in result["conditions"]))

    def test_ai_fabricated_quotes_dropped(self):
        response = {"choices": [{"message": {"content": json.dumps({"conditions": [{"category": "documents", "requirement": "Лицензия", "quote": "Требуется лицензия поставщика"}, {"category": "delivery", "requirement": "Поставка 15 дней", "quote": "Срок поставки: 15 дней"}], "search_queries": ["стол нержавеющий"], "ambiguities": []})}}]}
        with patch("tender.intelligence.request_json", return_value=response):
            r = review_text(self.lot["raw_spec"], ai={"enabled": True, "url": "https://example.com/v1", "model": "test"})
        self.assertTrue(any("отброшена" in w for w in r["warnings"]))
        self.assertFalse(any(c["quote"] == "Требуется лицензия поставщика" for c in r["conditions"]))

    def test_confirmation_expires_and_bound_to_product_supplier(self):
        self.workflow()
        key = self.lot["id"]
        # A newly extracted warranty is unknown, so choose the offer explicitly.
        post(self.work, "case", {"lot_id": key, "product_id": self.product["id"]})
        post(self.work, "case", {"lot_id": key, "supplier_id": "supplier-a"})
        post(self.work, "case", {"lot_id": key, "confirmation": {"stock": "pass", "delivery": "pass", "payment": "pass", "documents": "pass", "evidence": "КП номер 1", "valid_until": "2099-01-01T12:00:00+05:00"}})
        checks = {r["id"]: r["status"] for r in self.work.context(key)["report"]["checklist"]}
        self.assertEqual(checks["supplier_stock"], "pass")
        post(self.work, "case", {"lot_id": key, "supplier_id": "supplier-b"})
        checks = {r["id"]: r["status"] for r in self.work.context(key)["report"]["checklist"]}
        self.assertEqual(checks["supplier_stock"], "unknown")

    def test_original_integrity_and_path(self):
        doc = self.work.db.document(b"hello", "../../secret.txt", "hello", self.lot["id"])
        self.assertEqual(doc["filename"], "secret.txt")
        raw, _ = self.work.db.original(doc["id"])
        self.assertEqual(raw, b"hello")
        (self.work.db.directory/doc["sha256"]).write_bytes(b"modified")
        with self.assertRaises(ValueError):
            self.work.db.original(doc["id"])

    def test_new_document_invalidates_approved_completeness(self):
        key = self.lot["id"]
        post(self.work, "case", {"lot_id": key, "spec_reviewed": True})
        post(self.work, "document", {"lot_id": key, "filename": "new.txt", "data": base64.b64encode("Дополнительное условие: Гарантия 24 месяца".encode()).decode()})
        self.assertFalse(self.work.db.get("case", key)["spec_reviewed"])

    def test_secrets_never_in_state_or_plain_db(self):
        secret = "test-credential-not-real"
        post(self.work, "settings", {"secrets": {"ai_key": secret}})
        self.assertEqual(self.work.db.secret("ai_key"), secret)
        self.assertNotIn(secret, json.dumps(self.work.state()))
        self.assertNotIn(secret.encode(), Path(self.app.store.path).read_bytes())

    def test_ingest_dedup_and_change_event(self):
        a = normalize_tender({"id": "1", "title": "Стол", "quantity": 2, "unit": "шт", "budget": 100}, "test")
        self.assertEqual(self.work.ingest([a], "test"), 1)
        self.assertEqual(self.work.ingest([a], "test"), 0)
        b = normalize_tender({"id": "1", "title": "Стол", "quantity": 2, "unit": "шт", "budget": 200}, "test")
        self.work.ingest([b], "test")
        self.assertEqual(len(self.work.db.list("revision")), 1)
        self.assertEqual(len(self.work.db.list("notification")), 1)

    def test_missing_quantity_not_guessed(self):
        row = normalize_tender({"id": "1", "title": "Стол"}, "test")
        self.work.ingest([row], "test")
        with self.assertRaises(ValueError):
            self.work.adopt(row["id"])

    def test_freshness_not_renewed_by_editing_name(self):
        s = post(self.work, "supplier", {"name": "A", "checks": {"tax": {"status": "pass", "evidence": "Документ 1"}}})
        original = s["checks"]["tax"]["checked_at"]
        s = post(self.work, "supplier", {**s, "name": "B", "checks": {"tax": {"status": "pass", "evidence": "Документ 1"}}})
        self.assertEqual(s["checks"]["tax"]["checked_at"], original)

    def test_notification_sends_nothing_without_config(self):
        self.workflow()
        self.assertEqual(self.work.db.list("outbox"), [])

    def test_outbox_timeout_not_automatically_retried(self):
        from tender.delivery import send_outbox
        self.work.db.secret("telegram_token", "123456:not-a-real-token")
        post(self.work, "settings", {"notifications": {"chat_id": "123"}})
        row = self.work.db.put("outbox", {"channel": "telegram", "text": "QA", "state": "pending"})
        with patch("tender.delivery.request_json", side_effect=ValueError("timeout")) as send:
            self.assertFalse(send_outbox(self.work, row["id"]))
            self.assertFalse(send_outbox(self.work, row["id"]))
            self.assertEqual(send.call_count, 1)
        self.assertEqual(self.work.db.get("outbox", row["id"])["state"], "uncertain")


class ImportAndConnectorsTests(unittest.TestCase):
    def test_unrelated_search_response_never_becomes_supplier(self):
        rows = [{"title": "Как отключить F1 в Windows", "url": "https://example.com/a", "snippet": "Поисковик Bing"}, {"title": "Столы производственные из стали", "url": "https://example.com/b", "snippet": "Завод"}]
        found = relevant_pages("стол производственный нержавеющая сталь производитель Казахстан", rows)
        self.assertEqual([r["url"] for r in found], ["https://example.com/b"])

    def test_catalog_navigation_not_a_tender(self):
        from tender.network import Network
        net = Network()
        with patch.object(net, "get", return_value=('<a href="/tender/search/">Расширенный поиск</a>', "https://www.bicotender.ru/catalog/")):
            with self.assertRaises(ValueError):
                feed_read({"kind": "html", "url": "https://www.bicotender.ru/catalog/", "link_contains": "/tender"}, network=net)
    def test_spreadsheet_requirements_and_rows(self):
        raw = workbook([("ТЗ", [["Наименование товара:", "Стол"], ["Количество:", 2], ["Материал:", "Сталь"]])])
        r = read_document(raw, "spec.xlsx")
        self.assertIn("Материал:\tСталь", r["text"])
        self.assertEqual(records(workbook([("Лоты", [["title", "quantity"], ["Стол", 2]])]), "lots.xlsx")[0]["title"], "Стол")

    def test_docx_split_run_placeholder_no_xml_injection(self):
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{{company.</w:t></w:r><w:r><w:t>name}}</w:t></w:r></w:p><w:p><w:r><w:t>{{missing}}</w:t></w:r></w:p></w:body></w:document>')
        result, missing = fill_docx(raw.getvalue(), {"company.name": "A & <B>"})
        self.assertEqual(missing, ["missing"])
        with zipfile.ZipFile(io.BytesIO(result)) as z:
            xml = z.read("word/document.xml")
            self.assertIn(b"A &amp; &lt;B&gt;", xml)

    def test_feed_mapping_and_cross_origin_pagination(self):
        config = {"name": "Example", "kind": "json", "url": "https://example.com/api", "items_path": "data.rows", "mapping": {"title": "name", "budget": "cost.total"}}
        with patch("tender.connections.request_json", return_value={"data": {"rows": [{"id": 1, "name": "Стол", "cost": {"total": 123}}]}, "links": {"next": "/next"}}):
            rows, cursor = feed_read(config)
        self.assertEqual(rows[0]["budget"], 123)
        self.assertEqual(cursor, "/next")
        with self.assertRaises(ValueError):
            feed_read(config, "secret", cursor="https://other.example/api")

    def test_filters_codes_exclusions_and_budget(self):
        row = dict(title="Стол металлический", budget=1000, enstru="310012", city="Астана")
        self.assertTrue(filtered(row, {"keywords": "стол,шкаф", "codes": "31", "region": "Астана", "min_budget": 900}))
        self.assertFalse(filtered(row, {"exclude": "металлический"}))
        self.assertFalse(filtered(row, {"codes": "99"}))

    def test_external_insecure_or_credential_url_rejected(self):
        for url in ("http://example.com/api", "https://user:secret@example.com/api", "http://127.0.0.1:8765/api/config"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                request_json(url, local_ai=True)


if __name__ == "__main__":
    unittest.main()
