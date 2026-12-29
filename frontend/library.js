'use strict';
let archiveEntries=[];
let loadArchivePage;
let inMemoryDocumentSave=null;
function documentHeaders(headers={}){
  return identity?.documentGeneration
    ?{...headers,'X-CID-Document-Generation':identity.documentGeneration}
    :headers;
}
function documentBody(data){
  return JSON.stringify(identity?.documentGeneration?{...data,_documentGeneration:identity.documentGeneration}:data);
}
async function fetchDocuments(path='',options){
  const response=await fetch('/api/documents'+path,options);
  if(!response.ok){
    const error=Error((await response.json().catch(()=>({}))).error||'HTTP '+response.status);
    error.status=response.status;throw error;
  }
  return response.json();
}
function replaceDocument(doc){
  data=withPreparer(doc);
  data.customer=documentCustomer(data);
  defaultOrientation();
  for(const field of fields){el(field).value=displayField(field);validate(el(field))}
  companyOptions();el('companyStatus').textContent='';
  render();save();
}
function drawResults(){
  const container=el('results');container.replaceChildren();
  if(!archiveEntries.length){
    listNotice(container,['ไม่พบเอกสารตามตัวกรอง','No documents match these filters']);
    return;
  }
  const wrapper=document.createElement('div');wrapper.className='table-scroll';
  const table=document.createElement('table');table.className='archive-table';
  const header=table.createTHead().insertRow();
  for(const label of [['เลขที่และประเภท','Number and type'],['ลูกค้าและโครงการ','Customer and project'],['วันที่','Date'],['สถานะ','Status'],['จัดการ','Actions']]){
    const th=localize(document.createElement('th'),label);th.scope='col';header.append(th);
  }
  const results=table.createTBody();wrapper.append(table);container.append(wrapper);
  for(const entry of archiveEntries){
    const row=results.insertRow();row.dataset.documentId=entry.id;
    for(const [first,second] of [[entry.number||'#'+entry.id,wording(...formNames[entry.kind])],
       [entry.customer||'—',entry.project||'']]){
      const cell=row.insertCell();
      for(const [tag,text] of [['strong',first],['small',second]])if(text){
        const node=document.createElement(tag);node.textContent=text;cell.append(node);
      }
    }
    row.insertCell().textContent=entry.date||'—';
    const state=entry.state==='cancelled'?'cancelled':entry.approvedAt?'approved':'active';
    const badge=listBadge(row.insertCell(),state,{active:['อยู่ในคลัง','Archived'],approved:['อนุมัติแล้ว','Approved'],cancelled:['ยกเลิก','Cancelled']});
    if(entry.reason)badge.title=entry.reason;
    const actions=rowActions(row.insertCell());
    action(['เปิด','Open'],async()=>{
      if(!confirm(t('เปิดเอกสารนี้แทนฉบับร่างบนหน้าจอ?')))return;
      loadArchiveDocument(await fetchDocuments('/'+entry.id),entry);
      closeArchive();
    },actions).classList.add('accent-action');
    if(entry.state==='active'){
      action(['พิมพ์','Print'],()=>archiveOutput(entry,'print'),actions);
      action(['ดาวน์โหลด','Download'],()=>archiveDownloads(entry),actions);
    }
    const more=action(['คำสั่งเพิ่มเติม','More actions'],()=>archiveActions(entry),actions);
    more.setAttribute('aria-haspopup','dialog');
  }
}
function archiveActions(entry){
  const dialog=document.createElement('dialog');
  dialog.className='document-actions-dialog';
  const heading=document.createElement('div');heading.className='section-head';
  const title=localize(document.createElement('h2'),['คำสั่งเพิ่มเติม','More actions']);
  title.id='archive-action-title';dialog.setAttribute('aria-labelledby',title.id);
  heading.append(title);
  action(['ปิด','Close'],()=>dialog.close(),heading).autofocus=true;
  const context=document.createElement('p');
  context.textContent=[entry.number||'#'+entry.id,entry.customer].filter(Boolean).join(' · ');
  const options=document.createElement('div');options.className='document-action-list';
  dialog.append(heading,context,options);
  const option=(text,fn)=>action(text,()=>{dialog.close();return fn()},options);
  option(['ประวัติ','History'],()=>showHistory(entry));
 option(['ติดตามและผูกโครงการ','Track and link project'],()=>businessPage('tracking',{q:entry.number||String(entry.id)})).dataset.buttonIcon='tracking';
  const run=async command=>{
    if(!await manageDocument({...entry,entity:'document'},command))return;
    if(String(entry.id)===data.archiveId){
      if(command==='delete'){
        el('serverStatus').textContent=wording('เอกสารอยู่ในถังขยะ','Document is in the recycle bin');
      }else await refreshArchiveStatus();
    }
    await loadArchivePage();
  };
  if(entry.state==='active'){
    if(!vendorForm(entry.kind))option(['สร้างเอกสารต่อ','Create related document'],()=>prepareRelated(entry));
    const manager=['ceo','admin'].includes(identity.role);
    if(!entry.approvedAt&&manager)
      option(['อนุมัติ','Approve'],()=>run('approve'));
    const accounting=isAccountingArchive(entry);
    if(!accounting||manager){
      option(accounting?['ยกเลิกเอกสาร','Cancel document']:['ลบ','Delete'],
        ()=>run(accounting?'cancel':'delete')).classList.add('danger-action');
    }
  }else if(entry.state==='cancelled'&&['ceo','admin'].includes(identity.role)){
    option(['ย้ายไปถังขยะ','Move to recycle bin'],()=>run('delete')).classList.add('danger-action');
  }
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});
  document.body.append(dialog);dialog.showModal();
}
function listNotice(container,text){
  container.replaceChildren();
  const note=localize(document.createElement('p'),text);
  note.className='list-notice';note.setAttribute('role','status');container.append(note);return note;
}
function listBadge(cell,state,labels){
  const badge=localize(document.createElement('span'),labels[state]);
  badge.className='customer-badge '+state;cell.append(badge);return badge;
}
function isAccountingArchive(entry){
  return ['tax','billing','receipt'].includes(entry.kind);
}
async function archiveOutput(entry,format,edition=isAccountingArchive(entry)?'original':'current'){
  const viewer=format==='print'?window.open('','_blank'):null;
  if(format==='print'&&!viewer)throw Error(wording('อนุญาตหน้าต่าง PDF เพื่อพิมพ์','Allow the PDF window to open'));
  if(viewer)viewer.document.body.textContent=wording('กำลังเตรียม PDF…','Preparing PDF…');
  try{
    const doc=await fetchDocuments('/'+entry.id);
    let configured;
    if(edition==='original'){
      try{configured=JSON.parse(doc.issuerSnapshot||'{}').document?.layout}catch{}
    }else configured=(await api('company-info')).document?.layout;
    const orientation=configured&&configured!=='auto'?configured:['detail','inspection','workDelivery'].includes(entry.kind)?'landscape':'portrait';
    const path=format==='xlsx'?'excel':'pdf';
    const job={document:{...doc,archiveId:String(entry.id),signatureMode:'manual'},language,orientation,internal:false,
      edition,intent:format==='print'?'print':'download',title:wording(...formNames[entry.kind]),details:'',footer:'',issuer:''};
    const response=await fetch('/api/'+path,{method:'POST',headers:documentHeaders({'Content-Type':'application/json'}),
      body:documentBody(job),signal:AbortSignal.timeout(65000)});
    if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||'Export failed');
    const blob=await response.blob();
    if(!viewer){saveDownload(blob,entry.number||String(entry.id),format);return}
    if(viewer.closed)return;
    const url=URL.createObjectURL(blob);viewer.location.replace(url);
    const timer=setInterval(()=>{if(viewer.closed){clearInterval(timer);URL.revokeObjectURL(url)}},3000);
  }catch(error){
    if(viewer&&!viewer.closed)viewer.close();
    throw error;
  }
}
function archiveDownloads(entry){
  const {content}=customerDialog(['ดาวน์โหลดเอกสาร','Download document']);
  const items=document.createElement('div');items.className='actions';content.append(items);
  const accounting=isAccountingArchive(entry);
  action(accounting?['PDF ตามข้อมูลที่ออกไว้','PDF from the issued record']:'PDF',
    ()=>archiveOutput(entry,'pdf'),items,'pdf');
  action('Excel',()=>archiveOutput(entry,'xlsx'),items,'sheet');
  if(accounting)action(['PDF ตามการตั้งค่าปัจจุบัน','PDF with current settings'],()=>archiveOutput(entry,'pdf','current'),items,'pdfCurrent');
  else action(['PDF ตามข้อมูลที่ออกไว้','PDF from the issued record'],()=>archiveOutput(entry,'pdf','original'),items);
}
function paintArchiveTypes(){
  const kind=el('archiveType').value;
  el('archiveType').replaceChildren(new Option(t('ทุกประเภท'),''));
  for(const [value,names] of availableForms())el('archiveType').add(new Option(wording(...names),value));
  el('archiveType').value=kind;
}
el('library').onclick=async()=>{
  paintArchiveTypes();
  openArchive();el('searchDocs').focus();
  await loadArchivePage(1);
};
const archiveControls=el('archiveFilters');
const archiveState=listControl(archiveControls,['สถานะ','Status'],[
 ['',['ทุกสถานะ','All statuses']],['active',['อยู่ในคลัง','Archived']],['approved',['อนุมัติแล้ว','Approved']],['cancelled',['ยกเลิก','Cancelled']]]);
