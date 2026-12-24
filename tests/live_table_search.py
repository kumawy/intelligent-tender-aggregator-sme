"""Manual end-to-end source check for the screenshot query, using real public pages."""
import json
import sys
import threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tender.sources import Searcher, SOURCES
from tender.matching import validate_request, rank

sys.stdout.reconfigure(encoding="utf-8")
request = validate_request({"query":"стол металлический кухонный", "quantity":2, "unit":"шт",
                            "budget":163000, "city":"Астана", "requirements":"", "use_catalog":False,
                            "sources":[s["id"] for s in SOURCES]})
statuses = []
def progress(status):
    statuses.append(status)
    print(json.dumps(status, ensure_ascii=False), flush=True)

products = rank(Searcher().search(request, progress, threading.Event()), request)
output = Path(__file__).resolve().parents[1] / "artifacts" / "live-table-search.json"
output.write_text(json.dumps({"request":request, "products":products, "sources":statuses},ensure_ascii=False,indent=2),encoding="utf-8")
assert products, "The screenshot query still produces no candidates"
assert all(not p["demo"] and p["origin"] == "web" for p in products)
assert all(not p["confirmed"] for p in products), "No detailed tender specifications were provided"
print(json.dumps({"total":len(products), "under_budget_before_shipping":sum(p["currency_ok"] and p["subtotal"] is not None and p["subtotal"]<=163000 for p in products),
                  "samples":[{k:p[k] for k in ("title","price","subtotal","url","source","technical")} for p in products[:5]]},ensure_ascii=False),flush=True)
