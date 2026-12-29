'use strict';
const businessManager=()=>['admin','ceo'].includes(identity.role);
const bizNames={
 projects:['โครงการ','Projects'],materials:['วัสดุและคลังสินค้า','Materials & stock'],vendors:['ผู้ขาย','Vendors'],
 movements:['รับเข้าและเบิกใช้','Stock movements'],prices:['ประวัติราคา','Price history'],
 tracking:['ติดตามเอกสาร','Document tracking'],finance:['การเงินโครงการ','Project finance'],
 customers:['ลูกค้า','Customers'],drafts:['ฉบับร่าง','Drafts'],employees:['พนักงาน','Employees'],area:['แบบวิศวกรรม','Engineering designs'],
 approved:['อนุมัติแล้ว','Approved'],pending:['รออนุมัติ','Pending approval'],cancelled:['ยกเลิก','Cancelled'],
 active:['กำลังดำเนินการ','In progress'],late:['โครงการเกินกำหนด','Late projects'],done:['เสร็จแล้ว','Completed'],
 low:['ถึงจุดสั่งซื้อ','Reorder needed'],open:['ค้างชำระ','Outstanding'],overdue:['ลูกหนี้เกินกำหนด','Overdue invoices'],
 receive:['รับเข้า','Receive'],issue:['เบิกเข้าโครงการ','Issue to project'],cost:['บันทึกต้นทุนอื่น','Other cost'],
 invoice:['ตั้งลูกหนี้','Record invoice'],payment:['รับชำระ','Payment'],void:['กลับรายการ','Reverse'],
 link:['ผูกโครงการ','Link project'],project:['โครงการ','Project'],vendor:['ผู้ขาย','Vendor'],material:['วัสดุ','Material'],
 search:['ค้นหาทุกระบบ','Search all'],sell:['ราคาขาย','Sale price'],buy:['ราคาซื้อ','Purchase price'],
 name:['ชื่อ','Name'],code:['รหัส','Code'],unit:['หน่วย','Unit'],balance:['คงเหลือ','On hand'],minimum:['จุดสั่งซื้อ','Reorder level'],
 note:['หมายเหตุ','Note'],due:['กำหนดส่ง','Due date'],progress:['ความคืบหน้า','Progress'],lead:['ผู้รับผิดชอบ','Project lead'],
 revenue:['ยอดตั้งหนี้ก่อน VAT','Billed excl. VAT'],expense:['ต้นทุนบันทึก','Recorded cost'],profit:['กำไรขั้นต้น','Gross profit'],
 amount:['จำนวนเงิน','Amount'],wht:['หัก ณ ที่จ่าย','Withholding'],ref:['เลขอ้างอิง','Reference'],qty:['จำนวน','Quantity'],actor:['ผู้บันทึก','Recorded by'],
 status:['สถานะ','Status'],type:['รายการ','Entry'],at:['วันที่บันทึก','Posted'],actions:['จัดการ','Actions'],
 contact:['ผู้ติดต่อ / โทรศัพท์','Contact / Phone'],document:['เอกสาร','Document'],date:['วันที่เอกสาร','Document date'],
};
function businessNavigation(){
 return ['projects','materials','tracking',...(businessManager()?['finance']:[])].map(k=>[k,...bizNames[k],()=>businessPage(k)]);
}
const bizNumber=(n,scale=100)=>n==null?'—':(n/scale).toLocaleString('en-US',{minimumFractionDigits:scale===100?2:0,maximumFractionDigits:scale===100?2:3});
const bizNode=(parent,tag,cls='',title)=>{
 const node=document.createElement(tag);if(cls)node.className=cls;
 if(title!=null)localize(node,title);parent.append(node);return node;
};
let bizAlerts=null,bizSequence=0,bizAlertRequest=null,bizCheckedAt=0;
function refreshBusinessAlerts(afterWrite=false){
 if(document.hidden||!identity||!navigator.onLine)return;
 if(bizAlertRequest&&afterWrite!==true)return bizAlertRequest;
 const seq=++bizSequence;
 const pending=api('alerts').then(next=>{
  if(seq===bizSequence){bizAlerts=next;bizCheckedAt=Date.now()}
 }).catch(()=>{if(seq===bizSequence){bizAlerts=null;bizCheckedAt=0}}).finally(()=>{
  if(bizAlertRequest===pending)bizAlertRequest=null;
  appAlerts.update();
 });
 bizAlertRequest=pending;return pending;
}
function businessNotices(){
 if(!bizAlerts)return [];
 return [['projects','late'],['materials','low'],...(businessManager()?[['tracking','pending'],['finance','overdue']]:[])]
  .filter(([,key])=>bizAlerts[key]>0).map(([tab,key])=>({tab,key,title:bizNames[key].map(t=>t+' · '+bizAlerts[key])}));
}
function startBusiness(){
 const button=document.createElement('button');button.type='button';button.id='globalSearch';button.dataset.buttonIcon='lookup';
 button.setAttribute('aria-haspopup','dialog');button.setAttribute('aria-keyshortcuts','Control+K');
 bizNode(button,'span','',bizNames.search);el('refreshData').before(button);
 button.onclick=()=>searchBusiness();
 document.addEventListener('keydown',e=>{
  if(e.ctrlKey&&e.key.toLowerCase()==='k'&&!document.querySelector('dialog[open]')){e.preventDefault();button.click()}
 });
 refreshBusinessAlerts();setInterval(refreshBusinessAlerts,120000);
 document.addEventListener('visibilitychange',()=>{if(!document.hidden&&Date.now()-bizCheckedAt>=120000)refreshBusinessAlerts()});
 window.addEventListener('online',refreshBusinessAlerts);
}
function searchBusiness(){
 const {dialog,content}=customerDialog(bizNames.search);
 dialog.classList.add('biz-dialog');
 const search=input(content,['เลขเอกสาร โครงการ ลูกค้า หรือรหัส','Document, project, customer or code'],'','search');
 search.maxLength=120;search.focus();
 const note=bizNode(content,'p','biz-muted');note.setAttribute('role','status');
 const results=bizNode(content,'div','biz-results');
 let pending,timer;
 function stop(){clearTimeout(timer);pending?.abort()}
 dialog.addEventListener('close',stop,{once:true});
 search.oninput=()=>{
  stop();results.replaceChildren();const q=search.value.trim();
  if(q.length<2){localize(note,['พิมพ์อย่างน้อย 2 ตัวอักษร','Enter at least two characters']);return}
  localize(note,['กำลังค้นหา…','Searching…']);
  const controller=new AbortController();pending=controller;
  timer=setTimeout(async()=>{
   try{
    const matches=await api('find?q='+encodeURIComponent(q),undefined,AbortSignal.any([controller.signal,AbortSignal.timeout(15000)]));
    if(controller.signal.aborted||!dialog.open)return;
    localize(note,Object.keys(matches).length?['แสดงสูงสุด 5 รายการต่อหมวด','Up to 5 results per category']:['ไม่พบรายการ','No matches']);
    for(const [tab,rows] of Object.entries(matches)){
     bizNode(results,'h3','',bizNames[tab]);
     for(const row of rows){
      const label=(['customers','tracking','drafts'].includes(tab)?row.slice(1):row).filter(Boolean).join(' · ')||row[0];
      const open=action(String(label),()=>{
       dialog.close();
       const route={area:engineeringPage,drafts:draftPage,customers:customersPage,employees:employeesPage}[tab];
       if(route)return route(tab==='customers'?q:String(row[0]).slice(0,200));
       return businessPage(tab,{q:tab==='tracking'?q:row[0]});
      },results);
      open.className='biz-match';open.dataset.target=tab;
     }
    }
   }catch(error){if(!controller.signal.aborted)localize(note,error.message)}
  },250);
 };
 search.oninput();
}
function businessOverview(view,o){
 bizSequence++;bizAlerts=o;bizCheckedAt=Date.now();appAlerts.update();
 const strip=bizNode(view,'div','biz-grid');
 const states=bizNode(strip,'section','biz-panel');
 bizNode(states,'h3','',bizNames.tracking);
 const sum=Object.values(o.states).reduce((a,b)=>a+b,0);
 for(const state of ['pending','approved','cancelled']){
  const count=o.states[state]||0;
  const btn=action(bizNames[state],()=>businessPage('tracking',{state}),states);
  btn.className='biz-bar';btn.dataset.state=state;
  const bar=bizNode(btn,'i');bar.style.setProperty('--ratio',(sum?count*100/sum:0)+'%');
  bizNode(btn,'b','',String(count));
 }
 const tasks=bizNode(strip,'section','biz-panel');
 bizNode(tasks,'h3','',['งานที่ต้องติดตาม','Follow-up']);
 for(const [key,tab] of [['active','projects'],['late','projects'],['low','materials'],...(o.finance?[['overdue','finance']]:[])]){
  const button=action(key==='active'?['โครงการที่กำลังทำ','Open projects']:bizNames[key],()=>businessPage(tab,{state:key}),tasks);
  button.className='biz-task';bizNode(button,'b',key!=='active'&&o[key]?'biz-warn':'',String(o[key]));
 }
 if(o.finance)financeSummary(view,o.finance);
}
function financeSummary(parent,f,scope={}){
 const strip=bizNode(parent,'div','biz-stats');
 for(const [key,n] of [['revenue',f.revenue],['expense',f.cost],['profit',f.profit],['open',f.outstanding]]){
  const item=action(bizNames[key],()=>businessPage('finance',{...scope,state:key==='open'?'open':''}),strip);
  item.className='biz-stat';bizNode(item,'b',n<0?'biz-warn':'','฿ '+bizNumber(n));
 }
 if(f.unpriced)bizNode(parent,'p','biz-warn',['ยังคำนวณกำไรไม่ได้ มีการเบิกที่ไม่มีราคาซื้อ '+f.unpriced+' รายการ','Profit unavailable · '+f.unpriced+' unpriced issues']);
}
const bizLayouts={
 projects:['project','lead','due','progress','docs','actions'],
 materials:['material','vendor','unit','balance','minimum','sell','buy','actions'],
 vendors:['vendor','contact','note','actions'],
 movements:['at','type','material','qty','project','actor','note','actions'],
 tracking:['document','project','date','status','actions'],
 finance:['at','type','project','ref','amount','vat','open','dateDue','note','actions'],
 prices:['at','material','unit','sell','buy','actor']
};
Object.assign(bizNames,{docs:['เอกสาร','Docs'],dateDue:['ครบกำหนดชำระ','Payment due'],vat:['ภาษี','VAT']});
async function businessPage(tab,options={}){
 if(tab==='finance'&&!businessManager())return;
 const nav=['vendors','movements','prices'].includes(tab)?'materials':tab;
 const view=showWorkspace(bizNames[nav],nav);view.classList.add('biz-page');view.dataset.tab=tab;
 const top=bizNode(view,'div','biz-tabs');
 if(nav==='materials')for(const key of ['materials','movements','vendors']){
  const b=action(bizNames[key],()=>businessPage(key),top,key);b.setAttribute('aria-pressed',String(key===tab));
 }
 if(options.caption){
  bizNode(top,'strong','',options.caption);
  action(['แสดงทั้งหมด','Show all'],()=>businessPage(nav),top,'showAll');
 }
 if(tab==='prices')bizNode(top,'b','',bizNames.prices);
 const summary=bizNode(view,'div','biz-totals');
 function totals(finance){
  const {id,caption}=options;
  summary.replaceChildren();financeSummary(summary,finance,{id,caption});
  bizNode(summary,'p','biz-muted',id
   ?['ยอดรวมโครงการนี้ทุกสถานะก่อนกรองรายการ ไม่รวมรายการที่กลับแล้ว','Project totals before list filters, excluding reversals']
   :['ยอดรวมทุกโครงการ · กำไร = ยอดตั้งหนี้ก่อน VAT − ต้นทุนอื่น − ต้นทุน ณ วันเบิก','All projects · Profit = billed excl. VAT − other costs − material cost at issue']);
 }
 const tools=bizNode(view,'div','biz-tools');
 const controls=bizNode(tools,'div');
 const categories={tracking:['pending','approved','cancelled'],projects:['active','late','done'],materials:['low'],finance:['open','overdue']}[tab];
 const filters={filter:new Option('',tab),customer:new Option('',options.id||'')};
 if(categories){
  filters.state=listControl(controls,bizNames.status,[['',['ทั้งหมด','All']],...categories.map(s=>[s,bizNames[s]])]);
  filters.state.value=options.state||'';
 }
 const columns=bizLayouts[tab].filter(k=>k!=='buy'||businessManager());
 if(tab==='projects'&&businessManager())columns.splice(-1,0,'profit','open');
 const body=table(view,columns.map(k=>bizNames[k]));
 const notice=bizNode(view,'p','biz-muted');notice.setAttribute('role','status');
 const footer=bizNode(view,'div');
 const reload=pagedList({controls,footer,filters,initialSearch:options.q||'',
  request:(query,signal)=>api('business'+query,undefined,signal),
  onLoading:()=>{body.replaceChildren();localize(notice,['กำลังโหลด…','Loading…'])},
  onError:error=>{summary.replaceChildren();localize(notice,error.message)},
  draw:(rows,result)=>{
   if(result.finance)totals(result.finance);
   localize(notice,rows.length?'':['ไม่พบรายการในมุมมองนี้','No items in this view']);
   for(const row of rows)drawBusinessRow(body,tab,columns,row,refresh);
  }});
 async function refresh(){
  if(!view.isConnected)return;
  return reload();
 }
 footer.refreshList=refresh;
 for(const op of ({projects:['project'],vendors:['vendor'],materials:['material'],finance:['invoice','cost']}[tab]||[])){
  const text=['project','vendor','material'].includes(op)?['เพิ่ม'+bizNames[op][0],'Add '+bizNames[op][1]]:bizNames[op];
  const preset=tab==='finance'&&options.id?{projectId:options.id,project:options.caption}:{};
  action(text,()=>businessForm(op,preset,refresh),tools,op==='cost'?'cost':'add').className='primary';
 }
 if(tab==='finance')reportControl(tools);
 await refresh();
}
function reportControl(tools){
 const group=bizNode(tools,'div','biz-report');
 const month=input(group,['เดือนของรายงาน','Report month'],bizAlerts?.today?.slice(0,7)||today.slice(0,7),'month');
 month.required=true;
 action(['ดาวน์โหลดรายงานบัญชี','Accounting report'],async()=>{
  if(!month.reportValidity())return;
  const response=await fetch('/api/report?month='+encodeURIComponent(month.value)+'&lang='+language,{signal:AbortSignal.timeout(65000)});
  if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||'HTTP '+response.status);
  saveDownload(await response.blob(),wording('รายงานบัญชี ','Accounting report ')+month.value,'xlsx');
 },group,'sheet');
}
// Managers start or extend a purchase order for the material's vendor.
async function orderMaterial(r){
 const shortage=Math.max(0,r.minimum-r.balance)/1000;
 const row={...blank(),name:r.name,unit:r.unit,qty:shortage?String(shortage):'',sale:r.buy==null?'':(r.buy/100).toFixed(2)};
 const vendor=r.vendor||'';
 if(data.docType==='purchaseOrder'&&!data.archiveId&&data.customer===vendor){
  const existing=data.items.filter(item=>Object.values(item).some(Boolean));
  data.items=[...existing,row];render();save();
 }else{
  await autosave();
  if(JSON.stringify(data)!==draftSaved&&data.items.some(item=>Object.values(item).some(Boolean))
     &&!confirm(wording('ร่างปัจจุบันยังไม่ได้ซิงก์ เปิดใบสั่งซื้อใหม่หรือไม่?','The current draft is unsynced. Open a new purchase order?')))return;
  replaceDocument({...newDocument(),docType:'purchaseOrder',recipient:'ฝ่ายขาย',customer:vendor,items:[row]});
  defaultAuthor=true;
 }
 exitWorkspace();
 el('serverStatus').textContent=wording('เพิ่มรายการในใบสั่งซื้อแล้ว กรุณาตรวจจำนวนและราคา','Added to the purchase order. Check quantity and price.');
}
let vendorChoices=[],vendorLoaded=0;
function selectVendorChoice(){
 el('vendorList').value=vendorChoices.find(vendor=>vendor.name===data.customer)?.id||'';
}
async function loadVendorChoices(force=false){
 if(typeof identity==='undefined'||!identity||!businessManager())return;
 if(!force&&Date.now()-vendorLoaded<60000){selectVendorChoice();return}
 vendorLoaded=Date.now();
 const list=el('vendorList'),status=el('vendorStatus');
 try{
  const result=await api('business?filter=vendors&size=100');
  vendorChoices=result.items;
  list.replaceChildren(localize(new Option('',''),['เลือกผู้ขาย','Select vendor']));
  for(const vendor of vendorChoices)list.add(new Option(vendor.code+' · '+vendor.name,vendor.id));
  selectVendorChoice();
  localize(status,result.total>100?['แสดง 100 รายการแรก','First 100 shown']:result.total?'':['ยังไม่มีผู้ขายในระบบ พิมพ์ชื่อได้ในช่องด้านล่าง','No saved vendors yet. Type the name below.']);
 }catch(error){vendorLoaded=0;localize(status,error.message)}
}
el('vendorList').onfocus=()=>loadVendorChoices();
el('refreshData').addEventListener('click',()=>{if(data.docType==='purchaseOrder')loadVendorChoices(true)});
el('vendorList').onchange=()=>{
 const vendor=vendorChoices.find(item=>item.id===el('vendorList').value);
 if(!vendor)return;
 data.customer=el('customer').value=vendor.name;
 data.contact=el('contact').value=vendor.contact;
 save();
};
function drawBusinessRow(body,tab,columns,r,refresh){
 const tr=body.insertRow();tr.dataset.record=r.id;
 if(r.voided)tr.className='biz-voided';
 for(const k of columns){
  const c=tr.insertCell();c.className='biz-field-'+k;
  const line=(text,cls='')=>bizNode(c,'span',cls,text??'—');
  if(k==='actions'){
   const group=rowActions(c);
   const cmd=(name,fn,icon)=>action(name,fn,group,icon);
   if(['projects','materials','vendors'].includes(tab))cmd(['แก้ไข','Edit'],()=>businessForm(tab.slice(0,-1),r,refresh),'edit');
   if(tab==='projects'){
    cmd(bizNames.tracking,()=>businessPage('tracking',{id:r.id,caption:r.name}),'tracking');
    if(r.finance)cmd(bizNames.finance,()=>businessPage('finance',{id:r.id,caption:r.name}),'finance');
   }
   if(tab==='materials'){
    for(const op of ['receive','issue'])cmd(bizNames[op],()=>businessForm(op,r,refresh),op==='receive'?'stockIn':'stockOut');
    cmd(bizNames.prices,()=>businessPage('prices',{id:r.id,caption:r.name}),'history');
    cmd(['นำเข้า BOQ','Add to BOQ'],()=>materialPlan(r),'follow');
    if(businessManager())cmd(['สั่งซื้อ','Order'],()=>orderMaterial(r),'order');
   }
   if(tab==='tracking'){
    cmd(bizNames.link,()=>businessForm('link',r,refresh),'linkDoc');
    cmd(['เปิดในคลัง','Open in archive'],()=>openBusinessArchive(r),'books');
    if(r.status==='pending'&&businessManager())cmd(['อนุมัติ','Approve'],async()=>{
     if(await manageDocument({...r,entity:'document'},'approve'))await refresh();
    },'check');
   }
   if(!r.voided&&r.kind==='invoice'&&r.outstanding>0)cmd(bizNames.payment,()=>businessForm('payment',r,refresh),'payment');
   if(r.kind&&!r.voided&&(tab==='movements'||(tab==='finance'&&r.kind!=='issue')))
    cmd(bizNames.void,()=>businessForm('void',r,refresh),'undo').classList.add('danger-action');
   continue;
  }
  if((k==='project'&&tab==='projects')||(k==='material'&&['materials','prices'].includes(tab))||(k==='vendor'&&tab==='vendors')){
   line(r.name,'biz-title');if(r.code)bizNode(c,'small','',r.code+(r.customer?' · '+r.customer:''));
   if(tab==='projects'&&r.note)bizNode(c,'small','',r.note);
  }else if(k==='progress'){
   line(r.progress+'%');const meter=bizNode(c,'progress');meter.max=100;meter.value=r.progress;
  }else if(k==='type'){
   line(bizNames[r.kind]);if(r.voided)bizNode(c,'small','biz-warn',['กลับรายการแล้ว','Reversed']);
  }else if(k==='document'){
   line(r.title,'biz-title');bizNode(c,'small','','#'+r.id);
  }else if(k==='status'){
   line(bizNames[r.status],'customer-badge '+(r.status==='approved'?'active':r.status));
   if(r.approved)bizNode(c,'small','',hostTime(r.approved));
  }else if(k==='at'){
   c.classList.add('biz-stamp');
   const stamp=new Date(r.at);
   line(['th-TH','en-GB'].map(locale=>stamp.toLocaleDateString(locale,{dateStyle:'medium'})));
   bizNode(c,'small','',stamp.toLocaleTimeString('en-GB',{timeStyle:'short'}));
  }
  else if(k==='date')line(r.issued);
  else if(k==='ref')line(r.reference);
  else if(k==='dateDue'||k==='due')line(r.due||'—',r.due&&r.due<bizAlerts?.today&&(r.progress<100||r.outstanding>0)&&!r.voided?'biz-warn':'');
  else if(k==='qty')line(bizNumber(r.qty,1000)+' '+r.unit);
  else if(['balance','minimum'].includes(k))line(bizNumber(r[k],1000),k==='balance'&&r.balance<=r.minimum?'biz-warn':'');
  else if(['sell','buy','vat','profit','open','amount'].includes(k)){
   const withheld=k==='vat'&&r.kind==='payment';
   const key=k==='open'?'outstanding':withheld?'wht':k;c.className='biz-amount';
   line(bizNumber((r.finance||r)[key]));
   if(withheld&&r.wht)bizNode(c,'small','',bizNames.wht);
  }else line(r[k]??'—');
 }
}
function openBusinessArchive(row){
 el('searchDocs').value=row.number||String(row.id);el('archiveType').value='';
 for(const field of [archiveState,archiveCustomer,archiveFrom,archiveTo])field.value='';
 el('library').click();
}
function bizField(parent,key,title,value='',type='text',required=true){
 const field=input(parent,title,value??'',type);field.name=key;field.required=required;
 field.maxLength=({code:40,name:160,lead:120,note:500,unit:16,contact:200,reference:80})[key]||120;
 return field;
}
function bizPicker(parent,key,title,tab,id,name,required=false,project=''){
 const wrapper=bizNode(parent,'div','biz-picker');
 const query=input(wrapper,title,'','search');query.maxLength=160;
 const list=bizNode(wrapper,'select');list.name=key;list.required=required;
 list.setAttribute('aria-label',wording(...title));
 const defaults=()=>localize(new Option('',''),required?['เลือกรายการ','Select an item']:['ไม่ระบุ','None']);
 list.add(defaults());
 if(id){list.add(new Option(name,id));list.value=id}
 let timer,version=0;
 const status=bizNode(wrapper,'small','biz-muted');
 async function load(){
  const token=++version;
  const params=new URLSearchParams({q:query.value.trim(),size:20});
  const path=tab==='customers'?'customers':'business';
  if(path==='customers')params.set('filter','active');
  else params.set('filter',tab);
  if(project)params.set('customer',project);
  try{
   const result=await api(path+'?'+params);
   if(token!==version||!list.isConnected)return;
   const chosen=list.value?list.selectedOptions[0]:null;
   list.replaceChildren(defaults());if(chosen)list.add(chosen);
   for(const row of result.items){
    if(chosen?.value===String(row.id)||row.status==='cancelled')continue;
    list.add(new Option(row.title||[row.code,row.name||row.customer,row.branch].filter(Boolean).join(' · '),row.id));
   }
   list.value=chosen?.value||'';
   localize(status,result.total>20?['แสดง 20 รายการแรก พิมพ์เพื่อค้นหา','First 20 shown. Type to filter.']:result.total?'':['ไม่พบรายการ','No results']);
  }catch(error){if(token===version)localize(status,error.message)}
 }
 query.placeholder=wording('พิมพ์เพื่อค้นหา แล้วเลือกด้านล่าง','Search, then select below');
 query.addEventListener('keydown',e=>{if(e.key==='Enter')e.preventDefault()});
 list.addEventListener('change',()=>{query.value='';query.setCustomValidity('')});
 query.oninput=()=>{
  version++;clearTimeout(timer);
  query.setCustomValidity(query.value.trim()?wording('เลือกผลลัพธ์ด้านล่าง หรือล้างคำค้น','Choose a result below or clear the search'):'');
  const selected=list.value?list.selectedOptions[0]:null;
  list.replaceChildren(defaults());
  if(selected){list.add(selected);selected.selected=true}
  localize(status,['กำลังค้นหา…','Searching…']);
  timer=setTimeout(load,250);
 };
 wrapper.closest('dialog')?.addEventListener('close',()=>{version++;clearTimeout(timer)},{once:true});
 load();return list;
}
function businessForm(op,r,refresh){
 const {dialog,content}=customerDialog(bizNames[op]);dialog.classList.add('biz-dialog');
 const form=bizNode(content,'form','biz-form');form.dataset.operation=op;
 const payload={action:op,requestId:crypto.randomUUID()};
 const field=(k,t,initial='',required=true,type='text')=>bizField(form,k,t,initial,type,required);
 const number=(k,t,value='',scale=100,required=true)=>{
  const f=field(k,t,value,required,'number');f.min='0';f.step=String(1/scale);return f;
 };
 const hint=t=>bizNode(form,'p','biz-full biz-muted',t);
 const projectField=(required=true)=>bizPicker(form,'projectId',bizNames.project,'projects',r.projectId,r.project,required);
 if(['project','vendor','material'].includes(op)){
  if(r.id)Object.assign(payload,{id:r.id,revision:r.revision});
  field('code',bizNames.code,r.code);field('name',bizNames.name,r.name);
  if(op==='project'){
   bizPicker(form,'customerId',bizNames.customers,'customers',r.customerId,r.customer);
   field('lead',bizNames.lead,r.lead,false);
   field('due',bizNames.due,r.due,false,'date');
   number('progress',['ความคืบหน้า (%)','Progress (%)'],r.progress||0,1).max='100';
  }
  if(op==='vendor')field('contact',bizNames.contact,r.contact,false);
  if(op==='material'){
   field('unit',bizNames.unit,r.unit);number('minimum',bizNames.minimum,(r.minimum||0)/1000,1000);
   number('sell',bizNames.sell,(r.sell||0)/100);
   if(businessManager())number('buy',bizNames.buy,r.buy==null?'':r.buy/100,100,false);
   bizPicker(form,'vendorId',bizNames.vendor,'vendors',r.vendorId,r.vendor);
  }else field('note',bizNames.note,r.note,false,'textarea');
 }else if(op==='link'){
  hint(r.title);Object.assign(payload,{documentId:r.id,revision:r.revision});projectField(false);
  hint(['เลือกไม่ระบุเพื่อปลดการเชื่อมโยง เนื้อหาเอกสารเดิมไม่เปลี่ยน','Choose None to unlink. Document contents are preserved.']);
 }else if(op==='void'){
  payload.id=r.id;hint([r.project,r.material,r.reference,r.kind,r.qty?bizNumber(r.qty,1000)+' '+r.unit:bizNumber(r.amount),r.note].filter(Boolean).join(' · '));
  hint(['ยืนยันกลับรายการนี้และเก็บประวัติไว้หรือไม่','Reverse this entry and retain its history?']);
 }else{
  if(op==='receive'||op==='issue'){
   hint(r.name+' · '+bizNumber(r.balance,1000)+' '+r.unit);
   Object.assign(payload,{materialId:r.id,revision:r.revision});
   number('quantity',bizNames.qty,r.suggested||'',1000).min='0.001';
   if(op==='issue')projectField();
  }else{
   if(op==='payment'){
    payload.invoiceId=r.id;hint([r.project,r.reference,'฿ '+bizNumber(r.outstanding)].join(' · '));
   }else{
    const project=projectField();
    if(op==='invoice'){
     const link=bizNode(form,'div','biz-full');
     project.onchange=()=>{
      link.replaceChildren();
      if(project.value)bizPicker(link,'documentId',['เอกสารที่ผูกกับโครงการ','Linked document'],'tracking',null,null,false,project.value);
     };
     if(project.value)project.onchange();
     field('reference',bizNames.ref);field('due',bizNames.dateDue,'',true,'date');
     number('vat',bizNames.vat,0);
    }
   }
   const money=number('amount',op==='payment'?['เงินที่รับจริง','Cash received']:['จำนวนเงินก่อน VAT','Amount excl. VAT']);
   money.min='0.01';
   if(op==='payment'){
    money.max=String(r.outstanding/100);
    const wht=number('wht',['ภาษีหัก ณ ที่จ่าย (ถ้ามี)','Withholding tax (if any)'],'',100,false);
    wht.max=String(r.outstanding/100);
    wht.oninput=()=>{money.max=String(Math.max(0,r.outstanding-Math.round(Number(wht.value||0)*100))/100)};
    hint([
     'ยอดที่ตัดจากลูกหนี้ = เงินที่รับจริง + ภาษีที่ลูกค้าหักไว้ · 3% ของยอดก่อน VAT ทั้งใบคือ ฿ '+bizNumber(Math.round(r.amount*.03)),
     'Settled = cash received + tax withheld by the customer · 3% of the full amount excl. VAT is ฿ '+bizNumber(Math.round(r.amount*.03))]);
   }
  }
  field('note',bizNames.note,'',['cost','payment','receive'].includes(op),'textarea');
 }
 const msg=bizNode(form,'p','biz-full biz-warn');msg.setAttribute('role','alert');
 const submit=bizNode(form,'button',op==='void'?'danger-action':'primary',op==='void'?bizNames.void:['บันทึก','Save']);
 submit.type='submit';if(op==='void')submit.dataset.buttonIcon='undo';
 let sending=false,last,retry=null;
 const close=dialog.querySelector('header button:not([data-language])');
 const guard=e=>{
  if(sending||(retry&&!confirm(wording('ยังไม่ได้รับผลจากเครื่องกลาง ปิดแล้วให้ตรวจประวัติก่อนทำรายการใหม่','No confirmation from the host. Check the ledger before submitting again. Close?')))){
   e.preventDefault();e.stopImmediatePropagation();
  }
 };
 dialog.addEventListener('cancel',guard);
 close?.addEventListener('click',guard,true);
 form.onsubmit=async e=>{
  e.preventDefault();if(sending)return;
  const values=retry||Object.fromEntries(new FormData(form));
  if(last&&last!==JSON.stringify(values))payload.requestId=crypto.randomUUID();
  last=JSON.stringify(values);sending=true;
  const fields=[...form.elements];fields.forEach(el=>el.disabled=true);
  submit.setAttribute('aria-busy','true');
  try{
   const receipt=await api('business',{...payload,...values});
   if(!receipt.id||typeof receipt.created!=='boolean')throw Error('Unconfirmed transaction');
   retry=null;dialog.close();toast(wording('บันทึกแล้ว','Saved'));refreshBusinessAlerts(true);
   if(op==='vendor')vendorLoaded=0;
   await refresh();
  }catch(error){
   if(!dialog.open){showError(error);return}
   if(!error.status||error.status>=500){
    retry=values;
    localize(msg,['ยังยืนยันผลไม่ได้ กดส่งซ้ำเพื่อใช้เลขคำขอเดิม ป้องกันการลงรายการซ้ำ','No confirmation yet. Retry the original request to avoid a duplicate.']);
    localize(submit,['ส่งคำขอเดิมซ้ำ','Retry original request']);return;
   }
   retry=null;
   localize(submit,op==='void'?bizNames.void:['บันทึก','Save']);
   const messages={
    'Duplicate code':'รหัสนี้มีอยู่แล้ว','Duplicate invoice reference':'เลขอ้างอิงนี้ใช้ตั้งลูกหนี้แล้ว',
    'Project and document customers differ':'ลูกค้าในโครงการไม่ตรงกับเอกสาร',
    'Record changed. Refresh and try again.':'ข้อมูลมีการเปลี่ยนแปลง กรุณารีเฟรชก่อนแก้ไข',
    'Material changed. Refresh first.':'ยอดวัสดุเปลี่ยนแล้ว กรุณารีเฟรชก่อนทำรายการ',
    'Insufficient stock or capacity exceeded':'ยอดวัสดุไม่เพียงพอหรือเกินขีดจำกัด',
    'Invoice unavailable or payment exceeds outstanding amount':'ตรวจสอบใบตั้งหนี้และยอดชำระที่เกินยอดค้าง',
    'Document already billed':'เอกสารนี้ใช้ตั้งลูกหนี้แล้ว',
    'Already reversed or has active payments':'กลับรายการแล้วหรือยังมีการรับชำระอยู่',
    'Document linked to receivables':'ต้องกลับรายการลูกหนี้ก่อนเปลี่ยนโครงการ',
    'Project already has linked records':'ไม่สามารถเปลี่ยนลูกค้าหลังผูกเอกสารหรือบันทึกรายการแล้ว',
    'Cannot change the unit after stock movements':'ไม่สามารถเปลี่ยนหน่วยหลังมีการเคลื่อนไหวสต็อก'
   };
   localize(msg,error.status===403?['ไม่มีสิทธิ์ทำรายการ','Access denied']:[messages[error.message]||error.message,error.message]);
  }finally{sending=false;submit.removeAttribute('aria-busy');fields.forEach(el=>el.disabled=!!retry&&el!==submit)}
 };
}
function materialPlan(r,quantity=1){
 const {dialog,content}=customerDialog(['คำนวณวัสดุ','Material estimate']);dialog.classList.add('biz-dialog');
 bizNode(content,'h3','',r.name+' · '+r.unit);
 const qty=bizField(content,'quantity',bizNames.qty,quantity,'number');qty.min='0.001';qty.step='0.001';qty.max='999999999';
 const output=bizNode(content,'div','biz-stats');
 const tools=bizNode(content,'div','biz-tabs');
 const send=action(['นำเข้า BOQ','Add to BOQ'],async()=>{
  if(!qty.reportValidity())return;
  if(await sendEngineeringRows([{name:r.name,unit:r.unit,net:Number(qty.value),price:(r.sell/100).toFixed(2)}],false))dialog.close();
 },tools,'follow');
 const issue=action(bizNames.issue,()=>{
  if(!qty.reportValidity())return;
  dialog.close();businessForm('issue',{...r,suggested:qty.value},async()=>{if(el('workspaceContent').dataset.tab==='materials')await businessPage('materials')});
 },tools,'stockOut');
 qty.oninput=()=>{
  const units=Math.round(Number(qty.value)*1000);
  output.replaceChildren();send.disabled=!qty.validity.valid;issue.disabled=send.disabled||units>r.balance;
  if(send.disabled)return;
  for(const [title,amount] of [[['ต้องซื้อเพิ่ม','Shortage'],bizNumber(Math.max(0,units-r.balance),1000)+' '+r.unit],
     [bizNames.sell,'฿ '+bizNumber(Math.round(units*r.sell/1000))],...(r.buy!=null?[[bizNames.buy,'฿ '+bizNumber(Math.round(units*r.buy/1000))]]:[])]){
   const card=bizNode(output,'div','biz-stat');bizNode(card,'span','',title);bizNode(card,'b','',amount);
  }
 };
 qty.oninput();
}
function estimateFromDesign(result){
 const {dialog,content}=customerDialog(['เลือกวัสดุจากคลัง','Select stock material']);
 const material=bizPicker(content,'material',bizNames.material,'materials',null,null,true);
 const mode=listControl(content,['ใช้ปริมาณจาก','Quantity source'],[['area',['พื้นที่รวมเผื่อ (m²)','Area with allowance (m²)']],['kg',['น้ำหนักรวม (kg)','Total weight (kg)']]]);
 const msg=bizNode(content,'p','biz-warn');
 action(['คำนวณวัสดุ','Estimate material'],async()=>{
  if(!material.reportValidity())return;
  const key=mode.value;
  const row=(await api('business?filter=materials&customer='+material.value)).items[0];
  if(!row||!(key==='area'?['m²','m2','ตร.ม.','ตร.ม','sqm']:['kg','กก.','กก']).includes(row.unit.toLowerCase())){
   localize(msg,['หน่วยวัสดุไม่ตรงกับปริมาณที่เลือก','Material unit does not match quantity source']);return;
  }
  const qty=key==='area'?result.required:result.totalWeight;
  if(!(qty>0)){localize(msg,['กรุณาตรวจขนาดและความหนาวัสดุ','Check dimensions and material thickness']);return}
  dialog.close();materialPlan(row,Math.ceil(qty*1000)/1000);
 },content,'estimate');
}
// All dimensions are counted in hundredths of a millimetre. Each separated piece consumes one cut.
function linearPlan(stock,kerf,lines){
 function mm(s){
  if(!/^\d{1,7}(\.\d{1,2})?$/.test(s))throw Error('mm');
  return Math.round(Number(s)*100);
 }
 const size=mm(stock),gap=mm(kerf),pieces=[],bars=[];
 if(!size||gap>=size)throw Error('size');
 for(const line of lines.trim().split(/\n/)){
  const parts=line.trim().split(/[x×,\s]+/i);
  const length=mm(parts[0]),count=Number(parts[1]);
  if(parts.length!==2||!/^\d+$/.test(parts[1])||count<1||pieces.length+count>2000||!length||length>size)throw Error('length');
  for(let i=0;i<count;i++)pieces.push(length);
 }
 for(const n of pieces.sort((a,b)=>b-a)){
  let bar=bars.find(b=>b.left===n||b.left>=n+gap);
  if(!bar){bar={left:size,items:[],loss:0};bars.push(bar)}
  const loss=bar.left===n?0:gap;
  if(bar.left<n+loss)throw Error('kerf');
  bar.left-=n+loss;bar.loss+=loss;bar.items.push(n);
 }
 return {bars,size,used:pieces.reduce((a,b)=>a+b,0),loss:bars.reduce((a,b)=>a+b.loss,0)};
}
const cutInputs={stock:'6000',kerf:'3',lines:'1800 x 4\n1200 x 3\n750 x 6'};
function cutPlanner(content){
 const card=bizNode(content,'section','biz-panel biz-cut');
 bizNode(card,'h3','',['วางแผนตัดเหล็กเส้นและท่อ','Bar and pipe cutting plan']);
 bizNode(card,'p','biz-muted',['เรียงชิ้นยาวก่อน คิดรอยตัดทุกชิ้นยกเว้นชิ้นที่พอดีปลายเส้น ไม่รวมการตัดแต่งปลาย','Longest first. Kerf is charged per cut except an exact end fit. No end trimming.']);
 const form=bizNode(card,'div','biz-form');
 const stock=bizField(form,'stock',['ความยาวต่อเส้น (มม.)','Stock length (mm)'],cutInputs.stock);
 const kerf=bizField(form,'kerf',['รอยตัด (มม.)','Saw kerf (mm)'],cutInputs.kerf);
 const lines=bizField(form,'lines',['ความยาว มม. × จำนวน (สูงสุด 2,000 ชิ้น)','Length mm × quantity (up to 2,000 pieces)'],cutInputs.lines,'textarea');
 lines.maxLength=32000;lines.parentElement.className='biz-full';
 const results=bizNode(card,'div');
 const draw=()=>{
  results.replaceChildren();Object.assign(cutInputs,{stock:stock.value,kerf:kerf.value,lines:lines.value});
  let plan;
  try{plan=linearPlan(stock.value,kerf.value,lines.value)}catch{
   bizNode(results,'p','biz-warn',['ตรวจความยาว จำนวนชิ้น และระยะรอยตัด ตัวอย่าง 1500 x 4','Check stock length, quantity and saw kerf. Example 1500 x 4']);return;
  }
  const {size,bars,loss,used}=plan;
  const strip=bizNode(results,'div','biz-stats');
  for(const [label,value] of [[['จำนวนเส้น','Stock bars'],bars.length],[['ใช้เนื้อวัสดุ','Utilization'],(used*100/(size*bars.length)).toFixed(2)+'%'],
   [['เสียจากการตัด','Kerf loss'],loss/100+' mm'],[['เศษเหลือ','Offcuts'],(bars.length*size-used-loss)/100+' mm']]){
   const item=bizNode(strip,'div','biz-stat');bizNode(item,'span','',label);bizNode(item,'b','',String(value));
  }
  const groups=new Map();
  for(const bar of bars){
   const key=bar.items.join(',');
   if(groups.has(key))groups.get(key).count++;else groups.set(key,{...bar,count:1});
  }
  const body=table(results,[['เส้น','Bars'],['ตัดตามลำดับ (มม.)','Cut sequence (mm)'],['เหลือ (มม.)','Offcut (mm)']]);
  for(const bar of groups.values()){
   const row=body.insertRow();row.insertCell().textContent=bar.count;
   const cell=row.insertCell();cell.textContent=bar.items.map(n=>n/100).join(' + ');
   const diagram=bizNode(cell,'div','biz-diagram');
   for(const n of bar.items){const piece=bizNode(diagram,'i');piece.style.width=n*100/size+'%'}
   row.insertCell().textContent=bar.left/100;
  }
  action(['ส่งจำนวนเส้นไป BOQ','Add bars to BOQ'],()=>sendEngineeringRows([{name:wording('วัสดุยาว ','Stock length ')+size/100+' mm',net:bars.length,unit:wording('เส้น','bar')}],false),results,'follow').className='primary';
 };
 form.oninput=draw;draw();
}
