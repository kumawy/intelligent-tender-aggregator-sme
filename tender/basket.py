"""Multi-position coverage and cash requirements across procurement cases."""
from decimal import Decimal
from datetime import date
from .economics import number
from .workstore import digest


def save(work,data):
    ids=data.get('lot_ids',[])
    if not isinstance(ids,list) or len(ids)>100:raise ValueError('В корзине может быть до 100 позиций')
    ids=list(dict.fromkeys(str(x) for x in ids))
    for key in ids:work.lot(key)
    shipping=data.get('shipping',{})
    if not isinstance(shipping,dict) or len(shipping)>100:raise ValueError('Некорректная доставка')
    shipping={str(k):None if v in ('',None) else float(number(v,maximum=10**12)) for k,v in shipping.items()}
    return work.db.put('basket',{'id':'main','name':str(data.get('name','Корзина закупок'))[:150],'lot_ids':ids,'shipping':shipping})


def report(work):
    basket=work.db.get('basket','main',{'id':'main','name':'Корзина закупок','lot_ids':[],'shipping':{}})
    rows=[];groups={};total=Decimal(0);unknown=[]
    for key in basket['lot_ids']:
        context=work.context(key)
        selected=context['report'].get('selected') or {}
        product=selected.get('product') or {}
        lot=context['lot'];qty=number(lot['quantity'])
        price=product.get('price_kzt')
        # Match output owns currency conversion. Do not reinterpret a foreign-currency price as KZT.
        if price is None and product.get('currency')=='KZT':price=product.get('price')
        problems=[]
        if not product:problems.append('Товар не выбран')
        if price is None:problems.append('Нет подтверждённой цены в тенге')
        if product.get('subtotal') is None:problems.append('Единицу цены и количество нужно сверить с лотом')
        if product.get('min_quantity') and qty<number(product['min_quantity']):problems.append('Количество меньше минимальной партии')
        if product.get('max_quantity') is not None and qty>number(product['max_quantity']):problems.append('Количество превышает доступный лимит')
        if product.get('available') is not True or product.get('stock') is None:problems.append('Наличие всей партии требует подтверждения')
        elif number(product['stock'])<qty:problems.append('Остатка недостаточно')
        if context['inputs'].get('product_id')!=product.get('id'):problems.append('Рекомендованный товар ещё не выбран')
        if product.get('technical')!='pass':problems.append('Соответствие характеристикам не подтверждено')
        if selected.get('freshness')!='pass':problems.append('Нужно обновить цену')
        supplier= context.get('supplier') or {}
        gid=supplier.get('id') or digest([product.get('source'),product.get('seller'),key])[:16]
        label=supplier.get('name') or product.get('seller') or product.get('source') or 'Поставщик не выбран'
        groups.setdefault(gid,{'id':gid,'name':label,'lines':0,'shipping':basket['shipping'].get(gid)})['lines']+=1
        cost=number(price)*qty if price is not None and product.get('subtotal') is not None else None
        if cost is not None:total+=cost
        else:unknown.append('Нет цены: '+lot['title'])
        rows.append({'lot_id':key,'title':lot['title'],'quantity':float(qty),'unit':lot['unit'],'product':product.get('title',''),
                     'cost':float(cost) if cost is not None else None,'supplier_group':gid,'issues':problems,'readiness':context['report']['state']})
    shipping=Decimal(0)
    for group in groups.values():
        if group['shipping'] is None:unknown.append('Уточните общую доставку: '+group['name'])
        else:shipping+=number(group['shipping'])
    return {'basket':basket,'rows':rows,'groups':list(groups.values()),'goods_total':float(total),'shipping_total':float(shipping),
            'total':None if unknown else float(total+shipping),'known_subtotal':float(total+shipping),'unknown':unknown,
            'covered':sum(not r['issues'] for r in rows),'positions':len(rows),'note':'Цена товара × количество. Общая доставка каждого поставщика учитывается один раз. Налоги, комиссии и обеспечения проверяйте в экономике каждого лота.'}


def save_cash(work,data):
    events=data.get('events',[])
    if not isinstance(events,list) or len(events)>500:raise ValueError('Допускается до 500 платежей')
    normalized=[]
    for event in events:
        when=date.fromisoformat(str(event.get('date','')))
        kind=event.get('kind')
        if kind not in ('expense','income','deposit','refund'):raise ValueError('Неизвестный тип платежа')
        lot_id=str(event.get('lot_id',''))
        if lot_id:work.lot(lot_id)
        normalized.append({'date':when.isoformat(),'kind':kind,'amount':float(number(event.get('amount'),maximum=10**12)),
            'lot_id':lot_id,'label':str(event.get('label',''))[:200],'confirmed':bool(event.get('confirmed'))})
    return work.db.put('cashplan',{'id':'main','capital':float(number(data.get('capital'),maximum=10**12)),'events':normalized})


def cash_report(work):
    plan=work.db.get('cashplan','main',{'id':'main','capital':work.profile().get('available_capital') or 0,'events':[]})
    balance=number(plan['capital']);low=balance;rows=[]
    # Conservative ordering: cash out before cash in on the same day.
    events=sorted(plan['events'],key=lambda x:(x['date'],0 if x['kind'] in ('expense','deposit') else 1))
    profit=Decimal(0)
    for event in events:
        amount=number(event['amount']);delta=-amount if event['kind'] in ('expense','deposit') else amount
        balance+=delta;low=min(low,balance)
        if event['kind'] in ('expense','income'):profit+=delta
        rows.append({**event,'delta':float(delta),'balance':float(balance)})
    return {'plan':plan,'rows':rows,'minimum_balance':float(low),'capital_gap':float(max(Decimal(0),-low)),
            'operating_net':float(profit),'ending_balance':float(balance),'unconfirmed':sum(not r['confirmed'] for r in events),
            'note':'Сценарий по введённым датам. Обеспечение и его возврат влияют на деньги, но не считаются расходом и доходом. Неуказанные платежи в расчёт не включены.'}
