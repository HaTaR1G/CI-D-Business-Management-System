'use strict';
const customerName=['ลูกค้า','Customers'];
const customerStatus={
  active:['เปิดใช้งาน','Active'],suspended:['ระงับการใช้งาน','Inactive'],deleted:['ลบแล้ว','Deleted']
};
const customerLabels={
  customer:['ชื่อบริษัท','Company name'],address:['ที่อยู่','Address'],taxId:['เลขประจำตัวผู้เสียภาษี','Tax ID'],
  branch:['สำนักงานใหญ่ / สาขา','Head office / branch'],vendor:['รหัส Vendor','Vendor code'],
  recipient:['ผู้ติดต่อสำหรับเอกสาร','Document contact'],contact:['โทรศัพท์บริษัท','Company phone'],
  buyer:['ผู้ขอราคา','Requested by'],clientSigner:['ผู้ลงนามฝั่งลูกค้า','Customer signatory'],
  email:['อีเมลบริษัท','Company email'],notes:['หมายเหตุ','Notes']
};
const contactLabels={
  name:['ชื่อผู้ติดต่อ','Contact name'],position:['ตำแหน่ง','Position'],phone:['โทรศัพท์','Phone'],email:['อีเมล','Email']
};
const customerMessages={
  'Customer changed. Reopen the customer and try again.':['ข้อมูลลูกค้าถูกแก้ไขแล้ว กรุณาเปิดรายการใหม่','Customer changed. Reopen the customer and try again.'],
  'This company and branch already exist':['ชื่อบริษัทและสาขานี้มีอยู่แล้ว','This company and branch already exist'],
  'This customer has linked documents or drafts. Suspend it instead.':['ลูกค้ามีเอกสารหรือฉบับร่างอ้างอิง สามารถระงับได้','This customer has linked documents or drafts. Suspend it instead.'],
  'Customer is no longer available':['ลูกค้ารายนี้ไม่พร้อมใช้งาน','Customer is no longer available'],
  'Customer state has changed':['สถานะลูกค้าเปลี่ยนแล้ว กรุณาเลือกจากรายการล่าสุด','Customer state has changed. Use the refreshed list.'],
  'Selected customer is unavailable':['ลูกค้าที่เลือกไม่พร้อมใช้งาน','Selected customer is unavailable'],
  'Invalid email address':['รูปแบบอีเมลไม่ถูกต้อง','Invalid email address'],
  'Customer name is required':['กรุณาระบุชื่อบริษัท','Customer name is required'],
  'Enter a name for each contact':['กรุณาระบุชื่อผู้ติดต่อทุกคน','Enter a name for each contact'],
  'Permission denied':['บัญชีนี้ไม่มีสิทธิ์ดำเนินการ','Permission denied']
};
function customerError(error){
  const pair=customerMessages[error.message];
  return pair?wording(...pair):error.message;
}
function customerHeading(tag,text,parent){
  const node=localize(document.createElement(tag),text);parent.append(node);return node;
}
function customerDialog(title){
  const dialog=document.createElement('dialog');dialog.className='customer-dialog';
  dialog.setAttribute('aria-label',wording(...title));
  const header=document.createElement('header');
  customerHeading('h2',title,header);
  const controls=document.createElement('div');controls.className='actions';
  const languageControl=document.createElement('details');languageControl.className='language-switch';
  controls.append(languageControl);
  const close=action(['ปิด','Close'],()=>dialog.close(),controls);close.autofocus=true;
  header.append(controls);dialog.append(header);
  const content=document.createElement('div');content.className='customer-dialog-content';dialog.append(content);
  const abort=new AbortController();mountLanguageSwitcher(languageControl,abort.signal);
  dialog.addEventListener('close',()=>{abort.abort();dialog.remove()},{once:true});
  document.body.append(dialog);dialog.showModal();
  return {dialog,content};
}
function customerNotice(node,text){localize(node,text);node.hidden=false}
function customerStateAction(customer,reload,parent,details=null){
  if(!identity.canChangeCustomerStatus||!['active','suspended'].includes(customer.state))return;
  const method=customer.state==='active'?'suspend':'reactivate';
  const title=method==='suspend'?['ระงับลูกค้า','Suspend customer']:['เปิดใช้งานลูกค้า','Reactivate customer'];
  const button=action(title,()=>confirmCustomer(customer,method,title,details,reload),parent);
  button.classList.add(method==='suspend'?'danger-action':'reactivate-action');
  return button;
}

