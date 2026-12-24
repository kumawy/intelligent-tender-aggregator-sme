// Первый экран: анимация из дизайна. Данные примерные, об этом сказано под картинкой.
import {$, $$, esc, I, N, M, css, calm, pic, logo, plat, un, dueT, dueC, dm, hm} from './core.js';
const day=(n,h=10)=>{const d=new Date();d.setDate(d.getDate()+n);d.setHours(h,0,0,0);return d};
export const PL={gz:plat('goszakup'),sk:plat('samruk'),mw:plat('mitwork'),om:plat('omarket')};
export const TAX=3,DOCS=['Ценовое предложение','Техническая спецификация','Справка об отсутствии задолженности','Обеспечение заявки','Сертификат соответствия','Доверенность'];
const ex=(n,c,pl,sum,q,buy,st,due)=>({n,c,pl:PL[pl],sum,q,u:'шт.',buy,st,due});
export const EX=[ex('Стол ученический двухместный','Отдел образования','gz',1920000,60,24500,140,day(6,12)),ex('Картридж для принтера HP M404','Сервисная компания','sk',1040000,80,11200,260,day(1,15)),ex('Кресло офисное, ткань','Центр обслуживания населения','gz',1680000,40,33900,45,day(5,16)),ex('Папка-регистратор 75 мм','Областной архив','om',575000,500,890,2100,day(8,18))];
export const wCalc=(l,p=l.sum)=>{const cost=l.buy*l.q,k=1-TAX/100,profit=p*k-cost;return{o:l,cost,p,profit,mar:profit/p*100,zero:cost/k}};
export const mark36='<svg viewBox="0 0 36 36" aria-hidden="true"><path d="M31 4 18.200 32l-4.300-10.300z" fill="#1ca88a"/><path class="mk2" d="M4 16.800l9.900 4.900L18.200 32z"/></svg>';
const SW=[6.1,11.3],SEND=18;
export const sceneHTML=()=>{const l=EX[0],s=wCalc(l,l.sum),ls=EX;
 const bar=t=>`<div class="sc-bar">${mark36}<span class="sc-q">${I('find')}${t}</span><i class="sc-a">ПС</i></div>`;
 const row=x=>`<li>${pic(x.n,x.pl)}<span><b>${esc(x.n)}</b><small class="${dueC(x)}">${dueT(x)}</small></span><b class="num green">+${M(wCalc(x,x.sum).profit)}</b></li>`;
 const lt=`<div class="sc-lt">${pic(l.n,l.pl)}<span><b>${esc(l.n)}</b><small>${esc(l.c)}</small></span></div>`;
 return`<div class="sc" role="img" aria-label="Как выглядит TenderScout: подходящие лоты, расчёт прибыли и документы для заявки"><div class="sc-in" aria-hidden="true"><div class="sc-bg"></div>
 <div class="sc-rot"><svg class="sc-fr" viewBox="0 0 460 412"><defs><linearGradient id="scg" x1="1" y1="0" x2="0" y2="1"><stop stop-color="#1ca88a"/><stop class="scf" offset="1"/></linearGradient></defs><rect x="3" y="3" width="454" height="406" rx="31" pathLength="1"/></svg>
 <div class="sc-win"><div class="sc-scrs"><div class="scr">${bar('Мебель')}<h4>Вам подходят 9 лотов</h4><ul>${ls.map(row).join('')}</ul></div>
 <div class="scr">${bar('Стол ученический')}${lt}<div class="sc-st"><i data-css="flex:${s.cost}"></i><i data-css="flex:${l.sum*TAX/100}"></i><i data-css="flex:${s.profit}"></i></div><dl><dt>Сумма лота</dt><dd class="num">${M(l.sum)}</dd><dt>Закупка, ${un(l.q,l.u)}</dt><dd class="num">−${M(s.cost)}</dd><dt>Налог ${N(TAX)}%</dt><dd class="num">−${M(l.sum*TAX/100)}</dd><dt>Останется вам</dt><dd class="num green">${M(s.profit)}</dd></dl></div>
 <div class="scr">${bar('Стол ученический')}${lt}<h4>Документы для заявки</h4><ul class="vt">${DOCS.slice(0,5).map(d=>`<li><i><em>${I('ok')}</em></i><span>${d}</span></li>`).join('')}</ul></div></div></div>
 <div class="scc" data-s="0" data-css="left:-132px;top:150px;--z:95px"><small>Товар на складе</small><b>${s.o.st} шт.</b><small>Нужно ${l.q}, хватает</small></div>
 <div class="scc rw" data-s="0" data-css="right:-92px;top:-20px;--z:70px">${logo(PL.gz)}<span><b>Новый лот</b><small>Госзакупки</small></span></div>
 <div class="scc" data-s="0" data-css="right:-66px;bottom:-44px;--z:125px"><small>До конца подачи</small><b>${dueT(l)}</b><small>${dm(l.due)}, ${hm(l.due)}</small></div>
 <div class="scc gn" data-s="1" data-css="right:-84px;top:-46px;--z:115px"><small>Прибыль</small><b class="num" id="sc-p"></b><small>Маржа ${N(s.mar)}%</small></div>
 <div class="scc" data-s="1" data-css="left:-104px;top:338px;--z:85px"><small>Чем ниже цена, тем меньше прибыль</small><svg class="sc-ch" viewBox="0 0 170 70"><path d="M0 58.500h170" class="ax"/><path d="M6 58 58 44 112 27 162 9" class="ln" pathLength="1"/><circle cx="162" cy="9" r="5"/></svg></div>
 <div class="scc" data-s="1" data-css="right:-56px;bottom:-30px;--z:60px"><small>В ноль при цене</small><b class="num">${M(Math.ceil(s.zero))}</b></div>
 <div class="scc" data-s="2" data-css="left:-100px;bottom:-34px;--z:100px"><small>Документы</small><b>Готово <span id="sc-d"></span> из 5</b><div class="prog"><i></i></div></div>
 <div class="scc rw" data-s="2" data-css="right:-104px;top:-24px;--z:75px"><i class="sc-bl">${I('bell')}</i><span><b>Осталось 6 дней</b><small>Напомним заранее</small></span></div>
 <div class="scc rw gn" data-s="2" data-css="right:-50px;bottom:28px;--z:125px"><i class="sc-ok">${I('ok')}</i><span><b>Можно подавать</b><small>Всё собрано</small></span></div></div></div>
 <button class="ico sc-pz" data-pz></button></div>`};
