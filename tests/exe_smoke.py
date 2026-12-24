"""Launch the built EXE with isolated data and verify its bundled capabilities."""
import argparse
import base64
import io
import zipfile
import json
from pathlib import Path
import subprocess
import time
import urllib.request
import urllib.error
import uuid

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument("--live",action="store_true")
parser.add_argument("--exe",type=Path,default=ROOT/"TenderScout-KZ.exe")
parser.add_argument("--port",type=int,default=8766)
args=parser.parse_args()
DATA=ROOT/"artifacts"/("exe-smoke-"+uuid.uuid4().hex[:8])
DATA.mkdir(parents=True,exist_ok=True)
BASE=None
command=[str(args.exe.resolve()),"--no-browser","--classic","--port",str(args.port),"--data-dir",str(DATA)]
process=subprocess.Popen(command,creationflags=subprocess.CREATE_NO_WINDOW)
token=""

def request(path,data=None):
    headers={"X-App-Token":token}
    req=urllib.request.Request(BASE+path,data=json.dumps(data).encode() if data is not None else None,headers=headers)
    with urllib.request.urlopen(req,timeout=120 if path=='/api/spec/extract' else 25) as response:
        raw=response.read()
        return json.loads(raw) if "json" in response.headers.get("Content-Type","") else raw

