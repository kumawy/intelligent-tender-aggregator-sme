// Рисунки пустых экранов и товаров. Взяты из дизайна без изменений.
export const OBJ={
 find:'<path class="g" d="m31 27.500 10 10a2.800 2.800 0 0 1-4 4l-10-10z"/><circle class="w" cx="20.500" cy="20.500" r="13.500"/><path d="M13 20.500a7.500 7.500 0 0 1 7.500-7.500"/>',
 saved:'<path class="g" d="M14 6h20a3 3 0 0 1 3 3v33l-13-8.500L11 42V9a3 3 0 0 1 3-3z"/>',
 box:'<path class="w" d="m9 21 15 7 15-7v14l-15 7-15-7z"/><path class="g" d="m9 21 15-7 15 7-15 7z"/><path class="w" d="m9 21-5-6 15-7 5 6zM39 21l5-6-15-7-5 6z"/><path d="M24 28v14"/>',
 work:'<path d="M17.500 14v-3a3 3 0 0 1 3-3h7a3 3 0 0 1 3 3v3"/><rect class="w" x="6" y="14" width="36" height="26" rx="4"/><path class="g" d="M10 14h28a4 4 0 0 1 4 4v6c-11 6-25 6-36 0v-6a4 4 0 0 1 4-4z"/>',
 cmp:'<path d="M24 7v34M15.500 41h17M10 13h28M10 13 4 27.500M10 13l6 14.500M38 13l-6 14.500M38 13l6 14.500"/><path class="g" d="M3.500 27.500h13a6.500 6.500 0 0 1-13 0zM31.500 27.500h13a6.500 6.500 0 0 1-13 0z"/>',
 lost:'<path class="w" d="M13 5h15l8 8v27a3 3 0 0 1-3 3H13a3 3 0 0 1-3-3V8a3 3 0 0 1 3-3z"/><path class="g" d="M28 5v8h8z"/><path d="M19 23a4.200 4.200 0 1 1 6 3.800c-1.400.7-1.900 1.500-1.900 2.900M23.100 35v.1"/>',
 gone:'<rect class="w" x="7" y="10" width="34" height="32" rx="4"/><path class="g" d="M11 10h26a4 4 0 0 1 4 4v6H7v-6a4 4 0 0 1 4-4z"/><path d="M16 6v8M32 6v8M19.500 26.500l9 9M28.500 26.500l-9 9"/>',
 off:'<path d="M18 6v9M30 6v9M24 34v3a5 5 0 0 0 5 5h9"/><path class="g" d="M10.500 15h27M12 15h24v7a12 12 0 0 1-24 0z"/>',
 srv:'<circle class="w" cx="24" cy="24" r="18.500"/><g transform="rotate(38 24 24)"><path class="g" d="m24 11.500 4.500 12.500h-9z"/><path class="w" d="m24 36.500 4.500-12.500h-9z"/></g>'};
