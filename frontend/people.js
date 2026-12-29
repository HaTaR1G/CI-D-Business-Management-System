'use strict';

const employeeStates={
 working:['ทำงาน','Active'],suspended:['พักงาน','Suspended'],resigned:['ลาออก','Resigned']
};
const employeeFields={
 code:['รหัสพนักงาน','Employee code'],name:['ชื่อ–นามสกุล','Full name'],
 position:['ตำแหน่ง','Position'],department:['แผนก','Department']
};
const businessDateFormats=Object.fromEntries(['th','en'].map(lang=>[lang,new Intl.DateTimeFormat(
 lang==='th'?'th-TH':'en-GB',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Bangkok'}
)]));

function businessDate(value){
 const date=new Date(value);
 return Number.isFinite(date.getTime())?businessDateFormats[language].format(date):'—';
}

async function employeesPage(createdCode=''){
 const view=showWorkspace(['รายชื่อพนักงาน','Employees'],'employees');
 const manages=identity.role==='admin';
 const intro=document.createElement('div');intro.className='staff-overview';view.append(intro);
 const metrics=document.createElement('div');metrics.className='staff-metrics';intro.append(metrics);
 metrics.setAttribute('aria-live','polite');
 const totals={};
 for(const [status,title] of Object.entries({all:['ทั้งหมด','Total'],...employeeStates})){
  const card=document.createElement('div');card.dataset.status=status;
  customerHeading('span',title,card);totals[status]=customerHeading('strong','—',card);metrics.append(card);
 }
 action(['เพิ่มพนักงาน','Add employee'],()=>editEmployee(null,reload),intro,'userAdd').classList.add('primary');
 const warning=customerHeading('p','',view);warning.setAttribute('role','alert');warning.hidden=true;
 const headers=[...Object.values(employeeFields),['สถานะ','Status']];
 if(manages)headers.push(['แก้ไขล่าสุด','Updated']);
 headers.push(['จัดการ','Actions']);
 const reload=workspaceList(view,'employees',headers,
  (body,items)=>{
   for(const item of items){
    const row=body.insertRow();row.dataset.employee=item.code;
    for(const field of Object.keys(employeeFields))row.insertCell().textContent=item[field]||'—';
    listBadge(row.insertCell(),item.status,employeeStates).classList.add('employee-badge');
    if(manages)row.insertCell().textContent=businessDate(item.updated);
    const controls=rowActions(row.insertCell());
    if(!item.archived)action(['เปลี่ยนสถานะ','Change status'],()=>editEmployee(item,reload,true),controls,'status');
    if(manages){
     if(!item.archived)action(['แก้ไข','Edit'],()=>editEmployee(item,reload),controls,'edit');
     const label=item.archived?['คืนเข้ารายชื่อ','Restore to directory']:['เก็บออกจากรายชื่อ','Archive from directory'];
     action(label,async()=>{
      if(!confirm(wording(...label)+' · '+item.code))return;
      await api('employees',{id:item.id,revision:item.revision,action:item.archived?'restore':'archive'});
      toast(wording('อัปเดตรายชื่อแล้ว','Directory updated'));
      await reload();
     },controls,item.archived?'restore':'archive');
    }
   }
  },{
   initialSearch:createdCode,sort:'asc',sortFields:[['name',employeeFields.name],['updated',['แก้ไขล่าสุด','Updated']]],
   filters:[['',['ทุกสถานะ','All statuses']],...Object.entries(employeeStates)],
   extra:manages?controls=>({state:listControl(controls,['มุมมองรายชื่อ','Directory view'],[
    ['',['รายชื่อพนักงาน','Staff directory']],['archived',['รายการที่เก็บออก','Archived']]
   ])}):undefined,
   onResults:({counts,directoryTotal,unknownStatusCount})=>{
    totals.all.textContent=directoryTotal;
    for(const status of Object.keys(employeeStates))totals[status].textContent=counts[status];
    warning.hidden=!unknownStatusCount;
    if(unknownStatusCount)localize(warning,['สถานะที่ไม่รู้จัก '+unknownStatusCount+' รายการ',unknownStatusCount+' unknown statuses']);
   },
   onError:()=>{for(const node of Object.values(totals))node.textContent='—';warning.hidden=true}
  });
 view.addEventListener('refresh-directory',()=>reload());
 await reload(1);
}

// One listener, regardless of how often the user reopens the directory.
function refreshStaffDirectory(){
 if(document.hidden||document.querySelector('dialog[open]'))return;
 document.querySelector('#workspace:not([hidden]) [data-page=employees]')?.dispatchEvent(new Event('refresh-directory'));
}
window.addEventListener('online',refreshStaffDirectory);
document.addEventListener('visibilitychange',refreshStaffDirectory);

