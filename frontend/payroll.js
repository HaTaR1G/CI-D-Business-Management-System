'use strict';

const payrollStates={
 worked:['ทำงาน','Worked'],half:['ครึ่งวัน','Half day'],absent:['ไม่ทำงาน','Not worked'],
 leave:['ลาไม่รับค่าจ้าง','Unpaid leave'],paid_leave:['ลามีค่าจ้าง','Paid leave']
};
// Captions that fit a calendar day or a choice button.
const payrollShort={
 worked:['ทำงาน','Work'],half:['ครึ่งวัน','Half'],absent:['ไม่ทำ','Off'],leave:['ลา','Leave'],paid_leave:['ลาจ่าย','Paid']
};
const payrollEmpty=['ยังไม่ลงเวลา','Unrecorded'];
const payrollClear=['ล้าง','Clear'];
const payrollModes={daily:['รายวัน','Daily'],monthly:['รายเดือน','Monthly']};
const payrollConflict=[
 'งวดนี้ถูกแก้ไขจากอีกเครื่อง กรุณาจดรายการที่ยังไม่ได้บันทึก แล้วโหลดข้อมูลล่าสุด',
 'This record changed on another device. Note your unsaved entries and load the latest record.'
];

// Mirrors backend/payroll.py can_see_wages().
const payrollWages=()=>['admin','ceo','standard'].includes(identity.role);

function payrollToday(){
 return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Bangkok'}).format(new Date());
}
function payrollDate(month,day){
 const [year,number]=month.split('-').map(Number);
 return new Date(Date.UTC(year,number-1,day));
}
// Thai and English captions of one date, in the order localize() expects.
function payrollDates(month,day,options){
 return ['th-TH','en-GB'].map(locale=>new Intl.DateTimeFormat(locale,{...options,timeZone:'UTC'})
  .format(payrollDate(month,day)));
}
function payrollMonthName(month){return payrollDates(month,1,{year:'numeric',month:'long'})}
function payrollJoin(...parts){
 return [0,1].map(i=>parts.map(part=>Array.isArray(part)?part[i]:part).join(''));
}

function payrollSums(statuses){
 const count={'':0,worked:0,half:0,absent:0,leave:0,paid_leave:0};
 for(const status of statuses)count[status]++;
 const worked=count.worked+count.half/2;
 return {count,worked,payable:worked+count.paid_leave};
}
// Preview of backend/payroll.py summarize(): half days and satang stay integers until the last division.
function payrollEstimate(payable,wage){
 if(!wage||!/^[0-9]{1,7}(\.[0-9]{1,2})?$/.test(wage.rate))return null;
 const monthly=wage.mode==='monthly';
 if(monthly&&!(Number.isInteger(wage.baseDays)&&wage.baseDays>=1))return null;
 if(monthly&&payable>wage.baseDays)return 'over';
 const [whole,fraction='']=wage.rate.split('.');
 const cents=Number(whole)*100+Number(fraction.padEnd(2,'0'));
 const divisor=monthly?2*wage.baseDays:2;
 return Math.floor((2*cents*payable*2+divisor)/(2*divisor));
}

