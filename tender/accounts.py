"""Local accounts, sessions and one isolated workspace per account.

Nothing here talks to a TenderScout cloud. Google sign-in and reset letters stay
off until the owner fills data/auth.json (see docs/AUTH-RU.md).
"""
import base64
import hashlib
import json
import logging
import re
import secrets
import smtplib
import sqlite3
import ssl
import threading
import time
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from email.message import EmailMessage
from pathlib import Path

SESSION_DAYS = 30
CODE_SECONDS = 15 * 60
COOKIE = "ts_session"
OAUTH_COOKIE = "ts_oauth"
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}
EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}")
WRONG = "Почта или пароль не подходят"


class TooMany(ValueError):
    pass


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    return salt.hex() + "$" + hashlib.scrypt(password.encode(), salt=salt, **SCRYPT).hex()


def check_password(password, saved):
    salt = bytes.fromhex(saved.split("$", 1)[0])
    return secrets.compare_digest(hash_password(password, salt), saved)


DUMMY = hash_password("no-such-account")


def clean_email(value):
    email = str(value or "").strip().lower()
    if len(email) > 200 or not EMAIL.fullmatch(email):
        raise ValueError("Проверьте адрес: нужен вид name@company.kz")
    return email


def clean_password(value):
    if not isinstance(value, str) or len(value) < 8:
        raise ValueError("Пароль должен быть не короче 8 символов")
    if len(value) > 200:
        raise ValueError("Пароль должен быть не длиннее 200 символов")
    return value