function archiveField(title,type){
  const label=document.createElement('label'),field=document.createElement('input');
  field.type=type;label.append(localize(document.createElement('span'),title),field);archiveControls.append(label);
  return field;
}
const archiveCustomer=archiveField(['ชื่อลูกค้า','Customer name'],'search');archiveCustomer.maxLength=200;
const archiveFrom=archiveField(['ตั้งแต่วันที่','From date'],'date');
const archiveTo=archiveField(['ถึงวันที่','To date'],'date');
loadArchivePage=pagedList({controls:archiveControls,footer:el('archivePages'),
  request:(query,signal)=>fetchDocuments(query,{signal}), search:el('searchDocs'),filter:el('archiveType'),
  sortFields:[['id',['ล่าสุดที่จัดเก็บ','Archive order']],['date',['วันที่เอกสาร','Document date']],['number',['เลขที่เอกสาร','Number']],['customer',['ลูกค้า','Customer']]],
  filters:{state:archiveState,customer:archiveCustomer,from:archiveFrom,to:archiveTo},
  draw:entries=>{archiveEntries=entries;drawResults()},
  onLoading:()=>listNotice(el('results'),['กำลังโหลดเอกสาร…','Loading documents…']),
  onError:error=>{listNotice(el('results'),[error.message,error.message]);action(['ลองอีกครั้ง','Retry'],()=>loadArchivePage(),el('results'))}});
