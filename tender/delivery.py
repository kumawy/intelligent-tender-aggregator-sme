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
    for channel in ("telegram", "email"):
        if settings.get(channel):
            key = digest([channel, context["lot"]["id"], report["lot_hash"], selected["product"]["id"], eco])[:32]
            if not work.db.get("outbox", key):
                work.db.put("outbox", {"id": key, "channel": channel, "text": text, "state": "pending", "lot_id": context["lot"]["id"]})
                work.queue("send", key)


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
        if channel == "telegram":
            token = work.db.secret("telegram_token")
            chat_id = settings.get("notifications", {}).get("chat_id", "")
            if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token) or not chat_id:
                raise ValueError("Укажите токен Telegram-бота и chat_id")
            result = request_json("https://api.telegram.org/bot" + token + "/sendMessage", {"chat_id": chat_id, "text": row["text"][:4000]})
            if result.get("ok") is not True:
                raise ValueError("Telegram не подтвердил отправку")
            receipt = str(result.get("result", {}).get("message_id", ""))
        elif channel == 'supplier_email':
            receipt = send_email({**settings.get('notifications', {}), 'email_to':row['recipient']}, work.db.secret('smtp_password'), row['text'], row['subject'])
        elif channel == "email":
            receipt = send_email(settings.get("notifications", {}), work.db.secret("smtp_password"), row["text"])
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
