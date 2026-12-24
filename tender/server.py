"""Connections of the whole server: Telegram bot, mail, the Goszakup token and Google sign-in.

The owner fills them once, every account uses them. Values come from data/auth.json (a file made by hand)
and data/server.json (saved from the "Подключения" screen, secrets encrypted). They are never sent to the browser.
"""
import base64
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from .connections import request_json
from .workstore import protect

SECRETS = ("telegram_token", "goszakup_token", "smtp_password")
PLAIN = ("smtp_host", "smtp_port", "smtp_user", "email_from")
LOCK = threading.RLock()


def read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if v not in ("", None)} if isinstance(data, dict) else {}


def settings(root):
    result = read(Path(root) / "auth.json")
    for key, value in read(Path(root) / "server.json").items():
        if key in SECRETS:
            try:
                value = protect(base64.b64decode(value), True).decode()
            except (ValueError, TypeError):
                continue  # the key belongs to another computer: it has to be entered again
        result[key] = value
    return result


def features(root):
    s = settings(root)
    return {"google": bool(s.get("google_client_id") and s.get("google_client_secret")),
            "mail": bool(s.get("smtp_host") and s.get("email_from")),
            "telegram": bool(s.get("telegram_token")), "goszakup": bool(s.get("goszakup_token"))}


def public(root):
    s = settings(root)
    return {**{k: s.get(k, "") for k in PLAIN}, "saved": [k for k in SECRETS if s.get(k)]}


def save(root, data):
    path = Path(root) / "server.json"
    with LOCK:
        row = read(path)
        for key in PLAIN:
            if key in data:
                row[key] = str(data[key] or "").strip()[:200]
        if row.get("smtp_host") and not re.fullmatch(r"[A-Za-z0-9.-]+", row["smtp_host"]):
            raise ValueError("Адрес почтового сервера: например, smtp.gmail.com")
        if str(row.get("smtp_port") or "465") not in ("465", "587"):
            raise ValueError("Порт почты: 465 или 587")
        if row.get("email_from") and not re.fullmatch(r"[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+", row["email_from"]):
            raise ValueError("Проверьте адрес отправителя")
        for key in SECRETS:
            value = str(data.get(key) or "").strip()
            if len(value) > 5000 or not value.isprintable():
                raise ValueError("Ключ введён неверно")
            if key == "telegram_token" and value and not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", value):
                raise ValueError("Токен бота выглядит так: 123456789:AAE…")
            if value:
                row[key] = base64.b64encode(protect(value.encode())).decode()
        for key in data.get("clear") or []:
            if key in SECRETS:
                row.pop(key, None)
        temporary = path.with_suffix(".tmp")
        handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump({k: v for k, v in row.items() if v not in ("", None)}, file, ensure_ascii=False)
        os.replace(temporary, path)
    return public(root)


class Telegram:
    """Connects a chat to an account: the person opens the bot by a one-time link and presses Start."""

    WAIT = 15 * 60

    def __init__(self):
        self.lock, self.pending, self.thread, self.offset, self.names = threading.Lock(), {}, None, {}, {}
        self.error = ""

    @staticmethod
    def call(token, method, payload=None):
        answer = request_json("https://api.telegram.org/bot" + token + "/" + method, payload or {}, timeout=35)
        if not isinstance(answer, dict) or answer.get("ok") is not True:
            raise ValueError("Telegram не ответил")
        return answer["result"]

    def link(self, work, token):
        if token not in self.names:
            try:
                self.names[token] = str(self.call(token, "getMe")["username"])
            except Exception:
                raise ValueError("Telegram сейчас не отвечает. Попробуйте через минуту") from None
        code = secrets.token_urlsafe(18)
        with self.lock:
            self.error = ""
            self.pending = {k: v for k, v in self.pending.items() if v[2] > time.time() and v[0] is not work}
            self.pending[code] = (work, token, time.time() + self.WAIT)
            if not self.thread or not self.thread.is_alive():
                self.thread = threading.Thread(target=self.listen, daemon=True, name="TelegramLink")
                self.thread.start()
        return {"url": f"https://t.me/{self.names[token]}?start={code}"}

    def listen(self):
        failures = 0
        while True:
            with self.lock:
                self.pending = {k: v for k, v in self.pending.items() if v[2] > time.time()}
                if not self.pending or failures > 5:
                    self.error = "Telegram не ответил. Нажмите «Подключить» ещё раз" if self.pending else ""
                    self.pending = {}
                    self.thread = None
                    return
                token = next(iter(self.pending.values()))[1]
            try:
                for update in self.call(token, "getUpdates", {"timeout": 20, "offset": self.offset.get(token, 0), "allowed_updates": ["message"]}):
                    self.offset[token] = update["update_id"] + 1
                    self.receive(token, update.get("message") or {})
                failures = 0
            except Exception:
                failures += 1
                time.sleep(3)

    def receive(self, token, message):
        chat = message.get("chat") or {}
        found = re.fullmatch(r"/start ([A-Za-z0-9_-]{10,64})", str(message.get("text", "")))
        if not found or chat.get("type") != "private":
            return
        with self.lock:
            row = self.pending.pop(found[1], None)
        if not row or row[1] != token or row[2] < time.time():
            return
        work = row[0]
        name = "@" + chat["username"] if chat.get("username") else str(chat.get("first_name", ""))[:60]
        saved = work.settings()
        saved["notifications"] = {**saved.get("notifications", {}), "telegram": True, "chat_id": str(chat["id"]), "chat_linked": str(chat["id"]), "telegram_name": name}
        work.db.put("settings", saved)
        self.call(token, "sendMessage", {"chat_id": chat["id"], "text": "Готово. Сюда будут приходить новые лоты и сроки подачи из TenderScout."})


