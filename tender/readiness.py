"""Readiness is a checklist with evidence, not an opaque probability of winning."""
from datetime import datetime, timezone, timedelta
from .economics import calculate, parse_date
from .matching import evaluate, validate_request
from .workstore import digest
from .lot_rules import admission, unit_name

def lot_fingerprint(lot):
    return digest({k: v for k, v in lot.items() if k not in ("selection", "last_job_id", "updated_at", "created_at", "status")})


def assess(lot, products, review, inputs, company, supplier=None,access=None):
    request = validate_request({**lot, "sources": [], "links": "", "demo": False})
    request["purpose_text"]=lot.get('raw_spec','')[:8000]
    access=access or admission(lot,company,inputs)
    request['document_warnings']=lot.get('document_warnings')
    snapshot = lot_fingerprint(lot)
    current = datetime.now(timezone.utc)
    checklist = []
    def item(key, title, status="unknown", detail=""):
        checklist.append({"id": key, "title": title, "status": status, "detail": detail})
    item("company", "Реквизиты участника", "pass" if company.get("name") and company.get("bin") else "unknown", company.get("name", "Заполните профиль компании"))
    deadline = parse_date(lot.get("deadline"))
    item("deadline", "Срок подачи заявки", "fail" if deadline and deadline <= current else "pass" if deadline else "unknown", lot.get("deadline") or "Дата не указана")
    item("spec", "Полнота исходного ТЗ", "pass" if inputs.get("spec_reviewed") and inputs.get("lot_hash") == snapshot else "unknown", "Подтвердите, что загружены документы выбранного лота и все обязательные требования учтены")
    item("eligibility", "Условия участия компании", "fail" if access['blocked'] else "pass" if access['verified'] else "unknown",
         access["message"] or access["evidence"] or "Проверьте квалификацию, разрешения и ограничения по условиям этой закупки")
    if review.get("needs_lot"):
        item("multi", "Выбор одного лота из документов", "fail", "В документе несколько лотов")
    from .consolidate import offers as distinct_offers
    for n,message in enumerate(dict.fromkeys((lot.get('document_warnings') or [])+(review.get('warnings') or []))):
        item('document_note_'+str(n),'Проверка исходных документов','unknown' if not inputs.get('spec_reviewed') or inputs.get('lot_hash')!=snapshot else 'pass',message)
    offers = []
    rejected=[]
    for product in ([] if access['blocked'] else distinct_offers(products,inputs.get('product_id'))):
        if product.get("demo"):
            continue
        p = evaluate(product, request)
        if p['blocked_reason']:
            rejected.append({'id':p['id'],'title':p['title'],'reason':p['blocked_reason']})
            continue
        cost = {**inputs.get("economy", {}), "quantity": lot["quantity"], "unit_price": p.get("price"), "currency": p.get("currency"),
                "budget": lot.get("budget"), "available_capital": company.get("available_capital")}
        cost.setdefault("bid_total", lot.get("budget"))
        if "shipping" not in cost:
            cost["shipping"] = p.get("shipping")
        if p.get("currency") == "KZT":
            cost["fx"] = 1
        economy = calculate(cost)
        freshness=p['freshness']
        offers.append({"product": p, "economy": economy, "freshness": freshness})
    offers.sort(key=lambda row: (row['product'].get('budget_status')=='above',row['freshness']=='fail',row["product"]["technical"] == "fail", not row["product"]["eligible"], bool(row["economy"]["unknown"]), -(row["economy"]["profit"] if row["economy"]["profit"] is not None else -1e30)))
    chosen = next((r for r in offers if r["product"]["id"] == inputs.get("product_id")), None)
    # A recommendation never silently replaces a user's selected product.
    if inputs.get("product_id") and not chosen:
        reason=next((p['reason'] for p in rejected if p['id']==inputs['product_id']), 'Выберите товар заново после обновления поиска')
        item("selected", "Выбранное предложение доступно в актуальном подборе", "fail", reason)
    selected = chosen or (offers[0] if offers and not inputs.get("product_id") else None)
    if not selected:
        item("offers", "Предложения поставщиков", "fail" if rejected and not offers else "unknown",
             rejected[0]['reason'] if rejected and not offers else "Выберите сопоставимое предложение")
    else:
        p, eco = selected["product"], selected["economy"]
        item("selected", "Предложение выбрано для заявки", "pass" if chosen else "unknown", "Рекомендация требует выбора")
        item("technical", "Модель и характеристики", p["technical"], "; ".join(c["key"] for c in p["checks"] if c["status"] != "pass"))
        item("quantity", "Количество и единица товара", "fail" if p["subtotal"] is None else "pass", "; ".join(p["risks"]))

        item("vat", "Сопоставимость основания НДС", "pass" if lot.get("budget_vat") in ("included", "excluded") and lot.get("budget_vat") == p.get("vat_basis") else "unknown", "Основание цены товара должно быть согласовано с ценой предложения")
        item("currency", "Валюта цены", "pass" if p.get("currency") == "KZT" else "unknown", "Для валютных предложений подтвердите курс и валютные расходы")
        item("freshness","Свежесть цены (24 часа)",selected["freshness"],p.get('as_of') or "Нет даты поставщика. Загрузите прайс с датой обновления.")
        if p.get('budget_status')=='above':
            item('budget_limit','Сумма выше лимита лота','fail',f"Стоимость партии {(p['total'] if p['total'] is not None else p['subtotal']):g} ₸ при лимите {lot['budget']:g} ₸. Сверьте НДС и доставку.")

        item("economy", "Полнота расходов", "pass" if not eco["unknown"] else "unknown", "; ".join(eco["unknown"]))
        target = float(inputs.get("economy", {}).get("target_margin_pct") or company.get("target_margin_pct") or 0)
        item("profit", "Прибыль и целевая маржа", "unknown" if eco["profit"] is None else "pass" if eco["profit"] > 0 and (eco["margin_pct"] or 0) >= target and not eco["budget_exceeded"] else "fail", "Недостаточно данных для расчёта" if eco["profit"] is None else f"Сценарная прибыль: {eco['profit']} ₸; маржа: {eco['margin_pct']}%")
        item("capital", "Средства для исполнения", "unknown" if eco["capital_gap"] is None else "fail" if eco["capital_gap"] > 0 else "pass", f"Потребность с запасом: {eco['capital_required']} ₸")
        confirmation = inputs.get("confirmation", {})
        expires = parse_date(confirmation.get("valid_until"))
        valid = confirmation.get("product_id") == p["id"] and confirmation.get("supplier_id") == inputs.get("supplier_id") and confirmation.get("lot_hash") == snapshot and expires and expires > current and bool(confirmation.get("evidence"))
        count=confirmation.get('stock_quantity') if valid and supplier and confirmation.get('stock') in ('pass','fail') and unit_name(confirmation.get('stock_unit'))==lot['unit'] else None
        if p.get('price_city'):
            item('stock_city','Регион цены и отгрузки','pass' if valid and supplier and confirmation.get('delivery')=='pass' else 'unknown',str(p['price_city']))
        quantity=p.get('stock')
        if count is not None:
            state='pass' if count>=lot['quantity'] else 'fail'
            detail=f"Ответ поставщика · {count:g} {lot['unit']} · {confirmation['evidence']}"
        elif quantity is not None:
            state='fail' if quantity<lot['quantity'] or p.get('available') is False else 'pass' if selected['freshness']=='pass' else 'unknown'
            detail=f"{quantity:g} {lot['unit']} · {p.get('stock_source') or p.get('source','')} · {p.get('warehouse','')} · {p.get('as_of') or 'дата остатка неизвестна'}"
        else:
            state,detail='unknown','Нет числового остатка. Запросите количество у поставщика.'
        item("availability", "Количество на складе",state,detail)
        for key, title in (("stock", "Наличие всей партии"), ("delivery", "Сроки и место поставки"), ("payment", "Оплата и ответственность поставщика"), ("documents", "Документы, происхождение и гарантия")):
            status = confirmation.get(key, "unknown") if valid else "unknown"
            item("supplier_" + key, title, status if status in ("pass", "fail") else "unknown", confirmation.get("evidence", "Нужно актуальное подтверждение поставщика"))
        delivery_days = confirmation.get("delivery_days")
        allowed_days = inputs.get("delivery_days_limit")
        if delivery_days not in (None, "") and allowed_days not in (None, ""):
            item("delivery_days", "Запас по сроку поставки", "pass" if float(delivery_days) + float(inputs.get("buffer_days") or 0) <= float(allowed_days) else "fail", "Сравнение в днях после согласованной точки отсчёта")
        answers = inputs.get("condition_answers", {}) if inputs.get("lot_hash") == snapshot and inputs.get("review_hash") == review.get("source_hash") and inputs.get("answers_product_id") == p["id"] else {}
        for condition in review.get("conditions", []):
            answer = answers.get(condition["id"], {})
            status = answer.get("status") if answer.get("evidence") else "unknown"
            if condition.get('category')=='technical':
                match=next((c for c in p['checks'] if c['key']+' '+c['expected']==condition['requirement']),None)
                if match and (match['status']=='fail' or status=='unknown'):
                    status=match['status']
            item("condition_" + condition["id"], condition["requirement"], status if status in ("pass", "fail") else "unknown", answer.get("evidence") or condition.get("quote", ""))
    if supplier:
        checks = supplier.get("checks", {})
        for key, title in (("rnu", "Поставщик: реестр недобросовестных"), ("tax", "Поставщик: задолженность"), ("court", "Поставщик: судебные риски"), ("bankruptcy", "Поставщик: банкротство")):
            check = checks.get(key, {})
            checked = parse_date(check.get("checked_at"))
            valid = checked and current - checked < timedelta(days=7) and check.get("evidence")
            status = check.get("status", "unknown") if valid else "unknown"
            item(key, title, status if status in ("pass", "fail") else "unknown", check.get("evidence", "Проверка не выполнена"))
        if supplier.get("kind") == "dealer":
            item("dealer", "Статус официального дилера", "pass" if supplier.get("dealer_proof") and supplier.get("dealer_confirmed") else "unknown", supplier.get("dealer_proof", "Нужен источник на сайте производителя"))
    else:
        item("supplier", "Поставщик и проверка надёжности", "unknown", "Выберите компанию из базы поставщиков")
    if not review.get("conditions"):
        item("conditions", "Дополнительные условия ТЗ", "unknown", "Разбор документов ещё не выявил условия; проверьте полноту ТЗ")
    failures = [r for r in checklist if r["status"] == "fail"]
    unknowns = [r for r in checklist if r["status"] == "unknown"]
    report = {"lot_hash": snapshot, "access":access,"rejected":rejected[:100], "offers": offers[:3], "selected": selected, "checklist": checklist,
            "state": "blocked" if failures else "needs_review" if unknowns else "prepared",
            "passed": sum(r["status"] == "pass" for r in checklist), "total": len(checklist),
            "failures": len(failures), "unknown": len(unknowns), "calculated_at": current.isoformat()}
    report['decision']=decision(report)
    return report