export const state=(k,h,p,btns='',more='')=>`<div class="state ${/off|srv|lost/.test(k)?'big':''}"><svg class="obj" viewBox="0 0 48 48" aria-hidden="true">${OBJ[k]}</svg><h2>${h}</h2><p>${p}</p><div class="go">${btns.replaceAll('class="btn"','class="btn text"')}</div>${more?`<div class="more">${more}</div>`:''}</div>`;
export const DRAW={
 paper:'<path class="l" d="m7 31 17 7 17-7v4l-17 7-17-7z"/><path class="w" d="m7 25 17 7 17-7v5l-17 7-17-7z"/><path class="w" d="m7 19 17-7 17 7v5l-17 7-17-7z"/><path d="m7 19 17 7 17-7M24 26v5"/>',
 table:'<path d="M10 21v19M38 21v19M10 31h28"/><path class="g" d="M5 15h38v6H5z"/><path class="l" d="M16 11h12v4H16z"/>',
 cart:'<path class="g" d="M9 17h30a3 3 0 0 1 3 3v9H6v-9a3 3 0 0 1 3-3z"/><path class="l" d="M10 29h28v6H10z"/><path d="M12 23h9M34 23h2M16 17v-4h16v4"/>',
 print:'<path class="w" d="M15 7h18v12H15z"/><rect class="g" x="6" y="18" width="36" height="16" rx="3"/><path class="w" d="M14 28h20v13H14z"/><path d="M18 33h12M18 37h7M36 23h1"/>',
 binder:'<path class="g" d="M13 7h17v34H13z"/><path class="l" d="M30 7h6v34h-6z"/><path class="w" d="M17 12h9v11h-9z"/><circle class="w" cx="21.500" cy="32" r="3.500"/>',
 cab:'<path class="g" d="M10 5h28v36H10z"/><path d="M24 5v36M20 21v6M28 21v6M14 10h6M14 14h6M28 10h6M28 14h6M13 41v2M35 41v2"/>',
 chair:'<path class="l" d="M17 5h14a3 3 0 0 1 3 3.400L32 23H16L14 8.400A3 3 0 0 1 17 5z"/><rect class="g" x="11" y="25" width="26" height="6" rx="3"/><path d="M24 31v7M13 42l11-4 11 4M9 19v8h2M39 19v8h-2"/>',
 note:'<rect class="w" x="9" y="9" width="30" height="22" rx="2.500"/><path class="g" d="M13 13h22v14H13z"/><path class="l" d="M4 33h40l-3 5H7z"/><path d="M20 33h8"/>',
 pen:'<g transform="rotate(42 24 24)"><path class="g" d="M20 9h8v22h-8z"/><path class="w" d="M20 31h8l-4 9z"/><path class="l" d="M20 5h8v5h-8z"/><path d="M28 10h3v10"/></g>',
 bench:'<path d="M9 21v20M39 21v20M9 35h30"/><path class="l" d="M4 15h40v6H4z"/><path class="g" d="M25 21h14v9H25z"/><path d="M30 25.500h4M10 15v-4h8v4"/>',
 mark:'<path class="g" d="M8 18h8v23H8z"/><path class="l" d="M20 18h8v23h-8z"/><path class="w" d="M32 18h8v23h-8z"/><path class="w" d="M9.500 9h5l1.500 9H8zM21.500 9h5l1.500 9h-8zM33.500 9h5l1.500 9h-8z"/>',
 cable:'<circle class="g" cx="23" cy="23" r="17"/><circle cx="23" cy="23" r="12.500"/><circle class="w" cx="23" cy="23" r="7.500"/><path d="M36 34c3 3 1 7 6 8"/>',
 bag:'<path class="w" d="M12 7h24l-2 5c4 8 4 18 2 29H12c-2-11-2-21 2-29z"/><path class="g" d="M13 20h22v11H13z"/><path d="M14 12h20M20 25.500h8"/>',
 soap:'<path class="g" d="M16 19h16a4 4 0 0 1 4 4v15a4 4 0 0 1-4 4H16a4 4 0 0 1-4-4V23a4 4 0 0 1 4-4z"/><path class="w" d="M20 13h8v6h-8z"/><path class="l" d="M17 26h14v10H17z"/><path d="M24 13V7H14v3"/>',
 drill:'<path class="l" d="M8 10h22a6 6 0 0 1 6 6v2a5 5 0 0 1-5 5H8z"/><path class="g" d="M12 23h11l-3 12H9z"/><path class="w" d="M6 35h17v6H6z"/><path d="M36 17h8M13 14v5M18 14v5"/>',
 box:'<path class="g" d="m7 16 17-7 17 7v17l-17 8-17-8z"/><path class="l" d="m7 16 17 7 17-7-17-7z"/><path d="M24 23v18"/>'};
export const KIND=[[/верстак/i,'bench'],[/бумаг/i,'paper'],[/стол/i,'table'],[/картридж/i,'cart'],[/мфу|принтер/i,'print'],[/папк/i,'binder'],[/шкаф/i,'cab'],[/кресл|стул/i,'chair'],[/ноутбук/i,'note'],[/ручк/i,'pen'],[/маркер/i,'mark'],[/кабел/i,'cable'],[/цемент/i,'bag'],[/мыл/i,'soap'],[/шуруп|дрел/i,'drill']];
