"""Durable workspace objects, content-addressed originals and protected credentials."""
import base64
import ctypes
import hashlib
import json
import os
import re
import threading
import uuid
from pathlib import Path
from .parsers import now


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def cipher():
    """The key for macOS and Linux: from the environment on a server, otherwise a private file outside the data folder and its copies."""
    from cryptography.fernet import Fernet
    value = os.environ.get("TENDERSCOUT_SECRET_KEY", "").strip()
    if value:
        try:
            return Fernet(value.encode())
        except ValueError:
            raise ValueError("TENDERSCOUT_SECRET_KEY задан неверно") from None
    path = Path(os.environ.get("TENDERSCOUT_KEY_FILE") or Path.home() / ".tenderscout" / "secret.key")
    if not path.exists():
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
                file.write(Fernet.generate_key())
        except FileExistsError:
            pass
    return Fernet(path.read_bytes())


def protect(raw, decrypt=False):
    if os.name != "nt":
        from cryptography.fernet import InvalidToken
        box = cipher()
        try:
            return box.decrypt(raw) if decrypt else box.encrypt(raw)
        except InvalidToken:
            raise ValueError("Сохранённый ключ с другого компьютера. Введите его заново") from None
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_ubyte))]
    buffer = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    target = Blob()
    function = ctypes.windll.crypt32.CryptUnprotectData if decrypt else ctypes.windll.crypt32.CryptProtectData
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ValueError("Windows не смог прочитать ключ. Введите его заново в этой учётной записи.")
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        ctypes.windll.kernel32.LocalFree(target.data)


class WorkStore:
    def __init__(self, store, data_dir):
        self.store = store
        self.directory = Path(data_dir) / "originals"
        self.directory.mkdir(exist_ok=True)
        self.lock = threading.RLock()
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS workspace_objects(kind TEXT NOT NULL,id TEXT NOT NULL,data TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(kind,id));
                CREATE TABLE IF NOT EXISTS workspace_events(id INTEGER PRIMARY KEY,at TEXT NOT NULL,kind TEXT NOT NULL,object_id TEXT NOT NULL,message TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS workspace_secrets(id TEXT PRIMARY KEY,value BLOB NOT NULL);
            """)

    def put(self, kind, obj):
        obj = dict(obj)
        obj.setdefault("id", uuid.uuid4().hex)
        obj.setdefault("created_at", now())
        obj["updated_at"] = now()
        raw = json.dumps(obj, ensure_ascii=False, allow_nan=False)
        if len(raw) > 4_000_000:
            raise ValueError("Слишком большая запись рабочего пространства")
        with self.lock, self.store.connect() as db:
            db.execute("INSERT OR REPLACE INTO workspace_objects VALUES (?,?,?,?)", (kind, obj["id"], raw, obj["updated_at"]))
        return obj

    def get(self, kind, key, default=None):
        with self.store.connect() as db:
            row = db.execute("SELECT data FROM workspace_objects WHERE kind=? AND id=?", (kind, key)).fetchone()
        return json.loads(row[0]) if row else default

    def list(self, kind, limit=500):
        with self.store.connect() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT data FROM workspace_objects WHERE kind=? ORDER BY updated_at DESC LIMIT ?", (kind, limit))]

    def delete(self, kind, key):
        with self.lock, self.store.connect() as db:
            db.execute("DELETE FROM workspace_objects WHERE kind=? AND id=?", (kind, key))

    def event(self, kind, key, message):
        with self.lock, self.store.connect() as db:
            db.execute("INSERT INTO workspace_events(at,kind,object_id,message) VALUES(?,?,?,?)", (now(), kind, key, str(message)[:1500]))

    def events(self):
        with self.store.connect() as db:
            return [dict(zip(("id", "at", "kind", "object_id", "message"), row)) for row in db.execute("SELECT id,at,kind,object_id,message FROM workspace_events ORDER BY id DESC LIMIT 150")]

    def secret(self, key, value=None):
        with self.lock, self.store.connect() as db:
            if value is not None:
                if value:
                    db.execute("INSERT OR REPLACE INTO workspace_secrets VALUES (?,?)", (key, protect(value.encode())))
                else:
                    db.execute("DELETE FROM workspace_secrets WHERE id=?", (key,))
                return None
            row = db.execute("SELECT value FROM workspace_secrets WHERE id=?", (key,)).fetchone()
        return protect(row[0], True).decode() if row else ""

    def secret_names(self):
        with self.store.connect() as db:
            return [r[0] for r in db.execute("SELECT id FROM workspace_secrets")]

    def document(self, raw, filename, text="", lot_id="", url="", generated=False):
        if len(raw) > (50 if generated else 6) * 1024 * 1024:
            raise ValueError("Документ больше 6 МБ")
        sha = hashlib.sha256(raw).hexdigest()
        filename = Path(str(filename).replace("\\", "/")).name[:180]
        target = self.directory / sha
        with self.lock:
            if not target.exists():
                temp = self.directory / (uuid.uuid4().hex[:16] + ".tmp")
                temp.write_bytes(raw)
                os.replace(temp, target)
        key = digest([sha, lot_id, filename])
        if url and lot_id:
            for previous in self.list("document"):
                if previous.get("url") == url and previous.get("lot_id") == lot_id and previous["id"] != key and previous.get("active", True):
                    self.put("document", {**previous, "active": False})
        return self.put("document", {"id": key, "sha256": sha, "filename": filename, "active": True,
                                      "size": len(raw), "text": text[:180000], "lot_id": lot_id, "url": url})

    def original(self, key):
        record = self.get("document", key)
        if not record or not re.fullmatch(r"[a-f0-9]{64}", record.get("sha256", "")):
            raise ValueError("Оригинал не найден")
        raw = (self.directory / record["sha256"]).read_bytes()
        if hashlib.sha256(raw).hexdigest() != record["sha256"]:
            raise ValueError("Контрольная сумма оригинала не совпала")
        return raw, record