async function customersPage(initialSearch=''){
  const workspace=showWorkspace(customerName,'customers');
  const root=document.createElement('section');root.className='customer-workspace';workspace.append(root);
  const metrics=document.createElement('div');metrics.className='customer-metrics';root.append(metrics);
  const counts={};
  for(const [key,title] of [['all',['ลูกค้าทั้งหมด','Total customers']],...Object.entries(customerStatus).slice(0,2)]){
    const card=document.createElement('div');
    customerHeading('span',title,card);counts[key]=customerHeading('strong','—',card);metrics.append(card);
  }
  const pageActions=document.createElement('div');pageActions.className='page-actions';root.append(pageActions);
  const toolbar=document.createElement('div');toolbar.className='customer-toolbar';root.append(toolbar);
  const search=input(toolbar,['ค้นหาบริษัท สาขา เลขภาษี หรือผู้ติดต่อ','Search company, branch, tax ID or contact'],'','search');
  search.id='customerSearch';search.maxLength=200;
  const filter=document.createElement('label');customerHeading('span',['สถานะ','Status'],filter);
  const status=document.createElement('select');status.id='customerFilter';
  for(const [key,title] of [['all',['ทุกสถานะ','All statuses']],...Object.entries(customerStatus).slice(0,2)]){
    const option=localize(new Option('',key),title);status.add(option);
  }
  filter.append(status);toolbar.append(filter);
  const add=action(['เพิ่มลูกค้า','Add customer'],()=>editCustomer(null,reload),pageActions);add.className='primary';
  const notice=customerHeading('p','',root);notice.className='customer-notice';notice.setAttribute('role','status');
  const rows=table(root,[
    customerLabels.customer,customerLabels.taxId,customerLabels.contact,['ผู้ติดต่อ','Contacts'],
    ['สถานะ','Status'],['จัดการ','Actions']
  ]);
  function draw(matches,result){
    rows.replaceChildren();
    for(const key of ['active','suspended'])counts[key].textContent=result.counts[key]||0;
    counts.all.textContent=Object.values(result.counts).reduce((sum,n)=>sum+n,0);
    notice.hidden=matches.length>0;
    if(!matches.length)customerNotice(notice,['ไม่พบลูกค้าที่ตรงกัน','No matching customers']);
    for(const item of matches){
      const row=rows.insertRow();row.dataset.customerId=item.id;
      const who=row.insertCell();
      const name=action(item.customer,()=>showCustomer(item.id,reload),who);name.className='customer-name';
      customerHeading('small',[item.branch,item.vendor].filter(Boolean).join(' · '),who);
      row.insertCell().textContent=item.taxId||'—';
      row.insertCell().textContent=item.contact||'—';
      row.insertCell().textContent=item.contacts.length;
      const badge=customerHeading('span',customerStatus[item.state],row.insertCell());
      badge.className='customer-badge '+item.state;
      const actions=rowActions(row.insertCell());
      action(['แก้ไข','Edit'],()=>editCustomer(item,reload),actions);
      customerStateAction(item,reload,actions);
    }
  }
  const footer=document.createElement('div');root.append(footer);
  const reload=pagedList({initialSearch,controls:toolbar,footer,search,filter:status,sort:'asc',
    sortFields:[['name',['ชื่อบริษัท','Company name']],['branch',['สาขา','Branch']],['tax',['เลขภาษี','Tax ID']]],
    request:(query,signal)=>api('customers'+query,undefined,signal),draw,onError:error=>{
      customerNotice(notice,['โหลดข้อมูลลูกค้าไม่ได้','Could not load customers']);
      action(['ลองอีกครั้ง','Retry'],()=>reload(),notice);
      toast(customerError(error));
    }});
  customerNotice(notice,['กำลังโหลดข้อมูลลูกค้า…','Loading customers…']);
  await reload();
}

