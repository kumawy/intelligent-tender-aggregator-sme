"""Manual diagnostic for the user's kitchen-table query; saves public pages only."""
import concurrent.futures
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tender.sources import SOURCES, belongs, relevant
from tender.parsers import parse_html
from tender.network import Network
from tender.browser import render

OUT = Path(__file__).resolve().parents[1] / "artifacts" / "table-probe"
OUT.mkdir(parents=True, exist_ok=True)

def probe(source):
    n = Network()
    query = "стол металлический кухонный"
    for text in (query, "стол производственный", "стол кухонный"):
        url = source["search"].format(query=quote(text))
        for method in ("static", "browser"):
            try:
                body, final = (n.get(url) if method == "static" else render(url, n))
                (OUT / f'{source["id"]}-{text}-{method}.html').write_text(body, encoding="utf-8")
                products, links = parse_html(body, final, source["name"])
                links = list(dict.fromkeys(u for u in links if belongs(u, source) and re.search(source["path"], u)))
                print(json.dumps({"source": source["id"], "query": text, "method": method, "len": len(body), "count": len(products), "relevant": sum(relevant(p,query) for p in products), "products": [{"title":p["title"],"price":p["price"],"currency":p["currency"],"url":p["url"]} for p in products[:6]], "links": links[:5]}, ensure_ascii=False), flush=True)
                if products:
                    break
            except Exception as e:
                print(json.dumps({"source": source["id"], "query": text, "method": method, "error": str(e)},ensure_ascii=False),flush=True)
                break

if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(probe, [s for s in SOURCES if s["id"] in ("satu", "kaspi")]))
