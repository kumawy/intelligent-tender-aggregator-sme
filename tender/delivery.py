"""Configured outbound integrations with durable receipts and no blind retries."""
import json
import re
import smtplib
import socket
import ssl
from email.message import EmailMessage
from urllib.parse import urlsplit
from .connections import request_json
from .network import public_address
from .parsers import now
from .workstore import digest
from . import server


def enqueue_notifications(work, context):
    report = context["report"]
    selected = report.get("selected")
    if not selected:
        return
    settings = work.settings().get("notifications", {})
    eco = selected["economy"]
    if eco["unknown"] or (eco["margin_pct"] or 0) < float(settings.get("min_margin") or 0) or report["failures"]:
        return
    text = f"TenderScout: {context['lot']['title']}\nТовар: {selected['product']['title']}\nСценарная прибыль: {eco['profit']} ₸; маржа {eco['margin_pct']}%.\nНеподтверждённых проверок: {report['unknown']}. Подготовлен черновик."
    push(work, [context["lot"]["id"], report["lot_hash"], selected["product"]["id"], eco], text, "Лот подготовлен: " + context["lot"]["title"], context["lot"]["id"])


def push(work, event, text, subject, lot_id=""):
    """Queue one message per connected channel. The same event never makes a second message."""
    chosen = work.settings().get("notifications", {})
    for channel in ("telegram", "email"):
        if not chosen.get(channel):
            continue
        key = digest([channel, event])[:32]
        if work.db.get("outbox", key):
            continue
        work.db.put("outbox", {"id": key, "channel": channel, "text": text, "subject": subject[:180], "state": "pending", "lot_id": lot_id})
        try:
            work.queue("send", key)
        except ValueError:
            pass  # the queue is full: the scheduler picks the message up later


def announce(work, source, name, rows):
    """New lots of one saved search. A receipt per search and lot is kept, so a repeated run stays silent."""
    fresh = []
    for row in rows:
        key = digest(["alert", source, row["id"]])[:32]
        if not work.db.get("alert", key):
            work.db.put("alert", {"id": key, "source": source, "tender_id": row["id"]})
            fresh.append(row)
    if not fresh:
        return []
    event = [source, sorted(r["id"] for r in fresh)]
    many = len(fresh) > 1
    work.notify("match-" + digest(event)[:40], ("Новые лоты: " + str(len(fresh)) if many else "Новый лот") + " по поиску «" + name + "»",
                "; ".join(r["title"][:90] for r in fresh[:3]) + (f" и ещё {len(fresh) - 3}" if len(fresh) > 3 else ""), "" if many else fresh[0]["id"])
    push(work, event, letter(name, fresh), f"{name}: " + (f"новых лотов {len(fresh)}" if many else "новый лот"))
    return fresh


def remember(work, source, rows):
    """The person has already seen these lots on the screen."""
    for row in rows:
        key = digest(["alert", source, row["id"]])[:32]
        if not work.db.get("alert", key):
            work.db.put("alert", {"id": key, "source": source, "tender_id": row["id"]})


def letter(name, rows):
    parts = []
    for row in rows[:10]:
        try:
            total = f"{round(float(row.get('budget') or 0)):,}".replace(",", " ")
        except (TypeError, ValueError):
            total = "0"
        end = re.sub(r"^(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d:\d\d))?.*$", lambda m: f"{m[3]}.{m[2]}.{m[1]}" + (" " + m[4] if m[4] and m[4] != "00:00" else ""), str(row.get("deadline") or ""))
        facts = ", ".join(filter(None, [total + " ₸" if total != "0" else "", "до " + end if end else "", str(row.get("city") or "")[:80]]))
        parts.append("\n".join(filter(None, [str(row["title"])[:200], facts, row.get("url", "")])))
    text = f"Новые лоты по поиску «{name}»\n\n" + "\n\n".join(parts)
    return text + (f"\n\nИ ещё {len(rows) - 10}. Откройте TenderScout, чтобы посмотреть все." if len(rows) > 10 else "")


def channel_settings(work):
    """The server's own mail and bot; keys saved earlier inside one workspace keep working."""
    own, common = work.settings().get("notifications", {}), server.settings(work.app.root_dir)
    mail = {k: common[k] for k in ("smtp_host", "smtp_port", "smtp_user", "email_from") if common.get(k)} if common.get("smtp_host") else {}
    password = common.get("smtp_password", "") if mail else work.db.secret("smtp_password")
    return {**own, **mail}, password, common.get("telegram_token") or work.db.secret("telegram_token")