async function payrollPage(){
 const view=showWorkspace(['เวลางานและค่าจ้าง','Attendance & payroll'],'payroll');
 const wages=payrollWages();
 const current=payrollToday().slice(0,7);

 const toolbar=bizNode(view,'div','payroll-toolbar');
 const picker=bizNode(toolbar,'div','payroll-month');
 action(['เดือนก่อน','Previous month'],()=>shift(-1),picker,'previous').classList.add('payroll-step');
 const month=input(picker,['งวดเดือน','Payroll month'],current,'month');
 month.min='2000-01';month.max='2099-12';month.required=true;
 action(['เดือนถัดไป','Next month'],()=>shift(1),picker,'next').classList.add('payroll-step');
 action(['เดือนนี้','This month'],()=>show(current),picker,'today');
 const commands=bizNode(toolbar,'div','payroll-actions');
 const team=action(['ลงเวลาทั้งทีม','Team attendance'],
                   ()=>editDay(view,month.value||current,reload),commands,'roster');
 team.classList.add('primary');
 action(['พิมพ์ / ส่งออกทั้งทีม','Print or export team'],
        ()=>exportPayroll(month.value||current,null),commands,'print');

 function show(value){
  if(value<'2000-01'||value>'2099-12'||value===month.value)return;
  month.value=value;month.dispatchEvent(new Event('change'));
 }
 function shift(delta){
  const [year,number]=(month.value||current).split('-').map(Number);
  show(new Date(Date.UTC(year,number-1+delta,1)).toISOString().slice(0,7));
 }

 const period=bizNode(view,'h3','payroll-period');
 const stats=bizNode(view,'div','payroll-stats');
 function card(title,value,note,warn=false,kind=''){
  const box=bizNode(stats,'div',kind);
  bizNode(box,'span','',title);
  bizNode(box,'strong','',value);
  if(note)bizNode(box,'small',warn?'payroll-warn':'',note);
 }
 function paintSummary({month:shown,totals,today}){
  localize(period,payrollJoin(['งวด ',''],payrollMonthName(shown)));
  stats.replaceChildren();
  card(['ลงเวลาแล้วในงวด','Recorded this month'],totals.recorded+' / '+totals.employees,['คน','employees']);
  if(today)card(['ลงเวลาวันนี้','Recorded today'],totals.todayRecorded+' / '+totals.todayExpected,
   totals.todayRecorded<totals.todayExpected
    ?payrollJoin(['ค้าง ',''],String(totals.todayExpected-totals.todayRecorded),[' คน',' remaining'])
    :['ครบแล้ว','Complete'],totals.todayRecorded<totals.todayExpected);
  card(['วันทำงานรวม','Days worked'],String(totals.workedDays),['คน-วัน','person-days']);
  card(['ลา / ไม่ทำงาน','Leave / off'],totals.leaveDays+' / '+totals.absentDays,['คน-วัน','person-days']);
  if(!wages)return;
  const notes=[];
  if(totals.unpriced)notes.push(payrollJoin(['ยังไม่ตั้งอัตรา ','No rate: '],String(totals.unpriced),[' คน','']));
  if(totals.overBase)notes.push(payrollJoin(['เกินวันฐาน ','Over base: '],String(totals.overBase),[' คน','']));
  card(['ค่าจ้างเบื้องต้นรวม (บาท)','Estimated gross pay (THB)'],bizNumber(totals.amountCents),
   notes.length?payrollJoin(notes[0],notes[1]?payrollJoin(' · ',notes[1]):''):null,true,'payroll-money');
 }

 const headers=[['พนักงาน','Employee'],['ภาพรวมรายวัน','Daily overview'],['วันทำงาน','Days worked'],
  ['วันคิดค่าจ้าง','Payable days'],['ลา / ไม่ทำงาน','Leave / off'],['ยังไม่ลงเวลา','Unrecorded']];
 if(wages)headers.push(['ค่าจ้างเบื้องต้น (บาท)','Estimated gross pay (THB)']);
 headers.push(['จัดการ','Actions']);
 const reload=workspaceList(view,'payroll',headers,(body,items,{month:shown,days})=>{
  items.forEach((item,index)=>{
   const row=body.insertRow();
   row.dataset.payrollEmployee=item.code;
   const cell=position=>{
    const node=row.insertCell();
    bizNode(node,'span','payroll-label',headers[position]);
    return node;
   };
   const person=cell(0);
   person.className='payroll-person';
   bizNode(person,'strong','',item.name);
   bizNode(person,'small','payroll-code',item.department?item.code+' · '+item.department:item.code);
   if(item.status!=='working')
    listBadge(person,item.status,{suspended:['พักงาน','Suspended'],resigned:['ลาออก','Resigned']});

   const overview=cell(1);
   const strip=bizNode(overview,'div','payroll-strip');
   strip.setAttribute('aria-hidden','true');
   for(let day=1;day<=days;day++)bizNode(strip,'i').dataset.attendance=item.attendance[day]||'';

   const count=item.counts;
   for(const [position,value] of [[2,item.workedDays],[3,item.payDays],
       [4,(count.leave+count.paid_leave)+' / '+count.absent],[5,item.unrecorded]]){
    const node=cell(position);
    node.className='payroll-number';
    bizNode(node,'span','',String(value));
   }
   if(wages){
    const node=cell(6);
    node.className='payroll-number payroll-amount';
    const value=bizNode(node,'span');
    if(item.overBase){
     value.className='payroll-warn';
     localize(value,['วันคิดค่าจ้างเกินวันฐาน','Payable days exceed base']);
    }else if(item.amountCents!==null)value.textContent=bizNumber(item.amountCents);
    else{
     value.className='payroll-pending';
     localize(value,item.wage?['รอลงเวลา','Awaiting attendance']:['ยังไม่ตั้งอัตรา','No wage rate']);
    }
   }
   const controls=rowActions(row.insertCell());
   action(['ลงเวลา','Record attendance'],
          ()=>editAttendance(view,items,index,shown,days,reload),controls,'edit');
   action(['พิมพ์ใบสรุป','Print summary'],()=>exportPayroll(shown,item),controls,'print');
  });
 },{sort:'asc',extra:()=>({month}),onResults:paintSummary,
    onError:()=>stats.replaceChildren()});
 await reload(1);
}

