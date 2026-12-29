'use strict';
let identity=null,companySettings=null;
let settingsRequest=null;
function fetchDocumentSettings(){
 if(!settingsRequest){
  const previous=companySettings;
  settingsRequest=api('company-info').then(latest=>{
   if(companySettings!==previous)return false;
   companySettings=latest;
   if(!manualDocumentOrientation&&latest.document?.layout!==previous?.document?.layout)defaultOrientation();
   return JSON.stringify(latest)!==JSON.stringify(previous);
  }).finally(()=>{settingsRequest=null});
 }
 return settingsRequest;
}
async function loadDocumentSettings(){
 if(!identity)return;
 try{await fetchDocumentSettings()}
 catch(error){toast(error.message,'error')}
}
let openedArchive=null,defaultAuthor=true;
let draftId=crypto.randomUUID(),draftRevision=0,draftSaved='',draftInFlight=null,draftConflict=false,draftPending=null,draftRejected='';
// The draft left on the other side, so that a look at a purchase order and back keeps the work.
let partyStash=null;
const originalNew=newDocument;
newDocument=function(){const doc=originalNew();if(companySettings){doc.vat=companySettings.vat;doc.issuerSnapshot=JSON.stringify(companySettings)}return doc};
async function api(path,body,signal=AbortSignal.timeout(25000)){
 const options=body===undefined?{}:{method:'POST',headers:documentHeaders({'Content-Type':'application/json'}),body:documentBody(body)};
 let response;
 try{response=await fetch('/api/'+path,{...options,signal})}
 catch(error){if(error.name!=='AbortError')appAlerts.connection('offline');throw error}
 let payload;
 try{payload=await response.json()}
 catch(error){
  if(response.ok){
   if(error.name==='AbortError')throw error;
   appAlerts.connection('unavailable');
   throw Error(wording('ได้รับข้อมูลจากเครื่องกลางไม่ครบ กรุณาลองอีกครั้ง','Incomplete response from host. Please retry.'));
  }
  payload={};
 }
 if(response.ok&&(!payload||typeof payload!=='object')){
  appAlerts.connection('unavailable');
  throw Error(wording('รูปแบบคำตอบจากเครื่องกลางไม่ถูกต้อง','Invalid response from host.'));
 }
 appAlerts.connection(response.status===401?'expired':response.status>=500?'unavailable':'online');
 if(response.status===401){el('syncStatus').textContent=wording('เซสชันหมดอายุ กรุณาเข้าสู่ระบบใหม่','Session expired. Sign in again.');throw Error('Please sign in again')}
 if(!response.ok){const error=Error(payload?.error||'HTTP '+response.status);error.status=response.status;throw error}
 return payload;
}
function label(th,en){return wording(th,en)}
// Leave the open draft as it is and show the one for the vendor (or customer) side.
async function switchParty(kind){
 if(!canUseForm(kind))return;
 try{
  await autosave();
  if(identity&&JSON.stringify(data)!==draftSaved&&data.items.some(item=>Object.values(item).some(Boolean))
     &&!confirm(label('ร่างปัจจุบันยังไม่ได้ซิงก์ ต้องการเปลี่ยนประเภทต่อหรือไม่?','The current draft is unsynced. Change type anyway?'))){
   render();return;
  }
  const leaving={vendor:vendorForm(data.docType),data:structuredClone(data),id:draftId,revision:draftRevision,saved:draftSaved,defaultAuthor,archive:openedArchive};
  const back=partyStash?.vendor===vendorForm(kind)?partyStash:null;
  if(back){
   replaceDocument(back.data);
   setDraft(back.id,back.revision);draftSaved=back.saved;defaultAuthor=back.defaultAuthor;openedArchive=back.archive;
   render();save();
   if(data.docType!==kind){el('docType').value=kind;el('docType').dispatchEvent(new Event('input'))}
  }else{replaceDocument(partyDraft(data,kind));defaultAuthor=true}
  partyStash=leaving;
  el('serverStatus').textContent=back?label('กลับมาที่ร่างเดิม','Back to the draft you left')
   :label('เปิดร่างใหม่ คัดลอกเฉพาะรายการงาน กรุณากรอกคู่ค้าและราคา','New draft with the work items only. Enter the other party and prices.');
 }catch(error){showError(error)}
}
function autosave(){
 if(!identity||draftConflict)return Promise.resolve();
 if(!draftInFlight)draftInFlight=syncDraft().finally(()=>{draftInFlight=null;appAlerts.update()});
 return draftInFlight;
}
async function syncDraft(){
 while(identity&&!draftConflict){
  if(!draftPending){
   const snapshot=JSON.stringify(data);
   if(snapshot===draftSaved||snapshot===draftRejected)return;
   const invalid=invalidDocumentControl();
   if(invalid){
    el('syncStatus').textContent=draftProblem(invalid);
    return;
   }
   draftPending={id:draftId,revision:draftRevision,snapshot};
   writeLocal(key,snapshot);
   writeLocal(key+'-draft',JSON.stringify({id:draftId,revision:draftRevision}));
   writeLocal(key+'-draft-pending',JSON.stringify(draftPending));
  }
  const pending=draftPending;
  try{
   const result=await api('drafts',{id:pending.id,revision:pending.revision,document:JSON.parse(pending.snapshot)});
   if(pending!==draftPending)return;
   if(!Number.isSafeInteger(result.revision)||result.revision<1)throw Error(wording('ยังยืนยันการบันทึกร่างไม่ได้','Draft save not confirmed.'));
   draftRevision=result.revision;draftSaved=pending.snapshot;draftPending=null;draftRejected='';
   writeLocal(key+'-draft',JSON.stringify({id:draftId,revision:draftRevision}));
   removeLocal(key+'-draft-pending');
   el('syncStatus').textContent=label('บันทึกร่างบนเซิร์ฟเวอร์แล้ว','Draft saved on server');
  }catch(error){
   if(pending!==draftPending)return;
   if(error.status===400||error.status===413){
    // The server rejected this payload before saving. Keep the local edit, not the retry.
    draftRejected=pending.snapshot;
    draftPending=null;
    removeLocal(key+'-draft-pending');
    if(JSON.stringify(data)!==draftRejected)continue;
   }
   if(error.status===409){
    draftConflict=true;
    toast(error.message);
   }
   el('syncStatus').textContent=error.message;
   return;
  }
 }
}
window.addEventListener('beforeunload',event=>{
 if(identity&&JSON.stringify(data)!==draftSaved){event.preventDefault();event.returnValue=''}
});
const originalReplace=replaceDocument;
function setDraft(id,revision){
 draftId=id;draftRevision=revision;draftConflict=false;draftPending=null;draftRejected='';partyStash=null;
 appAlerts.update();
 removeLocal(key+'-draft-pending');
 writeLocal(key+'-draft',JSON.stringify({id,revision}));
}
replaceDocument=function(doc){
 openedArchive=null;defaultAuthor=false;
 el('serverStatus').textContent='';
 el('signerImage').content.replaceChildren();
 setDraft(crypto.randomUUID(),0);draftSaved='';
 originalReplace({...doc,signatureMode:identity.canSign?doc.signatureMode:'manual'});
 assignAuthor();
};
function loadArchiveDocument(doc,entry){
 replaceDocument({...doc,archiveId:String(entry.id)});
 openedArchive=entry;
 el('serverStatus').textContent=entry.state==='cancelled'
  ?label('เอกสารถูกยกเลิก','Document cancelled')
  :t('เปิดเอกสารฉบับที่')+' #'+entry.id;
}
el('author').addEventListener('input',()=>{defaultAuthor=false});
function showWorkspace(title,target){
 closeArchive();el('workspaceMessage').textContent='';document.body.classList.remove('preview','archive-view');
 document.body.classList.add('workspace-view');
 el('workspace').hidden=false;localize(el('workspaceTitle'),title);
 const content=document.createElement('div');content.id='workspaceContent';content.dataset.page=target;
 content.reloadForm=({settings:settingsPage,system:systemPage})[target];
 content.oninput=()=>{content.dataset.edited='true'};
 el('workspaceContent').replaceWith(content);
 selectNav(target);
 return content;
}
let workspaceRequest=0;
function exitWorkspace(){
 workspaceRequest++;
 document.body.classList.remove('workspace-view');el('workspace').hidden=true;
 el('workspace').removeAttribute('aria-busy');el('workspace').style.minHeight='';selectNav('editor');
}
el('workspaceClose').onclick=exitWorkspace;
const originalPaint=paintNav;
let navSignature='';
paintNav=function(){
 const nav=el('sideNav');
 // Only the account and the language change the menu. Rebuilding it on every edit replays its animations.
 const signature=identity?JSON.stringify([language,identity.id,identity.role,identity.username]):'';
 if(signature&&signature===navSignature&&nav.querySelector('[data-view=dashboard]'))return selectNav(navTarget);
 navSignature=signature;
 const focusedView=nav.contains(document.activeElement)?document.activeElement.dataset.view:null;
 originalPaint();
 if(!identity)return;
 const home=document.createElement('button');home.dataset.view='dashboard';home.textContent=label('ภาพรวม','Dashboard');
 navIcon(home);
 home.onclick=()=>activate(home,dashboard);el('sideNav').prepend(home);
 for(const [key,th,en,action] of [
  ['customers','ลูกค้า','Customers',customersPage],['drafts','ฉบับร่าง','Drafts',draftPage],['profile','โปรไฟล์ของฉัน','My profile',profilePage],
  ['area','งานวิศวกรรม','Engineering',engineeringPage],
  ...businessNavigation(),
  ['employees','รายชื่อพนักงาน','Employees',employeesPage],
  ['payroll','เวลางานและค่าจ้าง','Attendance & payroll',payrollPage],
  ...(['ceo','admin'].includes(identity.role)?[['recycle','ถังขยะ','Recycle bin',recyclePage]]:[]),
  ...(identity.role==='admin'?[
   ['users','จัดการผู้ใช้','Users & roles',usersPage],
   ['settings','ตั้งค่าบริษัท','Company settings',settingsPage],['audit','ประวัติการใช้งาน','Activity log',auditPage],
   ['system','สถานะระบบ','System status',systemPage]
  ]:[])
 ]){
  const button=document.createElement('button');button.dataset.view=key;button.textContent=label(th,en);
  if(key==='profile')paintProfileNav(button);
  else navIcon(button);
  if(['customers','users'].includes(key))button.dataset.sectionStart='';
  button.onclick=()=>activate(button,action);
  el('sideNav').append(button);
 }
 selectNav(navTarget);
 if(focusedView)nav.querySelector(`[data-view="${CSS.escape(focusedView)}"]`)?.focus({preventScroll:true});
};
async function activate(button,fn){
 const request=++workspaceRequest,card=el('workspace');
 // Hold the card at its height until the next page is drawn, so it does not collapse and grow again.
 const height=card.hidden?0:card.offsetHeight;
 card.style.minHeight=height?height+'px':'';
 selectNav(button.dataset.view);
 card.setAttribute('aria-busy','true');
 try{await fn()}catch(error){if(request===workspaceRequest)showError(error)}
 finally{if(request===workspaceRequest){card.removeAttribute('aria-busy');card.style.minHeight=''}}
}
function showError(error){el('workspaceMessage').textContent=error.message;toast(error.message,'error')}
function input(form,title,value='',type='text'){
 const row=document.createElement('label');row.append(localize(document.createElement('span'),title));
 const field=document.createElement(type==='textarea'?'textarea':'input');
 if(type!=='textarea')field.type=type;
 field.value=value;row.append(field);form.append(row);return field;
}
function action(text,fn,parent,icon){
 const button=document.createElement('button');button.type='button';
 if(icon)button.dataset.buttonIcon=icon;
 button.append(localize(document.createElement('span'),text));
 button.onclick=async()=>{
  if(button.getAttribute('aria-busy')==='true')return;
  el('workspaceMessage').textContent='';
  try{
   const result=fn();
   if(result?.then){button.setAttribute('aria-busy','true');await result}
  }catch(error){showError(error)}
  finally{button.removeAttribute('aria-busy')}
 };
 parent.append(button);return button;
}
function rowActions(cell){
 cell.classList.add('action-cell');
 const group=document.createElement('div');group.className='compact-actions';cell.append(group);return group;
}
function table(parent,headers){
 const wrapper=document.createElement('div');wrapper.className='table-scroll';const table=document.createElement('table');
 const head=table.createTHead().insertRow();for(const text of headers){const cell=localize(document.createElement('th'),text);cell.scope='col';head.append(cell)}
 wrapper.append(table);parent.append(wrapper);return table.createTBody();
}
function workspaceList(view,path,headers,draw,options={}){
 const controls=document.createElement('div'),footer=document.createElement('div');
 view.append(controls);
 const filter=options.filters&&listControl(controls,['ตัวกรอง','Filter'],options.filters);
 const extra=options.extra?options.extra(controls):{};
 const body=table(view,headers);view.append(footer);
 const state=document.createElement('p');state.className='list-notice';state.hidden=true;
 state.setAttribute('role','status');view.insertBefore(state,body.closest('.table-scroll'));
 return pagedList({controls,footer,filter,sort:options.sort,sortFields:options.sortFields,filters:extra,initialSearch:options.initialSearch,
  request:(query,signal)=>api(path+query,undefined,signal),
  onLoading:()=>{state.hidden=false;localize(state,['กำลังโหลด…','Loading…'])},
  onError:error=>{options.onError?.(error);state.hidden=false;state.textContent=error.message;showError(error)},
  draw:(items,result)=>{options.onResults?.(result);state.hidden=true;body.replaceChildren();if(items.length)draw(body,items,result);else{
   const cell=body.insertRow().insertCell();cell.colSpan=headers.length;
   localize(cell,['ไม่พบรายการ','No matching records']);
  }}});
}
async function draftPage(initialSearch=''){
 const view=showWorkspace(['ฉบับร่างบนเซิร์ฟเวอร์','Server drafts'],'drafts');
 if(JSON.stringify(data)!==draftSaved)listNotice(view.appendChild(document.createElement('div')),
  ['เอกสารที่เปิดอยู่มีการแก้ไขที่ยังไม่ซิงก์','The open document contains unsynced edits']);
 const toolbar=document.createElement('div');toolbar.className='page-actions';view.append(toolbar);
 const requireSaved=()=>{
  if(JSON.stringify(data)!==draftSaved)throw Error(label('ยังไม่ได้บันทึกฉบับร่าง','Draft has unsaved changes'));
 };
 action(['บันทึกร่างปัจจุบัน','Save current draft'],async()=>{
  await autosave();requireSaved();await draftPage();
 },toolbar).classList.add('primary');
 action(['เก็บเป็นร่างใหม่','Save as another draft'],async()=>{
  setDraft(crypto.randomUUID(),0);draftSaved='';await autosave();requireSaved();await draftPage();
 },toolbar);
 const dates=new Intl.DateTimeFormat(language==='th'?'th-TH':'en-GB',{dateStyle:'medium',timeStyle:'short'});
 const reload=workspaceList(view,'drafts',[['เลขที่ฉบับร่าง','Draft number'],['ประเภท','Type'],['ลูกค้า','Customer'],
  ['โครงการ','Project'],['ผู้สร้าง','Creator'],['แก้ไขล่าสุด','Updated'],['สถานะ','Status'],['จัดการ','Actions']],(body,drafts)=>{
 for(const row of drafts){
  const tr=body.insertRow();
  const key=tr.insertCell();key.className='draft-key';
  key.textContent=row.document.quoteNo||(row.id.length>20?'#'+row.id.slice(0,8):row.id);
  key.title=row.id;
  localize(tr.insertCell(),formNames[row.document.docType||'quotation']);
  for(const value of [row.document.customer,row.document.project])tr.insertCell().textContent=value||'—';
  const owner=document.createElement('span');owner.className='draft-owner';owner.textContent=row.owner||'—';
  if(row.owner)owner.title=row.owner;
  tr.insertCell().append(owner);
  const date=tr.insertCell();
  const updated=new Date(row.updated);
  date.textContent=Number.isNaN(updated.getTime())?'—':dates.format(updated);
  listBadge(tr.insertCell(),row.state,{active:['ฉบับร่าง','Draft'],issued:['ออกเอกสารแล้ว','Issued']});
  const actions=rowActions(tr.insertCell());
  const open=async(edit=false)=>{
   if(JSON.stringify(data)!==draftSaved){
    await autosave();
    if(JSON.stringify(data)!==draftSaved&&!confirm(label('ฉบับปัจจุบันยังไม่ได้ซิงก์ เปิดฉบับอื่นหรือไม่?','The current draft is unsynced. Open another draft?')))return;
   }
   if(edit){
    openedArchive=null;defaultAuthor=false;setDraft(row.id,row.revision);
    el('serverStatus').textContent='';
    originalReplace(row.document);assignAuthor();draftSaved=JSON.stringify(data);draftConflict=false;save();
    refreshArchiveStatus();
   }else{
    const {archiveId,editionBase,recordedBy,...copy}=row.document;
    if(row.state==='issued')copy.quoteNo='';
    replaceDocument(copy);
   }
   exitWorkspace();
  };
  if(row.state==='active'&&row.owned)action(['เปิดแก้ไข','Open draft'],()=>open(true),actions);
  action(['คัดลอก','Copy'],()=>open(),actions);
  if(row.issuedDocument&&['active','cancelled'].includes(row.issuedDocumentState))action(['ดูเอกสารที่ออก','View issued document'],async()=>{
   const saved=await fetchDocuments('/'+row.issuedDocument),state=await api('document-state/'+row.issuedDocument);
   loadArchiveDocument(saved,{id:row.issuedDocument,...state});await openPreview(false);
  },actions);
  if(row.issuedDocument&&['deleted','cancelled_bin','purged'].includes(row.issuedDocumentState)){
   const text=row.issuedDocumentState==='purged'
    ?['เอกสารที่ออกถูกลบถาวรแล้ว','Issued document permanently deleted']
    :['เอกสารที่ออกอยู่ในถังขยะ','Issued document is in the recycle bin'];
   actions.append(localize(document.createElement('small'),text));
  }
  if(row.owned||identity.role==='admin')action(['ลบ','Delete'],async()=>{
   const item={entity:'draft',id:row.id,title:row.document.project||row.document.customer,number:row.document.quoteNo};
   if(!await manageDocument(item,'delete'))return;
   if(row.id===draftId){
    replaceDocument(newDocument());defaultAuthor=true;
    draftSaved=JSON.stringify(data);
    el('syncStatus').textContent=label('ย้ายฉบับร่างไปถังขยะแล้ว','Draft moved to recycle bin');
   }
   await reload();
  },actions).className='danger-action';
 }
 },{initialSearch,filters:[['',['ทุกประเภท','All types']],...availableForms()],
     sortFields:[['updated',['วันที่แก้ไข','Updated']],['customer',['ลูกค้า','Customer']],['project',['โครงการ','Project']]],
     extra:controls=>({state:listControl(controls,['สถานะ','Status'],[
      ['',['ทุกสถานะ','All statuses']],['active',['ฉบับร่าง','Draft']],['issued',['ออกเอกสารแล้ว','Issued']]])})});
 await reload();
}
async function refreshArchiveStatus(){
 const id=data.archiveId;
 if(!id)return;
 try{
  const status=await api('document-state/'+id);
  if(id===data.archiveId)openedArchive=status;
 }catch(error){if(id===data.archiveId)el('serverStatus').textContent=error.message}
}
const recycleProtection={
 accounting:['เอกสารบัญชี ต้องยืนยันรายฉบับ','Accounting record requires individual confirmation'],
 references:['ยังถูกอ้างอิงจากเอกสาร ฉบับร่าง หรือโครงการ','Referenced by a document, draft or project'],
 receivable:['ยังเชื่อมกับรายการลูกหนี้','Linked to a receivable'],
 stale:['รายการมีการเปลี่ยนแปลง กรุณาเลือกใหม่หลังรีเฟรช','The item changed. Select it again after refreshing.']
};
async function recyclePage(){
 const view=showWorkspace(['ถังขยะ','Recycle bin'],'recycle');
 const selected=new Map();
 const choices=[];
 const selectAll=document.createElement('input');selectAll.type='checkbox';
 selectAll.title=label('เลือกทั้งหมดในหน้านี้','Select all on this page');
 selectAll.setAttribute('aria-label',selectAll.title);
 selectAll.onchange=()=>{
  const checked=selectAll.checked;
  for(const {check,key,item} of choices){
   check.checked=checked;
   if(checked)selected.set(key,item);else selected.delete(key);
  }
  updateSelection();
 };
 const toolbar=document.createElement('div');toolbar.className='list-controls';view.append(toolbar);
 const restore=action(['กู้คืนที่เลือก','Restore selected'],()=>bulk('restore',[...selected.values()]),toolbar);
 const purge=action(['ลบที่เลือกถาวร','Delete selected permanently'],()=>bulk('purge',[...selected.values()]),toolbar);
 purge.className='danger-action';
 const empty=action(['ล้างถังขยะ','Empty recycle bin'],async()=>bulk('empty',await api('recycle-bin')),toolbar);
 empty.className='danger-action';
 const selection=document.createElement('small');toolbar.append(selection);
 const feedback=document.createElement('div');
 feedback.className='list-notice';feedback.setAttribute('role','status');feedback.hidden=true;
 view.append(feedback);
 function updateSelection(){
  const checked=choices.filter(({check})=>check.checked).length;
  selectAll.disabled=choices.length===0;
  selectAll.checked=choices.length>0&&checked===choices.length;
  selectAll.indeterminate=checked>0&&checked<choices.length;
  const protectedCount=[...selected.values()].filter(item=>item.protection).length;
  restore.disabled=selected.size===0;
  purge.disabled=selected.size===protectedCount;
  localize(selection,[selected.size+' รายการที่เลือก'+(protectedCount?' · ยืนยันรายฉบับ '+protectedCount:''),
                      selected.size+' selected'+(protectedCount?' · '+protectedCount+' require individual confirmation':'')]);
 }
 async function bulk(command,items){
  const candidates=command==='restore'?items:items.filter(item=>!item.protection);
  if(!candidates.length){
   feedback.replaceChildren(localize(document.createElement('span'),items.length
    ?['กรุณาใช้ปุ่มลบถาวรในแต่ละแถวเพื่อยืนยันเอกสารบัญชี','Use the delete button in each row to confirm accounting documents']
    :['ถังขยะไม่มีรายการ','The recycle bin is empty']));
   feedback.hidden=false;
   return;
  }
  if(!await confirmRecycle(command,candidates,items.length-candidates.length))return;
  const result=await api('lifecycle/batch',{action:command,items:candidates.map(({entity,id,changed})=>({entity,id,changed}))});
  if(!view.isConnected)return;
  const itemKey=({entity,id})=>entity+':'+id;
  const submitted=new Map(candidates.map(item=>[itemKey(item),item]));
  for(const key of submitted.keys())selected.delete(key);
  updateSelection();
  const skipped=result.skipped.length+items.length-candidates.length;
  const message=[result.changed+' รายการสำเร็จ · ข้าม '+skipped,
                 result.changed+' completed · '+skipped+' skipped'];
  feedback.replaceChildren(localize(document.createElement('strong'),message));
  if(result.skipped.length){
   const detail=document.createElement('ul');
   for(const item of result.skipped){
    const number=submitted.get(itemKey(item))?.number||'#'+item.id;
    const reason=recycleProtection[item.code]||[item.reason,item.reason];
    detail.append(localize(document.createElement('li'),reason.map(text=>number+' · '+text)));
   }
   feedback.append(detail);
  }
  feedback.hidden=false;
  toast(label(...message));
  await reload();
 }
 const reload=workspaceList(view,'recycle-bin',[['เลือก','Select'],['เอกสาร','Document'],['เลขที่','Number'],['ย้ายเมื่อ','Deleted'],['จัดการ','Actions']],(body,entries)=>{
 for(const item of entries){
  const row=body.insertRow();
  const key=item.entity+':'+item.id;
  const check=document.createElement('input');check.type='checkbox';check.checked=selected.has(key);
  check.setAttribute('aria-label',item.number||item.title||String(item.id));
  check.onchange=()=>{
   if(check.checked)selected.set(key,item);else selected.delete(key);
   updateSelection();
  };
  choices.push({check,key,item});row.insertCell().append(check);
  const documentCell=row.insertCell();
  documentCell.textContent=[item.title,item.owner].filter(Boolean).join(' · ')||'—';
  if(item.protection){
   const note=localize(document.createElement('small'),recycleProtection[item.protection]);
   note.className='recycle-retention';
   if(item.cancellationReason)note.title=item.cancellationReason;
   documentCell.append(note);
  }
  row.insertCell().textContent=item.number||'#'+item.id;
  row.insertCell().textContent=new Date(item.changed).toLocaleString();
 const controls=rowActions(row.insertCell());
  action(['กู้คืน','Restore'],async()=>{if(await manageDocument(item,'restore'))await recyclePage()},controls);
  action(['ลบถาวร','Delete permanently'],async()=>{
   if(!item.protection)return bulk('purge',[item]);
   if(await manageDocument(item,'purge')){
    selected.delete(key);
    await reload();
   }
  },controls).className='danger-action';
 }
 updateSelection();
 },{onResults:()=>{choices.length=0;updateSelection()},
     extra:controls=>({state:listControl(controls,['การเก็บรักษา','Retention'],[
      ['',['ทั้งหมด','All records']],['candidates',['ตรวจเพื่อลบถาวร','Review for deletion']],
      ['protected',['ยืนยันเป็นรายฉบับ','Individual confirmation']]
     ])}),
     filters:[['',['ทุกประเภท','All types']],['document',['เอกสาร','Documents']],['draft',['ฉบับร่าง','Drafts']]]});
 const selectionHeading=view.querySelector('thead th');
 delete selectionHeading.dataset.langTh;delete selectionHeading.dataset.langEn;
 selectionHeading.replaceChildren(selectAll);
 view.addEventListener('input',event=>{
  if(!event.target.matches('input[type=search], select'))return;
  selected.clear();
  for(const {check} of choices)check.checked=false;
  updateSelection();
 });
 updateSelection();await reload();
}
async function confirmRecycle(command,items,protectedCount=0){
 const dialog=document.createElement('dialog');dialog.className='lifecycle-dialog';
 const form=document.createElement('form');form.method='dialog';
 const restore=command==='restore';
 const title=localize(document.createElement('h2'),restore?['กู้คืน '+items.length+' รายการ','Restore '+items.length+' records']:
  ['ยืนยันลบถาวร '+items.length+' รายการ','Confirm permanent deletion of '+items.length+' records']);
 form.append(title);
 if(!restore)form.append(localize(document.createElement('p'),['ระบบจะข้ามรายการที่ยังถูกอ้างอิง การลบถาวรกู้คืนไม่ได้','Items still in use will be skipped. Permanent deletion cannot be undone.']));
 if(protectedCount)form.append(localize(document.createElement('p'),
  ['ข้าม '+protectedCount+' รายการที่ต้องยืนยันรายฉบับ',protectedCount+' records require individual confirmation']));
 const list=document.createElement('ul');list.className='recycle-confirm-list';
 for(const item of items){const li=document.createElement('li');li.textContent=[item.number||'#'+item.id,item.title].filter(Boolean).join(' · ');list.append(li)}
 form.append(list);
 const actions=document.createElement('div');actions.className='row-actions';
 action(['กลับ','Go back'],()=>dialog.close('dismissed'),actions).autofocus=true;
 const confirm=localize(document.createElement('button'),['ยืนยัน','Confirm']);
 confirm.value='confirmed';confirm.className=restore?'primary':'danger-action';
 actions.append(confirm);form.append(actions);dialog.append(form);document.body.append(dialog);
 return new Promise(resolve=>{
  dialog.addEventListener('close',()=>{resolve(dialog.returnValue==='confirmed');dialog.remove()},{once:true});
  dialog.showModal();
 });
}
async function passwordPage(){
 const view=showWorkspace(['บัญชีของฉัน','My account'],'profile');
 const who=document.createElement('p');who.textContent=identity.username+' · '+roleLabel(identity.role);view.append(who);
 const form=document.createElement('div');form.className='settings-form';view.append(form);
 const old=input(form,['รหัสผ่านปัจจุบัน','Current password'],'','password');
 const next=input(form,newPasswordLabel,'','password');
 const again=input(form,['ยืนยันรหัสผ่าน','Confirm password'],'','password');
 old.autocomplete='current-password';next.autocomplete=again.autocomplete='new-password';
 action(['เปลี่ยนรหัสผ่าน','Change password'],async()=>{
  validatePasswordLength(next.value);
  if(next.value!==again.value)throw Error(label('รหัสผ่านไม่ตรงกัน','Passwords do not match'));
  await autosave();await api('password',{current:old.value,password:next.value});identity=null;location.replace('/');
 },form);
}
async function settingsPage(){
 const view=showWorkspace(['ตั้งค่าเอกสารส่วนกลาง','Central document settings'],'settings');
 const snapshot=await api('settings-revision'),current=snapshot.settings;
 const form=document.createElement('div');form.className='settings-form';view.append(form);
 let currentRevision=snapshot.revision;
 const values={};
 for(const [key,title] of Object.entries({nameTh:['ชื่อบริษัทภาษาไทย','Company name (Thai)'],nameEn:['ชื่อบริษัทภาษาอังกฤษ','Company name (English)'],taxId:['เลขประจำตัวผู้เสียภาษี','Tax ID'],address:['ที่อยู่','Address'],contact:['ผู้ติดต่อ','Contact'],email:['อีเมล','Email'],vat:'VAT %'}))values[key]=input(form,title,current[key]);
 const logo=input(form,['โลโก้ (PNG / JPEG)','Logo (PNG / JPEG)'],'','file');logo.accept='image/png,image/jpeg';
 const remove=input(form,['ใช้โลโก้เริ่มต้น','Use default logo'],'','checkbox');
 const configuration={...documentDefaults,...current.document},options={};
 for(const [key,caption] of Object.entries({
  website:['เว็บไซต์','Website'],header:['หัวเอกสารเพิ่มเติม','Document header'],footer:['ท้ายเอกสารเพิ่มเติม','Document footer'],
  standardInfo:['ข้อมูลมาตรฐาน','Standard information'],terms:['เงื่อนไขส่วนกลาง','Standard terms'],
  bank:['ข้อมูลโอนเงิน','Bank instructions'],fontSize:['ขนาดตัวอักษร (pt)','Font size (pt)']
 }))options[key]=input(form,caption,configuration[key],key==='website'?'url':key==='fontSize'?'number':'textarea');
 options.fontSize.min=8;options.fontSize.max=15;options.fontSize.step='.1';
 options.accent=input(form,['สีเอกสาร','Document colour'],configuration.accent,'color');
 options.font=listControl(form,['แบบอักษร','Font'],['Leelawadee UI','Tahoma','Arial','Segoe UI'].map(x=>[x,x]));
 options.layout=listControl(form,['แนวกระดาษเริ่มต้น','Default paper orientation'],[
  ['auto',['ตามชนิดเอกสาร','By document type']],['portrait',['แนวตั้ง','Portrait']],['landscape',['แนวนอน','Landscape']]]);
 options.template=listControl(form,['แม่แบบ','Template'],[['classic',['มาตรฐาน','Standard']],['compact',['กะทัดรัด','Compact']]]);
 for(const key of ['font','layout','template'])options[key].value=configuration[key];
 const prefixes={};for(const kind of Object.keys(current.prefixes))prefixes[kind]=input(form,['คำนำหน้า · '+formNames[kind][0],'Prefix · '+formNames[kind][1]],current.prefixes[kind]);
 action(['บันทึกตั้งค่า','Save settings'],async()=>{
  const result={...current};for(const [k,v] of Object.entries(values))result[k]=v.value;
  result.prefixes=Object.fromEntries(Object.entries(prefixes).map(([k,v])=>[k,v.value]));
  result.document=Object.fromEntries(Object.entries(options).map(([k,v])=>[k,v.value]));
  if(remove.checked)result.logo='';
  if(logo.files[0]){
   if(logo.files[0].size>500000)throw Error('Logo must be smaller than 500 KB');
   result.logo=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(logo.files[0])});
  }
  const response=await api('settings',{...result,_revision:currentRevision});
  currentRevision=response.revision;Object.assign(current,result);companySettings=result;
  delete view.dataset.edited;
  defaultOrientation();
  el('workspaceMessage').textContent=label('บันทึกแล้ว เอกสารทุกฉบับใช้การตั้งค่าล่าสุด','Saved. Documents now use the latest settings.');
 },form);
}
function validDraftMeta(value){
 return typeof value?.id==='string'&&uuidPattern.test(value.id)&&Number.isSafeInteger(value.revision)&&value.revision>=0;
}
function validLocalDraft(doc){
 const two=/^\d{0,9}(?:\.\d{0,2})?$/,three=/^\d{0,9}(?:\.\d{0,3})?$/;
 const numeric=(value,pattern)=>value==null||(['string','number'].includes(typeof value)&&pattern.test(value));
 return Array.isArray(doc?.items)&&(!doc.docType||Object.hasOwn(formNames,doc.docType))&&
  numeric(doc.vat,two)&&numeric(doc.discount,two)&&doc.items.every(item=>
   item&&typeof item==='object'&&!Array.isArray(item)&&numeric(item.qty,three)&&
   ['material','labor','sale'].every(field=>numeric(item[field],two)));
}
function validPendingDraft(value){
 return validDraftMeta(value)&&typeof value.snapshot==='string'&&validLocalDraft(JSON.parse(value.snapshot));
}
el('refreshData').onclick=async function(){
 if(!identity||this.disabled)return;
 this.disabled=true;this.setAttribute('aria-busy','true');
 const view=el('workspaceContent');
 const active=document.body.classList.contains('workspace-view');
 const list=active&&view.querySelector('[data-refresh-list]');
 try{
  if(document.body.classList.contains('archive-view')){
   if(!await loadArchivePage())return;
  }else if(list){
   if(!await list.refreshList())return;
  }else if(active&&view.dataset.page==='dashboard')await dashboard();
  else if(active&&view.reloadForm){
   if(view.dataset.edited){
    toast(label('บันทึกการแก้ไขก่อนรีเฟรชฟอร์มนี้','Save changes before refreshing this form'));
    return;
   }
   await view.reloadForm();
  }
  else{
   await Promise.all([loadCompanies(),fetchDocumentSettings()]);
   toast(label('อัปเดตรายชื่อลูกค้าและการตั้งค่าเอกสารแล้ว','Customers and document settings refreshed'));
   return;
  }
  toast(label('อัปเดตข้อมูลแล้ว','Data refreshed'));
 }catch(error){showError(error)}
 finally{this.disabled=false;this.removeAttribute('aria-busy')}
};
async function startWorkspace(){
 document.querySelector('main').inert=true;
 try{
  identity=await api('me');
  loadButtonMode(identity);
  [companySettings,profileData]=await Promise.all([api('company-info'),api('profile')]);
  el('companyBar').hidden=false;
  loadCompanies().catch(error=>{el('companyStatus').textContent=customerError(error)});
  preparerName=profileData.fullName;
  const legacyKey=identity.legacyUsername&&!identity.documentGeneration?key+'-'+identity.legacyUsername:null;
  key='thai-boq-v1-user-'+identity.id;
  if(identity.documentGeneration)key+='-ledger-'+identity.documentGeneration;
  if(legacyKey&&readLocal(key)===null){
   const oldDraft=readLocal(legacyKey)??(identity.legacyUnscoped?readLocal('thai-boq-v1'):null);
   if(oldDraft!==null&&writeLocal(key,oldDraft)){
    for(const suffix of ['-draft','-pending','-draft-pending']){
     const value=readLocal(legacyKey+suffix);
     if(value!==null)writeLocal(key+suffix,value);
    }
   }
  }
  const hadDraft=readLocal(key)!==null;
  const localDraft=readLocalJSON(key,validLocalDraft);
  const meta=readLocalJSON(key+'-draft',validDraftMeta);
  const pending=readLocalJSON(key+'-draft-pending',validPendingDraft);
  const matchingPending=meta&&pending?.id===meta.id&&pending.revision===meta.revision;
  const own=localDraft||(matchingPending?JSON.parse(pending.snapshot):null);
  if(meta&&own){
   draftId=meta.id;draftRevision=meta.revision;
   if(matchingPending)draftPending=pending;
  }else{
   removeLocal(key+'-draft');
  }
  let current=own||newDocument();
  if(!canUseForm(current.docType||'quotation')){
   current=newDocument();draftId=crypto.randomUUID();draftRevision=0;draftPending=null;removeLocal(key+'-draft');
  }
  if(!identity.canSign)current.signatureMode='manual';
  defaultAuthor=!own;
  originalReplace(current);assignAuthor();renderIdentity();paintNav();
  if(current.archiveId)refreshArchiveStatus();
  if(!own)draftSaved=JSON.stringify(data);
  if(hadDraft&&!own)toast(label('เปิดร่างในเบราว์เซอร์ไม่ได้ ตรวจสอบฉบับร่างบนเซิร์ฟเวอร์ได้จากเมนูฉบับร่าง','Cannot load the local draft. Check your server drafts.'),'error');
  el('manageBackup').hidden=identity.role!=='admin';
  if(identity.clientVersion!==identity.version)toast(label('กรุณาอัปเดตโปรแกรมเป็นรุ่น ','Update the app to ')+identity.version);
  appAlerts.start();
  startBusiness();
  setInterval(autosave,15000);
  setInterval(async()=>{
   if(!document.body.classList.contains('preview')||document.hidden||settingsRequest)return;
   try{
    if(await fetchDocumentSettings()&&document.body.classList.contains('preview')){
     showDocument(Boolean(el('quote').querySelector('.internal')));
    }
   }catch{}
  },5000);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)autosave()});
  window.addEventListener('online',autosave);
  window.addEventListener('offline',()=>toast(label('ออฟไลน์ · รอตรวจสอบการบันทึกร่าง','Offline · Check draft sync before closing')));
  el('newDoc').addEventListener('click',exitWorkspace,true);
  document.querySelector('main').inert=false;
 }catch(error){
  toast(error.message);
  el('syncStatus').textContent=label('เปิดข้อมูลไม่ได้ กรุณาลองใหม่','Cannot load account. Retry.');
  document.querySelector('main').inert=false;
  el('storeDoc').disabled=true;
  el('sideNav').replaceChildren();
  action(['ลองอีกครั้ง','Retry'],()=>location.reload(),el('sideNav'));
 }
}
startWorkspace();
