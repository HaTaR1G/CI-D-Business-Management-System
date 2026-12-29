
'use strict';
const el=id=>document.getElementById(id);
let key='thai-boq-v1';
const protectedLocalValues=new Set();
const uuidPattern=/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
function readLocal(key){
  try{return localStorage.getItem(key)}catch{return null}
}
function writeLocal(key,value){
  if(protectedLocalValues.has(key))return false;
  try{localStorage.setItem(key,value);return true}catch{return false}
}
function removeLocal(key){
  if(protectedLocalValues.has(key))return;
  try{localStorage.removeItem(key)}catch{}
}
function readLocalJSON(key,valid){
  const raw=readLocal(key);
  if(raw===null)return null;
  try{
    const value=JSON.parse(raw);
    if(valid(value))return value;
  }catch{}
  if(writeLocal(key+'-recovery-'+crypto.randomUUID(),raw))removeLocal(key);
  else protectedLocalValues.add(key);
  return null;
}
const blank=()=>({name:'',unit:'',qty:'',material:'',labor:''});
const now=new Date();
const today=[now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
let preparerName='';
function withPreparer(doc){return {...extraDefaults,...doc,author:doc.author??preparerName,signatureMode:doc.signatureMode||'manual'}}
function newDocument(){return withPreparer({project:'',date:today,vat:'7',discount:'',quoteNo:'',recipient:'ฝ่ายจัดซื้อ',customer:'',vendor:'',address:'',contact:'',subject:'เสนอราคา',buyer:'',validity:'15 วันนับจากวันที่ในใบเสนอราคา',delivery:'2 สัปดาห์หลังได้รับใบสั่งซื้อ',payment:'เครดิต 30 วัน หลังส่งมอบสินค้า',items:[blank()]})}
let data=newDocument();
let storageWarning='';
const fields=Object.keys(data).filter(id=>document.getElementById(id) && id!=='items' && id!=='signatureMode');
const defaultFields=['recipient','subject','validity','delivery','payment'];
function displayField(id){return defaultFields.includes(id)?t(data[id]):data[id]}
for(const id of fields)el(id).value=displayField(id);
function scaled(value,places){
  const [whole,fraction='']=String(value||'0').split('.');
  return BigInt(whole||'0')*10n**BigInt(places)+BigInt(fraction.padEnd(places,'0')||'0');
}
function money(cents){return (cents/100n).toLocaleString('th-TH')+'.'+String(cents%100n).padStart(2,'0')}
function printAmount(cents){return '<td class="num document-amount"><span>'+money(cents)+'</span></td>'}
function rowCost(item){
  const qty=scaled(item.qty,3);
  return ['material','labor'].map(k=>(qty*scaled(item[k],2)+500n)/1000n);
}
function saleRate(item){return item.sale?scaled(item.sale,2):scaled(item.material,2)+scaled(item.labor,2)}
function saleAmount(item){return (saleRate(item)*scaled(item.qty,3)+500n)/1000n}
function validate(input){
  if(input.type!=='number')return;
  const places=input.dataset.key==='qty'?3:2;
  const allowed=places===3?/^\d*(?:\.\d{0,3})?$/:/^\d*(?:\.\d{0,2})?$/;
  input.setCustomValidity(allowed.test(input.value)?'':wording('กรอกจำนวนทศนิยมไม่เกิน ','Maximum decimal places: ')+places);
}
function calculate(){
  let materials=0n,labor=0n,base=0n,valid=true;
  [...el('rows').rows].forEach((row,i)=>{
    const ok=!row.querySelector(':invalid');
    const [m,l]=ok?rowCost(data.items[i]):[0n,0n];
    const sales=ok?saleAmount(data.items[i]):0n;
    base+=sales;row.querySelector('output').textContent=ok?money(sales):'—';
    valid=valid&&ok;materials+=m;labor+=l;
  });
  const disc=el('discount');validate(disc);
  const discount=disc.validity.valid?scaled(data.discount,2):0n;
  if(discount>base)disc.setCustomValidity(t('ส่วนลดเกินยอดขาย'));
  const net=base-discount;
  const taxValid=el('vat').validity.valid;
  const tax=taxValid?(net*scaled(data.vat,2)+5000n)/10000n:0n;
  for(const [id,value] of Object.entries({material:materials,labor,subtotal:base,net,tax,grand:net+tax})){
    el(id).textContent=valid&&(!['net','tax','grand'].includes(id)||disc.validity.valid)&&(!['tax','grand'].includes(id)||taxValid)?money(value):'—';
  }
  el('itemCount').textContent=data.items.filter(item=>['name','qty','sale','material','labor','unit','quotationRef','taxRef'].some(k=>item[k])).length;
  el('costSummary').textContent=valid?money(materials+labor):'—';
  const profit=net-materials-labor;
  el('profit').textContent=valid&&disc.validity.valid?(profit<0n?'−':'')+money(profit<0n?-profit:profit):'—';
  el('grandSummary').textContent=el('grand').textContent;
}
function invalidDocumentControl(){
  return Array.from(document.querySelectorAll('main > :is(.card,.lower) :is(input,select,textarea):invalid'))
    .find(field=>!field.closest('[hidden]'));
}
// Names the field that keeps the draft from syncing, which may be out of view.
function draftProblem(field){
  const name=field.getAttribute('aria-label')||field.labels?.[0]?.firstChild?.textContent.trim();
  return wording('ร่างยังไม่ซิงก์ ตรวจช่อง','Draft not synced. Check')+(name?' “'+name+'”':'');
}
function reportDocumentError(){
  const invalid=invalidDocumentControl();
  if(!invalid)return false;
  const section=invalid.closest('details');
  if(section)section.open=true;
  invalid.reportValidity();
  return true;
}
function save(){
  calculate();
  const invalid=invalidDocumentControl(),status=el('status');
  const corrected=status.hasAttribute('data-invalid')&&!invalid;
  status.toggleAttribute('data-invalid',Boolean(invalid));
  if(invalid){
    const field=invalid.getAttribute('aria-label')||invalid.labels?.[0]?.textContent.trim();
    status.textContent=field
      ?wording('ตรวจสอบช่อง ','Review ')+field+' · '+invalid.validationMessage
      :invalid.validationMessage;
    el('syncStatus').textContent=draftProblem(invalid);
    return;
  }
  status.textContent=writeLocal(key,JSON.stringify(data))
    ?t('บันทึกฉบับร่างในเบราว์เซอร์นี้แล้ว')
    :t('บันทึกฉบับร่างไม่ได้ กรุณาพิมพ์หรือบันทึก PDF เพื่อเก็บสำเนา');
  if(corrected)el('syncStatus').textContent=wording('รอซิงก์ฉบับร่าง','Draft waiting to sync');
}
function render(){
  refreshForm();
  el('useSignature').checked=data.signatureMode==='chatchay';
  const body=el('rows');body.replaceChildren();
  data.items.forEach((item,i)=>{
    const row=body.insertRow();row.insertCell().textContent=i+1;
    for(const [field,label] of Object.entries({group:'กลุ่มสินค้า',name:'รายการงาน',unit:'หน่วย',qty:'ปริมาณ',material:'ค่าวัสดุต่อหน่วย',labor:'ค่าแรงต่อหน่วย',sale:'ราคาขายต่อหน่วย'})){
      const cell=row.insertCell(),input=document.createElement(field==='name'?'textarea':'input');
      if(field==='name')input.rows=2;
      input.dataset.key=field;input.setAttribute('aria-label',t(label)+wording(' รายการ ',' item ')+(i+1));
      if(['qty','material','labor','sale'].includes(field)){
        cell.className='num';input.type='number';input.min='0';input.max='999999999';input.step=field==='qty'?'.001':'.01';input.placeholder='0';
      }else input.placeholder=t(label);
      if(field==='sale')input.placeholder=t('อัตโนมัติ');
      input.value=item[field]||'';validate(input);cell.append(input);
      input.oninput=()=>{item[field]=input.value;validate(input);save()};
    }
    const total=row.insertCell();total.className='num';total.append(document.createElement('output'));
    for(const [key,pair] of Object.entries({...inspectionFields,...deliveryFields})){
      const cell=row.insertCell();cell.hidden=data.docType!==(key in deliveryFields?'workDelivery':'inspection');
      const input=document.createElement('input');input.value=item[key]||'';
      input.maxLength=180;input.dataset.labelTh=pair[0];input.dataset.labelEn=pair[1];
      input.setAttribute('aria-label',wording(...pair)+' '+(i+1));
      input.oninput=()=>{item[key]=input.value;save()};cell.append(input);
    }
    const del=document.createElement('button');del.dataset.rowAction='trash';del.textContent=wording('ลบ','Delete');del.className='danger-action';del.setAttribute('aria-label',wording('ลบรายการ ','Delete item ')+(i+1));
    del.onclick=()=>{if(Object.values(item).some(Boolean)&&!confirm(wording('ลบรายการที่ ','Delete item ')+(i+1)+'?'))return;data.items.splice(i,1);render();save()};
    const copy=document.createElement('button');
    copy.dataset.rowAction='copy';copy.textContent=wording('คัดลอก','Copy');copy.title=t('คัดลอกบรรทัด');
    copy.setAttribute('aria-label',copy.title+' '+(i+1));
    copy.onclick=()=>{data.items.splice(i+1,0,{...item});render();save();body.rows[i+1].querySelector('[data-key=name]').focus()};
    const actions=document.createElement('div');actions.className='compact-actions';actions.append(copy,del);
    row.insertCell().append(actions);
  });
  calculate();
}
for(const id of fields)el(id).oninput=()=>{data[id]=el(id).value;validate(el(id));save()};
el('docType').oninput=()=>{
  const previous=data.docType,next=el('docType').value;
  if(vendorForm(previous)!==vendorForm(next)&&typeof switchParty==='function'){
    el('docType').value=previous;switchParty(next);return;
  }
  data.docType=next;
  const sourceNumber=previous!==data.docType?data.quoteNo:'';
  if(previous!==data.docType && data.quoteNo){
    if(data.docType==='workDelivery'){
      const ref=previous==='tax'?'taxRef':['quotation','detail'].includes(previous)?'quotationRef':null;
      if(ref)for(const item of data.items)if(Object.values(item).some(Boolean)&&!item[ref])item[ref]=data.quoteNo;
    }
    data.reference=data.quoteNo;data.quoteNo='';el('reference').value=data.reference;el('quoteNo').value='';
  }
  if(previous!==data.docType && data.archiveId){data.sourceId=data.archiveId;delete data.archiveId;delete data.editionBase}
  if(previous!==data.docType){
    if(typeof openedArchive!=='undefined')openedArchive=null;
    el('serverStatus').textContent=sourceNumber
      ?wording('ร่างเอกสารอ้างอิง ','Draft referencing ')+sourceNumber:'';
    defaultOrientation();
  }
  render();save();
};
el('add').onclick=()=>{data.items.push(blank());render();save();el('rows').lastElementChild.querySelector('input').focus()};
validate(el('vat'));render();el('status').textContent=t(storageWarning||'ฉบับร่างจะบันทึกในเบราว์เซอร์นี้เมื่อแก้ไข');
function bahtWords(cents){
  const names=['','หนึ่ง','สอง','สาม','สี่','ห้า','หก','เจ็ด','แปด','เก้า'];
  const units=['','สิบ','ร้อย','พัน','หมื่น','แสน'];
  function words(n,hasMillions=false){
    if(n>=1000000n)return words(n/1000000n)+'ล้าน'+words(n%1000000n,true);
    return String(n).split('').map((ch,i,arr)=>{
      const d=Number(ch),pos=arr.length-i-1;
      if(!d)return '';
      if(pos===1&&d<=2)return d===1?'สิบ':'ยี่สิบ';
      if(pos===0&&d===1&&(i||hasMillions))return 'เอ็ด';
      return names[d]+units[pos];
    }).join('');
  }
  const baht=cents/100n,satang=cents%100n;
  return (baht||!satang?(words(baht)||'ศูนย์')+'บาท':'')+(satang?words(satang)+'สตางค์':'ถ้วน');
}
function escapeText(value){
  return String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
}
function showDocument(internal=false){
  if(reportDocumentError())return;
  if(['tax','receipt'].includes(data.docType)){
    for(const id of data.docType==='tax'?['quoteNo','date','customer','address']:['quoteNo','date','customer']){
      if(!data[id].trim()){
        const input=el(id);
        input.setCustomValidity(data.docType==='tax'
          ?wording('กรอกข้อมูลนี้ก่อนพิมพ์ใบกำกับภาษี','Complete this field before printing a tax invoice.')
          :wording('กรอกข้อมูลนี้ก่อนพิมพ์ใบเสร็จรับเงิน','Complete this field before printing a receipt.'));
        const panel=input.closest('details');if(panel)panel.open=true;
        input.reportValidity();input.setCustomValidity('');return;
      }
    }
  }
  const field=id=>escapeText(displayField(id))||'—';
  const lines=[];
  let base=0n,count=0;
  const columns=internal?8:6;
  for(const item of data.items){
    if(!Object.values(item).some(Boolean))continue;
    if(item.group)lines.push('<tr><td class="group" colspan="'+columns+'">'+escapeText(item.group)+'</td></tr>');
    if(![item.name,item.unit,item.qty,item.sale,item.material,item.labor].some(Boolean))continue;
    const amount=saleAmount(item);
    base+=amount;
    const costs=internal?printAmount(scaled(item.material,2))+printAmount(scaled(item.labor,2)):'';
    lines.push('<tr><td>'+ (++count)+'</td><td>'+escapeText(item.name)+'</td><td class="num">'+escapeText(item.qty||'0')+'</td><td>'+escapeText(item.unit)+'</td>'+costs+printAmount(saleRate(item))+printAmount(amount)+'</tr>');
  }
  const discount=scaled(data.discount,2),net=base-discount;
  const tax=(net*scaled(data.vat,2)+5000n)/10000n;
  const totals=[[wording('ยอดก่อนส่วนลด','Sub total'),base],[wording('ส่วนลด','Discount'),discount],[wording('ยอดหลังส่วนลด','After discount'),net],['VAT '+field('vat')+'%',tax],[wording('ยอดสุทธิ','Grand Total'),net+tax]];
  el('quote').innerHTML=`
    <div class="qhead"><div><b>${wording('บริษัท ชาติชาย อินซูเลชั่น แอนด์ ดัคท์ จำกัด (สำนักงานใหญ่)','Chatchai Insulation &amp; Duct Co., Ltd. (Head Office)')}</b>${wording('<br>Chatchai Insulation &amp; Duct Co., Ltd. (Head Office)','')}<br>${wording('เลขประจำตัวผู้เสียภาษี','Tax ID')} 0000000000000<br>${wording('','')}<br><br></div><div class="qtitle"><b>${internal?wording('ต้นทุน BOQ ภายใน','Internal BOQ'):t('ใบเสนอราคา')}</b>${language==='th'?(internal?'BILL OF QUANTITIES':'QUOTATION'):''}</div></div>
    <div class="qinfo"><div>${wording('เรียน ','Attention: ')}${field('recipient')}<br><b>${field('customer')}</b><br>${field('address')}<br>${wording('โทร. ','Tel. ')}${field('contact')}<br>Vendor · ${field('vendor')}</div><div>Qu. no. · <b>${field('quoteNo')}</b><br>Date · ${field('date')}<br>${wording('เรื่อง ·','Subject ·')} ${field('subject')}<br>${wording('ผู้ขอราคา ·','Requested by ·')} ${field('buyer')}<br>${wording('โครงการ / หน่วยงาน ·','Project ·')} ${field('project')}</div></div>
    <table class="qtable ${internal?'internal':''}"><thead><tr><th>${wording('ลำดับ','Item')}</th><th>${wording('รายการ','Description')}</th><th>${wording('จำนวน','Q’ty')}</th><th>${wording('หน่วย','Unit')}</th>${internal?'<th>'+t('ค่าวัสดุ/หน่วย')+'</th><th>'+t('ค่าแรง/หน่วย')+'</th>':''}<th>${wording('ราคาต่อหน่วย','Unit price')}</th><th>${wording('จำนวนเงิน','Amount')}</th></tr></thead><tbody>${lines.join('')}</tbody></table>
    <div class="closing"><div class="totals">${internal?'<p>'+t('ค่าวัสดุรวม')+'<b>'+el('material').textContent+'</b></p><p>'+t('ค่าแรงรวม')+'<b>'+el('labor').textContent+'</b></p>':''}${totals.map(([title,value])=>'<p><span>'+title+'</span><b>'+money(value)+'</b></p>').join('')}</div><p><b>${language==='th'?bahtWords(net+tax):englishAmount(net+tax)}</b></p>
    </div><footer class="document-footer"><p class="document-terms"><span>${wording('ยืนราคา / Validity','Validity')} · ${field('validity')}</span><span>${wording('ส่งสินค้า / Delivery','Delivery')} · ${field('delivery')}</span><span>${wording('ชำระเงิน / Payment','Payment')} · ${field('payment')}</span></p>
    <div class="bank">${wording('กรุณาโอนเงินเข้าบัญชี บริษัท ชาติชาย อินซูเลชั่น แอนด์ ดัคท์ จำกัด','Account name: Chatchai Insulation &amp; Duct Co., Ltd.')}<br>${wording('รายละเอียดการชำระเงินตามที่บริษัทแจ้ง','Payment details provided by the company')} </div>
    <div class="signatures">
      <section><b>${wording('ผู้มีอำนาจอนุมัติสั่งซื้อ / ลูกค้า','Authorised purchaser / Customer')}</b><span class="signature-space"></span><span>${wording('วันที่ ................................','Date ................................')}</span></section>
      <section><b>${wording('ผู้เสนอราคา','Prepared by')}</b>
      <span class="signature-space" id="preparedSignature"></span>
      <span>${escapeText(displayField('author'))}</span>
      <span>${wording('วันที่','Date')} · ${field('date')}</span></section></div>
    ${internal?'':`<p class="order-confirmation"><span lang="th">กรุณาส่ง fax/E-mail ยืนยันการสั่งซื้อ/สั่งจ้างของท่านกลับมาให้บริษัทเพื่อได้ดำเนินการ</span><br><span lang="en">Please send fax/Email confirmation of order /hire order. return to the company for action</span></p>`}</footer>`;
  configurePrint(internal);
  if(data.docType==='detail'&&!internal)configureDetail();
  completeDocumentDetails(internal);
  if(typeof openedArchive!=='undefined'&&openedArchive?.state==='cancelled'){
    const status=document.createElement('p');status.className='cancelled-document';
    status.textContent=wording('ยกเลิก · ','Cancelled · ')+(openedArchive.reason||'');
    el('quote').querySelector('.qinfo').append(status);
  }
  const cancelled=typeof openedArchive!=='undefined'&&openedArchive?.state==='cancelled';
  el('downloadExcel').disabled=cancelled;
  el('quotePrint').disabled=cancelled;
  for(const section of el('quote').querySelectorAll('.signatures section')){
    const role=section.querySelector('b');
    const company=section.querySelector('.sign-company') || document.createElement('span');
    const space=section.querySelector('.signature-space');
    const date=section.lastElementChild;
    const name=document.createElement('span');
    name.className='signature-person';
    for(let node=space.nextSibling;node && node!==date;node=node.nextSibling){
      name.textContent+=node.textContent.trim();
    }
    section.replaceChildren(role,company,space,name,date);
  }
  if(data.signatureMode==='chatchay')el('preparedSignature').append(el('signerImage').content.cloneNode(true));
  const logo=el('companyLogo').cloneNode();
  logo.removeAttribute('id');
  logo.className='document-logo';
  el('quote').querySelector('.qhead > div').prepend(logo);
  applyIssuer();
  document.body.classList.add('preview');
  paginateQuotation();
  window.scrollTo(0,0);el('back').focus();
}
// Rule each sheet from its last item down to the totals, so the paper reads as one form.
function ruleDocumentSheets(sheets,capacity,table){
  const rowHeight=26,spare=6;
  for(const sheet of sheets){
    const footer=sheet.querySelector(':scope>.document-footer');
    let grid=sheet.querySelector(':scope>.qtable');
    if(!grid){
      grid=table.cloneNode(false);grid.append(table.tHead.cloneNode(true));grid.createTBody();
      sheet.insertBefore(grid,footer);
    }
    const end=footer?footer.offsetTop:sheet.offsetHeight-parseFloat(getComputedStyle(sheet).paddingBottom);
    const free=end-grid.offsetTop-grid.offsetHeight-spare;
    if(free<8)continue;
    const count=Math.max(1,Math.floor(free/rowHeight));
    for(let number=0;number<count;number++){
      const row=grid.tBodies[0].insertRow();
      row.className='blank-row';row.style.height=free/count+'px';row.setAttribute('aria-hidden','true');
      for(let column=0;column<table.tHead.rows[0].cells.length;column++)row.insertCell();
    }
    // A sheet must never grow past the paper, or the printer adds a page.
    while(sheet.offsetHeight>capacity&&grid.tBodies[0].lastElementChild?.className==='blank-row')
      grid.tBodies[0].lastElementChild.remove();
  }
}
// Lay out physical sheets so the terms and signatures occur once, on the final sheet.
function splitDescription(row){
  const col=row.dataset.splittable==='true'?0:1;
  if(row.cells.length<=col)return [row];
  const text=Array.from(row.cells[col].textContent);
  const parts=[];
  let start=0;
  while(start<text.length){
    let end=start,breaks=0;
    while(end<text.length&&end-start<650&&breaks<11){
      if(text[end++]==='\n')breaks++;
    }
    if(end<text.length&&breaks<11){
      let space=end;
      while(space>start+500&&!/\s/.test(text[space-1]))space--;
      if(space>start+500)end=space;
    }
    parts.push(text.slice(start,end).join(''));start=end;
  }
  if(parts.length<2)return [row];
  row.cells[col].textContent=parts[0];
  return [row,...parts.slice(1).map(part=>{
    const next=row.cloneNode(true);next.classList.add('continuation-row');
    for(const cell of next.cells)cell.textContent='';
    next.cells[col].textContent=part;return next;
  })];
}
function fitDocumentAmounts(table){
  const spans=Array.from(table.querySelectorAll('.document-amount span'));
  if(!spans.length)return;
  const style=getComputedStyle(spans[0].parentElement);
  const padding=parseFloat(style.paddingLeft)+parseFloat(style.paddingRight);
  const widths=spans.map(span=>{
    const available=span.parentElement.clientWidth-padding;
    return available/span.getBoundingClientRect().width;
  });
  spans.forEach((span,index)=>{
    if(widths[index]<1)span.style.fontSize=Math.floor(widths[index]*99)+'%';
  });
}
function placeDocumentTotals(summary,footer){
  footer.querySelector('.signatures').before(summary);
  const terms=footer.querySelector('.document-terms');
  if(!terms)return;
  const payment=document.createElement('div');
  payment.className='quotation-payment';
  terms.before(payment);
  payment.append(terms,footer.querySelector('.bank'));
  const details=summary.querySelectorAll('.specification');
  if(details.length){
    const specifications=document.createElement('div');
    specifications.className='quotation-specifications';
    specifications.append(...details);
    payment.before(specifications);
  }
}
function paginateQuotation(){
  const quote=el('quote');
  const [head,info,table,summary,footer]=Array.from(quote.children);
  placeDocumentTotals(summary,footer);
  const rows=Array.from(table.tBodies[0].rows).flatMap(splitDescription);
  table.tBodies[0].replaceChildren();
  quote.replaceChildren();
  function newSheet(){
    const sheet=document.createElement('section');
    sheet.className='quotation-sheet';
    if(quote.childElementCount){
      const label=document.createElement('div');
      label.className='continued-head';
      label.textContent=[head.querySelector('.qtitle b').textContent,data.quoteNo,data.customer].filter(Boolean).join(' · ');
      sheet.append(label);
    }
    quote.append(sheet);
    return sheet;
  }
  let sheet=newSheet();
  const capacity=sheet.offsetHeight;
  sheet.append(head,info,table);
  table.tBodies[0].append(...rows);
  fitDocumentAmounts(table);
  table.tBodies[0].replaceChildren();
  let body=table.tBodies[0];
  for(const row of rows){
    body.append(row);
    if(sheet.offsetHeight>capacity && (body.rows.length>1 || sheet.contains(info))){
      const preceding=row.previousElementSibling;
      const group=preceding?.cells[0].classList.contains('group')&&!row.cells[0].classList.contains('group')
        ? preceding : null;
      if(group&&body.rows.length===2&&!sheet.contains(info))continue;
      row.remove();
      if(group)group.remove();
      if(!body.rows.length)body.closest('table').remove();
      sheet=newSheet();
      const continuation=table.cloneNode(false);
      continuation.append(table.tHead.cloneNode(true));
      body=continuation.createTBody();
      sheet.append(continuation);
      if(group)body.append(group);
      body.append(row);
    }
  }
  sheet.append(footer);
  if(sheet.offsetHeight>capacity){
    sheet=newSheet();
    const closingTable=table.cloneNode(false);
    closingTable.append(table.tHead.cloneNode(true));
    const closingRows=closingTable.createTBody();
    sheet.append(closingTable,footer);
    let closingItems=0;
    while(closingItems<2&&body.rows.length>1){
      const last=body.lastElementChild;
      const previous=last.previousElementSibling;
      const move=previous?.cells[0].classList.contains('group')?[previous,last]:[last];
      if(body.rows.length<=move.length)break;
      closingRows.prepend(...move);
      if(sheet.offsetHeight>capacity){body.append(...move);break}
      closingItems++;
    }
  }
  const sheets=Array.from(quote.children);
  ruleDocumentSheets(sheets,capacity,table);
  sheets.forEach((page,index)=>{
    const marker=document.createElement('small');
    marker.className='sheet-number';
    marker.textContent=wording('หน้า ','Page ')+(index+1)+' / '+sheets.length;
    page.append(marker);
  });
}
async function openPreview(internal){
  if(reportDocumentError())return;
  if(typeof loadDocumentSettings==='function')await loadDocumentSettings();
  const template=el('signerImage');
  template.content.replaceChildren();
  const current=JSON.stringify(data);
  if(data.signatureMode==='chatchay'&&typeof identity!=='undefined'){
    if(!identity?.canSign)return;
    if(openedArchive?.state!=='cancelled'){
      try{
        const {image}=await api('signature/preview',{document:JSON.parse(current)});
        if(current!==JSON.stringify(data))return;
        const img=document.createElement('img');img.src=image;img.alt='';img.className='signature-ink';
        template.content.append(img);
      }catch(error){toast(error.message);return}
    }
  }
  showDocument(internal);
}
el('preview').onclick=()=>openPreview(false);
el('print').onclick=()=>openPreview(true);
function setOrientation(){
  const direction=el('orientation').value==='landscape'?'landscape':'portrait';
  document.body.dataset.paper=direction;
  el('paperSize').textContent='@page {size:A4 '+direction+';margin:0}';
}
let manualDocumentOrientation=false;
function defaultOrientation(){
  manualDocumentOrientation=false;
  const chosen=typeof companySettings!=='undefined'&&companySettings?.document?.layout;
  el('orientation').value=chosen&&chosen!=='auto'?chosen:
    ['detail','inspection','workDelivery'].includes(data.docType)?'landscape':'portrait';
  setOrientation();
}
el('orientation').onchange=()=>{
  manualDocumentOrientation=true;
  const internal=!!el('quote').querySelector('.internal');
  setOrientation();
  if(document.body.classList.contains('preview'))showDocument(internal);
};
setOrientation();
window.addEventListener('beforeprint',()=>{
  if(!document.body.classList.contains('preview')){showDocument(false);document.body.classList.add('direct-print')}
});
window.addEventListener('afterprint',()=>{
  if(document.body.classList.contains('direct-print'))document.body.classList.remove('preview','direct-print');
});
async function printQuotation(){
  if(location.protocol==='file:'){window.print();return}
  if(!document.body.classList.contains('preview'))showDocument(false);
  if(!document.body.classList.contains('preview')||el('quotePrint').disabled)return;
  const viewer=window.open('','_blank');
  if(!viewer){alert(wording('กรุณาอนุญาตให้เปิดหน้าต่าง PDF','Allow the PDF window to open.'));return}
  viewer.document.title='Quotation PDF';
  viewer.document.body.textContent=wording('กำลังเตรียม PDF…','Preparing PDF…');
  el('quotePrint').disabled=true;
  try{
    const response=await fetch('/api/pdf',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({document:data,language,orientation:el('orientation').value,internal:!!el('quote').querySelector('.internal'),intent:'print'}),
      signal:AbortSignal.timeout(65000)});
    if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||'HTTP '+response.status);
    if(viewer.closed)return;
    const url=URL.createObjectURL(await response.blob());
    viewer.location.replace(url);
    const cleanup=setInterval(()=>{if(viewer.closed){clearInterval(cleanup);URL.revokeObjectURL(url)}},3000);
  }catch(error){if(!viewer.closed)viewer.document.body.textContent=wording('สร้าง PDF ไม่สำเร็จ กรุณาปิดหน้าต่างนี้แล้วลองอีกครั้ง','Could not generate the PDF. Close this window and try again.')+' · '+error.message}
  finally{el('quotePrint').disabled=false}
}
el('quotePrint').onclick=printQuotation;
document.addEventListener('keydown',event=>{
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='p'){event.preventDefault();if(!el('quotePrint').disabled)printQuotation()}
});
el('back').onclick=()=>{document.body.classList.remove('preview');el('signerImage').content.replaceChildren();el('preview').focus()};