el('closeArchive').onclick=()=>closeArchive();
// Start a draft for the other side of the trade: keep the work items, never the prices or the party.
function partyDraft(source,kind,items=source.items){
  const work=items.map(item=>({...item,material:'',labor:'',sale:''}));
  return {...newDocument(),docType:kind,project:source.project,vat:source.vat,
    recipient:vendorForm(kind)?'ฝ่ายขาย':'ฝ่ายจัดซื้อ',items:work.length?work:[blank()]};
}
el('newDoc').onclick=()=>{
  if(!confirm(t('เริ่มเอกสารใหม่แทนฉบับร่างบนหน้าจอ? เอกสารในคลังจะยังเปิดได้')))return;
  replaceDocument({...newDocument(),docType:data.docType,...(vendorForm(data.docType)?{recipient:'ฝ่ายขาย'}:{})});defaultAuthor=true;
  el('serverStatus').textContent='';el('project').focus();
};
if(['http:','https:'].includes(location.protocol)){
  el('library').hidden=false;el('storeDoc').hidden=false;
}
el('storeDoc').onclick=async()=>{
  if(reportDocumentError())return;
  el('storeDoc').disabled=true;
  try{
    const body=JSON.stringify(data);
    const requestKey=key+'-pending';
    const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(body)))).join('.');
    const pending=readLocalJSON(requestKey,value=>typeof value?.id==='string'&&
      uuidPattern.test(value.id)&&typeof value.hash==='string');
    const retry=[inMemoryDocumentSave,pending].find(value=>value?.hash===hash);
    const id=retry?.id||crypto.randomUUID();
    if(!retry&&draftRevision>0&&body!==draftSaved)await autosave();
    if(body!==JSON.stringify(data))throw Error(wording('เอกสารมีการแก้ไข กรุณาบันทึกอีกครั้ง','Document changed. Save again.'));
    if(!retry&&draftRevision>0&&body!==draftSaved)throw Error(wording('โปรดบันทึกฉบับร่างล่าสุดก่อนออกเอกสาร','Save the latest draft before issuing'));
    const draftIssue=retry?retry.draftIssue:(draftRevision>0?{id:draftId,revision:draftRevision}:undefined);
    const requestBody=documentBody(draftIssue?{...data,_draftIssue:draftIssue}:data);
    inMemoryDocumentSave={id,hash,draftIssue};
    const stored=JSON.stringify(inMemoryDocumentSave);
    writeLocal(requestKey,stored);
    const result=await fetchDocuments('',{method:'POST',headers:documentHeaders({'Content-Type':'application/json','Idempotency-Key':id}),body:requestBody,signal:AbortSignal.timeout(25000)});
    if(!result?.id||typeof result.quoteNo!=='string')throw Error(wording('ยังยืนยันการออกเอกสารไม่ได้ โปรดกดบันทึกซ้ำ','Issue not confirmed. Retry this save.'));
    if(readLocal(requestKey)===stored)removeLocal(requestKey);
    inMemoryDocumentSave=null;
    toast(result.quoteNo);
    if(draftIssue?.id===draftId){setDraft(crypto.randomUUID(),0);draftSaved=''}
    if(body!==JSON.stringify(data)){await autosave();return}
    if(result.document)data=withPreparer(result.document);
    openedArchive={id:result.id,state:'active'};defaultAuthor=false;
    data.archiveId=String(result.id);data.quoteNo=result.quoteNo;el('quoteNo').value=result.quoteNo;
    draftSaved=JSON.stringify(data);save();
    el('serverStatus').textContent=t('บันทึกเข้าคลังแล้ว')+' · '+result.quoteNo+' (#'+result.id+')';
  }catch(error){el('serverStatus').textContent=t('บันทึกเข้าคลังไม่ได้')+' · '+error.message}
  finally{el('storeDoc').disabled=false}
};

