"""Manual network diagnostic. Not part of the offline test suite."""
import concurrent.futures
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tender.sources import SOURCES, belongs
from tender.parsers import PageParser, parse_html
from tender.network import Network

OUT = Path(__file__).resolve().parents[1] / "artifacts"
OUT.mkdir(exist_ok=True)


def probe(source):
    n = Network()
    url = source["search"].format(query=quote("Samsung Galaxy A16"))
    try:
        body, final = n.get(url)
        p = PageParser()
        p.feed(body)
        products, links = parse_html(body, final, source["name"])
        paths = list(dict.fromkeys(u for u in links if belongs(u, source) and re.search(source["path"], u)))
        (OUT / (source["id"] + "-search.html")).write_text(body, encoding="utf-8")
        result = {"source": source["id"], "url": final, "title": p.title.strip(), "len": len(body), "products": len(products), "links": paths[:3]}
        if paths:
            body, final = n.get(paths[0])
            (OUT / (source["id"] + "-product.html")).write_text(body, encoding="utf-8")
            found, _ = parse_html(body, final, source["name"])
            result["sample"] = [{"title": x["title"], "price": x["price"], "currency": x["currency"], "specs": len(x["specs"])} for x in found[:3]]
        return result
    except Exception as e:
        return {"source": source["id"], "error": str(e)}


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for result in pool.map(probe, SOURCES):
            print(json.dumps(result, ensure_ascii=False), flush=True)