def decision(report):
    """One decision for the workspace, search and export. Hard failures always take priority."""
    labels={'blocked':'Стоп · есть препятствия','needs_review':'Нужна проверка','prepared':'Проверки пройдены'}
    order=('eligibility','deadline','source_changed','stale_search','multi','offers','availability','budget_limit','profit','freshness','technical','spec','selected','supplier')
    def priority(row):
        key=row['id']
        return (row['status']!='fail',order.index(key) if key in order else 15)
    issues=sorted((r for r in report['checklist'] if r['status']!='pass'),key=priority)
    reasons=[]
    for r in issues:
        detail=str(r.get('detail') or '')
        reason=r['title']
        if r['id']=='offers' and report['access']['blocked']:
            continue
        if r['id'] in ('offers','eligibility','budget_limit','availability','technical','freshness','preflight','profit') and detail:
            reason+=' · '+detail[:280]
        if r['id']=='spec':
            reason='Сверьте обязательные требования с оригиналом ТЗ'
        if r['id']=='selected':
            reason='Выберите и проверьте товар'
        reasons.append(dict(id=r['id'],status=r['status'],reason=reason))
    return dict(state=report['state'],label=labels[report['state']],reasons=reasons,
                blocked=report['failures'],unknown=report['unknown'],passed=report['passed'],total=report['total'])