async function prepareRelated(entry){
  const source=await fetchDocuments('/'+entry.id);
  const dialog=el('relatedDialog'), list=el('relatedItems'), select=el('relatedType');
  select.replaceChildren();
  for(const [kind,names] of availableForms()){
    if(kind!==entry.kind)select.add(new Option(wording(...names),kind));
  }
  el('relatedSource').textContent=source.quoteNo||'#'+entry.id;
  list.replaceChildren();
  for(const [index,item] of source.items.entries()){
    if(!Object.values(item).some(Boolean))continue;
    const label=document.createElement('label'),box=document.createElement('input');
    box.type='checkbox';box.checked=true;box.value=index;
    label.append(box,document.createTextNode(item.name||item.group||String(index+1)));list.append(label);
  }
  el('makeRelated').onclick=()=>{
    const items=Array.from(list.querySelectorAll(':checked'),box=>({...source.items[Number(box.value)]}));
    if(list.childElementCount&&!items.length){el('relatedHint').textContent=wording('เลือกรายการอย่างน้อยหนึ่งรายการ','Select at least one item');return}
    if(!confirm(wording('ใช้เอกสารนี้แทนฉบับร่างบนหน้าจอหรือไม่?','Replace the current draft?')))return;
    // A purchase order shares only the work items with a customer document: no prices or customer details.
    const order=vendorForm(select.value);
    const next=order?partyDraft(source,select.value,items):
      {...newDocument(),docType:select.value,sourceId:String(entry.id),reference:source.quoteNo||'#'+entry.id,items:items.length?items:[blank()]};
    if(order)next.sourceId=String(entry.id);
    else for(const key of ['companyId','customer','customerTh','customerEn','address','recipient','contact','buyer','vendor','taxId','branch','clientSigner','customerEmail','project','poNumber','vat'])if(source[key]!==undefined)next[key]=source[key];
    if(next.docType==='workDelivery'){
      const ref=entry.kind==='tax'?'taxRef':['quotation','detail'].includes(entry.kind)?'quotationRef':null;
      if(ref)for(const item of items)if(!item[ref])item[ref]=source.quoteNo;
    }
    if(!order&&items.length===list.childElementCount)next.discount=source.discount;
    replaceDocument(next);dialog.close();closeArchive();
    el('serverStatus').textContent=wording('สร้างฉบับร่างจาก ','Draft created from ')+(source.quoteNo||'#'+entry.id);
  };
  el('relatedHint').textContent='';dialog.showModal();
}
el('closeRelated').onclick=()=>el('relatedDialog').close();