// Saved records only, as a printable sheet for the whole team or for one person.
function exportPayroll(month,employee){
 const wages=payrollWages();
 const {dialog,content}=customerDialog(['พิมพ์และส่งออก','Print and export']);
 dialog.classList.add('payroll-dialog','payroll-export-dialog');
 if(employee)bizNode(content,'h3','',employee.name+' · '+employee.code);
 bizNode(content,'p','biz-muted',payrollMonthName(month));

 let layout='slips',money=null;
 if(!employee){
  const choices=bizNode(content,'fieldset','payroll-options');
  bizNode(choices,'legend','',['รูปแบบ','Layout']);
  for(const [value,title] of [
   ['slips',['ใบสรุปรายคน คนละ 1 หน้า สำหรับแจกพนักงาน','One page per person, to hand to each employee']],
   ['team',['ตารางทั้งทีม สำหรับเก็บเป็นหลักฐาน','Team table, for the records']]
  ]){
   const label=bizNode(choices,'label');
   const radio=bizNode(label,'input');
   radio.type='radio';radio.name='payrollLayout';radio.value=value;radio.checked=value===layout;
   // A team table lists everyone's pay side by side, so pay is opted in there.
   radio.addEventListener('change',()=>{layout=value;if(money){money.checked=value==='slips';warn()}});
   bizNode(label,'span','',title);
  }
 }
 let warning=null;
 function warn(){warning.hidden=!(money.checked&&layout==='team')}
 if(wages){
  const label=bizNode(content,'label','payroll-money-option');
  money=bizNode(label,'input');money.type='checkbox';money.checked=true;
  bizNode(label,'span','',['ใส่อัตราและยอดค่าจ้าง','Include wage rate and pay']);
  warning=bizNode(content,'p','payroll-warn',[
   'ตารางนี้มีค่าจ้างของทุกคน ไม่ควรติดประกาศ','This table shows everyone’s pay. Do not post it publicly.'
  ]);
  money.addEventListener('change',warn);
  warn();
 }else bizNode(content,'p','biz-muted',[
  'ฉบับนี้แสดงเฉพาะเวลาทำงาน','This copy shows attendance only.'
 ]);

 const footer=bizNode(content,'div','payroll-footer');
 const status=bizNode(footer,'p','list-notice payroll-status');
 status.setAttribute('role','status');
 const actions=bizNode(footer,'div','page-actions');
 let busy=false;
 async function run(format,print){
  if(busy)return;
  // Open the window while still inside the click, or the browser blocks it.
  const viewer=print?window.open('','_blank'):null;
  if(print&&!viewer){
   localize(status,['อนุญาตหน้าต่าง PDF เพื่อพิมพ์','Allow the PDF window to open']);
   return;
  }
  if(viewer)viewer.document.body.textContent=wording('กำลังเตรียม PDF…','Preparing PDF…');
  const job={month,employee:employee?.id??'',layout,format,language,money:Boolean(money?.checked)};
  busy=true;actions.inert=true;dialog.setAttribute('aria-busy','true');
  localize(status,['กำลังเตรียมไฟล์…','Preparing the file…']);
  try{
   const response=await fetch('/api/payroll-export',{method:'POST',
    headers:{'Content-Type':'application/json'},body:JSON.stringify(job),signal:AbortSignal.timeout(90000)});
   if(!response.ok){
    const {error=''}=await response.json().catch(()=>({}));
    throw Error(error.startsWith('No attendance')
     ?wording('งวดนี้ยังไม่มีการลงเวลา','No attendance recorded in this month')
     :error||wording('สร้างไฟล์ไม่สำเร็จ','Export failed'));
   }
   const blob=await response.blob();
   if(viewer){
    if(viewer.closed)return;
    const url=URL.createObjectURL(blob);viewer.location.replace(url);
    const timer=setInterval(()=>{if(viewer.closed){clearInterval(timer);URL.revokeObjectURL(url)}},3000);
   }else saveDownload(blob,[wording('เวลาทำงาน','Attendance'),month,employee?.name??''].filter(Boolean).join(' '),format);
   status.textContent='';
  }catch(error){
   if(viewer&&!viewer.closed)viewer.close();
   status.textContent=error.message;
  }finally{
   busy=false;actions.inert=false;dialog.removeAttribute('aria-busy');
  }
 }
 action(['พิมพ์','Print'],()=>run('pdf',true),actions,'print').classList.add('primary');
 action(['ดาวน์โหลด PDF','Download PDF'],()=>run('pdf',false),actions,'pdf');
 action(['ดาวน์โหลด Excel','Download Excel'],()=>run('xlsx',false),actions,'sheet');
}