TELEGRAM = Telegram()


class Mailbox:
    """An address starts receiving alerts only after its owner types the code from the letter."""

    def __init__(self):
        self.lock, self.codes, self.sent = threading.Lock(), {}, {}

    def ask(self, work, address):
        from .delivery import send_email
        address = str(address or "").strip().lower()
        if len(address) > 200 or not re.fullmatch(r"[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+", address):
            raise ValueError("Проверьте адрес: нужен вид name@company.kz")
        s = settings(work.app.root_dir)
        if not features(work.app.root_dir)["mail"]:
            raise ValueError("Почта для писем не настроена")
        with self.lock:
            recent = [t for t in self.sent.get(id(work), []) if t > time.time() - 3600]
            if len(recent) >= 5 or recent and recent[-1] > time.time() - 30:
                raise ValueError("Письмо уже отправлено. Проверьте почту или попробуйте позже")
            self.sent[id(work)] = [*recent, time.time()]
            code = f"{secrets.randbelow(10 ** 6):06d}"
            self.codes[id(work)] = [address, code, time.time() + 15 * 60, 0]
        try:
            send_email({**s, "email_to": address}, s.get("smtp_password", ""), f"Код для уведомлений TenderScout: {code}\n\nОн действует 15 минут. Если вы его не запрашивали, ничего делать не нужно.", "Код для уведомлений TenderScout")
        except Exception:
            raise ValueError("Письмо не отправилось. Попробуйте позже") from None
        return {"ok": True}

    def confirm(self, work, code):
        with self.lock:
            row = self.codes.get(id(work))
            if row:
                row[3] += 1
            if not row or row[2] < time.time() or row[3] > 5 or not secrets.compare_digest(row[1], re.sub(r"\D", "", str(code or ""))):
                raise ValueError("Код не подходит или устарел")
            self.codes.pop(id(work))
        saved = work.settings()
        saved["notifications"] = {**saved.get("notifications", {}), "email": True, "email_to": row[0], "email_confirmed": row[0]}
        work.db.put("settings", saved)
        return {"ok": True}


MAILBOX = Mailbox()


def post(work, action, data):
    root = work.app.root_dir
    if action == "telegram/link":
        token = settings(root).get("telegram_token")
        if not token:
            raise ValueError("Telegram пока не подключён к сайту")
        return TELEGRAM.link(work, token)
    if action == "email/code":
        return MAILBOX.ask(work, data.get("email") or work.app.email)
    if action == "email/confirm":
        return MAILBOX.confirm(work, data.get("code"))
    if action in ("telegram/off", "email/off"):
        saved, channel = work.settings(), action.split("/")[0]
        drop = ("chat_id", "chat_linked", "telegram_name") if channel == "telegram" else ("email_to", "email_confirmed")
        saved["notifications"] = {**{k: v for k, v in saved.get("notifications", {}).items() if k not in drop}, channel: False}
        work.db.put("settings", saved)
        return {"ok": True}
    if not work.app.owner:
        raise ValueError("Подключения меняет владелец сайта")
    if action == "connections":
        return save(root, data)
    raise ValueError("Неизвестное действие")
