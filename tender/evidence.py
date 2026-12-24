"""Link extracted conditions to originals and render verified PDF text rectangles."""
import base64
import io
import re
from contextlib import closing
from .procurement import PDF_LOCK, draft_from_text


def normalized(text):
    return re.sub(r'\s+',' ',str(text)).strip().casefold()


def bind(review, documents):
    documents=[d for d in documents if d.get('active',True) and d.get('text','').strip() and d.get('purpose') not in ('template','supplier_reply')]
    for condition in review.get('conditions',[]):
        quote=normalized(condition.get('quote',''))
        condition['evidence']=[]
        if not quote:continue
        for doc in documents:
            if quote not in normalized(doc.get('text','')):continue
            chunks=re.split(r'\[Страница (\d+)\]',doc.get('text',''))
            page=None
            for i in range(1,len(chunks)-1,2):
                if quote in normalized(chunks[i+1]):page=int(chunks[i]);break
            condition['evidence'].append({'document_id':doc['id'],'filename':doc['filename'],'page':page})
        if not condition['evidence']:
            condition['evidence_note']='Цитата из карточки лота; файл с точным фрагментом не установлен'
    explicit={}
    for doc in documents:
        fields=draft_from_text(doc.get('text','')).get('fields',{})
        for key in ('quantity','budget','model','warranty','deadline'):
            value=fields.get(key)
            if value not in ('',None):explicit.setdefault(key,{}).setdefault(normalized(value),[]).append(doc['filename'])
    for key,variants in explicit.items():
        if len(variants)>1:
            review.setdefault('warnings',[]).append('В документах различается '+key+': '+'; '.join(v+' ['+', '.join(names)+']' for v,names in variants.items())[:1800])
    return review


def view(work, key, page_number=1, condition_id=''):
    raw,doc=work.db.original(key)
    if len(raw)>6*1024**2:raise ValueError('Для просмотра оригинал должен быть не больше 6 МБ')
    quote=''
    if condition_id:
        review=work.db.get('review',doc.get('lot_id',''),{})
        review=bind(review,[d for d in work.db.list('document') if d.get('lot_id')==doc.get('lot_id')])
        condition=next((c for c in review.get('conditions',[]) if c['id']==condition_id),{})
        if any(e['document_id']==key for e in condition.get('evidence',[])):quote=condition.get('quote','')
    result={'filename':doc['filename'],'text':doc.get('text',''),'quote':quote,'page':page_number,'pages':1,'rectangles':[],'image':'','note':''}
    if doc['filename'].lower().endswith('.pdf'):
        import pypdfium2 as pdfium
        with PDF_LOCK, pdfium.PdfDocument(raw) as pdf:
            result['pages']=len(pdf)
            if not 1<=page_number<=min(len(pdf),80):raise ValueError('Страница вне диапазона')
            with closing(pdf[page_number-1]) as page:
                w,ht=page.get_size()
                if min(w,ht)<=0:raise ValueError('Некорректный размер страницы')
                scale=min(1.8,1800/max(w,ht))
                with closing(page.render(scale=scale)) as bitmap:
                    stream=io.BytesIO();bitmap.to_pil().save(stream,format='PNG')
                    result['image']='data:image/png;base64,'+base64.b64encode(stream.getvalue()).decode()
                if quote:
                    with closing(page.get_textpage()) as textpage, closing(textpage.search(quote)) as search:
                        hit=search.get_next()
                        if hit:
                            start,count=hit
                            for i in range(min(textpage.count_rects(start,count),100)):
                                left,bottom,right,top=textpage.get_rect(i)
                                result['rectangles'].append({'left':left/w*100,'top':(ht-top)/ht*100,'width':(right-left)/w*100,'height':(top-bottom)/ht*100})
                    if not result['rectangles']:result['note']='Точный фрагмент не найден в текстовом слое этой страницы. Для скана сверяйте распознанный текст с изображением; координаты не угадываются.'
    elif doc['filename'].lower().endswith(('.png','.jpg','.jpeg','.webp','.bmp')):
        from PIL import Image
        with Image.open(io.BytesIO(raw)) as im:
            im.thumbnail((1800,1800));stream=io.BytesIO();im.convert('RGB').save(stream,format='PNG')
        result['image']='data:image/png;base64,'+base64.b64encode(stream.getvalue()).decode()
        result['note']='Распознанный текст нужно сверить с оригиналом изображения.'
    else:
        result['note']='Текст оригинала DOCX/XLSX/TXT. Разбиение на печатные страницы зависит от редактора.'
    return result