const backupStamp='cid-boq-backup-time';
const backupDialog=el('backupDialog');
const backupStorageInfo=el('storageInfo');
const retryBackupStorage=localize(el('retryBackupStorage'),['ลองเชื่อมต่ออีกครั้ง','Retry connection']);
let backupStorageRequest=null;

async function loadBackupStorage(){
  backupStorageRequest?.abort();
  const request=new AbortController();
  const timeout=AbortSignal.timeout(10000);
  backupStorageRequest=request;
  retryBackupStorage.hidden=true;
  el('exportAccount').hidden=true;
  localize(backupStorageInfo,['กำลังโหลดข้อมูลจากเครื่องกลาง…','Loading storage details from the host…']);
  try{
    const info=await api('storage',undefined,AbortSignal.any([request.signal,timeout]));
    if(request.signal.aborted||!backupDialog.open)return;
    const storage=info.engine+' · '+info.location;
    localize(backupStorageInfo,['ฐานข้อมูลที่ใช้งาน · '+storage,'Current database · '+storage]);
    el('exportAccount').hidden=!info.canExport;
  }catch(error){
    if(request.signal.aborted||!backupDialog.open)return;
    const status=error.status?' (HTTP '+error.status+')':'';
    localize(backupStorageInfo,timeout.aborted
      ?['เครื่องกลางตอบช้าเกินกำหนด กรุณาลองอีกครั้ง','The host took too long to respond. Please retry.']
      :['โหลดข้อมูลเครื่องกลางไม่สำเร็จ'+status,'Could not load host storage details'+status]);
    retryBackupStorage.hidden=false;
  }finally{
    if(backupStorageRequest===request)backupStorageRequest=null;
  }
}

el('manageBackup').hidden=true;
el('manageBackup').onclick=()=>{
  if(backupDialog.open)return;
  let last=null;
  try{last=localStorage.getItem(backupStamp)}catch{}
  const downloaded=last?new Date(last):null;
  const date=downloaded&&!Number.isNaN(downloaded.getTime())?downloaded.toLocaleString():'';
  localize(el('backupMessage'),date
    ?['ดาวน์โหลดล่าสุดบนเครื่องนี้ · '+date,'Last download on this device · '+date]:'');
  backupDialog.showModal();
  loadBackupStorage();
};
retryBackupStorage.onclick=loadBackupStorage;
backupDialog.addEventListener('close',()=>{
  if(!backupDialog.open)backupStorageRequest?.abort();
});
el('closeBackup').onclick=()=>backupDialog.close();
async function libraryAction(path,payload){
  const response=await fetch('/api/'+path,{method:'POST',headers:documentHeaders({'Content-Type':'application/json'}),body:documentBody(payload)});
  if(!response.ok){const error=await response.json().catch(()=>({}));throw Error(error.error||'HTTP '+response.status)}
  return response.json();
}
el('exportBackup').onclick=async()=>{
  const button=el('exportBackup');button.disabled=true;
  try{
    const file=await libraryAction('backup',{});
    const link=document.createElement('a'),url=URL.createObjectURL(new Blob([JSON.stringify(file)],{type:'application/json'}));
    link.href=url;link.download='CI-D-BOQ-'+file.created.replace(/[:.]/g,'-')+'.json';link.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
    try{localStorage.setItem(backupStamp,file.created)}catch{}
    localize(el('backupMessage'),['ส่งไฟล์ไปยังรายการดาวน์โหลดแล้ว','Backup sent to Downloads']);
  }catch(error){localize(el('backupMessage'),error.message)}
  finally{button.disabled=false}
};
el('restoreBackup').onclick=async()=>{
  const input=el('restoreFile'),file=input.files[0];if(!file){input.click();return}
  const button=el('restoreBackup');button.disabled=true;
  try{
    if(file.size>100000000)throw Error(wording('ไฟล์ใหญ่เกิน 100 MB','File exceeds 100 MB'));
    const payload=JSON.parse(await file.text());
    if(payload.format!=='cid-boq-library-v1'||!Array.isArray(payload.documents)||!Array.isArray(payload.companies))throw Error(wording('รูปแบบไฟล์ไม่ถูกต้อง','Invalid backup format'));
    if(!confirm(wording('กู้รายการที่ยังไม่มีจากไฟล์นี้หรือไม่?','Restore missing entries from this file?')+'\n'+file.name+' · '+payload.documents.length+wording(' เอกสาร',' documents')))return;
    const counts=await libraryAction('restore',payload);
    localize(el('backupMessage'),['กู้คืนแล้ว · '+counts.documents+' เอกสาร · '+counts.companies+' บริษัท',
      'Restored · '+counts.documents+' documents · '+counts.companies+' companies']);
    input.value='';await loadCompanies();
  }catch(error){localize(el('backupMessage'),error.message)}
  finally{button.disabled=false}
};


