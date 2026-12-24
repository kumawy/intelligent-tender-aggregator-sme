"""Supplier correspondence: reviewed outbound draft and evidence-bound reply intake."""
import email.policy
import re
import uuid
from email.parser import BytesParser
from email.utils import parseaddr
from .bidpack import rfq
from .parsers import now
from .procurement import read_document
from .readiness import lot_fingerprint
from .workstore import digest


def draft(work, data):
    context=work.context(str(data.get('lot_id','')))
    supplier=work.db.get('supplier',str(data.get('supplier_id','')))
    if not supplier:raise ValueError('Выберите поставщика из справочника')
    ref='TS-'+uuid.uuid4().hex[:12].upper()
    return work.db.put('rfq',{'id':ref,'lot_id':context['lot']['id'],'supplier_id':supplier['id'],
        'recipient':supplier.get('email',''),'subject':ref+' — Запрос цены и условий поставки',
        'text':ref+'\n'+rfq(context,work.profile())+'\n\nВ ответе сохраните номер '+ref+'. Укажите цену в тенге, количество в наличии, срок действия цены, доставку, оплату, гарантию и приложите документы.',
        'lot_hash':lot_fingerprint(context['lot']),'state':'draft'})


def save(work, data):
    row=work.db.get('rfq',str(data.get('id','')))
    if not row or row.get('state')!='draft':raise ValueError('Редактировать можно только неотправленный черновик')
    recipient=str(data.get('recipient','')).strip()
    if not re.fullmatch(r'[^\s<>@,;]+@[^\s<>@,;]+\.[^\s<>@,;]+',recipient):raise ValueError('Укажите один email поставщика')
    subject=str(data.get('subject',row['subject'])).strip()
    body=str(data.get('text','')).strip()
    if not body or len(body)>40000 or len(subject)>300 or '\n' in subject or '\r' in subject:raise ValueError('Проверьте текст и тему письма')
    if row['id'] not in subject:subject=row['id']+' — '+subject
    return work.db.put('rfq',{**row,'recipient':recipient,'subject':subject,'text':body})


def send(work, data):
    row=work.db.get('rfq',str(data.get('id','')))
    if not row or row.get('state')!='draft' or data.get('approved') is not True:raise ValueError('Сначала проверьте черновик и подтвердите отправку')
    if row['lot_hash']!=lot_fingerprint(work.lot(row['lot_id'])):raise ValueError('Условия лота изменились. Создайте новый запрос')
    row=save(work,row)
    key='rfq-'+row['id']
    if work.db.get('outbox',key):raise ValueError('Запрос уже отправлялся. Результат проверьте в журнале доставки')
    work.db.put('outbox',{'id':key,'channel':'supplier_email','recipient':row['recipient'],'subject':row['subject'],'text':row['text'],'lot_id':row['lot_id'],'state':'pending'})
    work.db.put('rfq',{**row,'state':'queued','outbox_id':key})
    return work.queue('send',key)


def extract(text):
    patterns={'unit_price':r'(?:цена\s*(?:за\s*(?:единицу|шт\.?))?|бағасы)\s*[:=—-]\s*([\d ][\d .,]*)\s*(?:₸|тенге|KZT)',
              'stock_quantity':r'(?:в наличии|остаток|наличие|қолда бар)\s*[:=—-]\s*(\d+(?:[.,]\d+)?)',
              'delivery_days':r'(?:срок доставки|доставка|срок поставки|жеткізу мерзімі)\s*[:=—-]\s*(\d+)\s*(?:дн|күн)',
              'valid_until':r'(?:цена действительна до|предложение действительно до)\s*[:=—-]?\s*(\d{4}-\d{2}-\d{2})'}
    proposals={}
    for key,pattern in patterns.items():
        hits=list(re.finditer(pattern,text,re.I))
        distinct={m[1].strip() for m in hits}
        if len(distinct)==1:
            match=hits[0]
            proposals[key]={'value':match[1].strip().replace(' ','').replace(',','.'),'quote':match[0],'status':'needs_review'}
        elif len(distinct)>1:
            proposals[key]={'value':None,'quote':' / '.join(m[0] for m in hits[:6]),'status':'conflict'}
    return proposals


def intake(work, data, raw, filename):
    request=work.db.get('rfq',str(data.get('id','')))
    if not request:raise ValueError('Выберите запрос поставщику')
    sender='';subject='';attachments=[]
    if filename.lower().endswith('.eml'):
        msg=BytesParser(policy=email.policy.default).parsebytes(raw)
        sender=parseaddr(str(msg.get('From','')))[1]
        subject=str(msg.get('Subject',''))
        texts=[]
        for part in list(msg.walk())[:80]:
            if part.is_multipart():continue
            if part.get_filename():
                content=part.get_payload(decode=True) or b''
                name=str(part.get_filename())
                # Attachments are retained, never executed; extraction is bounded by the document reader.
                if len(content)>6*1024**2:continue
                try:report=read_document(content,name);body=report['text']
                except (ValueError,Exception):body=''
                doc=work.db.document(content,name,body,request['lot_id'])
                work.db.put('document',{**doc,'purpose':'supplier_reply'})
                attachments.append(doc['id'])
                if body:texts.append(body)
            elif part.get_content_type()=='text/plain':
                try:texts.append(part.get_content())
                except (LookupError,UnicodeError):pass
        body='\n\n'.join(texts)[:180000]
    else:
        body=read_document(raw,filename)['text']
    if not body.strip():raise ValueError('В ответе не найден текст. Загрузите PDF, TXT или EML с текстовой частью')
    doc=work.db.document(raw,filename,body,request['lot_id'])
    work.db.put('document',{**doc,'purpose':'supplier_reply'})
    warnings=['Предложения распознаны автоматически. Проверьте валюту, цену за единицу и срок действия.']
    if sender.casefold()!=request['recipient'].casefold():warnings.append('Email отправителя не совпал или отсутствует. Проверьте происхождение ответа.')
    if request['id'] not in subject and request['id'] not in body:warnings.append('В ответе нет номера запроса. Проверьте, к какому лоту он относится.')
    return work.db.put('supplier_reply',{'id':digest([request['id'],doc['sha256']]),'rfq_id':request['id'],'lot_id':request['lot_id'],
        'supplier_id':request['supplier_id'],'sender':sender,'subject':subject,'text':body,'document_id':doc['id'],
        'attachments':attachments,'proposals':extract(body),'warnings':warnings,'state':'review'})


def acknowledge(work,data):
    reply=work.db.get('supplier_reply',str(data.get('id','')))
    if not reply or data.get('confirmed') is not True:raise ValueError('Подтвердите проверку оригинала ответа')
    return work.db.put('supplier_reply',{**reply,'state':'reviewed','reviewed_at':now(),'review_note':str(data.get('note',''))[:3000]})
