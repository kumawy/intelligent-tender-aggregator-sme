"""Accounts, sessions, isolation between accounts and user marks on lots."""
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import make_server
from tender.accounts import Accounts

LOT = {"id": "a" * 32, "title": "Стол письменный", "query": "Стол письменный", "quantity": 10, "unit": "шт", "budget": 500000, "budget_vat": "included", "city": "Астана", "requirements": "", "source_url": ""}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Client:
    def __init__(self, server):
        self.base = f"http://127.0.0.1:{server.server_port}"
        self.cookies = {}
        self.opener = urllib.request.build_opener(NoRedirect)
        self.token = self.get("/api/auth/state")[1]["token"]

    def call(self, path, data=None, token=None, **headers):
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if data is not None:
            headers["X-App-Token"] = self.token if token is None else token
        request = urllib.request.Request(self.base + path, None if data is None else json.dumps(data).encode(), headers)
        try:
            response = self.opener.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read()
            for line in response.headers.get_all("Set-Cookie") or []:
                name, value = line.split(";", 1)[0].split("=", 1)
                self.cookies[name] = value
                self.last_cookie = line
            self.headers = response.headers
            return response.status, json.loads(raw) if "json" in response.headers.get("Content-Type", "") else raw

    def get(self, path):
        return self.call(path)

    def enter(self, action, email, password):
        result = self.call("/api/auth/" + action, {"email": email, "password": password}, token=self.get("/api/auth/state")[1]["token"])
        config = self.get("/api/config")[1]
        self.token = config["token"]
        return result


class AccountsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.server = make_server(0, self.data, accounts=True)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def test_nothing_is_open_without_sign_in(self):
        client = Client(self.server)
        for path in ("/api/work/state", "/api/lots", "/api/history", "/api/catalog", "/api/work/board/state", "/api/work/evidence?id=x", "/api/jobs/x", "/api/export?id=x", "/api/work/ops/state"):
            self.assertEqual(client.get(path)[0], 401, path)
        status, config = client.get("/api/config")
        self.assertEqual((status, set(config)), (200, {"token", "version", "startup_notice", "account"}))
        for path in ("/api/lots/save", "/api/work/profile", "/api/search", "/api/import"):
            self.assertEqual(client.call(path, LOT)[0], 401, path)

    def test_register_login_logout(self):
        client = Client(self.server)
        self.assertEqual(client.enter("register", "One@Mail.kz ", "password-1")[0], 200)
        self.assertIn("HttpOnly", client.last_cookie)
        self.assertIn("SameSite=Lax", client.last_cookie)
        self.assertEqual(client.get("/api/auth/state")[1]["user"]["email"], "one@mail.kz")
        self.assertEqual(client.get("/api/lots"), (200, []))
        old = dict(client.cookies)
        self.assertEqual(client.call("/api/auth/logout", {}, token=client.get("/api/auth/state")[1]["token"])[0], 200)
        client.cookies = old
        self.assertEqual(client.get("/api/lots")[0], 401)
        self.assertEqual(client.enter("login", "one@mail.kz", "wrong-pass")[0], 400)
        self.assertEqual(client.enter("login", "one@mail.kz", "password-1")[0], 200)
        self.assertEqual(client.get("/api/lots")[0], 200)
        self.assertEqual(client.enter("register", "one@mail.kz", "password-2")[0], 400)

    def test_password_is_not_stored(self):
        client = Client(self.server)
        client.enter("register", "one@mail.kz", "secret-word-77")
        raw = (self.data / "accounts.sqlite3").read_bytes()
        self.assertNotIn(b"secret-word-77", raw)
        self.assertNotIn(next(iter(client.cookies.values())).encode(), raw)

    def test_accounts_do_not_see_each_other(self):
        one, two = Client(self.server), Client(self.server)
        one.enter("register", "one@mail.kz", "password-1")
        two.enter("register", "two@mail.kz", "password-2")
        status, lot = one.call("/api/lots/save", LOT)
        self.assertEqual(status, 200, lot)
        self.assertEqual(len(one.get("/api/lots")[1]), 1)
        self.assertEqual(two.get("/api/lots")[1], [])
        self.assertNotEqual(one.token, two.token)
        self.assertEqual(two.call("/api/lots/save", LOT, token=one.token)[0], 403)
        self.assertTrue((self.data / "tenders.sqlite3").exists())
        self.assertEqual(len(list((self.data / "accounts").iterdir())), 1)

    def test_first_account_keeps_earlier_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            classic = make_server(0, tmp)
            classic.app.store.save_lot({**LOT, "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"})
            classic.server_close()
            server = make_server(0, tmp, accounts=True)
            threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
            try:
                client = Client(server)
                client.enter("register", "one@mail.kz", "password-1")
                self.assertEqual([r["id"] for r in client.get("/api/lots")[1]], [LOT["id"]])
                self.assertTrue(Accounts.registered(tmp))
            finally:
                server.shutdown()
                server.server_close()

    def test_guessing_is_limited(self):
        client = Client(self.server)
        client.enter("register", "one@mail.kz", "password-1")
        codes = [client.enter("login", "one@mail.kz", "guess-%d-xx" % n)[0] for n in range(6)]
        self.assertEqual(codes, [400] * 5 + [429])
        self.assertEqual(client.enter("login", "one@mail.kz", "password-1")[0], 429)

    def test_foreign_origin_and_missing_token(self):
        client = Client(self.server)
        body = {"email": "one@mail.kz", "password": "password-1"}
        self.assertEqual(client.call("/api/auth/register", body, token="")[0], 403)
        self.assertEqual(client.call("/api/auth/register", body, Origin="http://evil.example")[0], 403)
        self.assertEqual(client.call("/api/auth/register", {**body, "password": "short"})[0], 400)
        self.assertEqual(client.call("/api/auth/register", {**body, "email": "no"})[0], 400)

    def test_hidden_until_configured(self):
        client = Client(self.server)
        state = client.get("/api/auth/state")[1]
        self.assertEqual((state["google"], state["mail"]), (False, False))
        self.assertEqual(client.get("/api/auth/google")[0], 400)
        self.assertEqual(client.call("/api/auth/forgot", {"email": "one@mail.kz"})[0], 400)

    def configure(self):
        (self.data / "auth.json").write_text(json.dumps({"google_client_id": "client", "google_client_secret": "test-only", "smtp_host": "smtp.test", "email_from": "robot@tender.test"}))

    def test_reset_by_code(self):
        self.configure()
        client, letters = Client(self.server), []
        client.enter("register", "one@mail.kz", "password-1")
        with patch.object(Accounts, "send_code", lambda self, email, code: letters.append((email, code))):
            token = client.get("/api/auth/state")[1]["token"]
            self.assertEqual(client.call("/api/auth/forgot", {"email": "nobody@mail.kz"}, token=token), (200, {"ok": True}))
            self.assertEqual(client.call("/api/auth/forgot", {"email": "one@mail.kz"}, token=token), (200, {"ok": True}))
            for _ in range(50):
                if letters: break
                time.sleep(.02)
        self.assertEqual([x[0] for x in letters], ["one@mail.kz"])
        body = {"email": "one@mail.kz", "password": "password-new"}
        self.assertEqual(client.call("/api/auth/reset", {**body, "code": "x"}, token=token)[0], 400)
        other = Client(self.server)
        other.enter("login", "one@mail.kz", "password-1")
        self.assertEqual(client.call("/api/auth/reset", {**body, "code": letters[0][1]}, token=token)[0], 200)
        self.assertEqual(other.get("/api/lots")[0], 401, "старые сеансы закрыты")
        self.assertEqual(client.call("/api/auth/reset", {**body, "code": letters[0][1]}, token=token)[0], 400)

    def google(self, client, **change):
        status, _ = client.get("/api/auth/google")
        self.assertEqual(status, 302)
        url = client.headers["Location"]
        self.assertTrue(url.startswith("https://accounts.google.com/"))
        self.assertNotIn("test-only", url)
        state = url.split("&state=")[1].split("&")[0]
        accounts = self.server.accounts
        claims = {"aud": "client", "iss": "https://accounts.google.com", "nonce": accounts.oauth[state]["nonce"], "exp": time.time() + 60,
                  "email_verified": True, "sub": "77", "email": "g@mail.kz", **change}
        with patch.object(Accounts, "google_exchange", lambda *_: claims):
            client.get(f"/api/auth/google/callback?state={state}&code=ok")
        return client.headers["Location"]

    def test_google(self):
        self.configure()
        client = Client(self.server)
        for bad in ({"aud": "other"}, {"nonce": "x"}, {"email_verified": False}, {"exp": 1}, {"iss": "https://evil.example"}):
            self.assertIn("google=error", self.google(client, **bad))
            self.assertIsNone(client.get("/api/auth/state")[1]["user"])
        self.assertEqual(self.google(client), "/#lots")
        self.assertEqual(client.get("/api/auth/state")[1]["user"]["email"], "g@mail.kz")
        again = Client(self.server)
        self.assertEqual(self.google(again), "/#lots")
        with_password = Client(self.server)
        with_password.enter("register", "own@mail.kz", "password-1")
        stranger = Client(self.server)
        self.assertIn("google=error", self.google(stranger, sub="88", email="own@mail.kz"))
        self.assertIn("пароль", stranger.get("/api/auth/error")[1]["error"])
        without_cookie = Client(self.server)
        without_cookie.get("/api/auth/google")
        state = without_cookie.headers["Location"].split("&state=")[1].split("&")[0]
        without_cookie.cookies = {}
        without_cookie.get(f"/api/auth/google/callback?state={state}&code=ok")
        self.assertIn("google=error", without_cookie.headers["Location"])

    def test_page_and_files(self):
        client = Client(self.server)
        page = client.get("/workspace")[1].decode()
        self.assertIn("/unified.js", page)
        self.assertIn("/workspace.js", page)
        self.assertNotIn("https://fonts", page)
        self.assertNotIn(' style="', page)
        self.assertEqual(client.get("/ui/font.css")[0], 200)
        for path in ("/ui/../app.py", "/ui/%2e%2e/app.py", "/ui/", "/ui/nope.js"):
            self.assertEqual(client.get(path)[0], 404, path)


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = make_server(0, self.tmp.name)
        self.work = self.server.app.workspace
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}/api/"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def call(self, path, data=None):
        request = urllib.request.Request(self.base + path, None if data is None else json.dumps(data).encode(), {"X-App-Token": self.server.app.token})
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)

    def test_marks(self):
        self.work.db.put("tender", {"id": "row1", "title": "Стол"})
        self.assertEqual(self.call("work/board/mark", {"id": "row1", "saved": True})[0], 200)
        state = self.call("work/board/state")[1]
        self.assertEqual(state["marks"]["row1"], {"saved": True, "compare": None, "hidden": None, "stage": None})
        self.assertEqual([r["id"] for r in state["rows"]], ["row1"])
        self.call("work/board/mark", {"id": "row1", "saved": False, "stage": 2})
        self.assertEqual(self.call("work/board/state")[1]["marks"]["row1"]["stage"], 2)
        for bad in (6, -1, True, "1"):
            self.assertEqual(self.call("work/board/mark", {"id": "row1", "stage": bad})[0], 400)
        for result in (4, 5):
            self.assertEqual(self.call("work/board/mark", {"id": "row1", "stage": result})[0], 200)
            self.assertEqual(self.call("work/board/state")[1]["marks"]["row1"]["stage"], result)
        self.call("work/board/mark", {"id": "row1", "stage": None})
        self.assertEqual(self.call("work/board/state")[1]["marks"], {})
        self.assertEqual(self.call("work/board/mark", {"id": "missing", "saved": True})[0], 400)
        self.assertEqual(self.call("work/board/mark", {"id": "../x", "saved": True})[0], 400)

    def test_one_sentence_is_one_requirement(self):
        from tender.intelligence import review_text
        text = "Бумага А4. Поставщик должен предоставить сертификат соответствия и гарантию до оплаты."
        found = [c["requirement"] for c in review_text(text)["conditions"]]
        self.assertTrue(found)
        self.assertEqual(len(found), len(set(found)))

    def test_row_of_a_running_search_is_kept(self):
        self.work.db.put("hunt", {"id": "h", "items": [{"id": "fresh", "title": "Стул"}]})
        self.assertEqual(self.call("work/board/mark", {"id": "fresh", "stage": 0})[0], 200)
        self.assertEqual(self.work.db.get("tender", "fresh")["title"], "Стул")

    def test_unknown_profit_stays_unknown(self):
        self.assertEqual(self.call("lots/save", LOT)[0], 200)
        row = self.call("work/board/state")[1]["lots"][LOT["id"]]
        self.assertIsNone(row["economy"])
        self.assertNotEqual(row["state"], "prepared")

    def test_goods(self):
        self.server.app.jobs["job"] = {"id": "job", "state": "done", "request": {"query": "Стол", "quantity": 1, "unit": "шт", "budget": 100}, "products": [{"id": "p1", "title": "Стол", "price": 10, "url": "", "source": "Satu"}]}
        self.assertEqual(self.call("work/board/goods", {"id": "p1", "saved": True})[0], 400)
        self.assertEqual(self.call("work/board/goods", {"id": "p1", "job_id": "job", "compare": True})[0], 200)
        self.assertEqual(self.call("work/board/state")[1]["goods"][0]["product"]["title"], "Стол")
        self.call("work/board/goods", {"id": "p1", "compare": False})
        self.assertEqual(self.call("work/board/state")[1]["goods"], [])

    def test_catalog(self):
        self.assertEqual(self.call("work/board/catalog")[1], {"batches": [], "total": 0, "items": []})


if __name__ == "__main__":
    unittest.main()