// Keep unsaved entries: every way of closing the dialog asks first.
function payrollGuard(dialog,busy,dirty){
 function canClose(){
  return !busy()&&(!dirty()||confirm(wording(
   'ออกโดยไม่บันทึกการเปลี่ยนแปลงหรือไม่','Close without saving your changes?'
  )));
 }
 dialog.querySelector('header button[autofocus]').onclick=()=>{if(canClose())dialog.close()};
 dialog.addEventListener('cancel',event=>{if(!canClose())event.preventDefault()});
}

async function editAttendance(view,items,index,month,days,reload){
 const employee=items[index];
 const params=new URLSearchParams({month,employee:employee.id});
 const record=await api('payroll?'+params);
 if(!view.isConnected||navTarget!=='payroll'||document.querySelector('dialog[open]'))return;
 const {dialog,content}=customerDialog(['ลงเวลารายเดือน','Monthly attendance']);
 dialog.classList.add('payroll-dialog');
 const listeners=new AbortController();
 dialog.addEventListener('close',()=>listeners.abort(),{once:true});
 bizNode(content,'h3','',employee.name+' · '+employee.code);
 bizNode(content,'p','biz-muted',payrollMonthName(month));

 const form=bizNode(content,'form','payroll-form');
 const hasWage=Object.hasOwn(record,'wage');
 const layout=bizNode(form,'div','payroll-layout');
 if(hasWage)layout.dataset.wages='';
 const main=bizNode(layout,'div','payroll-main');

 const palette=bizNode(main,'fieldset','payroll-palette');
 bizNode(palette,'legend','',['เลือกสถานะ แล้วกดวันในปฏิทิน','Pick a status, then press days']);
 let brush='worked';
 for(const [value,title] of [...Object.entries(payrollStates),['',payrollClear]]){
  const chip=bizNode(palette,'label','payroll-chip');
  chip.dataset.attendance=value;
  const radio=bizNode(chip,'input');
  radio.type='radio';radio.name='payrollBrush';radio.value=value;radio.checked=value===brush;
  radio.addEventListener('change',()=>{brush=value});
  bizNode(chip,'span','',title);
 }

 const quick=bizNode(main,'div','page-actions payroll-quick');
 const today=payrollToday(),currentMonth=today.slice(0,7);
 const lastPast=month<currentMonth?days:month===currentMonth?Number(today.slice(8)):0;
 const note=bizNode(main,'p','biz-muted');
 note.setAttribute('role','status');

 const calendar=bizNode(main,'div','payroll-grid');
 // Monday-first columns; 5 January 2026 is a Monday.
 for(let i=0;i<7;i++)bizNode(calendar,'span','payroll-weekday',payrollDates('2026-01',5+i,{weekday:'short'}));
 const offset=(payrollDate(month,1).getUTCDay()+6)%7;
 const attendance=new Map(),buttons=[];
 for(let day=1;day<=days;day++){
  attendance.set(day,record.attendance[day]||'');
  const button=bizNode(calendar,'button','payroll-day');
  button.type='button';button.dataset.day=day;
  if(day===1)button.style.gridColumnStart=offset+1;
  if(payrollDate(month,day).getUTCDay()===0)button.dataset.sunday='';
  if(month===currentMonth&&day===lastPast)button.dataset.today='';
  bizNode(button,'b','',String(day));
  bizNode(button,'span');
  button.onclick=()=>set(day,attendance.get(day)===brush?'':brush);
  button.addEventListener('keydown',event=>{
   const move={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7}[event.key];
   if(move){event.preventDefault();buttons[day-1+move]?.focus();return}
   // The physical key, so that digits also work while the keyboard is set to Thai.
   if(event.ctrlKey||event.altKey||event.metaKey)return;
   const digit=/^(?:Digit|Numpad)([0-5])$/.exec(event.code)?.[1];
   const keys=['','worked','half','absent','leave','paid_leave'];
   const value=['Delete','Backspace'].includes(event.key)?'':keys[digit];
   if(value!==undefined){event.preventDefault();set(day,value)}
  });
  buttons.push(button);
 }
 bizNode(main,'p','biz-muted',[
  'กดวันเดิมซ้ำเพื่อล้าง · แป้นพิมพ์: ลูกศรย้ายวัน เลข 1–5 เลือกสถานะ เลข 0 ล้าง',
  'Press a day again to clear it · Keyboard: arrows move, 1–5 set a status, 0 clears'
 ]);

 let readWage=null,estimate=null;
 if(hasWage){
  const panel=bizNode(layout,'fieldset','payroll-rates');
  bizNode(panel,'legend','',['อัตราค่าจ้างเฉพาะงวดนี้','Wage rate for this month']);
  const mode=listControl(panel,['รูปแบบค่าจ้าง','Pay basis'],[
   ['',['ยังไม่ตั้งอัตรา','No wage rate']],...Object.entries(payrollModes)
  ]);
  mode.value=record.wage?.mode??'';
  const rate=input(panel,['อัตราค่าจ้าง (บาท)','Wage rate (THB)'],
                   record.wage?(record.wage.rateCents/100).toFixed(2):'','text');
  rate.inputMode='decimal';
  rate.pattern='[0-9]{1,7}(\\.[0-9]{1,2})?';
  const base=input(panel,['วันฐานในงวด','Base days in month'],record.wage?.baseDays??'','number');
  base.min='1';base.max=String(days);base.step='1';
  function syncMode(){
   rate.parentElement.hidden=rate.disabled=!mode.value;
   base.parentElement.hidden=base.disabled=mode.value!=='monthly';
   rate.required=!rate.disabled;base.required=!base.disabled;
   localize(rate.parentElement.firstElementChild,mode.value==='daily'
    ?['อัตราต่อวัน (บาท)','Daily rate (THB)']:['เงินเดือนเต็มงวด (บาท)','Full monthly salary (THB)']);
  }
  mode.addEventListener('change',syncMode);
  syncMode();
  const earlier=record.previousWage;
  if(earlier&&!record.wage){
   const detail=payrollJoin(payrollModes[earlier.mode],' '+bizNumber(earlier.rateCents),[' บาท',' THB'],
    earlier.mode==='monthly'?payrollJoin(' ÷ '+earlier.baseDays,[' วัน',' days']):'');
   // The rate is written beside the button, so it stays visible when buttons show icons only.
   const offer=bizNode(panel,'small','biz-muted payroll-previous',
    payrollJoin(['อัตราเดิม ','Rate of '],payrollMonthName(earlier.month),' · ',detail));
   const reuse=action(['ใช้อัตราเดิม','Use previous rate'],()=>{
    mode.value=earlier.mode;
    rate.value=(earlier.rateCents/100).toFixed(2);
    base.value=earlier.baseDays?String(Math.min(earlier.baseDays,days)):'';
    syncMode();paint();
    reuse.hidden=offer.hidden=true;
   },panel,'history');
   reuse.classList.add('payroll-reuse');
  }
  estimate=bizNode(panel,'div','payroll-estimate');
  estimate.setAttribute('role','status');
  bizNode(estimate,'span','',['ค่าจ้างเบื้องต้น (บาท)','Estimated gross pay (THB)']);
  bizNode(estimate,'strong');
  bizNode(panel,'small','biz-muted',[
   'รายวันใช้อัตราต่อวัน × วันคิดค่าจ้าง รายเดือนใช้เงินเดือน ÷ วันฐานของงวด × วันคิดค่าจ้าง',
   'Daily pay uses the daily rate × payable days. Monthly pay uses the salary ÷ base days × payable days.'
  ]);
  readWage=()=>mode.value?{mode:mode.value,rate:rate.value.trim(),baseDays:base.disabled?null:Number(base.value)}:null;
  panel.addEventListener('input',()=>paint());
  panel.addEventListener('change',()=>paint());
 }

 const footer=bizNode(form,'div','payroll-footer');
 const status=bizNode(footer,'p','list-notice payroll-status');
 status.setAttribute('role','status');
 const totals=bizNode(footer,'p','payroll-totals');
 totals.setAttribute('role','status');
 const actions=bizNode(footer,'div','page-actions');
 let advance=false,saving=false;
 if(index+1<items.length)action(['บันทึกและคนถัดไป','Save and next person'],
  ()=>{advance=true;form.requestSubmit()},actions,'saveNext');
 const save=action(['บันทึกงวด','Save month'],()=>{advance=false;form.requestSubmit()},actions,'save');
 save.classList.add('primary');

 function paint(){
  for(const [day,value] of attendance){
   const button=buttons[day-1];
   button.dataset.attendance=value;
   localize(button.lastElementChild,value?payrollShort[value]:['–','–']);
   button.setAttribute('aria-label',wording(...payrollJoin(
    payrollDates(month,day,{weekday:'long',day:'numeric',month:'long'}),': ',value?payrollStates[value]:payrollEmpty)));
  }
  const sums=payrollSums(attendance.values());
  localize(totals,[
   `ทำงานจริง ${sums.worked} วัน · คิดค่าจ้าง ${sums.payable} วัน · ยังไม่ลงเวลา ${sums.count['']} วัน`,
   `Worked ${sums.worked} day(s) · Payable ${sums.payable} day(s) · Unrecorded ${sums.count['']} day(s)`
  ]);
  if(!estimate)return;
  const amount=payrollEstimate(sums.payable,readWage());
  const value=estimate.lastElementChild;
  value.classList.toggle('payroll-warn',amount==='over');
  if(amount==='over')localize(value,['วันคิดค่าจ้างเกินวันฐาน','Payable days exceed base']);
  else localize(value,sums.count['']===days||amount===null?'—':bizNumber(amount));
 }
 function set(day,value){
  if(saving)return;
  attendance.set(day,value);
  note.textContent='';
  paint();
 }
 action(['เติมวันจันทร์–เสาร์ที่ว่างเป็นทำงาน','Mark empty Mon–Sat as worked'],()=>{
  let filled=0;
  for(let day=1;day<=lastPast;day++){
   if(attendance.get(day)||payrollDate(month,day).getUTCDay()===0)continue;
   attendance.set(day,'worked');filled++;
  }
  paint();
  localize(note,filled?payrollJoin(['เติมแล้ว ','Filled '],String(filled),[' วัน (ถึงวันนี้) ยังไม่ได้บันทึก',' day(s) up to today, not saved yet'])
   :['ไม่มีวันว่างให้เติมจนถึงวันนี้','No empty days up to today']);
 },quick,'check');
 action(['คืนค่าที่บันทึกไว้','Restore saved days'],()=>{
  for(let day=1;day<=days;day++)attendance.set(day,record.attendance[day]||'');
  note.textContent='';
  paint();
 },quick,'undo');

 function values(){
  const entries=Object.fromEntries([...attendance].filter(([,value])=>value).map(([day,value])=>[String(day),value]));
  return readWage?{attendance:entries,wage:readWage()}:{attendance:entries};
 }
 paint();
 document.addEventListener('languagechange',paint,{signal:listeners.signal});
 const opened=JSON.stringify(values());
 payrollGuard(dialog,()=>saving,()=>JSON.stringify(values())!==opened);
 form.addEventListener('submit',async event=>{
  event.preventDefault();
  if(saving)return;
  const next=advance?index+1:null;
  const payload={month,employee:employee.id,revision:record.revision,...values()};
  const enabled=[...form.elements].filter(control=>!control.disabled);
  saving=true;
  for(const control of enabled)control.disabled=true;
  dialog.setAttribute('aria-busy','true');
  localize(status,['กำลังบันทึก…','Saving…']);
  try{
   await api('payroll',payload);
  }catch(error){
   if(!dialog.open)return;
   if(error.status===409){
    localize(status,payrollConflict);
    action(['โหลดข้อมูลล่าสุด','Load the latest record'],async()=>{
     dialog.close();
     await reload();
     await editAttendance(view,items,index,month,days,reload);
    },status,'refresh');
   }else status.textContent=error.message;
   return;
  }finally{
   saving=false;
   for(const control of enabled)control.disabled=false;
   dialog.removeAttribute('aria-busy');
  }
  if(dialog.open)dialog.close();
  toast(wording('บันทึกงวดแล้ว','Payroll month saved'));
  await reload();
  if(next!==null)await editAttendance(view,items,next,month,days,reload);
 });
}