async function showCustomer(id,reload){
  const {dialog,content}=customerDialog(['รายละเอียดลูกค้า','Customer details']);
  const loading=customerHeading('p',['กำลังโหลดข้อมูลลูกค้า…','Loading customers…'],content);
  let result;
  try{result=await api('customers/'+id)}
  catch(error){loading.textContent=customerError(error);return}
  if(!dialog.open)return;
  const {customer,documents}=result;
  content.replaceChildren();
  customerHeading('h3',customer.customer,content);
  const badge=customerHeading('span',customerStatus[customer.state],content);
  badge.className='customer-badge '+customer.state;
  const details=document.createElement('dl');details.className='customer-details';content.append(details);
  for(const [key,title] of Object.entries(customerLabels)){
    if(key!=='customer'&&customer[key]){
      customerHeading('dt',title,details);customerHeading('dd',customer[key],details);
    }
  }
  customerHeading('h3',['ผู้ติดต่อ','Contacts'],content);
  if(customer.contacts.length){
    const contacts=table(content,Object.values(contactLabels));
    for(const person of customer.contacts){
      const row=contacts.insertRow();
      for(const key of Object.keys(contactLabels))row.insertCell().textContent=person[key]||'—';
    }
  }else customerHeading('p',['ยังไม่มีรายชื่อผู้ติดต่อ','No contacts recorded'],content);
  const projects=[...new Set(documents.map(doc=>doc.project).filter(Boolean))];
  customerHeading('h3',['โครงการ','Projects'],content);
  if(projects.length){
    const list=document.createElement('ul');
    for(const project of projects)customerHeading('li',project,list);
    content.append(list);
  }else customerHeading('p',['ยังไม่มีโครงการที่บันทึก','No projects recorded'],content);
  customerHeading('h3',['ประวัติเอกสาร','Document history'],content);
  if(documents.length){
    const log=table(content,[['ประเภท','Type'],['เลขที่เอกสาร','Document number'],['โครงการ','Project'],['วันที่','Date'],['สถานะ','Status'],['เปิด','Open']]);
    for(const doc of documents){
      const row=log.insertRow();
      localize(row.insertCell(),formNames[doc.kind]);
      for(const text of [doc.number||'#'+doc.id,doc.project||'—',doc.date||'—'])row.insertCell().textContent=text;
      localize(row.insertCell(),doc.state==='cancelled'?['ยกเลิก','Cancelled']:['อยู่ในคลัง','Archived']);
      action(['เปิด','Open'],async()=>{
        if(!confirm(t('เปิดเอกสารนี้แทนฉบับร่างบนหน้าจอ?')))return;
        const saved=await fetchDocuments('/'+doc.id);
        const status=await api('document-state/'+doc.id);
        dialog.close();loadArchiveDocument(saved,{...doc,...status});exitWorkspace();
      },rowActions(row.insertCell()));
    }
  }else customerHeading('p',['ยังไม่มีเอกสารอ้างอิง','No linked documents'],content);
  const buttons=document.createElement('div');buttons.className='actions customer-dialog-actions';content.append(buttons);
  action(['แก้ไข','Edit'],()=>{dialog.close();editCustomer(customer,reload)},buttons);
  if(customer.state==='active')action(['ใช้ในเอกสารปัจจุบัน','Use in current document'],()=>{
    dialog.close();exitWorkspace();applyCompany(customer);
  },buttons).className='primary';
  customerStateAction(customer,reload,buttons,dialog);
  if(identity.role==='admin')action(['ลบลูกค้า','Delete customer'],()=>
    confirmCustomer(customer,'delete',['ลบลูกค้า','Delete customer'],dialog,reload),buttons).className='danger-action';
}

