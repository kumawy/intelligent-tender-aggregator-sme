"""Exercise full restore and EXE update/rollback against a disposable portable copy."""
import base64
import hashlib
import json
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

root=Path(__file__).resolve().parents[1]
base=root/'artifacts'/('v3-lifecycle-'+uuid.uuid4().hex[:8]);base.mkdir()
exe=base/'TenderScout-KZ.exe';shutil.copy2(root/'dist'/'TenderScout-KZ.exe',exe)
data=base/'data';url='';token='';process=None
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def call(path,payload=None):
    req=urllib.request.Request(url+path,data=json.dumps(payload).encode() if payload is not None else None,headers={'X-App-Token':token,'Content-Type':'application/json'})
    with opener.open(req,timeout=60) as response:
        raw=response.read();return json.loads(raw) if 'json' in response.headers.get('Content-Type','') else raw
def wait_ready(previous=''):
    global url,token
    for _ in range(120):
        try:
            runtime=json.loads((data/'runtime.json').read_text(encoding='utf-8'));url=f"http://127.0.0.1:{runtime['port']}"
            config=call('/api/config');h=call('/api/health')
            if h['instance']!=previous:token=config['token'];return h['instance']
        except (OSError,ValueError):pass
        time.sleep(.5)
    result=data/'updates'/'result.txt'
    raise AssertionError('EXE did not start: '+(result.read_text(encoding='utf-8-sig') if result.exists() else 'no updater result'))
def launch():
    global process
    process=subprocess.Popen([str(exe),'--port','0','--no-browser','--classic','--data-dir',str(data)],creationflags=subprocess.CREATE_NO_WINDOW)
    return wait_ready()
def stop():
    try:call('/api/shutdown',{})
    except OSError:pass
    if process and process.poll() is None:process.wait(timeout=20)
try:
    instance=launch()
    call('/api/work/company',{'name':'До восстановления','bin':'123456789012'})
    doc=call('/api/work/document',{'filename':'proof.txt','data':base64.b64encode('Оригинал поставщика'.encode()).decode()})['document']
    copy=call('/api/work/ops/backup',{})
    call('/api/work/company',{'name':'После изменения','bin':'123456789012'})
    call('/api/work/ops/restore',{'id':copy['id'],'confirmed':True})
    stop();instance=launch()
    assert call('/api/work/state')['company']['name']=='До восстановления'
    assert call('/api/work/file?id='+doc['id'])=='Оригинал поставщика'.encode()
    print('Full database + original restore passed',flush=True)
    key=uuid.uuid4().hex;offset=0
    with (root/'dist'/'TenderScout-KZ.exe').open('rb') as stream:
        while chunk:=stream.read(1024**2):
            call('/api/work/ops/upload',{'id':key,'offset':offset,'data':base64.b64encode(chunk).decode()});offset+=len(chunk)
    checksum=hashlib.sha256(exe.read_bytes()).hexdigest()
    try:
        call('/api/work/ops/update',{'upload_id':key,'sha256':'0'*64,'trusted':True})
        raise AssertionError('Bad hash accepted')
    except urllib.error.HTTPError as error:assert error.code==400
    assert hashlib.sha256(exe.read_bytes()).hexdigest()==checksum
    call('/api/work/ops/update',{'upload_id':key,'sha256':checksum,'trusted':True})
    stop();instance=wait_ready(instance)
    status=call('/api/work/ops/state')['updater'];assert status['rollback_available'],status
    assert call('/api/work/state')['company']['name']=='До восстановления'
    print('Verified update and automatic relaunch passed',flush=True)
    call('/api/work/ops/update',{'rollback':True,'trusted':True})
    stop();instance=wait_ready(instance)
    assert hashlib.sha256(exe.read_bytes()).hexdigest()==checksum
    assert call('/api/work/file?id='+doc['id'])=='Оригинал поставщика'.encode()
    print('EXE rollback preserved database and original',flush=True)
    report={'version':'4.2.0','restore':'passed','update':'passed','bad_hash':'rejected','rollback':'passed','original':'preserved','data':str(data)}
    (root/'artifacts'/'v3-exe-lifecycle.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
finally:stop()
