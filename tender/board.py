"""User marks on lots and shop offers: saved, hidden, stage. Kept in the same database as the lots."""
import re

STAGES = ("Изучаю", "Считаю", "Готовлю", "Подано", "Выиграли", "Проиграли")
KEY = re.compile(r"[\w-]{1,80}")


def key_of(data):
    key = str(data.get("id", ""))
    if not KEY.fullmatch(key):
        raise ValueError("Некорректный номер лота")
    return key


def find_row(work, key):
    """A listing row lives in the tender table or, while a search is still running, only in that search."""
    row = work.db.get("tender", key)
    if row:
        return row
    for run in work.db.list("hunt", 30):
        for item in run.get("items", []):
            if item["id"] == key:
                work.db.put("tender", item)
                return item
    return None


def mark(work, data):
    key = key_of(data)
    if not work.app.store.lot(key) and not find_row(work, key):
        raise ValueError("Лот не найден. Обновите список")
    old = work.db.get("mark", key, {"id": key})
    if "saved" in data:
        old["saved"] = data["saved"] is True
    if "compare" in data:
        old["compare"] = data["compare"] is True
    if "hidden" in data:
        old["hidden"] = str(data["hidden"] or "")[:100]
    if "stage" in data:
        stage = data["stage"]
        if stage is not None and (type(stage) is not int or not 0 <= stage < len(STAGES)):
            raise ValueError("Неизвестный этап")
        old["stage"] = stage
    if not old.get("saved") and not old.get("compare") and not old.get("hidden") and old.get("stage") is None:
        work.db.delete("mark", key)
        return {"id": key}
    return work.db.put("mark", old)


def goods(work, data):
    key = key_of(data)
    old = work.db.get("good_mark", key, {"id": key})
    if data.get("job_id"):
        job = work.app.get(str(data["job_id"])) or {}
        product = next((p for p in job.get("products", []) if p["id"] == key), None)
        if product:
            old["product"] = product
    if not old.get("product"):
        raise ValueError("Товар не найден. Повторите поиск")
    for name in ("saved", "compare"):
        if name in data:
            old[name] = data[name] is True
    if not old.get("saved") and not old.get("compare"):
        work.db.delete("good_mark", key)
        return {"id": key}
    return work.db.put("good_mark", old)


def summary(work, key):
    context = work.context(key)
    report = context["report"]
    selected = report.get("selected") or {}
    product, economy = selected.get("product"), selected.get("economy")
    decision = report["decision"]
    result = {"state": decision["state"], "label": decision["label"], "passed": decision["passed"], "total": decision["total"],
              "blocked": decision["blocked"], "unknown": decision["unknown"], "reasons": decision["reasons"][:3],
              "documents": sum(d.get("active", True) for d in context["documents"]), "offers": len(report["offers"]),
              "chosen": bool(product and context["inputs"].get("product_id") == product["id"]), "product": None, "economy": None}
    if product:
        result["product"] = {k: product.get(k) for k in ("id", "title", "price", "currency", "unit", "source", "seller", "stock", "freshness", "technical")}
    if economy:
        result["economy"] = {k: economy.get(k) for k in ("profit", "margin_pct", "revenue", "expenses", "purchase", "capital_required", "break_even", "unknown")}
        result["economy"]["shipping"] = (context["inputs"].get("economy") or {}).get("shipping", product.get("shipping"))
    return result


def state(work):
    lots = {}
    for lot in work.app.store.lots():
        try:
            lots[lot["id"]] = summary(work, lot["id"])
        except (ValueError, KeyError, TypeError) as exc:
            lots[lot["id"]] = {"error": str(exc)[:200]}
    marks = work.db.list("mark", 5000)
    rows = [r for r in (work.db.get("tender", m["id"]) for m in marks) if r]
    return {"marks": {m["id"]: {k: m.get(k) for k in ("saved", "compare", "hidden", "stage")} for m in marks},
            "rows": rows, "goods": work.db.list("good_mark", 1000), "lots": lots, "stages": STAGES}


def catalog(work):
    items = work.app.store.catalog()
    keys = ("id", "title", "price", "currency", "unit", "stock", "category", "seller", "source", "as_of", "fetched_at", "url")
    return {"batches": work.app.store.batches(), "total": len(items), "items": [{k: p.get(k) for k in keys} for p in items[:2000]]}


def get(work, action, args):
    if action == "state":
        return state(work)
    if action == "catalog":
        return catalog(work)
    raise ValueError("Не найдено")


def post(work, action, data):
    if action == "mark":
        return mark(work, data)
    if action == "goods":
        return goods(work, data)
    raise ValueError("Не найдено")