try:
    for _ in range(60):
        try:
            runtime=json.loads((DATA/"runtime.json").read_text(encoding="utf-8"))
            BASE=f'http://127.0.0.1:{runtime["port"]}'
            config=request("/api/config")
            break
        except (OSError,ValueError,urllib.error.URLError):time.sleep(.5)
    else:raise AssertionError("EXE did not start")
    token=config["token"]
    assert request("/api/health")["version"]=="4.2.0"
    instance=request("/api/health")["instance"]
    repeated=subprocess.run(command,creationflags=subprocess.CREATE_NO_WINDOW,timeout=20)
    assert repeated.returncode==0
    assert request("/api/health")["instance"]==instance
    assert len(config["sources"])==10 and len(config["portals"])==8
    helper=request("/api/browser-helper")
    with zipfile.ZipFile(io.BytesIO(helper)) as bundle:
        assert not bundle.testzip()
        assert json.loads(bundle.read('BrowserHelper/manifest.json'))['version']=='1.4.0'
        for name in bundle.namelist():
            assert bundle.read(name)==(ROOT/'browser_helper'/Path(name).name).read_bytes()
    (DATA/'TenderScout-BrowserHelper.zip').write_bytes(helper)
    demo=request("/api/search",config["demo"])
    for _ in range(30):
        job=request("/api/jobs/"+demo["id"])
        if job["state"]!="running":break
        time.sleep(.2)
    assert job["products"][0]["total"]==47300
    assert request("/api/export?id="+job["id"]).startswith(b"PK")
    spec=(ROOT/"artifacts"/"qa-spec.pdf").read_bytes()
    draft=request("/api/spec/extract",{"filename":"spec.pdf","data":base64.b64encode(spec).decode()})
    assert draft["fields"]["quantity"]==2
    for filename in ('tender-ocr-example.png','tender-scan-example.pdf'):
        raw=(ROOT/'artifacts'/filename).read_bytes()
        draft=request('/api/spec/extract',{'filename':filename,'data':base64.b64encode(raw).decode()})
        assert draft['fields']['quantity']==2 and draft['fields']['budget']==163000
        assert 'Длина >= 600 мм' in draft['requirements']
        assert draft['extraction']['ocr_pages']==[1]
    workspace = request('/api/work/state')
    assert len(workspace['feeds']) == 8
    assert len(workspace['directory'])==13
    assert {'public_omarket','public_goszakup','public_mitwork','public_samruk'} <= {s['id'] for s in workspace['hunt_sources']}
    assert b'/unified.js' in request('/workspace')
    assert b'productsFor' in request('/unified.js') and b'.finder' in request('/unified.css')
    sample=request('/api/work/omarket',{'text':'Наименование товара\tКоличество\tЕдиница измерения\tСумма\nСтол\t2\tшт\t163000'})
    assert sample['items'][0]['quantity']==2
    assert b'/workspace.js' in request('/workspace')
    request('/api/work/settings', {'sources': [], 'discover_suppliers': False, 'secrets': {'ai_key': 'fixture-not-a-real-credential'}})
    assert 'fixture-not-a-real-credential' not in json.dumps(request('/api/work/state'))
    lot = request('/api/lots/save', {'title':'Стол производственный', 'query':'Стол производственный', 'quantity':2, 'unit':'шт', 'budget':163000, 'city':'Астана', 'requirements':'Длина >= 600 мм', 'raw_spec':'Наименование товара: Стол производственный\nКоличество: 2\nДлина не менее 600 мм\nСрок поставки: 15 дней'})
    catalog = 'Название;Цена;Валюта;Доставка;В наличии;Длина\nСтол производственный 600 мм;27000;KZT;0;Да;600 мм\n'.encode('utf-8-sig')
    request('/api/import', {'filename':'exe-qa.csv', 'data':base64.b64encode(catalog).decode()})
    task = request('/api/work/prepare', {'lot_id':lot['id']})
    for _ in range(80):
        current = next(t for t in request('/api/work/state')['tasks'] if t['id']==task['id'])
        if current['state'] in ('done','error','needs_review'):break
        time.sleep(.25)
    assert current['state']=='done',current
    assert request('/api/work/pack?id='+lot['id']).startswith(b'PK')
    assert request('/api/work/case?id='+lot['id'])['report']['offers']
    bench=request('/api/lots/save',dict(title='Стол',query='Стол',quantity=2,unit='шт',
                budget=163000,raw_spec='Металлический, для сборочных/ремонтных/радиомонтажных работ'))
    assert bench['query']=='стол монтажный металлический',bench['query']
    titles=['Стол разделочный из нержавеющей стали','Стол обеденный деревянный','Стол монтажный из стали']
    feed={'offers':[dict(title=t,price=12000+i,unit='шт',currency='KZT',stock=3) for i,t in enumerate(titles)]}
    request('/api/import',{'filename':'offers.json','data':base64.b64encode(json.dumps(feed).encode()).decode()})
    search=request('/api/search',dict(bench,lot_id=bench['id'],sources=[],use_catalog=True))
    for _ in range(50):
        result=request('/api/jobs/'+search['id'])
        if result['state']!='running':break
        time.sleep(.2)
    assert result['state']=='done',result.get('error')
    eligible=[p for p in result['products'] if not p.get('blocked_reason')]
    assert [(p['title'],p['stock']) for p in eligible]==[(titles[-1],3)],[(p['title'],p.get('blocked_reason')) for p in result['products']]
    print('EXE 4.2 passed: bundled BrowserHelper 1.4, mounting table filter, JSON supplier inventory',flush=True)
    print(json.dumps({"exe":"passed","version":"4.2.0","preferred_port":args.port,"actual_port":runtime["port"],"repeat_launch":"passed","sources":10,"portals":8,"pdf_extraction":"passed","bundled_ocr":"PNG and scanned PDF passed","export":"passed","workspace":"queue + matching + packet + protected secret passed"}),flush=True)
    if args.live:
        query={"query":"стол металлический кухонный","quantity":2,"unit":"шт","budget":163000,"city":"Астана","sources":["kaspi","satu"],"use_catalog":False,"requirements":""}
        job_id=request("/api/search",query)["id"]
        for _ in range(150):
            job=request("/api/jobs/"+job_id)
            if job["state"]!="running":break
            time.sleep(1)
        assert job["state"]=="done","Live search did not complete"
        assert len(job["products"]) > 0, "Screenshot query returned zero products"
        assert all(not p["demo"] and p["origin"]=="web" for p in job["products"])
        (ROOT/"artifacts"/"exe-table-search.json").write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"live_state":job["state"],"products":len(job["products"]),"sources":job["sources"]},ensure_ascii=False),flush=True)
finally:
    try:request("/api/shutdown",{})
    except Exception:pass
    try:process.wait(timeout=15)
    except subprocess.TimeoutExpired:process.terminate()
