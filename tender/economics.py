"""Scenario accounting in KZT. No statutory rates or tax regimes are guessed."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import datetime, timezone, timedelta
import statistics


def number(value, default=0, maximum=10**12):
    if value in (None, ""):
        value = default
    try:
        result = Decimal(str(value).replace(" ", "").replace(",", "."))
    except InvalidOperation:
        raise ValueError("В расчёте должно быть число")
    if not result.is_finite() or result < 0 or result > maximum:
        raise ValueError("Число вне допустимого диапазона")
    return result


def cash(value):
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate(data):
    quantity = number(data.get("quantity"), 1)
    if not quantity:
        raise ValueError("Количество должно быть больше нуля")
    price = number(data.get("unit_price"))
    fx = number(data.get("fx"), 1, 1000000)
    if not fx:
        raise ValueError("Укажите положительный курс к тенге")
    revenue = number(data.get("bid_total"))
    costs = {key: number(data.get(key)) for key in ("shipping", "packaging", "customs", "certification", "other", "tax_fixed", "guarantee_fee")}
    purchase = price * quantity * fx
    reserve = (purchase + sum(costs.values())) * number(data.get("reserve_pct"), 0, 100) / 100
    deposits = revenue * (number(data.get("bid_security_pct"), 0, 100) + number(data.get("contract_security_pct"), 0, 100)) / 100
    # Conservative envelope: all costs and both securities may overlap. Customer advance is not assumed.
    capital_before_finance = purchase + sum(costs.values()) + reserve + deposits
    finance = capital_before_finance * number(data.get("annual_finance_pct"), 0, 500) / 100 * number(data.get("cash_days"), 0, 3650) / 365
    fixed = purchase + sum(costs.values()) + reserve + finance
    fee_rate = number(data.get("commission_pct"), 0, 99) / 100
    tax_rate = number(data.get("tax_pct"), 0, 99) / 100
    basis = data.get("tax_basis", "revenue")
    if basis not in ("revenue", "profit"):
        raise ValueError("Неверная база расчёта налога")
    fee = revenue * fee_rate
    tax = revenue * tax_rate if basis == "revenue" else max(Decimal(0), revenue - fixed - fee) * tax_rate
    profit = revenue - fixed - fee - tax
    margin = profit / revenue * 100 if revenue else None
    target = number(data.get("target_margin_pct"), 0, 99) / 100
    denominator = 1 - fee_rate - tax_rate - target if basis == "revenue" else (1 - fee_rate) * (1 - tax_rate) - target
    break_denominator = 1 - fee_rate - tax_rate
    break_even = fixed / break_denominator if basis == "revenue" and break_denominator > 0 else fixed / (1 - fee_rate) if basis == "profit" else None
    floor = (fixed if basis == "revenue" else fixed * (1 - tax_rate)) / denominator if denominator > 0 else None
    unknown = []
    for key, title in (("unit_price", "Закупочная цена"), ("shipping", "Доставка"), ("bid_total", "Цена предложения")):
        if data.get(key) in (None, ""):
            unknown.append(title)
    if not data.get("costs_confirmed"):
        unknown.append("Полнота расходов и применимость налоговых параметров")
    if str(data.get("currency", "KZT")).upper() != "KZT" and data.get("fx") in (None, ""):
        unknown.append("Курс валюты")
    budget = number(data.get("budget"))
    available = number(data.get("available_capital")) if data.get("available_capital") not in (None, "") else None
    capital = capital_before_finance + finance + fee + tax
    incomplete_price = data.get("unit_price") in (None, "") or (str(data.get("currency", "KZT")).upper() != "KZT" and data.get("fx") in (None, ""))
    incomplete_revenue = data.get("bid_total") in (None, "")
    return {"purchase": None if incomplete_price else cash(purchase), "costs": {k: cash(v) for k, v in costs.items()}, "reserve": cash(reserve),
            "finance": cash(finance), "commission": cash(fee), "tax": cash(tax), "expenses": cash(fixed + fee + tax),
            "revenue": None if incomplete_revenue else cash(revenue), "profit": None if incomplete_price or incomplete_revenue else cash(profit), "margin_pct": cash(margin) if margin is not None and not incomplete_price else None,
            "refundable_security": cash(deposits), "capital_required": cash(capital),
            "capital_gap": cash(max(Decimal(0), capital - available)) if available is not None else None,
            "break_even": cash(break_even) if break_even is not None and not incomplete_price else None, "target_price": cash(floor) if floor is not None and not incomplete_price else None,
            "budget_exceeded": bool(budget and revenue > budget), "unknown": unknown,
            "note": "Сценарий по вашим ставкам; НДС и другие налоги должны быть учтены согласованно. Обеспечения возвратные, комиссия гарантии — расход. Капитал рассчитан с запасом при одновременной оплате расходов и блокировке обеспечений. Минимальная цена рассчитана при текущих суммах финансирования и обеспечений: после изменения цены пересчитайте сценарий."}


def competition(rows, query="", code=""):
    selected = []
    terms = query.casefold().split()
    for row in rows:
        if code and not str(row.get("enstru", "")).startswith(code):
            continue
        if terms and not all(t in str(row.get("title", "")).casefold() for t in terms):
            continue
        initial, awarded = number(row.get("budget")), number(row.get("award_price"))
        if not initial or not awarded or awarded > initial:
            continue
        selected.append({**row, "discount_pct": cash((1 - awarded / initial) * 100)})
    winners = {}
    for row in selected:
        name = row.get("winner") or "Победитель не указан"
        winners[name] = winners.get(name, 0) + 1
    discounts = [r["discount_pct"] for r in selected]
    return {"count": len(selected), "median_discount_pct": statistics.median(discounts) if discounts else None,
            "max_discount_pct": max(discounts) if discounts else None,
            "winners": sorted(({"name": k, "count": v} for k, v in winners.items()), key=lambda r: -r["count"]),
            "rows": selected[:200], "note": "Анализ только загруженных результатов; выборка не представляет весь рынок и не предсказывает исход торгов."}


def parse_date(value):
    if not value:
        return None
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return result if result.tzinfo else result.replace(tzinfo=timezone(timedelta(hours=5)))
    except ValueError:
        return None
