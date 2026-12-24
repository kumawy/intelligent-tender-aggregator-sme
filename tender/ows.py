"""Official Goszakup API (Unified services v3, GraphQL). Used when the server has a token; the public page is the fallback.

Schema: https://ows.goszakup.gov.kz/help/v3/schema/  Rules of use: docs/source-access.md
"""
import re
import time
from .connections import normalize_tender, request_json
from .lot_rules import unit_name
from .parsers import now, safe_link
from .workstore import digest

BASE = "https://ows.goszakup.gov.kz"
QUERY = """query($limit:Int,$after:Int,$filter:LotsFiltersInput){Lots(limit:$limit,after:$after,filter:$filter){
id lotNumber nameRu nameKz descriptionRu descriptionKz count amount customerBin customerNameRu customerNameKz trdBuyId trdBuyNumberAnno disablePersonId
RefLotsStatus{nameRu} RefTradeMethods{nameRu} RefBuyTradeMethods{nameRu}
TrdBuy{publishDate endDate RefSubjectType{id nameRu}}
Plans{refEnstruCode descRu extraDescRu supplyDateRu RefUnits{nameRu} PlansKato{fullDeliveryPlaceNameRu}}
Files{filePath originalName nameRu}}}"""
STATUSES = {}
SPEC = re.compile(r"техническ|техникалық|спецификац|(?:^|\W|_)тз(?:\W|_|$)", re.I)


def open_statuses(token):
    """Numbers of the statuses whose name says the lot is published; asked from the service, not guessed."""
    saved = STATUSES.get("open")
    if not saved or saved[0] < time.time() - 86400:
        answer = request_json(BASE + "/v3/refs/ref_lots_status", token=token)
        ids = [int(x["id"]) for x in answer.get("items", []) if str(x.get("name_ru", "")).casefold().startswith("опубликован")]
        if not ids:
            raise ValueError("Госзакуп не вернул справочник статусов")
        saved = STATUSES["open"] = (time.time(), ids)
    return saved[1]


def moment(value):
    text = str(value or "").strip()
    return text.replace(" ", "T") + "+05:00" if re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", text) else text


def convert(lot):
    notice, plan = lot.get("TrdBuy") or {}, next(iter(lot.get("Plans") or []), {}) or {}
    kind = (notice.get("RefSubjectType") or {}).get("id")
    if kind not in (None, 1):
        return None
    places = [p.get("fullDeliveryPlaceNameRu") for p in plan.get("PlansKato") or [] if p.get("fullDeliveryPlaceNameRu")]
    description = [lot.get("descriptionRu") or lot.get("descriptionKz"), plan.get("descRu"), plan.get("extraDescRu")]
    row = normalize_tender({
        "title": lot.get("nameRu") or lot.get("nameKz"), "lot_number": lot.get("lotNumber"), "tender_number": lot.get("trdBuyNumberAnno"),
        "budget": lot.get("amount"), "quantity": lot.get("count"), "unit": unit_name((plan.get("RefUnits") or {}).get("nameRu")),
        "enstru": plan.get("refEnstruCode"), "city": "; ".join(dict.fromkeys(places))[:500], "deadline": moment(notice.get("endDate")),
        "customer": lot.get("customerNameRu") or lot.get("customerNameKz"), "status": (lot.get("RefLotsStatus") or {}).get("nameRu"),
        "raw_spec": "\n".join(dict.fromkeys(str(x).strip() for x in description if x))[:8000],
        "conditions": ["Только среди организаций лиц с инвалидностью"] if lot.get("disablePersonId") else [],
        "attachments": [{"url": f["filePath"], "title": str(f.get("originalName") or f.get("nameRu") or "Файл")[:200]} for f in lot.get("Files") or []
                        if safe_link(str(f.get("filePath") or "")) and SPEC.search(f"{f.get('originalName')} {f.get('nameRu')}")],
        "url": f"https://old.goszakup.gov.kz/ru/subpriceoffer/index/{lot.get('trdBuyId')}/{lot.get('id')}"}, "Госзакуп")
    if not row:
        return None
    row.update(provider="public_goszakup", procurement_kind="goods", via="api", title_kz=str(lot.get("nameKz") or "")[:500],
               method=((lot.get("RefBuyTradeMethods") or lot.get("RefTradeMethods") or {}).get("nameRu") or "")[:200],
               delivery_term=str(plan.get("supplyDateRu") or "")[:500], published_at=moment(notice.get("publishDate")),
               budget_basis="Сумма лота на площадке; НДС уточнить")
    row["content_hash"] = digest({k: v for k, v in row.items() if k not in ("observed_at", "content_hash")})
    row["detail_checked_at"] = now()
    return row


def search(token, query, active, after=0):
    condition = {}
    if query:
        condition["nameDescriptionKz" if re.search("[әғқңөұүһі]", query.casefold()) else "nameDescriptionRu"] = query
    if active:
        condition["refLotStatusId"] = open_statuses(token)
    variables = {"limit": 100, "filter": condition, **({"after": after} if after else {})}
    answer = request_json(BASE + "/v3/graphql", {"query": QUERY, "variables": variables}, token=token)
    if not isinstance(answer, dict) or answer.get("errors") or not isinstance((answer.get("data") or {}).get("Lots"), list):
        raise ValueError("Госзакуп API не принял запрос")
    page = (answer.get("extensions") or {}).get("pageInfo") or {}
    rows = [row for lot in answer["data"]["Lots"] if (row := convert(lot))]
    return rows, "ows:" + str(int(page["lastId"])) if page.get("hasNextPage") and page.get("lastId") else ""