function editCustomer(customer,reload){
  const {dialog,content}=customerDialog(customer?['แก้ไขลูกค้า','Edit customer']:['เพิ่มลูกค้า','Add customer']);
  const form=document.createElement('form');content.append(form);
  const controls={};
  const lengths={customerTh:300,customerEn:300,address:2200,taxId:64,branch:120,vendor:120,recipient:150,contact:120,buyer:150,clientSigner:150,email:254,notes:4000};
  const labels={...customerLabels,customerTh:['ชื่อบริษัท (ไทย)','Company name (Thai)'],customerEn:['ชื่อบริษัท (อังกฤษ)','Company name (English)']};
  const groups=[
   [['บริษัท','Company'],['customerTh','customerEn','vendor','notes']],
   [['ที่อยู่และภาษี','Address and tax'],['address','branch','taxId']],
   [['ข้อมูลการติดต่อ','Communication'],['contact','email']],
   [['ผู้เกี่ยวข้องกับเอกสาร','Document contacts'],['recipient','buyer','clientSigner']]
  ];
  for(const [name,keys] of groups){
    const fields=document.createElement('fieldset');fields.className='customer-form-grid customer-field-group';form.append(fields);
    customerHeading('legend',name,fields);
    for(const key of keys){
      const title=labels[key];
      const type=['address','notes'].includes(key)?'textarea':key==='email'?'email':key==='contact'?'tel':'text';
      const field=input(fields,title,customer?.[key]||'',type);
      field.name=key;field.maxLength=lengths[key];
      if(type==='textarea'||key==='vendor')field.closest('label').classList.add('wide');
      controls[key]=field;
    }
  }
  customerHeading('h3',['ผู้ติดต่อ','Contacts'],form);
  const contacts=document.createElement('div');contacts.className='customer-contacts';form.append(contacts);
  function addContact(person={}){
    if(contacts.children.length>=40){toast(wording('เพิ่มผู้ติดต่อได้สูงสุด 40 คน','Up to 40 contacts'));return}
    const entry=document.createElement('fieldset');entry.className='customer-form-grid';contacts.append(entry);
    for(const [key,title] of Object.entries(contactLabels)){
      const field=input(entry,title,person[key]||'',key==='email'?'email':key==='phone'?'tel':'text');
      field.name=key;field.required=key==='name';field.maxLength=key==='email'?254:key==='name'?150:120;
    }
    action(['ลบผู้ติดต่อ','Remove contact'],()=>entry.remove(),entry).className='danger-action';
  }
  for(const person of customer?.contacts||[])addContact(person);
  action(['เพิ่มผู้ติดต่อ','Add contact'],()=>addContact(),form);
  const notice=customerHeading('p','',form);notice.setAttribute('role','alert');notice.className='customer-notice';
  const buttons=document.createElement('div');buttons.className='actions customer-dialog-actions';form.append(buttons);
  action(['ยกเลิก','Cancel'],()=>dialog.close(),buttons);
  const saveButton=customerHeading('button',['บันทึกลูกค้า','Save customer'],buttons);saveButton.className='primary';
  form.onsubmit=async event=>{
    event.preventDefault();saveButton.disabled=true;
    const profile=Object.fromEntries(Object.entries(controls).map(([key,input])=>[key,input.value]));
    if(!profile.customerTh.trim()&&!profile.customerEn.trim()){
      customerNotice(notice,['กรอกชื่อบริษัทอย่างน้อยหนึ่งภาษา','Enter a company name in at least one language']);
      saveButton.disabled=false;controls.customerTh.focus();return;
    }
    profile.contacts=Array.from(contacts.children,entry=>Object.fromEntries(
      Object.keys(contactLabels).map(key=>[key,entry.querySelector('[name='+key+']').value])
    ));
    try{
      await api('customers',{id:customer?.id,revision:customer?.revision,action:'save',profile});
      dialog.close();toast(wording('บันทึกลูกค้าแล้ว','Customer saved'));
      await Promise.all([reload(),loadCompanies()]);
    }catch(error){
      if(dialog.open)customerNotice(notice,customerError(error));
      else toast(customerError(error));
    }finally{saveButton.disabled=false}
  };
}

function confirmCustomer(customer,method,title,details,reload){
  const {dialog,content}=customerDialog(title);
  customerHeading('p',companyLabel(customer),content);
  const explanation={
    delete:['ลูกค้ารายนี้จะถูกลบออกจากสมุดรายชื่อ','This customer will be removed from the directory.'],
    suspend:['ลูกค้ารายนี้จะหายจากตัวเลือกเอกสารใหม่ ประวัติเดิมยังเปิดดูได้','This customer will be hidden from new document choices. Its history remains available.'],
    reactivate:['ลูกค้ารายนี้จะกลับมาเป็นตัวเลือกสำหรับเอกสารใหม่','This customer will be selectable on new documents again.']
  };
  customerHeading('p',explanation[method],content);
  const notice=customerHeading('p','',content);notice.setAttribute('role','alert');notice.className='customer-notice';
  const buttons=document.createElement('div');buttons.className='actions customer-dialog-actions';content.append(buttons);
  action(['กลับ','Go back'],()=>dialog.close(),buttons);
  const submit=action(title,async()=>{
    submit.disabled=true;
    try{
      await api('customers',{action:method,id:customer.id,revision:customer.revision});
      dialog.close();details?.close();toast(wording('อัปเดตสถานะลูกค้าแล้ว','Customer status updated'));
      await Promise.all([reload(),loadCompanies()]);
    }catch(error){
      if(dialog.open)customerNotice(notice,customerError(error));
      else toast(customerError(error));
      if(error.status===409)await Promise.all([reload(),loadCompanies()]);
      else if(dialog.open)submit.disabled=false;
    }
  },buttons);
  submit.classList.add(method==='reactivate'?'primary':'danger-action');
}
