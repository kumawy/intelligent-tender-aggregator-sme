"""Complete local backups and staged restore; no database replacement while running."""
import base64
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import uuid
import zipfile
from contextlib import contextmanager
from pathlib import Path
from .parsers import now
from .runtime import VERSION

LOCK = threading.RLock()
MAX_TOTAL = 2 * 1024**3

@contextmanager
def connection(path):
    db=sqlite3.connect(path)
    try:
        with db:yield db
    finally:db.close()


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def folder(work):
    p = Path(work.app.data_dir) / 'backups'
    p.mkdir(exist_ok=True)
    return p


def listing(work):
    return [{'id': p.name, 'size': p.stat().st_size, 'created_at': p.stat().st_mtime} for p in sorted(folder(work).glob('backup-*.zip'), key=lambda p:p.stat().st_mtime, reverse=True)][:100]


def backup_path(work, key):
    if not re.fullmatch(r'backup-[a-zA-Z0-9-]+\.zip', key):
        raise ValueError('Некорректное имя копии')
    p = folder(work) / key
    if not p.is_file():
        raise ValueError('Копия не найдена')
    return p


def create(work, automatic=False):
    with LOCK, tempfile.TemporaryDirectory(dir=work.app.data_dir, prefix='backup-tmp-') as temp:
        snapshot = Path(temp) / 'tenders.sqlite3'
        with work.app.store.connect() as source, connection(snapshot) as dest:
            source.backup(dest)
        with connection(snapshot) as db:
            docs = [json.loads(r[0]) for r in db.execute("SELECT data FROM workspace_objects WHERE kind='document'")]
        entries = {'tenders.sqlite3': snapshot}
        for doc in docs:
            key = doc.get('sha256', '')
            if not re.fullmatch(r'[a-f0-9]{64}', key):
                raise ValueError('Некорректный идентификатор оригинала')
            p = work.db.directory / key
            if not p.is_file() or sha(p) != key:
                raise ValueError('Не удалось проверить оригинал: ' + doc.get('filename', key))
            entries['originals/' + key] = p
        if sum(p.stat().st_size for p in entries.values()) > MAX_TOTAL:
            raise ValueError('Копия больше 2 ГБ: перенесите данные вручную при закрытой программе')
        manifest = {'schema': 'TenderScout.Backup.v1', 'version': VERSION, 'created_at': now(), 'automatic': automatic,
                    'files': {name: {'sha256': sha(p), 'size': p.stat().st_size} for name,p in entries.items()}}
        key = 'backup-' + time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8] + '.zip'
        out = folder(work) / key
        pending = out.with_suffix('.tmp')
        with zipfile.ZipFile(pending, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name,p in entries.items():
                archive.write(p, name)
            archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False))
        os.replace(pending, out)
        work.db.put('maintenance', {'id': 'backup', 'last_at': time.time(), 'last_file': key, 'error': ''})
        if automatic:
            auto = []
            for row in listing(work):
                try:
                    with zipfile.ZipFile(folder(work)/row['id']) as z:
                        if json.loads(z.read('manifest.json')).get('automatic'):
                            auto.append(folder(work)/row['id'])
                except (ValueError, OSError, zipfile.BadZipFile):
                    continue
            for p in auto[7:]:
                p.unlink()
        return {'id': key, 'size': out.stat().st_size, 'files': len(entries), 'sha256': sha(out)}


def upload_chunk(work, data):
    """Bounded sequential upload for backups and installer files, never arbitrary paths."""
    key = str(data.get('id', ''))
    if not re.fullmatch(r'[a-f0-9]{32}', key):
        raise ValueError('Некорректный номер загрузки')
    raw = base64.b64decode(data.get('data', ''), validate=True)
    offset = int(data.get('offset', 0))
    if not 0 < len(raw) <= 2 * 1024**2 or not 0 <= offset < MAX_TOTAL:
        raise ValueError('Некорректный размер части файла')
    target = Path(work.app.data_dir) / 'uploads'
    target.mkdir(exist_ok=True)
    p = target / (key + '.part')
    with LOCK:
        # Remove only stale upload fragments, bounded to this dedicated directory.
        for old in target.glob('*.part'):
            if time.time()-old.stat().st_mtime > 86400:
                old.unlink()
        if (p.stat().st_size if p.exists() else 0) != offset or offset+len(raw)>MAX_TOTAL:
            raise ValueError('Нарушен порядок загрузки файла')
        if not p.exists() and sum(x.stat().st_size for x in target.glob('*.part')) > MAX_TOTAL:
            raise ValueError('Завершите текущую загрузку перед новой')
        with p.open('ab') as stream:
            stream.write(raw)
    return {'id': key, 'offset': offset+len(raw)}