function editEmployee(item,reload,statusOnly=false){
 const title=statusOnly?['เปลี่ยนสถานะพนักงาน','Change employment status']:
  item?['แก้ไขพนักงาน','Edit employee']:['เพิ่มพนักงาน','Add employee'];
 const {dialog,content}=customerDialog(title);
 const form=document.createElement('form');form.className='employee-form';content.append(form);
 const fields={};
 if(statusOnly){
  const subject=document.createElement('strong');subject.textContent=item.code+' · '+item.name;form.append(subject);
 }else{
  for(const [key,label] of Object.entries(employeeFields))fields[key]=input(form,label,item?.[key]||'');
  fields.code.required=fields.name.required=true;
  fields.code.maxLength=32;fields.name.maxLength=160;fields.position.maxLength=fields.department.maxLength=100;
 }
 const status=listControl(form,['สถานะการทำงาน','Employment status'],Object.entries(employeeStates));
 status.value=item?.status||'working';
 const notice=customerHeading('p','',form);notice.className='customer-notice';notice.setAttribute('role','alert');
 const controls=document.createElement('div');controls.className='actions customer-dialog-actions';form.append(controls);
 action(['ยกเลิก','Cancel'],()=>dialog.close(),controls);
 const save=customerHeading('button',['บันทึก','Save'],controls);save.className='primary';save.dataset.buttonIcon='save';
 form.onsubmit=async event=>{
  event.preventDefault();
  if(save.disabled)return;
  save.disabled=true;
  notice.textContent='';
  try{
   const details=Object.fromEntries(Object.entries(fields).map(([key,field])=>[key,field.value.trim()]));
   const payload=statusOnly?{action:'status'}:item?details:{...details,action:'create'};
   const result=await api('employees',{...payload,status:status.value,id:item?.id??null,revision:item?.revision??0});
   dialog.close();toast(statusOnly?wording('อัปเดตสถานะพนักงานแล้ว','Employment status updated'):
    wording('บันทึกรายชื่อพนักงานแล้ว','Employee saved'));
   if(!item)await employeesPage(result.code);else if(statusOnly)await reload();else await reload(1);
  }catch(error){
   const messages={
    'Employee code already exists':['รหัสพนักงานนี้มีอยู่แล้ว','Employee code already exists'],
    'Employee record changed. Reload before saving.':['มีการแก้ไขจากอีกเครื่อง กรุณาเปิดรายการล่าสุด','Employee record changed. Reopen from the refreshed list.'],
    'Restore this employee record before editing.':['รายการนี้ถูกเก็บออกจากรายชื่อแล้ว','This employee record has been archived.'],
    'Invalid employee code':['ใช้รหัส A–Z ตัวเลข ขีด จุด หรือขีดล่าง','Use letters A–Z, numbers, hyphens, periods or underscores']
   };
   const message=messages[error.message];
   notice.textContent=message?wording(...message):error.message;
   if(error.message==='Employee record changed. Reload before saving.')await reload();
  }finally{save.disabled=false}
 };
}