// One day for the whole team on a single screen.
async function editDay(view,month,reload){
 const [year,number]=month.split('-').map(Number);
 const days=new Date(Date.UTC(year,number,0)).getUTCDate();
 const today=payrollToday();
 let day=today.startsWith(month)?Number(today.slice(8)):1;
 const first=await api('payroll?'+new URLSearchParams({month,day}));
 if(!view.isConnected||navTarget!=='payroll'||document.querySelector('dialog[open]'))return;
 const {dialog,content}=customerDialog(['ลงเวลาทั้งทีม','Team attendance']);
 dialog.classList.add('payroll-dialog','payroll-team-dialog');
 const listeners=new AbortController();
 dialog.addEventListener('close',()=>listeners.abort(),{once:true});

 const bar=bizNode(content,'div','payroll-daybar');
 const back=action(['วันก่อน','Previous day'],()=>open(day-1),bar,'previous');
 back.classList.add('payroll-step');
 const date=input(bar,['วันที่','Date'],'','date');
 date.min=month+'-01';date.max=month+'-'+String(days).padStart(2,'0');
 const forward=action(['วันถัดไป','Next day'],()=>open(day+1),bar,'next');
 forward.classList.add('payroll-step');
 const search=input(bar,['ค้นหาชื่อ รหัส หรือแผนก','Search name, code or department'],'','search');
 search.maxLength=200;
 // The field's label is only for screen readers, so the box names itself.
 const hint=()=>{search.placeholder=wording('ค้นหาชื่อ รหัส หรือแผนก','Search name, code or department')};
 hint();
 document.addEventListener('languagechange',hint,{signal:listeners.signal});
 const heading=bizNode(content,'h3');
 const quick=bizNode(content,'div','page-actions payroll-quick');
 const list=bizNode(content,'div','payroll-team');
 const footer=bizNode(content,'div','payroll-footer');
 const status=bizNode(footer,'p','list-notice payroll-status');
 status.setAttribute('role','status');
 const totals=bizNode(footer,'p','payroll-totals');
 totals.setAttribute('role','status');
 const actions=bizNode(footer,'div','page-actions');
 let members=[],busy=false,sequence=0;

 const onward=action(['บันทึกและวันถัดไป','Save and next day'],()=>submit(true),actions,'saveNext');
 const save=action(['บันทึกวันนี้','Save this day'],()=>submit(false),actions,'save');
 save.classList.add('primary');
 const changes=()=>members.filter(member=>member.value!==member.saved);

 function update(){
  const sums=payrollSums(members.map(member=>member.value));
  const changed=changes().length;
  const line=language=>[...Object.entries(payrollShort),['',payrollEmpty]]
   .map(([key,name])=>name[language]+' '+sums.count[key]).join(' · ');
  localize(totals,[line(0)+` · แก้ไข ${changed} คน`,line(1)+` · ${changed} change(s)`]);
  save.disabled=busy||!changed;
  onward.disabled=busy||!changed||day>=days;
  back.disabled=busy||day<=1;
  forward.disabled=busy||day>=days;
  quick.inert=busy;
 }
 function choose(member,value){
  member.value=value;
  for(const radio of member.radios)radio.checked=radio.value===value;
  member.row.dataset.attendance=value;
 }
 function filter(){
  const query=search.value.trim().toLowerCase();
  for(const member of members)member.row.hidden=!member.text.includes(query);
 }
 function draw(sheet){
  day=sheet.day;
  date.value=month+'-'+String(day).padStart(2,'0');
  localize(heading,payrollDates(month,day,{weekday:'long',day:'numeric',month:'long',year:'numeric'}));
  list.replaceChildren();
  members=sheet.items.map(item=>{
   const row=bizNode(list,'div','payroll-member');
   row.dataset.payrollMember=item.code;
   row.setAttribute('role','radiogroup');
   row.setAttribute('aria-label',item.name);
   const who=bizNode(row,'div','payroll-who');
   bizNode(who,'strong','',item.name);
   bizNode(who,'small','payroll-code',item.department?item.code+' · '+item.department:item.code);
   const choices=bizNode(row,'div','payroll-choices');
   const member={id:item.id,revision:item.revision,saved:item.attendance,value:item.attendance,row,radios:[],
    text:[item.name,item.code,item.department].join(' ').toLowerCase()};
   for(const [value,title] of [...Object.entries(payrollShort),['',payrollClear]]){
    const chip=bizNode(choices,'label','payroll-chip');
    chip.dataset.attendance=value;
    const radio=bizNode(chip,'input');
    radio.type='radio';radio.name='payroll-'+item.id;radio.value=value;
    radio.addEventListener('change',()=>{choose(member,value);update()});
    member.radios.push(radio);
    bizNode(chip,'span','',title);
   }
   choose(member,item.attendance);
   return member;
  });
  if(!members.length)bizNode(list,'p','list-notice',['ไม่มีพนักงานที่สถานะทำงาน','No active employees']);
  filter();
  update();
 }
 async function open(target,discard=false){
  if(target<1||target>days)return;
  if(!discard&&changes().length&&!confirm(wording(
     'ยังไม่ได้บันทึกวันนี้ เปลี่ยนวันโดยไม่บันทึกหรือไม่','This day is not saved. Change the day anyway?'))){
   date.value=month+'-'+String(day).padStart(2,'0');
   return;
  }
  const request=++sequence;
  busy=true;list.inert=true;update();
  localize(status,['กำลังโหลด…','Loading…']);
  try{
   const sheet=await api('payroll?'+new URLSearchParams({month,day:target}));
   if(request!==sequence||!dialog.open)return;
   status.textContent='';
   draw(sheet);
  }catch(error){
   if(request!==sequence||!dialog.open)return;
   date.value=month+'-'+String(day).padStart(2,'0');
   status.textContent=error.message;
  }finally{
   if(request===sequence){busy=false;list.inert=false;update()}
  }
 }
 async function submit(advance){
  const entries=changes().map(member=>({employee:member.id,revision:member.revision,status:member.value}));
  if(busy||!entries.length)return;
  busy=true;list.inert=true;date.disabled=true;update();
  dialog.setAttribute('aria-busy','true');
  localize(status,['กำลังบันทึก…','Saving…']);
  let result;
  try{
   result=await api('payroll',{month,day,entries});
  }catch(error){
   if(!dialog.open)return;
   if(error.status===409){
    localize(status,payrollConflict);
    action(['โหลดข้อมูลล่าสุด','Load the latest record'],()=>open(day,true),status,'refresh');
   }else status.textContent=error.message;
   return;
  }finally{
   busy=false;list.inert=false;date.disabled=false;
   dialog.removeAttribute('aria-busy');
   update();
  }
  toast(wording(`บันทึกเวลางานแล้ว ${result.saved} คน`,`Attendance saved for ${result.saved} employee(s)`));
  for(const member of members)member.saved=member.value;
  update();
  if(advance&&dialog.open)await open(day+1,true);
  else if(dialog.open)dialog.close();
  await reload();
 }

 action(['ทำงานทุกคนที่ยังว่าง (ตามที่แสดง)','Mark shown empty rows as worked'],()=>{
  for(const member of members)if(!member.row.hidden&&!member.value)choose(member,'worked');
  update();
 },quick,'check');
 action(['คืนค่าที่บันทึกไว้','Restore saved values'],()=>{
  for(const member of members)choose(member,member.saved);
  update();
 },quick,'undo');
 date.addEventListener('change',()=>{
  if(date.value.startsWith(month)&&date.validity.valid)open(Number(date.value.slice(8)));
  else date.value=month+'-'+String(day).padStart(2,'0');
 });
 search.addEventListener('input',filter);
 payrollGuard(dialog,()=>busy,()=>changes().length>0);
 draw(first);
}
