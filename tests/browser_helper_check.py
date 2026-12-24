"""Browser helper checks on controlled fixtures, not live Ozon/WB availability claims."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from tender.browser_import import parse_browser_capture

root=Path(__file__).resolve().parents[1]
collector=(root/'browser_helper/collector.js').read_text(encoding='utf-8')
fixtures=[
 ('https://ozon.kz/search/?text=paper', '''<div data-testid="product-card"><a href="/product/paper-9364/">Фото</a><span data-testid="product-title">Бумага тест 42</span><div data-testid="price">2250 ₸ / пачка</div><span data-testid="quantity-left">Осталось 57 пачек</span></div>''','Бумага тест 42',2250,'KZT'),
 ('https://www.wildberries.kz/catalog/0/search.aspx?search=table', '''<article class="productCard_1" data-nm-id="122"><a href="/catalog/122/detail.aspx">Фото</a><h3>Стол тест 42</h3><div class="priceFinal_b">55 000 ₸</div><span class="quantityLeft_Z">Осталось 4 штуки</span></article>''','Стол тест 42',55000,'KZT'),
 ('https://www.wildberries.kz/catalog/0/search.aspx?search=стол', '''<article class="product-card"><a class="product-card__link" href="/catalog/123/detail.aspx">Фото</a><span class="product-card__brand">TEST</span><span class="product-card__name">Стол металлический</span><div class="product-card__price"><del>99000 ₸</del><ins class="price__lower-price">25000 ₸</ins></div></article>''','TEST Стол металлический',25000,'KZT'),
 ('https://ozon.kz/search/?text=стол', '''<div data-widget="searchResultsV2"><div class="tile"><a href="/product/stol-123/"><span class="tsBody500Medium">TEST Стол кухонный</span></a><div class="price"><s>50000 ₸</s><span class="tsHeadline500Medium">30000 ₸</span></div></div></div>''','TEST Стол кухонный',30000,'KZT'),
 ('https://www.wildberries.ru/catalog/0/search.aspx?search=стол', '''<article class="product-card"><a class="product-card__link" href="/catalog/124/detail.aspx">Фото</a><span class="product-card__name">TEST Стол</span><span class="price__lower-price">5990 ₽</span></article>''','TEST Стол',5990,'RUB'),
]
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',headless=True)
    page=browser.new_page()
    for url,html,title,price,currency in fixtures:
        html=html.replace('>Фото</a>', '><img src="https://images.shop.kz/table.jpg" width="120" height="120" alt="Стол"></a>')
        html=html.replace('<span class="tsBody500Medium">', '<img src="https://images.shop.kz/table.jpg" width="120" height="120" alt="Стол"><span class="tsBody500Medium">')
        page.route('**/*',lambda route:route.fulfill(status=200,content_type='text/html; charset=utf-8',body=html))
        page.goto(url)
        page.add_script_tag(content=collector)
        data=page.evaluate('() => tenderScoutCollect()')
        assert len(data['products'])==1,data
        product=data['products'][0]
        assert (product['title'],product['price'],product['currency'])==(title,price,currency),product
        assert product['image_url']=='https://images.shop.kz/table.jpg',product
        if title.endswith('тест 42'):
            assert product['stock']==(57 if price==2250 else 4),product
        records,_=parse_browser_capture(json.dumps(data))
        assert records[0]['origin']=='browser'
        page.unroute('**/*')
    # Multiple visible prices require a user's choice rather than silently picking the minimum.
    page.route('**/*',lambda route:route.fulfill(status=200,content_type='text/html; charset=utf-8',body='<h1>TEST Стол</h1><div data-widget="webPrice"><b>10000 ₸</b><b>12000 ₸</b></div>'))
    page.goto('https://ozon.kz/product/stol-456/')
    page.add_script_tag(content=collector)
    data=page.evaluate('() => tenderScoutCollect()')
    assert data['products'][0]['price'] is None
    assert len(data['products'][0]['price_options'])==2
    page.close()
    popup=browser.new_page(viewport={'width':700,'height':750})
    popup.add_init_script('''window.chrome={tabs:{query:async()=>[{id:123}]},scripting:{executeScript:async(options)=>options.files?[]:[{result:window.testCapture}]},downloads:{download:async(options)=>{window.testDownload=options;return 1}}};''')
    popup.goto((root/'browser_helper/popup.html').as_uri())
    popup.evaluate('(data)=>{window.testCapture=data}',data)
    popup.evaluate("() => { window.testCapture.products[0].image_url='https://images.shop.kz/table.jpg'; }")
    popup.click('#read')
    popup.wait_for_selector('.row')
    assert popup.locator('.price').input_value()==''
    popup.locator('.unit').select_option('пачка')
    popup.locator('.merchant-name').fill('Fixture seller')
    popup.locator('.quantity').fill('12')
    popup.locator('.verified').check()
    popup.locator('.fields select').nth(1).select_option('1')
    assert popup.locator('.price').input_value()=='12000'
    popup.click('#save')
    popup.wait_for_function('() => Boolean(window.testDownload)')
    exported=popup.evaluate('() => decodeURIComponent(window.testDownload.url.split(",").slice(1).join(","))')
    imported,_=parse_browser_capture(exported)
    assert imported[0]['price']==12000
    assert imported[0]['image_url']=='https://images.shop.kz/table.jpg'
    assert (imported[0]['stock'],imported[0]['unit'],imported[0]['seller'])==(12,'пачка','Fixture seller')
    # Exercise the actual direct-transfer callback with a local-app fetch contract.
    popup.evaluate('''() => {
      window.directRequests=[];
      window.fetch=async (url,options)=>{window.directRequests.push({url,options});return {ok:true,json:async()=>url==='/api/health'?{app:'tenderscout-kz'}:url==='/api/config'?{token:'local-test-token'}:{count:1}};};
      chrome.tabs.query=async()=>[{id:321,lastAccessed:1}];
      chrome.tabs.reload=async id=>{window.reloaded=id};chrome.tabs.update=async()=>{};
      chrome.scripting.executeScript=async options=>[{result:await options.func(...options.args)}];
    }''')
    popup.click('#send-direct')
    popup.wait_for_function('()=>window.reloaded===321')
    sent=popup.evaluate("()=>window.directRequests.find(r=>r.url==='/api/import')")
    assert sent['options']['headers']['X-App-Token']=='local-test-token'
    import base64
    payload=json.loads(sent['options']['body']);record=json.loads(base64.b64decode(payload['data']))
    assert record['products'][0]['price']==12000 and record['products'][0]['currency']=='KZT'
    popup.screenshot(path=str(root/'artifacts/browser-helper-preview.png'))
    browser.close()
print('Browser capture fixtures passed: WB KZT/RUB, Ozon, old price exclusion, ambiguous prices, popup review/export, JSON import')
