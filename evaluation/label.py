"""Labelling page for the two team members. Runs only on this computer and never shows any ranking."""
import argparse
import json
import mimetypes
import threading
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from common import HERE, MEMBERS, POOL, duties, read, votes_path, write

UI = HERE.parent / "static"
LOCK = threading.Lock()


def state(member):
    pool = read(POOL)
    if not pool:
        raise ValueError("Сначала соберите лоты: python evaluation/build_pool.py")
    names = {p["id"]: p for p in pool["profiles"]}
    votes = read(votes_path(member), {})
    rows = []
    for key, lot in duties(pool)[member]:
        rows.append({"key": f"{key}/{lot['id']}", "profile": names[key]["name"], "offers": names[key]["offers"], "grade": votes.get(f"{key}/{lot['id']}", {}).get("grade"),
                     "lot": {k: lot.get(k) for k in ("title", "raw_spec", "budget", "quantity", "url", "customer")}})
    return {"rows": rows}


def vote(member, key, grade):
    if type(grade) is not int or grade not in (0, 1, 2) or key not in {f"{p}/{lot['id']}" for p, lot in duties(read(POOL))[member]}:
        raise ValueError("Такой пары нет")
    with LOCK:
        votes = read(votes_path(member), {})
        votes[key] = {"grade": grade, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        write(votes_path(member), votes)
    return {"ok": True}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, kind="application/json", status=200):
        body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                            ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def member(self):
        value = self.path.rsplit("/", 1)[-1]
        if value not in MEMBERS:
            raise ValueError("Выберите участника")
        return value

    def local(self):
        return self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self.local():
            return self.reply({"error": "Нет доступа"}, status=403)
        path = self.path.split("?")[0]
        if path.startswith("/api/pairs/"):
            try:
                return self.reply(state(self.member()))
            except ValueError as exc:
                return self.reply({"error": str(exc)}, status=400)
        own = {"/": "label.html", "/label.js": "label.js", "/label.css": "label.css"}.get(path)
        file = HERE / own if own else (UI / path.lstrip("/")).resolve()
        if not own and (UI.resolve() not in file.parents or file.suffix not in (".css", ".woff2", ".svg")) or not file.is_file():
            return self.reply({"error": "Не найдено"}, status=404)
        self.reply(file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream")

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not self.local() or not self.path.startswith("/api/vote/") or size > 2000 or self.headers.get("Content-Type") != "application/json":
                return self.reply({"error": "Нет доступа"}, status=403)
            data = json.loads(self.rfile.read(size))
            self.reply(vote(self.member(), str(data.get("key")), data.get("grade")))
        except (ValueError, AttributeError) as exc:
            self.reply({"error": str(exc)}, status=400)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--port", type=int, default=8770)
    args.add_argument("--no-browser", action="store_true")
    options = args.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", options.port), Handler)
    address = f"http://127.0.0.1:{options.port}/"
    print(address)
    if not options.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
