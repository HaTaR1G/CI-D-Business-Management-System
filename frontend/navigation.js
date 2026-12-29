'use strict';
let navTarget='editor';
const navIcons={
  dashboard:'M3 4h7v7H3z M14 4h7v4h-7z M14 12h7v8h-7z M3 15h7v5H3z',
  projects:'M3 6h7l2 3h9v12H3z M7 13h10 M7 17h6',
  materials:'M8 3h8v8H8z M3 13h8v8H3z M13 13h8v8h-8z',
  finance:'M3 4h18v16H3z M7 16v-3 M12 16V8 M17 16v-6',
  tracking:'M4 3h12v8 M4 3v18h7 M8 7h5 M8 11h2 M22 16a5 5 0 1 1-10 0 5 5 0 0 1 10 0 M15 16l1 1 3-3',
  history:'M4 11a8 8 0 1 1 2 7 M4 5v6h6 M12 8v5l4 2',
  customers:'M3 20h18 M5 20V8l7-4 7 4v12 M9 10h.1 M15 10h.1 M9 14h.1 M15 14h.1 M11 20v-3h2v3',
  employees:'M3 7h18v14H3z M8 7V4h8v3 M3 12h18 M10 12v2h4v-2',
  payroll:'M3 6h18v15H3z M7 3v6 M17 3v6 M3 11h18 M8 16l2 2 5-5',
  drafts:'M11 21H5V3h9l5 5v2 M14 3v5h5 M14 21v-3l5-5 3 3-5 5z',
  users:'M8 13a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-6 7v-2a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v2m2-15a4 4 0 0 1 0 8m2 2a4 4 0 0 1 4 4v1',
  recycle:'M4 6h16 M9 6V3h6v3 M6 6l1 15h10l1-15 M10 10v7 M14 10v7',
  settings:'M4 7h16 M4 17h16 M9 4v6 M15 14v6',
  audit:'M9 6h12 M9 12h12 M9 18h12 M4 6h.1 M4 12h.1 M4 18h.1',
  system:'M3 5h18v12H3z M8 21h8 M12 17v4 M7 12l3-3 3 3 4-4',
  area:'M12 3v2 M14 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M11 9 5 21 M13 9l6 12 M4 13a11 11 0 0 0 16 0',
  quotation:'M5 3h10l4 4v14H5z M14 3v5h5 M9 12h2v2l-2 2 M14 12h2v2l-2 2',
  detail:'M5 3h10l4 4v14H5z M14 3v5h5 M8 11h.1 M11 11h5 M8 14h.1 M11 14h5 M8 17h.1 M11 17h5',
  billing:'M3 7h18v13H3z M6 4h12 M3 11h18 M15 14h6v3h-6z',
  tax:'M5 21V3l3 2 4-2 4 2 3-2v18l-3-2-4 2-4-2z M9 15l6-6 M9 9h.2 M14.8 15h.2',
  inspection:'M10 19H4V4h4m8 0h3v5 M8 2h8v5H8z M19 15a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M18 18l4 4',
  receipt:'M6 2h12v20l-3-2-3 2-3-2-3 2z M9 7h6 M9 11h6 M9 15h3',
  purchaseOrder:'M2 3h3l3 12h11l3-9H6 M10 20a1 1 0 1 1-2 0 1 1 0 0 1 2 0 M19 20a1 1 0 1 1-2 0 1 1 0 0 1 2 0',
  workDelivery:'M4 4h4m8 0h4v17H4V4 M8 2h8v5H8z M8 14l3 3 5-6',
  document:'M6 3h8l4 4v14H6z M14 3v5h4 M9 12h6 M9 16h6'
};
function navIcon(button){
 if(button.querySelector(':scope > .nav-icon'))return;
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('viewBox','0 0 24 24');svg.classList.add('nav-icon');svg.setAttribute('aria-hidden','true');
 const path=document.createElementNS(svg.namespaceURI,'path');
 path.setAttribute('d',navIcons[button.dataset.view]||navIcons.document);
 path.setAttribute('fill','none');path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','1.65');
 path.setAttribute('stroke-linecap','round');path.setAttribute('stroke-linejoin','round');
 svg.append(path);button.prepend(svg);
}
function selectNav(target){
 navTarget=target;
 const nav=el('sideNav');
 let active;
 for(const button of nav.querySelectorAll('button')){
  const selected=button.dataset.view===(target==='editor'?data.docType:target);
  button.classList.toggle('selected',selected);
  if(selected){button.setAttribute('aria-current','page');active=button}
  else button.removeAttribute('aria-current');
 }
 if(active&&nav.scrollWidth>nav.clientWidth){
  const button=active.getBoundingClientRect(),menu=nav.getBoundingClientRect();
  if(button.left<menu.left||button.right>menu.right)nav.scrollLeft+=button.left-menu.left-8;
 }
}
function closeArchive(){
 document.body.classList.remove('archive-view');el('archive').hidden=true;
 if(navTarget==='history')selectNav('editor');
}
function openArchive(){
 exitWorkspace();document.body.classList.remove('preview');document.body.classList.add('archive-view');
 el('archive').hidden=false;selectNav('history');
}
el('useSignature').onchange=()=>{data.signatureMode=el('useSignature').checked?'chatchay':'manual';save()};
const detailKeys={size:'ขนาด',insulation:'ชนิดฉนวน',insulationThickness:'ความหนาฉนวน (มม.)',jacket:'วัสดุหุ้ม',jacketThickness:'ความหนาวัสดุหุ้ม (มม.)'};
function refreshDetail(){
 el('detailFields').hidden=data.docType!=='detail';
 const list=el('detailRows');list.replaceChildren();
 if(data.docType!=='detail')return;
 data.items.forEach((item,index)=>{
  const section=document.createElement('fieldset'),legend=document.createElement('legend');
  legend.textContent=(index+1)+' · '+(item.name||wording('รายการงาน','Work item'));section.append(legend);
  for(const [key,label] of Object.entries(detailKeys)){
   const field=document.createElement('label');field.textContent=t(label);
   const input=document.createElement('input');input.value=item[key]||'';
   input.oninput=()=>{item[key]=input.value;save()};field.append(input);section.append(field);
  }
  list.append(section);
 });
}
const baseRender=render;
render=function(){baseRender();refreshDetail();paintNav()};
function paintNav(){
 const nav=el('sideNav');nav.replaceChildren();
 for(const [kind,names] of availableForms()){
  const button=document.createElement('button');button.textContent=wording(...names);
  button.dataset.view=kind;
  if(kind==='quotation')button.dataset.sectionStart='';
  navIcon(button);
  button.onclick=()=>{exitWorkspace();closeArchive();el('docType').value=kind;el('docType').dispatchEvent(new Event('input'))};
  nav.append(button);
 }
 const history=document.createElement('button');history.dataset.view='history';history.textContent=wording('ประวัติเอกสาร','Document history');history.onclick=()=>el('library').click();nav.append(history);
 history.dataset.sectionStart='';navIcon(history);
 selectNav(navTarget);
}
paintNav();refreshDetail();
window.addEventListener('resize',()=>selectNav(navTarget),{passive:true});

