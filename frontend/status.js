'use strict';
const backupLabels={
  ok:['สำเร็จ','Verified'],pending:['รอสำรองครั้งแรก','Waiting for first backup'],
  overdue:['เลยเวลาสำรอง','Overdue'],missing:['ไฟล์ล่าสุดหายหรือขนาดเปลี่ยน','Latest file missing or resized'],
  invalid:['ไฟล์ล่าสุดไม่ผ่านการตรวจสอบ ห้ามใช้กู้คืน','Latest backup failed verification. Do not restore it.'],
  failed:['สำรองไม่สำเร็จ','Backup failed'],not_configured:['ยังไม่ได้ตั้งค่า','Not configured'],
  rotation_warning:['สำรองสำเร็จ แต่จัดการชุดเก่าไม่สำเร็จ','Backup verified, retention needs attention']
 };
 
const secondaryLabels={
 not_configured:['ยังไม่ได้ตั้งค่า','Not configured'],pending:['รอสำเนาชุดใหม่','Copy pending'],
 ok:['ตรวจสอบสำเนาแล้ว','Copy verified'],waiting:['รอชุดสำรองหลัก','Waiting for primary backup'],
 unavailable:['ตรวจสอบการเชื่อมต่อและสิทธิ์เขียน','Check connection and write access'],
 conflict:['ไฟล์ชื่อซ้ำและเนื้อหาต่างกัน','File conflict · copy preserved'],
 stale:['ขาดการติดตาม กรุณาตรวจเครื่องกลาง','Check the backup service'],
 failed:['ตรวจสอบไม่สำเร็จ','Verification failed']
};
const appAlerts=(()=>{
 let bell,feed,info,request,failed=false,connectionState='online',checked=0;
 const admin=()=>identity?.role==='admin';
 function items(){
  const rows=[];
  function add(level,title,text){rows.push({level,title,text})}
  const network=['การเชื่อมต่อ','Connection'];
  if(connectionState==='expired')add('bad',network,['เซสชันหมดอายุ กรุณาเข้าสู่ระบบใหม่','Session expired. Sign in again.']);
  else if(!navigator.onLine||connectionState==='offline')add('bad',network,['ตรวจสอบ Wi-Fi ระบบจะเชื่อมต่อใหม่อัตโนมัติ','Check Wi-Fi. Reconnecting automatically.']);
  else if(connectionState==='unavailable')add('bad',network,['บริการไม่พร้อม ระบบจะตรวจอีกครั้งอัตโนมัติ','Service unavailable. Rechecking automatically.']);
  if(draftConflict)add('bad',['ร่างมีการเปลี่ยนแปลง','Draft conflict'],['ตรวจฉบับล่าสุดหรือเก็บเป็นร่างใหม่ก่อนปิด','Review the latest version or save a copy before closing.']);
  else if(draftPending&&!draftInFlight)add('warn',['ร่างยังไม่ซิงก์','Draft not synced'],['รอให้บันทึกบนเซิร์ฟเวอร์สำเร็จก่อนปิด','Wait for the server to save your draft before closing.']);
  if(identity&&identity.clientVersion!==identity.version)add('warn',['อัปเดตตัวเปิดโปรแกรม','Update the launcher'],
   ['ใช้ไฟล์เครื่องลูกรุ่น '+identity.version,'Use the client package for '+identity.version]);
  if(connectionState==='expired')return rows;
  for(const notice of businessNotices())rows.push({...notice,level:'warn'});
  if(!admin())return rows;
  if(failed){
   if(connectionState==='online')add('bad',['สถานะเครื่องกลาง','Host status'],['โหลดสถานะไม่สำเร็จ กรุณาลองอีกครั้ง','Could not load status. Please retry.']);
   return rows;
  }
  if(!info)return rows;
  const {backup:b,secondaryBackup:s}=info;
  if(!info.databaseReady)add('bad',['ฐานข้อมูล','Database'],['ตรวจการเชื่อมต่อและรุ่นฐานข้อมูล','Check database connection and schema version.']);
  if(info.storageLevel!=='normal')add(info.storageLevel==='critical'?'bad':'warn',['พื้นที่ใกล้เต็ม','Low storage'],
   ['เหลือ '+info.freeDiskGB+' GB บนเครื่องกลาง',info.freeDiskGB+' GB available on the host']);
  if(!['ok','pending'].includes(b.state))add(['invalid','failed','missing'].includes(b.state)?'bad':'warn',
    ['สำรองข้อมูลหลัก','Primary backup'],backupLabels[b.state]||backupLabels.failed);
  if(b.replacedInvalid)add('warn',['สร้างชุดสำรองใหม่แล้ว','Backup replaced'],['กรุณาตรวจอุปกรณ์จัดเก็บ','Check the storage device.']);
  if(s.state==='not_configured')add('info',['สำรองข้อมูลชุดที่สอง','Secondary backup'],
   ['ยังไม่มีปลายทางแยกดิสก์ ตั้งค่าได้ที่เครื่องกลาง','No separate destination. Configure it on the host.']);
  else if(!['ok','pending'].includes(s.state))add(s.state==='conflict'?'bad':'warn',['สำรองข้อมูลชุดที่สอง','Secondary backup'],secondaryLabels[s.state]||secondaryLabels.failed);
  if(!info.pdfAvailable)add('warn',['ส่งออก PDF','PDF export'],['ตรวจ Edge หรือ Chrome บนเครื่องกลาง','Check Edge or Chrome on the host.']);
  if(info.certificateWarning)add('warn',['ใบรับรอง HTTPS','HTTPS certificate'],
   ['กรุณาต่ออายุภายใน '+Math.max(0,info.certificateDays)+' วัน','Renew within '+Math.max(0,info.certificateDays)+' days.']);
  return rows;
 }
 function update(){
  if(!bell)return;
  const rows=items(),count=rows.length;
  const name=wording('การแจ้งเตือน','Notifications')+' · '+count;
  bell.title=name;bell.setAttribute('aria-label',name);
  bell.dataset.count=count?String(count):'';
  bell.dataset.level=rows.some(r=>r.level==='bad')?'bad':rows.some(r=>r.level==='warn')?'warn':'info';
  if(!feed?.isConnected)return;
  const focus=feed.contains(document.activeElement)?document.activeElement.closest('li')?.dataset.notice:null;
  feed.replaceChildren();
  if(!count)rows.push({level:'ok',title:request?['กำลังตรวจสอบ','Checking status']:['ไม่มีรายการแจ้งเตือน','No current alerts']});
  for(const item of rows){
   const row=document.createElement('li');row.dataset.level=item.level;
   row.append(localize(document.createElement('strong'),item.title));
   if(item.text)row.append(localize(document.createElement('p'),item.text));
   if(item.tab)row.dataset.notice=item.key;
   if(item.tab)action(['ดูรายการ','View items'],()=>{
    feed.closest('dialog').close();return businessPage(item.tab,{state:item.key});
   },row,'eye');
   feed.append(row);
   if(focus&&focus===item.key)row.querySelector('button')?.focus({preventScroll:true});
  }
 }
 let retryTimer,probing=false,delay=5000;
 const disconnected=()=>['offline','unavailable'].includes(connectionState);
 function scheduleProbe(){
  if(!retryTimer&&!probing&&bell&&navigator.onLine&&disconnected()){
   retryTimer=setTimeout(probe,delay);
   delay=Math.min(delay*2,30000);
  }
 }
 async function probe(){
  clearTimeout(retryTimer);retryTimer=null;
  if(probing||!navigator.onLine||!disconnected())return;
  probing=true;
  try{await api('me',undefined,AbortSignal.timeout(10000));refreshAlerts()}
  catch{update()}
  finally{probing=false;scheduleProbe()}
 }
 function connection(value){
  if(value===connectionState||connectionState==='expired')return;
  if(value==='expired'){info=null;checked=0}
  connectionState=value;
  if(disconnected())scheduleProbe();
  else{clearTimeout(retryTimer);retryTimer=null;delay=5000}
  update();
 }
 function check(){
  if(request)return request;
  if(!admin())return Promise.reject(Error('Administrator only'));
  request=api('system').then(result=>{
   checked=Date.now();info=result;failed=false;return result;
  }).catch(error=>{failed=true;throw error}).finally(()=>{request=null;update()});
  return request;
 }
 function refreshAlerts(){
  if(admin()&&connectionState!=='expired'&&!document.hidden&&navigator.onLine)check().catch(()=>update());
 }
 function open(){
  refreshBusinessAlerts();
  const {dialog,content}=customerDialog(['การแจ้งเตือน','Notifications']);
  dialog.classList.add('alert-dialog');
  feed=document.createElement('ul');feed.className='alert-feed';
  feed.setAttribute('aria-live','polite');content.append(feed);
  if(admin()&&connectionState!=='expired'){
   const go=action(['ดูสถานะระบบ','View system status'],()=>{
    dialog.close();
    if(navTarget!=='system')el('sideNav').querySelector('[data-view=system]')?.click();
   },content,'health');
   go.className='primary';
   if(Date.now()-checked>30000||failed)refreshAlerts();
  }
  dialog.addEventListener('close',()=>{if(dialog.contains(feed))feed=null},{once:true});
  update();
 }
 function start(){
  if(bell)return;
  bell=document.createElement('button');bell.type='button';bell.id='notifications';bell.dataset.buttonIcon='notifications';
  bell.setAttribute('aria-haspopup','dialog');bell.onclick=open;
  bell.append(localize(document.createElement('span'),['แจ้งเตือน','Alerts']));
  el('refreshData').after(bell);
  document.addEventListener('languagechange',update);
  window.addEventListener('offline',()=>connection('offline'));
  window.addEventListener('online',probe);
  if(!navigator.onLine)connection('offline');
  scheduleProbe();
  if(admin()){
   refreshAlerts();
   setInterval(refreshAlerts,300000);
   document.addEventListener('visibilitychange',()=>{if(Date.now()-checked>300000)refreshAlerts()});
  }
  update();
 }
 return {start,connection,update,check};
})();

