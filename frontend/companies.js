'use strict';
const companyFields=['customer','recipient','address','contact','vendor','buyer','taxId','branch','clientSigner'];
let companies=[];
function documentCustomer(company){
  return wording(company.customerTh,company.customerEn)||company.customerTh||company.customerEn||company.customer;
}
function companyLabel(company){return [documentCustomer(company),company.branch].filter(Boolean).join(' · ')}
function rememberCompany(company){
  data.companyId=company.id;
  data.customerTh=company.customerTh||'';
  data.customerEn=company.customerEn||'';
  data.customer=el('customer').value=documentCustomer(company);
}
function detachCompany(){
  delete data.companyId;delete data.customerTh;delete data.customerEn;
  companyOptions();save();
}
function companyOptions(){
  const menu=el('companyList');
  const options=document.createDocumentFragment();
  options.append(new Option(t('เลือกบริษัท'),''));
  for(const company of companies)options.append(new Option(companyLabel(company),company.id));
  menu.replaceChildren(options);
  menu.value=data.companyId||'';
  contactOptions(companies.find(company=>company.id===menu.value));
}
let companyRequest=0;
async function loadCompanies(){
  const request=++companyRequest;
  const rows=await api('companies');
  if(request!==companyRequest)return;
  companies=rows;
  companyOptions();
}
el('newDoc').addEventListener('click',()=>loadCompanies().catch(error=>{el('companyStatus').textContent=customerError(error)}));
function contactOptions(company){
  const menu=el('companyContact');
  const contacts=company?.contacts||[];
  menu.replaceChildren(new Option(t('เลือกผู้ติดต่อ'),''));
  contacts.forEach((person,index)=>menu.add(new Option([person.name,person.position].filter(Boolean).join(' · '),index)));
  const selected=contacts.findIndex(person=>person.name===data.recipient&&(!person.phone||person.phone===data.contact));
  menu.value=selected<0?'':String(selected);
  el('companyContacts').hidden=!contacts.length;
}
function applyCompany(company){
  const index=companies.findIndex(item=>item.id===company.id);
  if(index<0)companies.push(company);
  else companies[index]=company;
  for(const field of companyFields){
    data[field]=company[field]||'';
    el(field).value=displayField(field);
  }
  rememberCompany(company);
  const first=company.contacts[0];
  data.customerEmail=company.email||'';
  if(!data.recipient&&first){
    data.recipient=first.name;el('recipient').value=first.name;
    data.contact=first.phone||data.contact;el('contact').value=data.contact;
    data.customerEmail=first.email||data.customerEmail;
  }
  el('customerEmail').value=data.customerEmail;
  companyOptions();save();
  el('companyStatus').textContent=t('ใช้ข้อมูลบริษัทแล้ว');
}
el('companyList').onchange=()=>{
  const profile=companies.find(company=>company.id===el('companyList').value);
  if(profile)applyCompany(profile);
  else detachCompany();
};
el('companyContact').onchange=()=>{
  const company=companies.find(profile=>profile.id===data.companyId);
  const selected=el('companyContact').value;
  const person=selected===''?null:company?.contacts[Number(selected)];
  if(!person)return;
  data.recipient=person.name;el('recipient').value=person.name;
  data.contact=person.phone||company.contact||'';el('contact').value=data.contact;
  data.customerEmail=person.email||company.email||'';el('customerEmail').value=data.customerEmail;
  save();
};
for(const field of ['customer','branch']){
  el(field).addEventListener('input',()=>{
    if(data.companyId||data.customerTh||data.customerEn)detachCompany();
  });
}
el('saveCompany').onclick=async()=>{
  const contact=Object.fromEntries(companyFields.map(field=>[field,data[field].trim()]));
  if(!contact.customer){el('companyStatus').textContent=t('กรอกชื่อบริษัทก่อนบันทึก');el('customer').focus();return}
  const match=companies.find(c=>c.id===data.companyId)
    ||companies.find(c=>[c.customer,c.customerTh,c.customerEn].some(name=>name?.toLowerCase()===contact.customer.toLowerCase())&&(c.branch||'').toLowerCase()===contact.branch.toLowerCase());
  if(match&&!confirm(t('อัปเดตข้อมูลบริษัทเดิมหรือไม่?')))return;
  el('saveCompany').disabled=true;
  try{
    const {id,revision,state, ...details}=match||{};
    const result=await api('customers',{action:'save',id,revision,profile:{...details,...contact,email:data.customerEmail}});
    rememberCompany(result);save();
    await loadCompanies();el('companyStatus').textContent=t('บันทึกข้อมูลบริษัทแล้ว');
  }catch(error){el('companyStatus').textContent=customerError(error)}
  finally{el('saveCompany').disabled=false}
};
document.addEventListener('languagechange',()=>{
  const name=documentCustomer(data);
  if(name!==data.customer){data.customer=el('customer').value=name;save()}
  refreshForm();
  for(const field of defaultFields)el(field).value=displayField(field);
  companyOptions();
  // Preserve numeric input and cursor state when changing labels.
  for(const input of el('rows').querySelectorAll('[data-key]')){
    const field=input.dataset.key;
    const labels={group:'กลุ่มสินค้า',name:'รายการงาน',unit:'หน่วย',qty:'ปริมาณ',material:'ค่าวัสดุต่อหน่วย',labor:'ค่าแรงต่อหน่วย',sale:'ราคาขายต่อหน่วย'};
    input.setAttribute('aria-label',t(labels[field])+' '+input.closest('tr').rowIndex);
    if(input.type!=='number')input.placeholder=t(labels[field]);
    if(field==='sale')input.placeholder=t('อัตโนมัติ');
    validate(input);
  }
  calculate();
  paintNav();refreshDetail();
  if(document.body.classList.contains('preview'))showDocument(!!el('quote').querySelector('.internal'));
  if(document.body.classList.contains('archive-view')){paintArchiveTypes();drawResults()}
});