el('downloadExcel').onclick=async()=>{
  const quote=el('quote'),button=el('downloadExcel');
  const internal=!!quote.querySelector('.internal');
  const title=internal?wording('ต้นทุน BOQ ภายใน','Internal BOQ'):formTitle();
  const details=(data.docType==='tax'?el('copyKind').selectedOptions[0].textContent+'\n':'')+quote.querySelector('.qinfo').innerText;
  const issuer=quote.querySelector('.qhead > div').innerText;
  const footer=quote.querySelector('.document-footer').cloneNode(true);
  footer.querySelector('.closing')?.remove();
  footer.querySelector('.quotation-specifications')?.remove();
  footer.querySelector('.document-custom-footer')?.remove();
  footer.querySelector('.document-standard')?.remove();
  const signatures=footer.querySelector('.signatures');
  if(signatures && data.docType==='workDelivery'&&!internal){
    signatures.remove();
  }else if(signatures){
    const captions=Array.from(signatures.querySelectorAll('section'),section=>
      Array.from(section.querySelectorAll('b,.sign-company')).map(node=>node.textContent).join(' · '));
    signatures.replaceWith(document.createTextNode(captions.join('\n')));
  }
  // innerText respects line breaks when the cloned footer is laid out.
  footer.style.cssText='position:fixed;left:-200vw;top:0';document.body.append(footer);
  const footerText=footer.innerText;footer.remove();
  button.disabled=true;
  try{
    const response=await fetch('/api/excel',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({document:data,language,orientation:el('orientation').value,internal,title,details,issuer,footer:footerText})});
    if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||'HTTP '+response.status);
    const url=URL.createObjectURL(await response.blob()),link=document.createElement('a');
    link.href=url;link.download=[title,data.quoteNo||data.project,data.date].filter(Boolean).join(' - ').replace(/[<>:"/\\|?*]/g,'-')+'.xlsx';
    link.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
  }catch(error){alert(wording('ดาวน์โหลด Excel ไม่สำเร็จ','Excel download failed')+' · '+error.message)}
  finally{button.disabled=false}
};
if(location.protocol==='file:')el('downloadExcel').hidden=true;