let scn=null;
export const sceneStop=()=>{scn?.stop();scn=null};
export const sceneToggle=()=>scn?.toggle();
export const scene=(once)=>{scn?.stop();const site=$('#site');css(site);const el=$('.sc',site);if(!el)return scn=null;const all=[],q=(s,p=el)=>$(s,p),l=EX[0],s=wCalc(l,l.sum);
 // шаги: [секунда, свойства, плавность до следующего шага]
 const K=(e,st)=>{const f=st.map(([t,p,z])=>({...p,offset:t/SEND,...z&&{easing:z}}));if(f[0].offset)f.unshift({...st[0][1],offset:0});if(f.at(-1).offset<1)f.push({...st.at(-1)[1],offset:1});all.push(e.animate(f,{duration:SEND*1e3,iterations:Infinity}))};
 const oI='cubic-bezier(.55,0,.9,.5)',oO='cubic-bezier(.15,.7,.25,1)',pop='cubic-bezier(.2,1.45,.4,1)',rnd=(i,k)=>{const x=Math.sin(i*127.1+k*311.7)*43758.5;return x-Math.floor(x)};
 // фон: полосы, квадраты, стрелка логотипа из точек
 const bg=q('.sc-bg');const add=(c,css)=>{const d=document.createElement('i');d.className=c;d.style.cssText=css;bg.append(d);return d};
 K(add('sc-dt','left:210px;top:0;width:400px;height:110px'),[[.3,{opacity:0}],[1.2,{opacity:1}],[16.9,{opacity:1}],[17.5,{opacity:0}]]);
 [[60,30,460],[92,8,620],[128,14,540],[176,5,700],[214,20,480],[262,8,640],[318,14,520],[372,6,680],[418,18,430],[470,6,560]].forEach(([y,h,w],i)=>{const a=.25+rnd(i,1)*.6;K(add('sc-ln',`right:${-20-rnd(i,2)*50}px;top:${y}px;height:${h}px;width:${w}px`),[[a,{transform:'scaleX(0)'},oO],[a+1,{transform:'scaleX(1)'}],[5.8,{transform:'translateX(-26px)'},oI],[6.1,{transform:'translateX(0) scaleX(.35)'},oO],[7,{transform:'scaleX(1)'}],[11,{transform:'translateX(-26px)'},oI],[11.3,{transform:'translateX(0) scaleX(.35)'},oO],[12.2,{transform:'scaleX(1)'}],[16.8,{transform:'translateX(-26px)'},oI],[17.4,{transform:'scaleX(0)'}]])});
 [[0,1,2],[1,0,1],[1,1,0],[2,1,1],[0,2,0],[1,2,2],[-1,2,1],[2,0,0],[11,8,1],[12,8,2],[11,9,0],[12,9,1],[13,9,2],[12,10,0],[13,8,0]].forEach(([x,y,c],i)=>{const r=rnd(i,3),fr={opacity:0,scale:'.15',translate:`${(rnd(i,4)-.5)*260}px ${(rnd(i,5)-.5)*220}px`},on={opacity:1,scale:'1',translate:'0 0'},off={opacity:0,scale:'.2',translate:`${(rnd(i,6)-.5)*70}px ${(rnd(i,7)-.5)*70}px`};
  K(add('sc-sq q'+c,`left:${14+x*46}px;top:${36+y*46}px`),[[.25+r*.35,fr,oO],[1.2+r*.4,on],[5.6+r*.25,on,oI],[6.1,off],[6.8+r,off,oO],[7.4+r,on],[10.8+r*.25,on,oI],[11.3,off],[12+r,off,oO],[12.6+r,on],[16.5+r*.3,on,oI],[17.4,fr]])});
 const inT=(x,y,a)=>{const d=(p,r)=>(x-r[0])*(p[1]-r[1])-(p[0]-r[0])*(y-r[1]),s=[d(a[0],a[1]),d(a[1],a[2]),d(a[2],a[0])];return s.every(v=>v>=0)||s.every(v=>v<=0)},k=11.5,T1=[[31,4],[18.2,32],[13.9,21.7]],T2=[[4,16.8],[13.9,21.7],[18.2,32]],P=Array.from({length:12},()=>['','']);let n=0;
 for(let y=4;y<32;y+=.95)for(let x=4+(Math.round((y-4)/.95)%2)*.475;x<32;x+=.95){const a=inT(x,y,T1),b=!a&&inT(x,y,T2);if(!a&&!b)continue;const r=(a?2.6+(32-y)/28*2.6:2.4+(x-4)/14*2.2).toFixed(1);P[n++%12][+b]+=`<circle cx="${(x*k).toFixed(1)}" cy="${(y*k).toFixed(1)}" r="${r}"/>`}
 const nd=document.createElement('div');nd.className='sc-nd';nd.innerHTML=`<svg viewBox="0 0 414 414">${P.map(p=>`<g><g class="d1">${p[0]}</g><g class="d2">${p[1]}</g></g>`).join('')}</svg>`;bg.append(nd);
 [...nd.firstChild.children].forEach((g,i)=>{const r=rnd(i,8),fr={opacity:0,transform:`translate(${-60-r*130}px,${70+rnd(i,9)*130}px)`},on={opacity:1,transform:'translate(0,0)'},aw={opacity:0,transform:`translate(${(rnd(i,10)-.5)*90}px,${40+r*70}px)`};K(g,[[.35+r*.3,fr,oO],[1.5+r*.3,on],[4.9+r*.4,on,oI],[5.9,aw],[15.4+r*.2,fr,oO],[16.2+r*.2,on],[16.7,on,oI],[17.4,aw]])});
 // поворот всей сцены: за четверть оборота экран подменяется
 const Y=d=>({transform:`rotateX(3deg) rotateY(${d}deg)`}),rot=q('.sc-rot');
 K(rot,[[1,Y(-15)],[5.7,Y(9),oI],[6.1,Y(90)],[6.1001,Y(-90),oO],[6.75,Y(-12)],[10.9,Y(9),oI],[11.3,Y(90)],[11.3001,Y(-90),oO],[11.95,Y(-12)],[16.6,Y(8),oI],[17.4,Y(20)]]);
 K(rot,[[16.7,{translate:'0 0'},oI],[17.4,{translate:'0 640px'}],[17.6,{translate:'0 640px'}],[17.6001,{translate:'0 0'}]]);
 K(q('.sc-fr rect'),[[.5,{strokeDashoffset:1,opacity:1},'ease-in-out'],[1.5,{strokeDashoffset:0,opacity:1}],[17.4,{strokeDashoffset:0,opacity:1}],[17.4001,{strokeDashoffset:1,opacity:0}]]);
 K(q('.sc-win'),[[1.1,{clipPath:'inset(100% 0 0 0 round 24px)'},oO],[1.75,{clipPath:'inset(0% 0 0 0 round 24px)'}],[17.4,{clipPath:'inset(0% 0 0 0 round 24px)'}],[17.4001,{clipPath:'inset(100% 0 0 0 round 24px)'}]]);
 K(q('.sc-scrs'),[[1.1,{translate:'0 200px'},oO],[1.75,{translate:'0 0'}]]);
 const show=[[0,SW[0]],[SW[0],SW[1]],[SW[1],SEND]],vis=(e,a,b)=>K(e,[...a?[[a,{opacity:0}],[a+.0001,{opacity:1}]]:[[0,{opacity:1}]],...b<SEND?[[b,{opacity:1}],[b+.0001,{opacity:0}]]:[]]);
 $$('.scr',el).forEach((e,i)=>vis(e,...show[i]));
 const h={opacity:0,scale:'.6'},o={opacity:1,scale:'1'};
 $$('.scc',el).forEach((e,i)=>{const c=+e.dataset.s,j=i%3,at=c?SW[c-1]+(j<2?0:1):1.75+j*.35,end=c<2?SW[c]:16.3+j*.12;K(e,[[at,h,pop],[at+(c&&j<2?.0001:.45),o],[end,o,c<2?undefined:oI],[end+(c<2?.0001:.25),h]])});
 $$('.scr:first-child li',el).forEach((e,i)=>K(e,[[1.5+i*.12,{opacity:0,translate:'0 26px'},oO],[2.1+i*.12,{opacity:1,translate:'0 0'}]]));
 $$('.sc-st i',el).forEach((e,i)=>K(e,[[6.4+i*.25,{transform:'scaleX(0)'},oO],[7+i*.25,{transform:'scaleX(1)'}]]));
 K(q('.sc-ch .ln'),[[6.7,{strokeDashoffset:1},'ease-in-out'],[8.1,{strokeDashoffset:0}]]);K(q('.sc-ch circle'),[[8,{opacity:0,scale:'0'},pop],[8.35,{opacity:1,scale:'1'}]]);
 $$('.vt em',q('.scr:nth-child(3)')).forEach((e,i)=>K(e,[[12+i*.4,{opacity:0,scale:'.2'},pop],[12.3+i*.4,{opacity:1,scale:'1'}]]));
 K(q('.scc .prog i'),[[12,{transform:'scaleX(0)'},'steps(5,jump-start)'],[14,{transform:'scaleX(1)'}]]);
 // последняя карточка третьего экрана ждёт, пока соберутся документы
 const fin=$$('.scc',el)[8];fin.getAnimations().forEach(a=>{a.cancel();all.splice(all.indexOf(a),1)});K(fin,[[14.1,h,pop],[14.55,o],[16.5,o,oI],[16.75,h]]);
 const at=()=>(all[0].currentTime/1e3)%SEND,txt=(e,t)=>{if(e.textContent!==t)e.textContent=t};let id=0,man=false,seen=true;
 const draw=()=>{const t=at(),p=1-(1-Math.max(0,Math.min(1,(t-6.4)/1.6)))**3;txt($('#sc-p'),'+'+M(Math.round(s.profit*p)));txt($('#sc-d'),String(Math.max(0,Math.min(5,Math.floor((t-12)/.4)+1))));if(once&&t>=4.2){all.forEach(a=>{a.pause();a.currentTime=4200});man=true;lab();return}if(el.isConnected)id=requestAnimationFrame(draw)};
 const lab=()=>{const b=q('[data-pz]');b.innerHTML=`<svg class="i" viewBox="0 0 24 24"><path d="${man?'M8 5.500v13l10.500-6.500z':'M9 6v12M15 6v12'}"/></svg>`;b.setAttribute('aria-label',man?'Запустить анимацию':'Остановить анимацию')};
 const sync=()=>{cancelAnimationFrame(id);const run=!man&&seen;all.forEach(a=>run?a.play():a.pause());if(run)draw()};
 const io=new IntersectionObserver(e=>{seen=e.at(-1).isIntersecting;sync()},{root:site}),fit=()=>el.style.setProperty('--k',el.clientWidth/640),ro=new ResizeObserver(fit);fit();io.observe(el);ro.observe(el);
 const seek=t=>{man=true;all.forEach(a=>{a.pause();a.currentTime=t*1e3});cancelAnimationFrame(id);const c=once;once=false;draw();cancelAnimationFrame(id);once=c;lab()};
 scn={toggle(){man=!man;once=false;lab();sync()},seek,stop(){cancelAnimationFrame(id);io.disconnect();ro.disconnect();all.forEach(a=>a.cancel())}};
 if(once)q('[data-pz]').hidden=true;if(calm.matches)seek(4.2);else{lab();sync()}};