function hostTime(value){
 if(!value)return '—';
 const date=new Date(typeof value==='number'?value*1000:value);
 if(!Number.isFinite(date.valueOf()))return '—';
 return ['th-TH','en-GB'].map(locale=>date.toLocaleString(locale,{dateStyle:'medium',timeStyle:'short',hour12:false}));
}
async function systemPage(){
 const view=showWorkspace(['สถานะระบบ','System status'],'system');
 const info=await appAlerts.check();
 if(!view.isConnected)return;
 const {backup:b,secondaryBackup:s}=info;
 const block=(parent,tag,style='',value)=>{
  const node=document.createElement(tag);
  if(style)node.className=style;
  if(value!==undefined)localize(node,value);
  parent.append(node);return node;
 };
 const top=block(view,'div','health-meta');
 block(top,'strong','',['เครื่องกลาง · v'+info.version+' '+info.stage,'Central host · v'+info.version+' '+info.stage]);
 const stamp=hostTime(info.checkedAt);
 block(top,'span','',['ตรวจเมื่อ '+stamp[0],'Checked '+stamp[1]]);
 const metrics=block(view,'div','health-metrics');
 const card=(heading,text,detail,state)=>{
  const node=block(metrics,'section','health-card');node.dataset.level=state;
  block(node,'span','',heading);block(node,'strong','',text);block(node,'small','',detail);
 };
 card(['ฐานข้อมูล','Database'],info.databaseReady?['พร้อมใช้งาน','Ready']:['ต้องตรวจสอบ','Check database'],
  'MySQL · Schema '+(info.schemaVersion??'—'),info.databaseReady?'ok':'bad');
 card(['พื้นที่ว่างเครื่องกลาง','Free host storage'],info.freeDiskGB+' GB',
  ['จาก '+info.totalDiskGB+' GB', 'of '+info.totalDiskGB+' GB'],info.storageLevel==='normal'?'ok':info.storageLevel==='low'?'warn':'bad');
 card(['สำรองข้อมูลหลัก','Primary backup'],backupLabels[b.state]||backupLabels.failed,hostTime(b.lastSuccess),
  b.state==='ok'?'ok':['pending','rotation_warning','overdue','not_configured'].includes(b.state)?'warn':'bad');
 card(['สำรองข้อมูลชุดที่สอง','Secondary backup'],secondaryLabels[s.state]||secondaryLabels.failed,
  s.lastSuccess?hostTime(s.lastSuccess):['ดิสก์แยก หรือ NAS','Separate drive or NAS'],
  s.state==='ok'?'ok':s.state==='not_configured'?'info':s.state==='pending'?'warn':'bad');
 const note=(text,level='warn')=>{block(view,'p','health-note',text).dataset.level=level};
 if(info.storageLevel!=='normal')note(['พื้นที่เหลือน้อยกว่า '+(info.storageLevel==='critical'?5:10)+' GB กรุณาตรวจสอบพื้นที่ก่อนสำรองข้อมูล','Low disk space. Check storage before the next backup.']);
 if(b.replacedInvalid)note(['สร้างชุดสำรองใหม่แทนชุดที่ตรวจสอบไม่ผ่านแล้ว กรุณาตรวจอุปกรณ์จัดเก็บ','A failed backup was replaced. Please check the storage device.']);
 if(s.state==='not_configured')note(['ยังไม่มีสำเนาแยกดิสก์ เมื่อมีอุปกรณ์ให้ตั้งค่าที่เครื่องกลางตามคู่มือใน README','No separate copy yet. When storage is available, configure it on the host using the README.'],'info');
 if(info.certificateWarning)note(info.certificateDays<0?['ใบรับรอง HTTPS หมดอายุแล้ว','HTTPS certificate expired']:
  ['กรุณาต่ออายุใบรับรอง HTTPS ภายใน '+info.certificateDays+' วัน','Renew HTTPS certificate within '+info.certificateDays+' days']);
 const columns=block(view,'div','health-columns');
 function panel(title){
  const node=block(columns,'section','health-panel');block(node,'h3','',title);return node;
 }
 function details(node,rows){
  const dl=block(node,'dl');
  for(const [term,value] of rows){
   block(dl,'dt','',term);block(dl,'dd','',value);
  }
 }
 const storage=panel(['รายละเอียดการสำรอง','Backup details']);
 details(storage,[
  [['เวลาสำรองรายวัน','Daily backup'],b.time||'—'],[['จำนวนชุดหลักที่เก็บ','Primary copies retained'],String(b.keep??'—')],
  [['สำรองสำเร็จล่าสุด','Last successful backup'],hostTime(b.lastSuccess)],
  [['พยายามสำรองล่าสุด','Last backup attempt'],hostTime(b.attempt)],
  [['ปลายทางหลัก','Primary destination'],b.destination||'—'],
  [['ตรวจสำเนาชุดที่สอง','Secondary check'],hostTime(s.checked)]
 ]);
 const service=panel(['บริการเครื่องกลาง','Host services']);
 details(service,[
  [['ส่งออก PDF','PDF export'],info.pdfAvailable?['พร้อมใช้งาน','Ready']:['ไม่พบ Edge / Chrome','Missing Edge / Chrome']],
  [['ใบรับรอง HTTPS หมดอายุ','HTTPS expiry'],hostTime(info.certificateExpires)],
  [['จำนวนวันที่เหลือ','Days remaining'],String(info.certificateDays??'—')]
 ]);
 action(['ดาวน์โหลดข้อมูลวินิจฉัย','Download diagnostics'],async()=>{
  const info=await api('diagnostics');const url=URL.createObjectURL(new Blob([JSON.stringify(info,null,2)],{type:'application/json'}));
  const a=document.createElement('a');a.href=url;a.download='CI-D-BOQ-diagnostics.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
 },service);
 const recovery=block(view,'section','health-panel recovery-tools');
 block(recovery,'h3','',['ชุดกู้เครื่องกลาง','Host recovery bundle']);
 block(recovery,'p','',['เก็บชุดกู้คืนที่เข้ารหัสบนอุปกรณ์แยก และเก็บรหัสผ่านไว้ต่างหาก','Keep this encrypted bundle on a separate device and store its password separately.']);
 const tools=block(recovery,'div','recovery-actions');
 const current=input(tools,['รหัสผ่านบัญชี CI&D ปัจจุบัน','Current CI&D account password'],'','password');
 current.maxLength=256;current.required=true;current.autocomplete='current-password';
 const password=input(tools,['รหัสสำหรับชุดกู้เครื่องกลาง (อย่างน้อย 12 ตัวอักษร)','Recovery bundle password (at least 12 characters)'],'','password');
 password.maxLength=256;password.minLength=12;password.required=true;password.autocomplete='new-password';
 current.oninput=password.oninput=()=>{view.dataset.edited=String(!!(current.value||password.value))};
 action(['ดาวน์โหลดชุดกู้เครื่องกลาง','Download host recovery bundle'],async()=>{
  if(!current.reportValidity()||!password.reportValidity())return;
  const request=JSON.stringify({currentPassword:current.value,passphrase:password.value});
  current.value='';
  const response=await fetch('/api/recovery',{method:'POST',headers:{'Content-Type':'application/json'},body:request});
  if(!response.ok)throw Error((await response.json()).error||'Recovery export failed');
  const url=URL.createObjectURL(await response.blob());const a=document.createElement('a');
  a.href=url;a.download='CI-D-BOQ-host.cidrecovery';a.click();password.value='';view.dataset.edited='false';setTimeout(()=>URL.revokeObjectURL(url),30000);
 },tools).className="primary";

}
