// До первой отрисовки: тёмная тема без вспышки. TS_UI говорит старому слою логики, что экраны рисует новый интерфейс.
window.TS_UI = true;
try { if (localStorage.getItem('tenderscout-theme') === 'dark') document.documentElement.classList.add('dark'); } catch (e) {}