def uploaded(work, key):
    if not re.fullmatch(r'[a-f0-9]{32}', str(key)):
        raise ValueError('Некорректный номер загрузки')
    p = Path(work.app.data_dir) / 'uploads' / (key+'.part')
    if not p.is_file():
        raise ValueError('Загрузите файл')
    return p


def validate_archive(source, dest):
    with zipfile.ZipFile(source) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        if len(names)>100000 or len(names)!=len(set(names)) or sum(i.file_size for i in infos)>MAX_TOTAL:
            raise ValueError('Недопустимый размер или повторяющиеся записи архива')
        if 'manifest.json' not in names or z.getinfo('manifest.json').file_size>8*1024**2:
            raise ValueError('Это не резервная копия TenderScout')
        meta = json.loads(z.read('manifest.json'))
        files = meta.get('files', {})
        if meta.get('schema')!='TenderScout.Backup.v1' or not isinstance(files,dict) or set(names)!=set(files)|{'manifest.json'} or 'tenders.sqlite3' not in files:
            raise ValueError('Состав резервной копии не совпадает с манифестом')
        dest = Path(dest)
        for name, info in files.items():
            if name!='tenders.sqlite3' and not re.fullmatch(r'originals/[a-f0-9]{64}', name):
                raise ValueError('Недопустимый путь в архиве')
            if z.getinfo(name).file_size!=info.get('size'):
                raise ValueError('Размер файла не совпадает')
            p = dest / name
            p.parent.mkdir(parents=True,exist_ok=True)
            with z.open(name) as src, p.open('wb') as out:
                shutil.copyfileobj(src,out,1024**2)
            if sha(p)!=info.get('sha256') or (name.startswith('originals/') and p.name!=info['sha256']):
                raise ValueError('Контрольная сумма файла не совпала')
    with connection(dest/'tenders.sqlite3') as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise ValueError('База повреждена')
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'history','catalog','lots','workspace_objects','workspace_secrets','workspace_events'} <= tables:
            raise ValueError('Неподдерживаемая структура базы')
        for (raw,) in db.execute("SELECT data FROM workspace_objects WHERE kind='document'"):
            doc=json.loads(raw)
            if 'originals/'+doc.get('sha256','') not in files:
                raise ValueError('В копии отсутствует оригинал документа')
    return meta


def idle(work):
    if any(j['state']=='running' for j in work.app.jobs.values()) or any(t.get('state') in ('queued','running') for t in work.db.list('task')):
        raise ValueError('Дождитесь завершения задач или остановите их в журнале')