async function showHistory(entry){
  const list=el('historyEntries');list.replaceChildren();
  const seen=new Set();
  let id=String(entry.id);
  while(id && !seen.has(id)){
    seen.add(id);
    let record;
    try{record=await fetchDocuments('/'+id)}
    catch(error){
      if(error.status!==404)throw error;
      const missing=document.createElement('li');
      missing.textContent=wording('เอกสารต้นทางไม่พร้อมเปิด · ','Source document unavailable · ')+'#'+id;
      list.append(missing);break;
    }
    const row=document.createElement('li'),label=document.createElement('span'),open=document.createElement('button');
    label.textContent=[record.quoteNo||'#'+id,wording(...formNames[record.docType||'quotation']),record.date].filter(Boolean).join(' · ');
    open.type='button';open.dataset.buttonIcon='record';localize(open,['เปิดฉบับนี้','Open this version']);
    const archiveId=id;
    open.onclick=()=>{
      if(!confirm(t('เปิดเอกสารนี้แทนฉบับร่างบนหน้าจอ?')))return;
      loadArchiveDocument(record,archiveEntries.find(item=>String(item.id)===archiveId)||{id:archiveId});
      el('historyDialog').close();closeArchive();
    };
    row.append(label,open);list.append(row);id=record.archiveId||record.sourceId;
  }
  el('historyDialog').showModal();
}
el('closeHistory').onclick=()=>el('historyDialog').close();

