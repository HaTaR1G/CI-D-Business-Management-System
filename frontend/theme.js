'use strict';
const themeStorageKey='cid-boq-theme';
try{document.documentElement.dataset.theme=localStorage.getItem(themeStorageKey)==='dark'?'dark':'light'}
catch{document.documentElement.dataset.theme='light'}

document.addEventListener('DOMContentLoaded',()=>{
  const switcher=document.getElementById('themeToggle');
  if(!switcher)return;
  function paint(){
    const dark=document.documentElement.dataset.theme==='dark';
    const text=dark?wording('ใช้ธีมสว่าง','Switch to light theme'):wording('ใช้ธีมมืด','Switch to dark theme');
    switcher.title=text;
    switcher.setAttribute('aria-label',text);
    switcher.setAttribute('aria-pressed',String(dark));
    switcher.dataset.icon=dark?'sun':'moon';
  }
  switcher.onclick=()=>{
    const next=document.documentElement.dataset.theme==='dark'?'light':'dark';
    document.documentElement.dataset.theme=next;
    document.querySelector('.engineering-drawing canvas')?.dispatchEvent(new Event('redraw'));
    try{localStorage.setItem(themeStorageKey,next)}catch{}
    paint();
  };
  document.addEventListener('languagechange',paint);
  paint();
});
