let profileData;
let toastTimer;
function toast(message,kind='info'){
 const box=el('notice');
 box.textContent=message;
 box.dataset.kind=kind;
 // A message that replaces one still on screen has to move again, or it goes unnoticed.
 if(!box.hidden){box.hidden=true;box.getBoundingClientRect()}
 box.hidden=false;
 clearTimeout(toastTimer);
 toastTimer=setTimeout(()=>box.hidden=true,4500);
}
function roleLabel(role){
 return {admin:'Administrator',ceo:'CEO',standard:'Standard User'}[role]||role;
}
function paintAvatar(node,url){
 node.replaceChildren();
 if(url){
  const image=document.createElement('img');image.src=url;image.alt='';node.append(image);
 }else{
  node.textContent=Array.from(profileData.fullName.trim()||identity.username).slice(0,2).join('').toUpperCase();
 }
}
function paintProfileNav(button){
 const portrait=document.createElement('span');portrait.className='nav-avatar';portrait.setAttribute('aria-hidden','true');
 paintAvatar(portrait,profileData.avatar);
 const caption=document.createElement('span');caption.className='nav-profile-text';
 const title=document.createElement('b');title.textContent=label('โปรไฟล์ของฉัน','My profile');
 const name=document.createElement('span');name.textContent=profileData.fullName;
 const role=document.createElement('small');role.textContent=roleLabel(identity.role);
 caption.append(title,name,role);button.replaceChildren(portrait,caption);
}
function renderIdentity(){
 const node=el('userIdentity');
 const portrait=document.createElement('span');portrait.className='nav-avatar';portrait.setAttribute('aria-hidden','true');
 paintAvatar(portrait,profileData.avatar);
 node.replaceChildren(portrait,document.createTextNode(profileData.fullName+' · '+roleLabel(identity.role)+' · v'+identity.version+' '+identity.stage));
 const tab=el('sideNav').querySelector('[data-view=profile]');
 if(tab)paintProfileNav(tab);
}
function assignAuthor(){
 preparerName=profileData.fullName;
 if(defaultAuthor){data.author=preparerName;el('author').value=preparerName}
 if(!identity.canSign){data.signatureMode='manual';el('useSignature').checked=false}
 el('useSignature').closest('label').hidden=!identity.canSign;
 el('author').readOnly=false;
}
async function profilePage(){
 const view=showWorkspace(['โปรไฟล์ของฉัน','My profile'],'profile');
 view.reloadForm=profilePage;
 const current=await api('profile');
 const head=document.createElement('div');head.className='profile-head';view.append(head);
 const portrait=document.createElement('div');portrait.className='portrait';head.append(portrait);
 function paintPhoto(url){paintAvatar(portrait,url)}
 paintPhoto(current.avatar);
 const caption=document.createElement('div');
 const title=document.createElement('strong');title.textContent=current.fullName;
 const detail=document.createElement('div');detail.textContent=identity.username+' · '+roleLabel(identity.role);
 caption.append(title,detail);head.append(caption);
 const form=document.createElement('div');form.className='settings-form';view.append(form);
 const fields={};
 for(const [key,th,en] of [['fullName','ชื่อและนามสกุล','Full name'],['position','ตำแหน่ง','Position'],['department','แผนก','Department'],['email','อีเมล','Email'],['phone','โทรศัพท์','Phone']]){
  fields[key]=input(form,[th,en],current[key],key==='email'?'email':'text');
  fields[key].name=key;
 }
 const photo=input(form,['รูปโปรไฟล์ · PNG/JPEG ไม่เกิน 500 KB','Photo · PNG/JPEG up to 500 KB'],'','file');
 photo.accept='image/png,image/jpeg';
 let avatar=current.avatar;
 photo.onchange=()=>{
  const file=photo.files[0];
  if(!file)return;
  if(file.size>500000||!['image/jpeg','image/png'].includes(file.type)){
   photo.value='';toast(label('กรุณาเลือก PNG/JPEG ไม่เกิน 500 KB','Use a PNG/JPEG up to 500 KB'));return;
  }
  const reader=new FileReader();
  reader.onload=()=>{avatar=reader.result;paintPhoto(avatar)};
  reader.readAsDataURL(file);
 };
 action(['ลบรูป','Remove photo'],()=>{photo.value='';avatar='';paintPhoto('');view.dataset.edited='true'},form);
 action(['บันทึกโปรไฟล์','Save profile'],async()=>{
  const body={avatar,revision:current.revision};
  for(const [key,field] of Object.entries(fields))body[key]=field.value;
  profileData=await api('profile',body);assignAuthor();renderIdentity();save();
  toast(label('บันทึกโปรไฟล์แล้ว','Profile saved'));await profilePage();
 },form).className='primary';
 action(['เปลี่ยนรหัสผ่าน','Change password'],passwordPage,view);
}
async function dashboard(){
 const view=showWorkspace(['ภาพรวม','Dashboard'],'dashboard');
 const {documentCount,draftCount,customerCount,recentDocuments,overview}=await api('dashboard');
 if(!view.isConnected)return;
 const strip=document.createElement('div');strip.className='metrics';view.append(strip);
 const draftLabel=identity.role==='standard'?['ฉบับร่างของฉัน','My drafts']:['ฉบับร่างทั้งหมด','All drafts'];
 for(const [name,count,fn] of [[['เอกสารในคลัง','Documents'],documentCount,()=>el('library').click()],[draftLabel,draftCount,draftPage],[customerName,customerCount,customersPage]]){
  const tile=action(name,fn,strip);const n=document.createElement('strong');n.textContent=count;tile.append(n);
 }
 businessOverview(view,overview);
 view.append(localize(document.createElement('h2'),['เอกสารล่าสุด','Recent documents']));
 const body=table(view,[['ประเภท','Type'],['เลขที่ · โครงการ · ลูกค้า','Number · Project · Customer'],'']);
 for(const doc of recentDocuments){
  const row=body.insertRow();localize(row.insertCell(),formNames[doc.kind]);row.insertCell().textContent=doc.title;
  action(['เปิด','Open'],async()=>{
   if(JSON.stringify(data)!==draftSaved&&!confirm(label('เปิดแทนฉบับร่างปัจจุบัน?','Replace your current draft?')))return;
   loadArchiveDocument(await fetchDocuments('/'+doc.id),doc);exitWorkspace();
 },rowActions(row.insertCell()));
 }
 if(!documentCount)view.append(localize(document.createElement('p'),['ยังไม่มีเอกสารในคลัง','No saved documents yet']));
}
async function usersPage(){
 const view=showWorkspace(['จัดการผู้ใช้','User management'],'users');
 const form=document.createElement('div');form.className='settings-form';view.append(form);
 const name=input(form,['ชื่อผู้ใช้','Username']);
 const password=input(form,newPasswordLabel,'','password');
 password.autocomplete='new-password';
 const active=input(form,['เปิดใช้งานบัญชี','Active account'],'','checkbox');active.checked=true;
 const roleField=document.createElement('label');roleField.append(localize(document.createElement('span'),['สิทธิ์','Role']));
 const role=document.createElement('select');
 for(const value of ['standard','ceo','admin'])role.add(new Option(roleLabel(value),value));
 roleField.append(role);form.append(roleField);
 let selected=null;
 const submit=action(['เพิ่มผู้ใช้','Add user'],async()=>{
  validatePasswordLength(password.value,!selected);
  const result=await api('users',{id:selected,username:name.value.trim(),active:active.checked,password:password.value,role:role.value,create:!selected});
  if(result.id===identity.id){identity.username=result.username;renderIdentity()}
  toast(label('บันทึกบัญชีแล้ว','Account saved'));await usersPage();
 },form);submit.className='primary';
 action(['ล้างฟอร์ม','Clear form'],usersPage,form);
 await workspaceList(view,'users',[['บัญชี','Account'],['สิทธิ์','Role'],['สถานะ','Status'],''],(body,users)=>{
 for(const user of users){
  const row=body.insertRow();row.insertCell().textContent=user.username;
  row.insertCell().textContent=roleLabel(user.role);
  const state=row.insertCell();state.className='account-status';
  listBadge(state,user.active?'active':'inactive',{active:['เปิดใช้งาน','Active'],inactive:['ระงับ','Suspended']});
  action(['แก้ไข / รีเซ็ตรหัส','Edit / Reset'],()=>{
   selected=user.id;name.value=user.username;active.checked=user.active;password.value='';role.value=user.role;
   active.disabled=role.disabled=password.disabled=user.id===identity.id;
   password.placeholder=label('เว้นว่างเพื่อใช้รหัสเดิม','Leave blank to keep password');
   localize(submit.firstElementChild,['บันทึกการเปลี่ยนแปลง','Save changes']);name.focus();
  },rowActions(row.insertCell()));
 }
 },{sort:'asc',filters:[['',['ทุกสิทธิ์','All roles']],...['admin','ceo','standard'].map(role=>[role,roleLabel(role)])]})();
}

const newPasswordLabel=['รหัสผ่านใหม่ 9–64 ตัวอักษร','New password, 9–64 characters'];
function validatePasswordLength(password,required=true){
 if(!required&&!password)return;
 const size=Array.from(password).length;
 if(size<9||size>64)throw Error(wording('รหัสผ่านใหม่ต้องมี 9–64 ตัวอักษร','Enter a new password of 9–64 characters'));
}
