/* Runs only on the tab explicitly chosen by the user. No requests, cookies or storage. */
globalThis.tenderScoutCollect = function () {
  const host = location.hostname.replace(/^www\./, "");
  const names = {"shop.sadi.kz":"SADI Shop","kz.all.biz":"Allbiz","ozon.kz":"Ozon","ozon.ru":"Ozon","wildberries.kz":"Wildberries","wildberries.ru":"Wildberries","technodom.kz":"Technodom","mechta.kz":"Mechta","alser.kz":"Alser","sulpak.kz":"Sulpak","kaspi.kz":"Kaspi","satu.kz":"Satu"};
  const domain = Object.keys(names).find(d => host === d || host.endsWith("."+d));
  if (!domain) throw new Error("Откройте страницу одного из магазинов TenderScout.");
  const source = names[domain];
  const clean = value => String(value || "").replace(/\s+/g," ").trim();
  const visible = el => el && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
  const text = el => el ? clean(el.innerText || el.textContent) : "";
  const first = (root, selector) => [...root.querySelectorAll(selector)].find(visible);
  const pathPattern = source === "Allbiz" ? /-g\d+/ : source === "Wildberries" ? /\/catalog\/\d+\/detail/ : source === "Kaspi" ? /\/shop\/p\// : source === "Satu" ? /\/p\d+/ : source === "Sulpak" ? /\/g\// : source === "Mechta" || source === "Ozon" || source === "SADI Shop" ? /\/product\// : /\/p\//;
  const productUrl = value => {
    try { const u=new URL(value,location.href); return /^https?:$/.test(u.protocol) && !u.username && !u.password && (u.hostname===domain || u.hostname.endsWith("."+domain)) && pathPattern.test(u.pathname) ? u.origin+u.pathname : ""; } catch { return ""; }
  };
  const prices = element => {
    if (!element) return [];
    const values=[];
    const nodes=[...element.querySelectorAll("*")].filter(el=>visible(el) && el.children.length===0);
    // A price may contain a separate span for its currency symbol.
    nodes.push(element);
    for (const el of nodes) {
      if (!visible(el) || el.closest('del,s,[class*="old-price"],[class*="price-old"],[class*="original-price"],[class*="installment"],[class*="instalment"]')) continue;
      if (el===element && element.querySelector('del,s,[class*="old-price"],[class*="price-old"]')) continue;
      const value=text(el);
      if (value.length>180 || /(?:\d\s*[x×]\s*\d|в рассрочку|\/мес|в месяц)/i.test(value)) continue;
      const regex=/(\d(?:[\d\s\u00a0\u202f]*\d)?(?:[,.]\d{1,2})?)\s*(₸|₽|KZT|RUB|тенге|руб\.?)/gi;
      for (const match of value.matchAll(regex)) {
        if (value.slice(Math.max(0,match.index-1),match.index)==="-") continue;
        const price=Number(match[1].replace(/[\s\u00a0\u202f]/g,"").replace(",","."));
        if (price>0 && price<1e12) values.push({price,currency:/₸|KZT|тенге/i.test(match[2])?"KZT":"RUB"});
      }
    }
    return [...new Map(values.map(p=>[p.currency+":"+p.price,p])).values()];
  };
  const records=[];
  const photoUrl = value => {
    try { const u=new URL(value,location.href); return u.protocol==="https:" && !u.username && !u.password ? u.href : ""; } catch { return ""; }
  };
  const photo = root => {
    if (typeof root === "string") return photoUrl(root);
    const img=root && (root.matches('img') ? root : first(root,'img'));
    return img ? photoUrl(img.currentSrc || img.getAttribute('data-src') || img.src) : "";
  };
  function merchant(card,price){
    if(!card?.querySelectorAll) return {};
    const label=text(first(card,'[data-widget="webCurrentSeller"], [data-qaid="company_name"], [data-testid="seller-name"], .seller-info__name, [itemprop="seller"], .seller-name, [data-widget="sellerName"], [class*="sellerName"], [data-testid="product-seller"]'));
    const written=text(first(card,'[data-qaid="product_presence"], [data-testid="stock"], [itemprop="inventoryLevel"], .product-stock, .stock-quantity, [data-widget="webStock"], [class*="stockQuantity"], [data-testid="quantity-left"], [class*="quantityLeft"]')) || (text(card).length<800?text(card):'');
    const counts=[...written.matchAll(/(?:остаток|на складе|в наличии|осталось|доступно)\s*[:–-]?\s*(\d+)\s*(шт(?:ук[аи]?)?|пач(?:ка|ки|ек)?|упак(?:овка|овки|овок)?|компл(?:ект|екта|ектов)?)(?![а-я])/gi)];
    const stock=counts.length===1?counts[0]:null;
    const priceUnit=text(price).match(/(?:₸|₽|KZT|RUB|тенге)\s*(?:\/|за)\s*(шт|пач(?:ка|ку|ек)?|упак(?:овка|овку)?|компл(?:ект)?|кг|м²|л)(?![а-я])/i);
    const unit=v=>/^шт/i.test(v)?"шт":/^пач/i.test(v)?'пачка':/^уп/i.test(v)?'упаковка':/^компл/i.test(v)?'комплект':v.toLowerCase();
    const saleUnit=priceUnit?unit(priceUnit[1]):'шт';
    const seller=first(card,'[itemprop="seller"], .seller-info, [data-widget="webCurrentSeller"]');
    const field=key=>seller?.querySelector('a[href^="'+key+':"]')?.getAttribute('href')?.split(':').slice(1).join(':').split('?')[0]||'';
    return {seller:label.slice(0,150),unit:saleUnit,stock:stock && unit(stock[2])===saleUnit?Number(stock[1]):null,
            email:field('mailto'),phone:field('tel')};
  }
  const add=(title,url,priceElement,imageRoot,scope=imageRoot) => {
    title=clean(title).replace(/^\s*\/\s*/,""); url=productUrl(url);
    if (!title || title.length<4 || !url || records.some(r=>r.url===url)) return;
    const options=prices(priceElement);
    if (!options.length) return;
    records.push({...merchant(scope,priceElement),title:title.slice(0,500),url,image_url:photo(imageRoot),price:options.length===1?options[0].price:null,currency:options.length===1?options[0].currency:"",price_options:options.slice(0,8)});
  };
  if(source==='Ozon'){
    for(const card of document.querySelectorAll('[data-index][class], [data-testid="product-card"], [data-widget="searchResultsV2"] [data-product-id], [data-widget="tileGridDesktop"] [data-index]')){
      if(!visible(card))continue;
      const links=[...new Set([...card.querySelectorAll('a[href*="/product/"]')].map(a=>productUrl(a.href)).filter(Boolean))];
      if(links.length!==1)continue;
      const name=text(first(card,'[data-testid="product-title"], [data-testid="product-name"], [class*="tsBody500"], [class*="tsBodyM"], h3'))||card.querySelector('img[alt]')?.alt||'';
      const amount=first(card,'[data-testid="price"], [data-widget="webPrice"], [class*="priceContainer"], [class*="tsHeadline"]');
      if(name&&amount)add(name,links[0],amount,card);
    }
  }
  if (source==="Wildberries") {
    for (const card of document.querySelectorAll('.product-card, article[data-nm-id], [data-testid="product-card"], [class*="productCard"][data-nm-id], article[class*="productCard"]')) {
      if (!visible(card)) continue;
      const link=card.querySelector('a.product-card__link, a[href*="/catalog/"]');
      const brand=text(first(card,'.product-card__brand'));
      const title=text(first(card,'.product-card__name, [data-testid="product-name"], [class*="productName"], [class*="product-card__name"], h3'))||link?.title||card.querySelector("img[alt]")?.alt||"";
      add((title.startsWith(brand)?"":brand+" ")+title,link?.href,first(card,'.price__lower-price, [class*="priceLower"], [class*="priceFinal"], [class*="lowerPrice"], .product-card__price, [data-testid="price"], [class*="lowerPrice"]'),card);
    }
  } else if (source==="Alser") {
    for (const card of document.querySelectorAll('article.product-card')) add(text(first(card,'.product-card__title')),card.closest('a')?.href,first(card,'.info-container-product-price'),card);
  } else if (source==="Sulpak") {
    for (const card of document.querySelectorAll('.product__item')) add(card.dataset.name || text(first(card,'.product__item-name')),card.querySelector('a[href*="/g/"]')?.href,first(card,'.product__item-price'),card);
  } else if (source==="Kaspi") {
    for (const card of document.querySelectorAll('.item-card')) add(text(first(card,'.item-card__name-link')),card.querySelector('.item-card__name-link')?.href,first(card,'.item-card__debet .item-card__prices-price'),card);
  }
  // Product pages, including Ozon's named price widget.
  const current=productUrl(location.href);
  if (current) {
    const heading=first(document,'h1');
    const price=first(document,'[data-widget="webPrice"], [data-widget="webSalePrice"], [data-testid="price"], [class*="priceBlockFinalPrice"], .price-block__final-price, [class*="priceFinal"], [data-testid="product-price"], .product-page__price, [itemprop="price"], .product-price, .product__price');
    if (heading && price) add(text(heading),current,price,document.querySelector('meta[property="og:image"]')?.content || document.querySelector('[itemprop="image"]'),price.closest('article, [itemtype*="Product"], main')||price.parentElement);
  }
  // Store tiles whose generated CSS names change: bound a tile to exactly one product URL.
  if (!current || !records.length) {
    for (const link of [...document.querySelectorAll('a[href]')].filter(visible).slice(0,1500)) {
      const url=productUrl(link.href);
      if (!url || records.some(r=>r.url===url)) continue;
      let root=link;
      for (let depth=0;depth<6 && root && root!==document.body;depth++,root=root.parentElement) {
        const urls=new Set([...root.querySelectorAll('a[href]')].map(a=>productUrl(a.href)).filter(Boolean));
        if (urls.size>1) break;
        const price=first(root,'[data-testid="price"], [class*="price"], [class*="Price"], [class*="tsHeadline"]') || root;
        if (!prices(price).length) continue;
        const titleNode=first(root,'[data-testid="product-name"], [class*="tsBody500"], [class*="tsBodyM"], [class*="product-name"], [class*="product-title"], h2, h3');
        let title=text(titleNode) || link.title || root.querySelector('img[alt]')?.alt || "";
        if (!title) title=[...root.querySelectorAll('a[href]')].map(text).find(t=>t.length>8 && t.length<300 && !/[₸₽]|в корзину|купить|отзыв/i.test(t)) || "";
        if (title) { add(title,url,price,root); break; }
      }
      if (records.length>=200) break;
    }
  }
  return {format:"tenderscout-browser-v1",source,source_url:location.href,captured_at:new Date().toISOString(),products:records.slice(0,200)};
};