async function manageDocument(item,command){
  const titles={
    delete:wording('ย้ายไปถังขยะ','Move to recycle bin'),
    restore:wording('กู้คืนเอกสาร','Restore document'),
    purge:wording('ลบถาวร','Delete permanently'),
    cancel:wording('ยกเลิกเอกสาร','Cancel document'),
    approve:wording('อนุมัติเอกสาร','Approve document')
  };
  const dialog=document.createElement('dialog');
  dialog.className='lifecycle-dialog';dialog.setAttribute('aria-labelledby','lifecycleTitle');
  const form=document.createElement('form');form.method='dialog';
  const title=document.createElement('h2');title.id='lifecycleTitle';title.textContent=titles[command];
  const name=document.createElement('p');name.textContent=item.title||wording('เอกสารไม่มีชื่อ','Untitled document');
  const number=document.createElement('p');number.textContent=wording('เลขที่เอกสาร · ','Document number · ')+(item.number||wording('ยังไม่มีเลขที่','Unassigned'))+' · #'+item.id;
  form.append(title,name,number);
  if(command==='delete'&&item.state==='cancelled'){
    form.append(localize(document.createElement('p'),['เอกสารจะยังมีสถานะยกเลิกและเก็บประวัติเดิมไว้ในถังขยะ',
      'The document will remain cancelled and its history will be kept in the recycle bin.']));
  }
  const accountingPurge=command==='purge'&&item.protection==='accounting';
  const basis=accountingPurge?listControl(form,['เงื่อนไขที่ยืนยัน','Eligibility confirmation'],[
    ['',['เลือกเงื่อนไข','Choose a basis']],
    ['test',['เป็นข้อมูลทดสอบและไม่เคยออกจริง','Test record never officially issued']],
    ['retention_complete',['ตรวจสอบแล้วว่าพ้นข้อกำหนดการเก็บรักษา','Retention requirements verified as complete']]
  ]):null;
  if(basis){basis.required=true;basis.name='retentionBasis'}
  let verifiedOn,reference;
  const reason=command==='cancel'?input(form,['เหตุผลที่ยกเลิก','Cancellation reason'],'','textarea'):
    accountingPurge?input(form,['เหตุผลหรือหลักฐานอ้างอิง','Reason or supporting reference'],'','textarea'):null;
  if(reason){reason.required=true;reason.maxLength=500;reason.oninput=()=>reason.setCustomValidity('')}
  if(accountingPurge){
    reason.maxLength=480;reason.name='retentionReason';
    const verification=document.createElement('div');
    form.append(verification);
    verifiedOn=input(verification,['วันที่ตรวจสอบการเก็บรักษา','Retention verification date'],'','date');
    reference=input(verification,['เลขอ้างอิงหลักฐานฝ่ายบัญชี','Accounting evidence reference']);
    verifiedOn.name='retentionVerifiedOn';reference.name='retentionReference';
    reference.maxLength=96;
    const updateVerification=()=>{
      const needed=basis.value==='retention_complete';
      verification.hidden=!needed;
      verifiedOn.required=reference.required=needed;
      reason.maxLength=needed?320:480;
    };
    basis.addEventListener('change',updateVerification);
    updateVerification();
    form.append(localize(document.createElement('p'),['หากเคยใช้จริงและยังไม่แน่ใจเรื่องระยะเวลาเก็บ ให้กลับไปตรวจสอบกับฝ่ายบัญชีก่อน',
      'If the record was used and retention is uncertain, check with Accounting before continuing.']));
  }
  if(command==='purge'){
    const warning=document.createElement('p');warning.textContent=wording('การลบถาวรไม่สามารถกู้คืนได้','Permanent deletion cannot be reversed.');
    form.append(warning);
  }
  const buttons=document.createElement('div');buttons.className='row-actions';
  const close=localize(document.createElement('button'),['กลับ','Go back']);
  close.type='button';close.autofocus=true;
  close.onclick=()=>dialog.close();
  const submit=document.createElement('button');submit.textContent=titles[command];
  submit.dataset.buttonIcon={delete:'trash',restore:'restore',purge:'purge',cancel:'cancel',approve:'check'}[command];
  submit.className=['delete','purge','cancel'].includes(command)?'danger-action':'primary';
  buttons.append(close,submit);form.append(buttons);dialog.append(form);document.body.append(dialog);
  const confirmed=await new Promise(resolve=>{
    form.onsubmit=event=>{
      event.preventDefault();
      if(reason&&!reason.value.trim()){
        reason.setCustomValidity(wording('กรุณาระบุเหตุผล','Enter a reason'));reason.reportValidity();return;
      }
      dialog.close('confirmed');
    };
    dialog.addEventListener('close',()=>resolve(dialog.returnValue==='confirmed'),{once:true});
    dialog.showModal();
  });
  dialog.remove();
  if(!confirmed)return false;
  const evidence=accountingPurge?{changed:item.changed,retention:{basis:basis.value,reason:reason.value,
    verifiedOn:verifiedOn.value,reference:reference.value}}:{};
  await api('lifecycle',{entity:item.entity,id:item.id,action:command,
    reason:command==='cancel'?reason.value:undefined,...evidence});
  refreshBusinessAlerts(true);toast(titles[command]);return true;
}

if(location.protocol==='http:'||location.protocol==='https:'){
  el('logout').hidden=false;
  el('logout').onclick=async()=>{
    try{
      await autosave();
      if(JSON.stringify(data)!==draftSaved&&!confirm(wording('ร่างยังไม่ซิงค์ ออกจากระบบหรือไม่?','Draft not synced. Sign out?')))return;
      const response=await fetch('/api/logout',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
      if(response.ok||response.status===401){identity=null;location.replace('/')}
      else throw Error('HTTP '+response.status);
    }catch(error){el('serverStatus').textContent=error.message}
  };
  window.addEventListener('pageshow',event=>{if(event.persisted)location.reload()});
}