def send_email(settings, password, text, subject="TenderScout — подготовка тендера"):
    host = str(settings.get("smtp_host", "")).strip()
    port = int(settings.get("smtp_port", 465))
    if port not in (465, 587) or not re.fullmatch(r"[A-Za-z0-9.-]+", host):
        raise ValueError("SMTP: укажите сервер и порт 465 или 587")
    _, _, ip = public_address("https://" + host)
    recipient = str(settings.get("email_to", "")).strip()
    sender = str(settings.get("email_from", "") or settings.get("smtp_user", "")).strip()
    if not re.fullmatch(r"[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+", recipient) or not re.fullmatch(r"[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+", sender):
        raise ValueError("Укажите корректные email отправителя и получателя")
    context = ssl.create_default_context()
    class PinnedSSL(smtplib.SMTP_SSL):
        def _get_socket(self, address, target_port, timeout):
            raw = socket.create_connection((ip, target_port), timeout)
            return context.wrap_socket(raw, server_hostname=host)
    class PinnedSMTP(smtplib.SMTP):
        def _get_socket(self, address, target_port, timeout):
            return socket.create_connection((ip, target_port), timeout)
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = sender, recipient, subject
    message.set_content(text)
    cls = PinnedSSL if port == 465 else PinnedSMTP
    with cls(host, port, timeout=25) as smtp:
        if port == 587:
            smtp.starttls(context=context)
        smtp.login(str(settings.get("smtp_user", "")), password)
        refused = smtp.send_message(message)
        if refused:
            raise ValueError("SMTP не подтвердил приём письма получателю")
    return "SMTP подтвердил приём"


def send_outbox(work, key):
    row = work.db.get("outbox", key)
    if not row or row.get("state") != "pending":
        return False
    row["state"] = "sending"
    work.db.put("outbox", row)
    try:
        settings = work.settings()
        channel = row["channel"]
        mail, password, bot = channel_settings(work) if channel in ("telegram", "email", "supplier_email") else ({}, "", "")
        if channel == "telegram":
            token = bot
            chat_id = settings.get("notifications", {}).get("chat_id", "")
            if token != work.db.secret("telegram_token") and settings.get("notifications", {}).get("chat_linked") != str(chat_id):
                raise ValueError("Подключите Telegram заново в разделе «Уведомления»")
            if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token) or not chat_id:
                raise ValueError("Укажите токен Telegram-бота и chat_id")
            result = request_json("https://api.telegram.org/bot" + token + "/sendMessage", {"chat_id": chat_id, "text": row["text"][:4000], "disable_web_page_preview": True})
            if result.get("ok") is not True:
                raise ValueError("Telegram не подтвердил отправку")
            receipt = str(result.get("result", {}).get("message_id", ""))
        elif channel == 'supplier_email':
            receipt = send_email({**mail, 'email_to':row['recipient']}, password, row['text'], row['subject'])
        elif channel == "email":
            if server.settings(work.app.root_dir).get("smtp_host") and mail.get("email_confirmed") != mail.get("email_to"):
                raise ValueError("Подтвердите адрес почты в разделе «Уведомления»")
            receipt = send_email(mail, password, row["text"], row.get("subject") or "TenderScout")
        elif channel == "bitrix":
            base = work.db.secret("bitrix_webhook").rstrip("/")
            if not base or urlsplit(base).query or urlsplit(base).fragment:
                raise ValueError("Укажите базовый входящий вебхук Битрикс24")
            result = request_json(base + "/crm.deal.add.json", {"fields": row["payload"]})
            if result.get("error") or not result.get("result"):
                raise ValueError("Битрикс24 не подтвердил создание сделки")
            receipt = str(result["result"])
        elif channel == "one_c":
            result = request_json(settings.get("crm", {}).get("one_c_url", ""), row["payload"], token=work.db.secret("one_c_key"))
            if not isinstance(result, dict) or result.get("ok") is not True:
                raise ValueError("1С должна вернуть JSON с ok: true; подтвердите результат в 1С")
            receipt = str(result.get("id", "ok"))
        else:
            raise ValueError("Неизвестный канал отправки")
        row.update(state="sent", sent_at=now(), receipt=receipt, error="")
        work.db.event("delivery", key, "Отправлено: " + channel)
        result = True
    except Exception as exc:
        # A timeout can occur after the remote side commits: never retry automatically.
        row.update(state="uncertain", error=str(exc)[:500] if isinstance(exc, ValueError) else "Сервис не подтвердил отправку. Проверьте получателя перед повтором")
        result = False
    work.db.put("outbox", row)
    return result