def stage_restore(work, data):
    if data.get('confirmed') is not True:
        raise ValueError('Подтвердите замену текущих данных резервной копией')
    idle(work)
    with LOCK:
        if (Path(work.app.data_dir)/'pending-restore.json').exists():
            raise ValueError('Восстановление уже подготовлено. Перезапустите программу')
        source=uploaded(work,data['upload_id']) if data.get('upload_id') else backup_path(work,str(data.get('id','')))
        stage=Path(work.app.data_dir)/('restore-'+uuid.uuid4().hex)
        stage.mkdir()
        try:meta=validate_archive(source,stage)
        except (zipfile.BadZipFile,KeyError,TypeError,json.JSONDecodeError) as exc:
            raise ValueError('Файл не является полной резервной копией TenderScout или повреждён') from exc
        saved=create(work)
        # Pause external actions and schedules in the restored copy. Credentials stay DPAPI protected.
        with connection(stage/'tenders.sqlite3') as db:
            rows=db.execute('SELECT kind,id,data FROM workspace_objects').fetchall()
            for kind,key,raw in rows:
                obj=json.loads(raw)
                if kind=='task' and obj.get('state') in ('queued','running'):obj['state']='cancelled'
                elif kind=='outbox' and obj.get('state') in ('pending','sending'):obj['state']='uncertain'
                elif kind=='hunt':obj.setdefault('spec',{})['scheduled']=False;obj['state']='cancelled' if obj.get('state') in ('queued','running') else obj.get('state')
                elif kind=='feed':obj['enabled']=False
                elif kind=='case':obj['monitor']=False
                elif kind=='supplier':obj['auto_prices']=False
                else:continue
                db.execute('UPDATE workspace_objects SET data=? WHERE kind=? AND id=?',(json.dumps(obj,ensure_ascii=False),kind,key))
        pointer={'stage':stage.name,'database_hash':sha(stage/'tenders.sqlite3'),'saved':saved['id'],'originals':{n:i for n,i in meta['files'].items() if n.startswith('originals/')}}
        (Path(work.app.data_dir)/'pending-restore.json').write_text(json.dumps(pointer),encoding='utf-8')
        return {'ok':True,'backup':saved['id'],'message':'Закройте программу кнопкой «Выход» и запустите EXE снова. Данные восстановятся до открытия базы. На другом компьютере ключи подключений нужно ввести заново.'}


def apply_pending(data_dir):
    base=Path(data_dir)
    pointer=base/'pending-restore.json'
    if not pointer.exists():return
    meta=json.loads(pointer.read_text(encoding='utf-8'))
    if not re.fullmatch(r'restore-[a-f0-9]{32}',meta.get('stage','')):raise ValueError('Некорректная папка восстановления')
    stage=base/meta['stage']
    dbfile=stage/'tenders.sqlite3'
    if sha(dbfile)!=meta['database_hash']:raise ValueError('Копия базы изменилась после проверки')
    for name,info in meta['originals'].items():
        if not re.fullmatch(r'originals/[a-f0-9]{64}',name) or sha(stage/name)!=info['sha256']:raise ValueError('Оригинал изменился после проверки')
        target=base/name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(stage/name,target)
    # SQLite writes use rollback journaling. Never reuse a journal from the previous database.
    for suffix in ('-wal','-shm','-journal'):
        p=base/('tenders.sqlite3'+suffix)
        if p.exists():p.rename(base/(p.name+'.before-restore-'+uuid.uuid4().hex[:8]))
    os.replace(dbfile,base/'tenders.sqlite3')
    pointer.rename(base/('restored-'+uuid.uuid4().hex[:8]+'.json'))


def diagnostics(work):
    from .runtime import VERSION
    status=[]
    with work.app.store.connect() as db:
        status.append({'name':'База данных','ok':db.execute('PRAGMA quick_check').fetchone()[0]=='ok','detail':'SQLite quick_check'})
    missing=[]
    for doc in work.db.list('document',100000):
        key=doc.get('sha256','')
        if not re.fullmatch(r'[a-f0-9]{64}',key) or not (work.db.directory/key).is_file():missing.append(doc.get('filename','Оригинал'))
    status.append({'name':'Оригиналы документов','ok':not missing,'detail':', '.join(missing[:5]) if missing else 'Все сохранённые файлы на месте'})
    for name in work.db.secret_names():
        try:work.db.secret(name)
        except ValueError:status.append({'name':'Ключ подключения '+name,'ok':False,'detail':'Сохраните ключ заново в этой учётной записи Windows'})
    status.append({'name':'Свободное место','ok':shutil.disk_usage(work.app.data_dir).free>512*1024**2,'detail':str(round(shutil.disk_usage(work.app.data_dir).free/1024**3,1))+' ГБ'})
    return {'version':VERSION,'checks':status,'backups':listing(work),'backup_status':work.db.get('maintenance','backup',{}),'pending_restore':(Path(work.app.data_dir)/'pending-restore.json').exists()}
