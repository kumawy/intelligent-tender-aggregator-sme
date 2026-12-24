"""Ranking, alerts, the official Goszakup API, server connections and the evaluation maths."""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evaluation")]
import common
import evaluate
import label
from app import Application
from tender import autosearch, delivery, ows, ranking, server
from tender.network import FetchError
from tender.workspace import filtered
from tender.workspace_api import post
from test_accounts import Client
from app import make_server


class NoModel:
    def ready(self):
        return False


class Case(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        key = patch.dict(os.environ, {"TENDERSCOUT_KEY_FILE": str(self.root / "keys" / "secret.key")})
        key.start()
        self.addCleanup(key.stop)


class AppCase(Case):
    def setUp(self):
        super().setUp()
        self.app = Application(self.root)
        self.work = self.app.workspace
        self.addCleanup(self.app.close) if hasattr(self.app, "close") else None

    def row(self, name="Бумага офисная А4", **more):
        return {"id": name, "title": name, "budget": 100000, "status": "Прием заявок", "url": "https://goszakup.gov.kz/1", "deadline": "2099-01-01", "city": "Алматы", **more}


class RankingTests(Case):
    def best(self, query, documents, **more):
        found = next(ranking.scores([query], documents, **more))[1]
        return sorted(found, key=lambda i: -found[i][0])

    def test_bm25_works_without_model_and_joins_forms(self):
        nothing = ranking.Vectors(encoder=NoModel())
        lots = ["Кабель силовой", "Поставка бумаги офисной", "Мыло жидкое"]
        self.assertEqual(self.best("Бумага офисная", lots, vectors=nothing), [1])

    def test_kazakh_names_find_russian_lots(self):
        nothing = ranking.Vectors(encoder=NoModel())
        lots = ["Насос водяной", "Стол письменный", "Мыло хозяйственное", "Бумага туалетная"]
        for query, index in (("Жазу үстелдері", 1), ("Сұйық сабын", 2), ("Дәретхана қағазы", 3)):
            self.assertEqual(self.best(query, lots, vectors=nothing)[0], index, query)
        self.assertEqual(ranking.russian("Стол и маска"), "Стол и маска")

    def test_weight_only_mixes_two_scores(self):
        class Fake:
            encoder = None
            def get(self, texts):
                import numpy as np
                return np.array([[1.0, 0.0] if "ноутбук" in t.casefold() or "портатив" in t.casefold() else [0.0, 1.0] for t in texts], np.float32)
        fake = Fake()
        fake.encoder = type("E", (), {"ready": lambda s: True, "base": lambda s: fake.get(["x"])})()
        lots = ["Кабель", "Портативная ЭВМ"]
        self.assertEqual(self.best("Ноутбук", lots, vectors=fake, semantic=1.0), [1])
        self.assertEqual(self.best("Ноутбук", lots, vectors=fake, semantic=0.0), [])

    def test_saved_search_matches_word_forms(self):
        lot = {"title": "Поставка бумаги для принтера", "budget": 1000}
        self.assertTrue(filtered(lot, {"keywords": "бумага, кабель", "active_only": False}))
        self.assertTrue(filtered(lot, {"keywords": "қағаз", "active_only": False}))
        self.assertFalse(filtered(lot, {"keywords": "мыло", "active_only": False}))


class MatcherTests(AppCase):
    def test_company_offers_rank_lots(self):
        for name in ("Бумага офисная А4", "Насос водяной"):
            self.work.db.put("tender", self.row(name))
        self.assertEqual(self.work.matcher.state()["lots"], {})
        post(self.work, "company", {"offers": "Бумага А4, папки"})
        self.work.matcher.vectors.encoder = NoModel()
        self.work.matcher.state()
        self.work.matcher.thread.join(20)
        lots = self.work.matcher.state()["lots"]
        self.assertGreater(lots["Бумага офисная А4"]["score"], 50)
        self.assertEqual(lots["Бумага офисная А4"]["offer"], "Бумага А4")
        self.assertLess(lots.get("Насос водяной", {"score": 0})["score"], 20)


class AlertTests(AppCase):
    def connect(self):
        server.save(self.root, {"telegram_token": "123:abc"})
        settings = self.work.settings()
        settings["notifications"] = {**settings["notifications"], "telegram": True, "chat_id": "77", "chat_linked": "77"}
        self.work.db.put("settings", settings)

    def test_one_alert_per_search_and_lot(self):
        self.connect()
        self.assertEqual(len(delivery.announce(self.work, "rule-1", "Бумага", [self.row(), self.row("Папка")])), 2)
        self.assertEqual(delivery.announce(self.work, "rule-1", "Бумага", [self.row(), self.row("Папка")]), [])
        self.assertEqual(len(delivery.announce(self.work, "rule-1", "Бумага", [self.row(), self.row("Ручка")])), 1)
        self.assertEqual(len(self.work.db.list("outbox")), 2)

    def test_send_uses_server_bot_and_linked_chat_only(self):
        self.connect()
        delivery.announce(self.work, "rule-1", "Бумага", [self.row()])
        key = self.work.db.list("outbox")[0]["id"]
        with patch.object(delivery, "request_json", return_value={"ok": True, "result": {"message_id": 5}}) as call:
            delivery.send_outbox(self.work, key)
        self.assertEqual(self.work.db.get("outbox", key)["state"], "sent")
        self.assertIn("bot123:abc", call.call_args[0][0])
        delivery.announce(self.work, "rule-1", "Бумага", [self.row("Папка")])
        post(self.work, "settings", {"notifications": {"chat_id": "99", "chat_linked": "99"}})
        self.assertEqual(self.work.settings()["notifications"]["chat_linked"], "77")
        with patch.object(delivery, "request_json") as call:
            for row in self.work.db.list("outbox"):
                try:
                    delivery.send_outbox(self.work, row["id"])
                except ValueError:
                    pass
        call.assert_not_called()

    def test_telegram_link_connects_the_chat_that_opened_it(self):
        server.save(self.root, {"telegram_token": "123:abc"})
        done, asked = threading.Event(), []
        bot = server.Telegram()
        def call(token, method, payload=None):
            asked.append(method)
            if method == "getMe":
                return {"username": "scout_bot"}
            if method == "getUpdates":
                code = next(iter(bot.pending))
                return [{"update_id": 1, "message": {"text": "/start wrong", "chat": {"id": 1, "type": "private"}, "from": {"first_name": "Чужой"}}},
                        {"update_id": 2, "message": {"text": "/start " + code, "chat": {"id": 42, "type": "private"}, "from": {"first_name": "Алия"}}}]
            done.set()
            return {}
        with patch.object(bot, "call", side_effect=call):
            self.assertTrue(bot.link(self.work, "123:abc")["url"].startswith("https://t.me/scout_bot?start="))
            self.assertTrue(done.wait(10))
        saved = self.work.settings()["notifications"]
        self.assertEqual((saved["chat_id"], saved["chat_linked"], saved["telegram"]), ("42", "42", True))
        self.assertNotIn("42", json.dumps(self.work.alerts()))

    def test_mail_needs_the_code_from_the_letter(self):
        server.save(self.root, {"smtp_host": "smtp.example.kz", "smtp_password": "x", "email_from": "robot@example.kz"})
        letters = []
        with patch.object(delivery, "send_email", side_effect=lambda s, p, text, subject: letters.append((s["email_to"], text))):
            box = server.Mailbox()
            box.ask(self.work, "me@example.kz")
            with self.assertRaises(ValueError):
                box.ask(self.work, "other@example.kz")
        code = letters[0][1].split(": ")[1][:6]
        with self.assertRaises(ValueError):
            box.confirm(self.work, "000000" if code != "000000" else "111111")
        self.assertFalse(self.work.settings()["notifications"].get("email"))
        box.confirm(self.work, code)
        self.assertEqual(self.work.alerts()["email"], "me@example.kz")

    def test_repeats_every_thirty_minutes(self):
        self.assertEqual(autosearch.INTERVAL, 30)
        self.assertEqual(autosearch.validate({"category": "office"})["interval_minutes"], 30)


class ConnectionTests(Case):
    def test_secrets_are_encrypted_and_never_returned(self):
        token = "123:very-secret"
        shown = server.save(self.root, {"telegram_token": token, "goszakup_token": "gz-secret"})
        self.assertEqual(shown["saved"], ["telegram_token", "goszakup_token"])
        self.assertNotIn("secret", json.dumps(shown))
        self.assertNotIn(b"very-secret", (self.root / "server.json").read_bytes())
        self.assertEqual(server.settings(self.root)["telegram_token"], token)
        server.save(self.root, {"telegram_token": ""})
        self.assertTrue(server.features(self.root)["telegram"])
        server.save(self.root, {"clear": ["telegram_token"]})
        self.assertFalse(server.features(self.root)["telegram"])

    def test_only_the_first_account_manages_connections(self):
        site = make_server(0, self.root, accounts=True)
        threading.Thread(target=site.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (site.shutdown(), site.server_close()))
        first, second = Client(site), Client(site)
        first.enter("register", "one@example.com", "long-password-1")
        second.enter("register", "two@example.com", "long-password-2")
        self.assertEqual(first.call("/api/work/server/connections", {"goszakup_token": "gz-secret"})[0], 200)
        status, body = first.get("/api/work/server/connections")
        self.assertEqual((status, body["saved"]), (200, ["goszakup_token"]))
        self.assertEqual(second.get("/api/work/server/connections")[0], 400)
        self.assertEqual(second.call("/api/work/server/connections", {"clear": ["goszakup_token"]})[0], 400)
        for client in (first, second):
            self.assertNotIn("gz-secret", json.dumps(client.get("/api/work/state")[1]))
        self.assertTrue(second.get("/api/work/state")[1]["alerts"]["api"])


class GoszakupTests(AppCase):
    LOT = {"id": 7, "lotNumber": "7-ЗЦП1", "nameRu": "Бумага", "nameKz": "Қағаз", "count": 10, "amount": 50000, "trdBuyId": 3, "trdBuyNumberAnno": "3-1", "customerNameRu": "Школа",
           "RefLotsStatus": {"nameRu": "Опубликован (прием заявок)"}, "RefBuyTradeMethods": {"nameRu": "Запрос ценовых предложений"},
           "TrdBuy": {"publishDate": "2099-01-01 09:00:00", "endDate": "2099-01-05 10:00:00", "RefSubjectType": {"id": 1}},
           "Plans": [{"refEnstruCode": "17.12", "RefUnits": {"nameRu": "Одна пачка"}, "PlansKato": [{"fullDeliveryPlaceNameRu": "г. Астана"}]}]}

    def test_official_answer_becomes_a_full_row(self):
        row = ows.convert(self.LOT)
        self.assertEqual((row["method"], row["quantity"], row["city"], row["deadline"][:16]), ("Запрос ценовых предложений", 10, "г. Астана", "2099-01-05T10:00"))
        self.assertIsNone(ows.convert({**self.LOT, "TrdBuy": {"RefSubjectType": {"id": 2}}}))

    def test_public_page_is_used_when_the_api_fails(self):
        server.save(self.root, {"goszakup_token": "gz-secret"})
        page = {"source": "public_goszakup", "query": "бумага", "url": "https://old.goszakup.gov.kz/ru/search/lots", "page": 1}
        with patch.object(ows, "search", side_effect=ValueError("нет")), patch.object(self.app.searcher.network, "get", side_effect=FetchError("страница")) as get:
            with self.assertRaises(FetchError):
                autosearch.read_page(self.work, page, {"active_only": True})
        get.assert_called_once()
        self.assertIn("API не ответил", page["note"])


class EmptyPageTests(unittest.TestCase):
    def test_nothing_found_is_not_a_failure(self):
        for source, text in (("public_goszakup", "Показано c 1 по 0 из 0 записей"), ("public_tenderplus", "К сожалению по запросу тендеров не найдено.")):
            self.assertEqual(autosearch.parse_listing(f"<p>{text}</p>", "https://example.kz/", source)[0], [])
        with self.assertRaises(ValueError):
            autosearch.parse_listing("<p>Показано c 1 по 10 из 10 записей</p>", "https://example.kz/", "public_goszakup")


class EvaluationTests(Case):
    def test_metrics(self):
        grades = {**{f"a{i}": 0 for i in range(28)}, "good": 2, "half": 1}
        row = evaluate.measure(["good", "a1", "half"], grades)
        self.assertEqual((row["p10"], row["r10"]), (0.1, 1.0))
        self.assertAlmostEqual(row["ndcg10"], (3 + 1 / 2) / (3 + 1 / 1.5849625), 5)
        self.assertEqual(evaluate.measure(["good", "half"], grades)["ndcg10"], 1)
        self.assertIsNone(evaluate.measure(["a1"], {"a1": 0})["r10"])
        self.assertEqual(evaluate.mean([row, evaluate.measure(["a1"], {"a1": 0})])["profiles"], 1)

    def test_pool_follows_the_protocol(self):
        pool = common.read(common.POOL)
        self.assertEqual([len(p["lots"]) for p in pool["profiles"]], [30] * 10)
        self.assertEqual([p["split"] for p in pool["profiles"]].count("dev"), 3)
        ids = [lot["id"] for p in pool["profiles"] for lot in p["lots"]]
        self.assertEqual(len(set(ids)), 300)
        duty = {m: {(p, lot["id"]) for p, lot in rows} for m, rows in common.duties(pool).items()}
        self.assertEqual([len(duty["1"]), len(duty["2"]), len(duty["1"] & duty["2"])], [165, 165, 30])
        self.assertFalse({"score", "rank"} & {k for p in pool["profiles"] for lot in p["lots"] for k in lot})

    def test_votes_are_kept_and_conflicts_reported(self):
        pool = common.read(common.POOL)
        with patch.object(label, "votes_path", lambda m: self.root / f"votes-{m}.json"), patch.object(evaluate, "votes_path", lambda m: self.root / f"votes-{m}.json"), patch.object(evaluate, "HERE", self.root):
            duty = common.duties(pool)
            shared = [k for k in (f"{p}/{x['id']}" for p, x in duty["1"]) if k in {f"{p}/{x['id']}" for p, x in duty["2"]}][0]
            label.vote("1", shared, 2)
            label.vote("2", shared, 0)
            with self.assertRaises(ValueError):
                label.vote("1", "no/such", 1)
            with self.assertRaises(ValueError):
                label.vote("1", shared, True)
            grades, left, conflicts, agreed = evaluate.labels(pool)
            self.assertEqual((conflicts, left, agreed["same"]), ([shared], {"1": 164, "2": 164}, 0))
            self.assertNotIn(shared, grades)


if __name__ == "__main__":
    unittest.main()