class Accounts:
    """Owns the account database and keeps one running Application per account."""

    def __init__(self, data_dir, factory):
        self.data_dir = Path(data_dir).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "accounts.sqlite3"
        self.factory = factory
        self.instance = uuid.uuid4().hex
        self.token = secrets.token_urlsafe(32)
        self.startup_notice = ""
        self.lock = threading.RLock()
        self.apps = {}
        self.failures = {}
        self.oauth = {}
        self.last_error = ""
        self.mark = hashlib.sha256(str(self.data_dir).encode()).hexdigest()[:10]
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT NOT NULL UNIQUE,password TEXT NOT NULL,google_sub TEXT UNIQUE,home TEXT NOT NULL,created_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id TEXT NOT NULL,expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS codes(user_id TEXT PRIMARY KEY,code TEXT NOT NULL,expires REAL NOT NULL,attempts INTEGER NOT NULL);
            """)
            db.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def registered(data_dir):
        path = Path(data_dir) / "accounts.sqlite3"
        if not path.exists():
            return False
        db = sqlite3.connect(path)
        try:
            return bool(db.execute("SELECT 1 FROM users LIMIT 1").fetchone())
        except sqlite3.OperationalError:
            return False
        finally:
            db.close()

    # ---- workspaces -------------------------------------------------------
    def home(self, user):
        return self.data_dir / user["home"] if user["home"] else self.data_dir

    def start_all(self):
        """Monitoring of every account continues while the program is open."""
        with self.connect() as db:
            users = [dict(r) for r in db.execute("SELECT * FROM users")]
        for user in users:
            try:
                self.app(user)
            except Exception:
                logging.exception("Workspace of an account did not start")

    def app(self, user):
        with self.lock:
            if user["id"] not in self.apps:
                from .maintenance import apply_pending
                home = self.home(user)
                home.mkdir(parents=True, exist_ok=True)
                apply_pending(home)
                app = self.factory(home)
                app.root_dir = self.data_dir
                app.workspace.start_worker()
                self.apps[user["id"]] = app
            return self.apps[user["id"]]

    def running(self):
        with self.lock:
            return list(self.apps.values())

    # ---- sign in ----------------------------------------------------------
    def throttle(self, key):
        recent = [t for t in self.failures.get(key, []) if t > time.time() - 900]
        self.failures[key] = recent
        if len(recent) >= 5:
            wait = int(max(1, (recent[-5] + 900 - time.time()) // 60 + 1))
            raise TooMany(f"Слишком много попыток. Попробуйте через {wait} мин")

    def fail(self, key):
        with self.lock:
            if len(self.failures) > 5000:
                self.failures.clear()
            self.failures.setdefault(key, []).append(time.time())

    def create(self, email, password="", google_sub=None):
        key = uuid.uuid4().hex
        saved = hash_password(password) if password else ""
        with self.lock, self.connect() as db:
            if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                raise ValueError("Аккаунт с этой почтой уже есть. Войдите в него")
            # The first account keeps the data that was collected before accounts appeared.
            first = not db.execute("SELECT 1 FROM users LIMIT 1").fetchone()
            home = "" if first else "accounts/" + key
            db.execute("INSERT INTO users VALUES(?,?,?,?,?,?)", (key, email, saved, google_sub, home, time.time()))
            return dict(db.execute("SELECT * FROM users WHERE id=?", (key,)).fetchone())

    def register(self, data):
        return self.create(clean_email(data.get("email")), clean_password(data.get("password")))

    def login(self, data):
        email = clean_email(data.get("email"))
        password = str(data.get("password") or "")[:200]
        with self.lock:
            self.throttle(email)
        with self.connect() as db:
            user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        good = check_password(password, user["password"] if user and user["password"] else DUMMY)
        if not (user and user["password"] and good):
            self.fail(email)
            raise ValueError(WRONG)
        self.failures.pop(email, None)
        return dict(user)

    def open_session(self, user):
        token = secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (self.digest(token), user["id"], time.time() + SESSION_DAYS * 86400))
        return token

    @staticmethod
    def digest(value):
        return hashlib.sha256(value.encode()).hexdigest()

    def user(self, token):
        if not token:
            return None
        with self.connect() as db:
            row = db.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?",
                             (self.digest(token), time.time())).fetchone()
        return dict(row) if row else None

    def close_session(self, token):
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE token=?", (self.digest(token or ""),))

    # ---- optional connections --------------------------------------------
    def settings(self):
        try:
            data = json.loads((self.data_dir / "auth.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items() if v not in ("", None)} if isinstance(data, dict) else {}

    def features(self):
        s = self.settings()
        return {"google": bool(s.get("google_client_id") and s.get("google_client_secret")),
                "mail": bool(s.get("smtp_host") and s.get("email_from"))}

    # ---- password reset by a code from a letter --------------------------
    def forgot(self, data):
        email = clean_email(data.get("email"))
        if not self.features()["mail"]:
            raise ValueError("Почта для писем не настроена")
        with self.lock:
            self.throttle("reset:" + email)
        self.fail("reset:" + email)
        with self.connect() as db:
            user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if user:
                code = f"{secrets.randbelow(10 ** 8):08d}"
                db.execute("INSERT OR REPLACE INTO codes VALUES(?,?,?,0)", (user["id"], self.digest(user["id"] + code), time.time() + CODE_SECONDS))
        if user:
            # The answer does not reveal whether the account exists, neither by text nor by delay.
            threading.Thread(target=self.send_code, args=(email, code), daemon=True).start()
        return {"ok": True}

    def send_code(self, email, code):
        s = self.settings()
        message = EmailMessage()
        message["Subject"] = "Код для нового пароля TenderScout"
        message["From"] = s["email_from"]
        message["To"] = email
        message.set_content(f"Код для нового пароля: {code}\n\nОн действует 15 минут. Если вы его не запрашивали, ничего делать не нужно.")
        try:
            port = int(s.get("smtp_port") or 465)
            context = ssl.create_default_context()
            if port == 465:
                client = smtplib.SMTP_SSL(s["smtp_host"], port, timeout=20, context=context)
            else:
                client = smtplib.SMTP(s["smtp_host"], port, timeout=20)
            with client:
                if port != 465:
                    client.starttls(context=context)
                if s.get("smtp_user"):
                    client.login(s["smtp_user"], s.get("smtp_password", ""))
                client.send_message(message)
        except (OSError, smtplib.SMTPException, ValueError):
            logging.exception("Reset letter was not sent")

    def reset(self, data):
        email = clean_email(data.get("email"))
        password = clean_password(data.get("password"))
        code = re.sub(r"\D", "", str(data.get("code", "")))
        wrong = ValueError("Код не подходит или устарел. Запросите новый")
        with self.lock, self.connect() as db:
            user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            row = db.execute("SELECT * FROM codes WHERE user_id=?", (user["id"],)).fetchone() if user else None
            good = bool(row and row["expires"] > time.time() and row["attempts"] < 5
                        and secrets.compare_digest(row["code"], self.digest(user["id"] + code)))
            if good:
                db.execute("UPDATE users SET password=? WHERE id=?", (hash_password(password), user["id"]))
                db.execute("DELETE FROM codes WHERE user_id=?", (user["id"],))
                db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
            elif row:
                db.execute("UPDATE codes SET attempts=attempts+1 WHERE user_id=?", (user["id"],))
        if not good:
            raise wrong
        self.failures.pop(email, None)
        return dict(user)

    # ---- Google, authorization code with PKCE ----------------------------
    def google_start(self, host):
        s = self.settings()
        if not self.features()["google"]:
            raise ValueError("Вход через Google не настроен")
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        with self.lock:
            self.oauth = {k: v for k, v in self.oauth.items() if v["at"] > time.time() - 600}
            self.oauth[state] = {"at": time.time(), "nonce": nonce, "verifier": verifier, "redirect": f"http://{host}/api/auth/google/callback"}
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        query = urllib.parse.urlencode({"client_id": s["google_client_id"], "redirect_uri": self.oauth[state]["redirect"], "response_type": "code",
                                        "scope": "openid email", "state": state, "nonce": nonce, "code_challenge": challenge,
                                        "code_challenge_method": "S256", "prompt": "select_account"})
        return "https://accounts.google.com/o/oauth2/v2/auth?" + query, state

    def google_exchange(self, code, pending):
        s = self.settings()
        body = urllib.parse.urlencode({"code": code, "client_id": s["google_client_id"], "client_secret": s["google_client_secret"],
                                       "redirect_uri": pending["redirect"], "grant_type": "authorization_code", "code_verifier": pending["verifier"]}).encode()
        with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=body), timeout=20) as response:
            answer = json.loads(response.read(200000))
        # The token comes straight from Google over TLS, so its claims are checked without a second signature request.
        part = answer["id_token"].split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))

    def google_finish(self, state, cookie, code):
        with self.lock:
            pending = self.oauth.pop(state, None)
        if not pending or not cookie or not secrets.compare_digest(cookie.encode(), state.encode()) or pending["at"] < time.time() - 600 or not code:
            raise ValueError("Вход через Google не завершён. Попробуйте ещё раз")
        claims = self.google_exchange(code, pending)
        if (claims.get("aud") != self.settings()["google_client_id"] or claims.get("iss") not in ("https://accounts.google.com", "accounts.google.com")
                or claims.get("nonce") != pending["nonce"] or float(claims.get("exp", 0)) < time.time()
                or claims.get("email_verified") is not True or not claims.get("sub")):
            raise ValueError("Google не подтвердил эту почту")
        with self.connect() as db:
            user = db.execute("SELECT * FROM users WHERE google_sub=?", (claims["sub"],)).fetchone()
        if user:
            return dict(user)
        try:
            return self.create(clean_email(claims.get("email")), google_sub=claims["sub"])
        except ValueError:
            # Addresses of password accounts are not verified, so they are never merged silently.
            raise ValueError("Для этой почты уже есть пароль. Войдите по почте и паролю") from None
