"""Extended workspace endpoints."""
from pathlib import Path
from . import basket, maintenance, rfqflow, updater, preflight


def state(work):
    return {'diagnostics':maintenance.diagnostics(work),'updater':updater.status(work),'basket':basket.report(work),'cash':basket.cash_report(work),
            'rfqs':work.db.list('rfq',100),'replies':[{k:v for k,v in r.items() if k!='text'} for r in work.db.list('supplier_reply',100)]}


def post(work, action, data):
    if action=='backup':return maintenance.create(work)
    if action=='upload':return maintenance.upload_chunk(work,data)
    if action in ('restore','update'):
        with work.task_lock:
            work.maintenance_pause.set()
            try:return maintenance.stage_restore(work,data) if action=='restore' else updater.stage(work,data)
            except Exception:
                work.maintenance_pause.clear()
                raise
    if action=='basket':return basket.save(work,data)
    if action=='cash':return basket.save_cash(work,data)
    if action=='basket/prepare':
        row=work.db.get('basket','main',{})
        return {'tasks':[work.queue('prepare',key) for key in row.get('lot_ids',[])]}
    if action=='rfq/draft':return rfqflow.draft(work,data)
    if action=='rfq/save':return rfqflow.save(work,data)
    if action=='rfq/send':return rfqflow.send(work,data)
    if action=='rfq/reply':
        from .workspace_api import upload
        raw,filename=upload(data)
        return rfqflow.intake(work,data,raw,filename)
    if action=='rfq/review':return rfqflow.acknowledge(work,data)
    if action=='preflight':return work.queue('preflight',str(data.get('lot_id','')))
    if action=='preflight/apply':return preflight.apply(work,data)
    if action=='supplier/schedule':
        supplier=work.db.get('supplier',str(data.get('id','')))
        if not supplier or not supplier.get('price_url'):raise ValueError('Сначала сохраните ссылку на прайс поставщика')
        return work.db.put('supplier',{**supplier,'auto_prices':bool(data.get('enabled'))})
    raise ValueError('Неизвестная операция')


def get(work, action, args):
    if action=='state':return state(work),None,None
    if action=='backup':
        path=maintenance.backup_path(work,args.get('id',[''])[0])
        return path.read_bytes(),'application/zip',path.name
    raise ValueError('Неизвестная операция')