const auditGroups={
 access:['บัญชีและการเข้าระบบ','Accounts and access'],documents:['เอกสาร','Documents'],
 directory:['ลูกค้าและพนักงาน','Customer and employee records'],engineering:['งานวิศวกรรม','Engineering'],
 system:['ระบบและการสำรอง','System and backups']
};
const activityLabels={
 login:['เข้าสู่ระบบ','Sign in'],logout:['ออกจากระบบ','Sign out'],
 'document.save':['บันทึกเอกสาร','Save document'],'document.cancel':['ยกเลิกเอกสาร','Cancel document'],
 'document.approve':['อนุมัติเอกสาร','Approve document'],'document.delete':['ย้ายเอกสารไปถังขยะ','Remove document'],
 'document.restore':['กู้คืนเอกสาร','Restore document'],'draft.delete':['ย้ายร่างไปถังขยะ','Remove draft'],
 'draft.restore':['กู้คืนฉบับร่าง','Restore draft'],'account.create':['สร้างบัญชีผู้ใช้','Create account'],
 'account.suspend':['ระงับบัญชีผู้ใช้','Suspend account'],'account.enable':['เปิดบัญชีผู้ใช้','Enable account'],
 'account.password_reset':['รีเซ็ตรหัสผ่าน','Reset password'],'password.change':['เปลี่ยนรหัสผ่าน','Change password'],
 'employee.create':['เพิ่มพนักงาน','Add employee'],'employee.update':['แก้ไขรายชื่อพนักงาน','Edit employee'],
 'employee.status_change':['เปลี่ยนสถานะพนักงาน','Change employment status'],
 'payroll.attendance':['บันทึกเวลางาน','Record attendance'],
 'payroll.wage':['ตั้งอัตราค่าจ้าง','Set wage rate'],
 'payroll.export':['พิมพ์หรือส่งออกเวลาและค่าจ้าง','Print or export attendance & pay'],
 'employee.archive':['เก็บพนักงานออกจากรายชื่อ','Archive employee'],'employee.restore':['คืนพนักงานเข้ารายชื่อ','Restore employee'],
 'customer.create':['เพิ่มลูกค้า','Add customer'],'customer.update':['แก้ไขลูกค้า','Edit customer'],
 'customer.delete':['ลบลูกค้า','Delete customer'],
 ...Object.fromEntries(['pdf','xlsx','dxf','dwg'].map(format=>['engineering.export.'+format,
  ['ส่งออกแบบ '+format.toUpperCase(),'Export drawing '+format.toUpperCase()]])),
 'customer.suspend':['ระงับลูกค้า','Suspend customer'],'customer.reactivate':['เปิดใช้งานลูกค้า','Reactivate customer'],
 'profile.update':['แก้ไขโปรไฟล์','Edit profile'],'settings.update':['บันทึกการตั้งค่า','Update settings'],
 'backup.export':['ส่งออกข้อมูลสำรอง','Export backup'],'recovery.export':['ส่งออกชุดกู้คืน','Export recovery bundle'],
 'library.restore':['กู้คืนคลังเอกสาร','Restore library'],'engineering.save':['บันทึกงานวิศวกรรม','Save engineering work'],
 'engineering.remove':['ลบงานวิศวกรรม','Delete engineering record'],
 'engineering.restore':['กู้คืนงานวิศวกรรม','Restore engineering record'],
 'export.pdf':['ส่งออก PDF','Export PDF'],'export.excel':['ส่งออก Excel','Export Excel'],
 'account.rename':['แก้ไขชื่อผู้ใช้','Rename account'],'account.role_change':['เปลี่ยนสิทธิ์ผู้ใช้','Change account role'],
 'draft.issue':['ออกเอกสารจากฉบับร่าง','Issue draft'],'recycle.empty':['ล้างถังขยะ','Empty recycle bin']
};

const auditDateFormats=Object.fromEntries(['th-TH','en-GB'].map(locale=>[locale,new Intl.DateTimeFormat(
 locale,{dateStyle:'medium',timeStyle:'medium',hourCycle:'h23',timeZone:'Asia/Bangkok'}
)]));
function auditText(cell,text,detail=''){
 const node=customerHeading('span',text,cell);
 node.title=detail||[...new Set([node.textContent,...(Array.isArray(text)?text:[])])].join(' · ');
 node.tabIndex=0;
 return node;
}
async function auditPage(){
 const view=showWorkspace(['ประวัติการใช้งาน','Activity log'],'audit');
 const bar=document.createElement('div');bar.className='audit-overview';view.append(bar);
 customerHeading('p',['ค้นหาตามผู้ใช้ รายการ หรือเลขอ้างอิง','Search by user, action code or reference'],bar);
 customerHeading('small',['500 รายการล่าสุด · เวลาไทย (UTC+7)','Latest 500 activities · Asia/Bangkok (UTC+7)'],bar);
 const reload=workspaceList(view,'audit',[['ลำดับ','No.'],['วันและเวลา','Date and time'],['ผู้ใช้','User'],['เหตุการณ์','Event'],['อ้างอิง','Reference']],(body,events,result)=>{
  let ordinal=(result.page-1)*result.size;
  for(const event of events){
   const row=body.insertRow(),date=document.createElement('time');
   row.insertCell().textContent=String(++ordinal);
   const instant=new Date(event.time);
   date.dateTime=event.time;date.title=event.time;
   localize(date,Number.isFinite(instant.getTime())?Object.values(auditDateFormats).map(fmt=>fmt.format(instant)):'—');
   row.insertCell().append(date);
   auditText(row.insertCell(),event.actor,[event.actor,event.actorId].filter(Boolean).join(' · '));
   const activity=row.insertCell();auditText(activity,activityLabels[event.action]||event.action);
   if(activityLabels[event.action])customerHeading('small',event.action,activity);
   const reference=row.insertCell();
   const match=event.action==='employee.status_change'&&event.reference.match(/^(.+) · (\w+) → (\w+)$/);
   if(match&&employeeStates[match[2]]&&employeeStates[match[3]]){
    const [code,from,to]=match.slice(1);
    auditText(reference,[0,1].map(i=>code+' · '+employeeStates[from][i]+' → '+employeeStates[to][i]),event.reference);
   }else auditText(reference,event.reference||'—');
  }
 },{
  filters:[['',['ทุกหมวด','All categories']],...Object.entries(auditGroups)],
  extra:controls=>({from:input(controls,['ตั้งแต่วันที่','From date'],'','date'),to:input(controls,['ถึงวันที่','To date'],'','date')})
 });
 await reload(1);
}
