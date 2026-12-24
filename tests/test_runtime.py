import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from app import Application, make_server
from tender.demo import DEMO_REQUEST, products
from tender.runtime import VERSION, existing_url
from tender.sources import Searcher, SOURCES

ROOT = Path(__file__).resolve().parents[1]


class RuntimeTests(unittest.TestCase):
    def test_port_is_exclusive(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = make_server(0, Path(tmp))
            try:
                with self.assertRaises(OSError):
                    make_server(server.server_port, Path(tmp))
            finally:
                server.server_close()

    def test_new_version_never_reuses_old_server_and_repeat_launch_reuses_new(self):
        class OldHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                raw = b'{"app":"tenderscout-kz","version":"1.1.0"}'
                self.send_response(200); self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw)
            def log_message(self, *args): pass
        old = ThreadingHTTPServer(("127.0.0.1",0),OldHandler)
        threading.Thread(target=old.serve_forever,daemon=True).start()
        process = None
        base = None
        try:
            with tempfile.TemporaryDirectory() as tmp:
                data_dir=Path(tmp)
                self.assertIsNone(existing_url(data_dir,old.server_port))
                command=[sys.executable,str(ROOT/"app.py"),"--no-browser","--port",str(old.server_port),"--data-dir",tmp]
                process=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                for _ in range(100):
                    if (data_dir/"runtime.json").exists(): break
                    time.sleep(.05)
                state=json.loads((data_dir/"runtime.json").read_text(encoding="utf-8"))
                self.assertNotEqual(state["port"],old.server_port)
                base=f'http://127.0.0.1:{state["port"]}'
                with urllib.request.urlopen(base+"/api/config") as response: config=json.load(response)
                self.assertEqual(config["version"],VERSION)
                self.assertIn("1.1.0",config["startup_notice"])
                self.assertEqual(existing_url(data_dir,old.server_port),base)
                repeated=subprocess.run(command,capture_output=True,timeout=15)
                self.assertEqual(repeated.returncode,0,repeated.stderr)
                self.assertEqual(json.loads((data_dir/"runtime.json").read_text())["port"],state["port"])
                req=urllib.request.Request(base+"/api/shutdown",data=b"{}",headers={"X-App-Token":config["token"]})
                with urllib.request.urlopen(req) as response: response.read()
                process.wait(timeout=10)
                self.assertFalse((data_dir/"runtime.json").exists())
        finally:
            if process:
                if process.poll() is None: process.terminate(); process.wait(timeout=10)
                if process.stderr: process.stderr.close()
            old.shutdown(); old.server_close()

    def test_same_version_different_data_directory_is_not_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload={"app":"tenderscout-kz", "version":VERSION, "data_dir":str(Path(tmp)/"one")}
            with patch("tender.runtime.health",return_value=payload):
                self.assertIsNone(existing_url(Path(tmp)/"two",8765))

    def test_products_are_published_before_all_sources_finish(self):
        finished=threading.Event()
        got_results=threading.Event()
        searcher=Searcher()
        def source(s, request, cancelled):
            if s["id"]=="satu":
                self.assertTrue(got_results.wait(timeout=3))
                finished.set()
                return [],{"id":"satu","status":"empty"}
            return [products()[0]],{"id":"kaspi","status":"ok"}
        def received(found):
            if found:
                self.assertFalse(finished.is_set())
                got_results.set()
        with patch.object(searcher,"source",side_effect=source):
            result=searcher.search({"sources":["kaspi","satu"],"links":""},lambda s:None,threading.Event(),received)
        self.assertEqual(len(result),1)

    def test_application_publishes_partial_results_and_tags_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Application(Path(tmp))
            entered,release=threading.Event(),threading.Event()
            def search(request,progress,event,on_products):
                on_products([products()[0]])
                entered.set()
                release.wait(timeout=3)
                return [products()[0]]
            with patch.object(app.searcher,"search",side_effect=search):
                result=app.start(dict(DEMO_REQUEST,demo=False,use_catalog=False,sources=["satu"]))
                try:
                    self.assertTrue(entered.wait(timeout=3))
                    job=app.get(result["id"])
                    self.assertEqual(job["state"],"running")
                    self.assertEqual(len(job["products"]),1)
                    self.assertEqual(job["app_version"],VERSION)
                finally:
                    release.set()
                    for _ in range(100):
                        if not app.events: break
                        time.sleep(.02)


if __name__=="__main__":unittest.main()
