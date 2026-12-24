'use strict';
const formNames={
  quotation:['ใบเสนอราคา','Quotation'],
  detail:['ใบเสนอราคาแบบละเอียด','Detailed quotation'],
  billing:['ใบวางบิล','Billing Note'],
  tax:['ใบกำกับภาษี','Tax Invoice'],
  receipt:['ใบเสร็จรับเงิน','Receipt'],
  inspection:['ใบขอให้ตรวจสอบงาน','Work Inspection Request'],
  workDelivery:['ใบส่งมอบงาน','Work Delivery Note'],
  purchaseOrder:['ใบสั่งซื้อ','Purchase Order']
};
// A purchase order is addressed to a vendor and carries purchase prices.
const vendorForm=kind=>kind==='purchaseOrder';
function canUseForm(kind){return !vendorForm(kind)||['admin','ceo'].includes(typeof identity!=='undefined'?identity?.role:undefined)}
const availableForms=()=>Object.entries(formNames).filter(([kind])=>canUseForm(kind));
const extraDefaults={equipmentSpec:'',pipeSpec:'',poNumber:'',clientSigner:'',customerEmail:'',inspectorCompany:'',docType:'quotation',taxId:'',branch:'',reference:'',dueDate:'',note:'',location:'',inspector:'',outcome:'pending',inspectionDate:'',copyKind:'original',
  deliveryDept:'',deliveryDetails:'',deliveryReceiver:'',receivedOn:'',deliveredOn:'',paymentMethod:''};
const inspectionFields={code:['รหัสสินค้า','Item code'],po:['เลขใบสั่งซื้อ','PO number'],accepted:['จำนวนที่ผ่านตรวจ','Accepted qty'],invoice:['เลขใบแจ้งหนี้','Invoice number']};
const deliveryFields={quotationRef:['เลขที่ใบเสนอราคา','Quotation no.'],taxRef:['เลขที่ใบกำกับภาษี','Tax invoice no.']};
function signatureCompany(name){return name.replace(/\s*(?:[（(]\s*(?:สำนักงานใหญ่|Head\s+Office)\s*[)）]|(?:[–—,-]\s*|\s+)(?:สำนักงานใหญ่|Head\s+Office))\s*$/iu,'').trim()}
function formTitle(){return wording(...formNames[data.docType])}
function refreshForm(){
  const kind=data.docType;
  document.body.dataset.kind=kind;
  document.querySelector('.title h1').textContent=formTitle();
  el('preview').textContent=wording('ดู','Preview ')+formTitle();
  for(const node of document.querySelectorAll('[data-forms]'))node.hidden=!node.dataset.forms.split(' ').includes(kind==='detail'?'quotation':kind);
  for(const node of document.querySelectorAll('[data-party]')){
    const [th,en,vendorTh,vendorEn]=node.dataset.party.split('|');
    localize(node,vendorForm(kind)?[vendorTh,vendorEn]:[th,en]);
  }
  for(const option of el('docType').options)option.hidden=option.disabled=!canUseForm(option.value);
  el('docType').value=kind;
  if(vendorForm(kind)&&typeof loadVendorChoices==='function')loadVendorChoices();
}
function configurePrint(internal){
  const kind=data.docType;
  if(internal||['quotation','detail'].includes(kind))return;
  const quote=el('quote'),info=quote.querySelector('.qinfo'),footer=quote.querySelector('.document-footer');
  const inspection=kind==='inspection',tax=kind==='tax',delivery=kind==='workDelivery';
  const receipt=kind==='receipt',order=vendorForm(kind);
  const details=(label,value)=>value?'<p><b>'+label+'</b> · '+escapeText(value)+'</p>':'';
  const field=(th,en,key)=>details(wording(th,en),data[key]);
  const left=info.firstElementChild,right=info.lastElementChild;
  left.innerHTML=(order?wording('ผู้ขาย · ','Vendor · '):'')+'<b>'+escapeText(data.customer)+'</b>'+field('ที่อยู่','Address','address')+field('เลขผู้เสียภาษี','Tax ID','taxId')+field('สถานประกอบการ','Branch','branch')+field('โทร.','Phone','contact')+(order||receipt?'':field('เรียน','Attention','buyer'));
  right.innerHTML=field('เลขที่','Document no.','quoteNo')+field('วันที่','Date','date')+field('อ้างอิง','Reference','reference')+field('โครงการ','Project','project');
  const caption=quote.querySelector('.qtitle');
  caption.replaceChildren();const title=document.createElement('b');title.textContent=tax?'ใบกำกับภาษี':formTitle();caption.append(title);
  if(language==='th'||tax)caption.append(document.createTextNode(formNames[kind][1].toUpperCase()));
  if(tax)caption.append(document.createElement('br'),document.createTextNode(data.copyKind==='copy'?wording('สำเนา','Copy'):wording('ต้นฉบับ','Original')));
  if(kind==='billing')right.insertAdjacentHTML('beforeend',field('ครบกำหนด','Due date','dueDate')+field('ผู้ขาย','Salesperson','author'));
  if(receipt)right.insertAdjacentHTML('beforeend',field('ชำระโดย','Paid by','paymentMethod'));
  if(order)right.insertAdjacentHTML('beforeend',field('กำหนดส่งสินค้า','Deliver by','dueDate')+field('ผู้สั่งซื้อ','Ordered by','author'));
  if(inspection)right.insertAdjacentHTML('beforeend',field('สถานที่ตรวจ','Inspection location','location')+field('วันที่นัดตรวจ','Requested inspection date','inspectionDate'));
  if(delivery)right.insertAdjacentHTML('beforeend',field('หน่วยงาน','Department','deliveryDept')+field('ผู้ตรวจรับงาน','Accepted by','deliveryReceiver'));
  if(inspection){
    const outcomes={pending:['รอตรวจ','Pending'],pass:['ผ่าน','Accepted'],revise:['ให้แก้ไข','Rework required']};
    right.insertAdjacentHTML('beforeend',details(wording('ผลตรวจ','Inspection result'),wording(...outcomes[data.outcome])));
  }
  footer.querySelector('p').remove();footer.querySelector('.bank').remove();footer.querySelector('.order-confirmation')?.remove();
  const notes=document.createElement('p');notes.className='form-notes';
  notes.textContent=[
    receipt?wording('ได้รับเงินตามรายการข้างต้นแล้ว','Payment for the items above has been received.'):'',
    order&&data.delivery?wording('การส่งสินค้า · ','Delivery · ')+displayField('delivery'):'',
    order&&data.payment?wording('การชำระเงิน · ','Payment · ')+displayField('payment'):'',
    data.note?wording('หมายเหตุ · ','Notes · ')+data.note:''
  ].filter(Boolean).join('\n');
  footer.prepend(notes);
  const [receiver,issuer]=footer.querySelectorAll('.signatures section');
  if(delivery){
    receiver.querySelector('b').textContent=wording('ผู้ตรวจรับงาน','Accepted by');
    issuer.querySelector('b').textContent=wording('ผู้ส่งมอบงาน','Delivered by');
    for(const [section,date] of [[receiver,data.receivedOn],[issuer,data.deliveredOn||data.date]]){
      section.lastElementChild.textContent=wording('วันที่','Date')+' · '+(date||'........................');
    }
    const table=quote.querySelector('.qtable');
    table.classList.add('delivery-table');
    const headers=[['ลำดับ','No.'],['รายการ','Item'],deliveryFields.quotationRef,deliveryFields.taxRef,
      ['จำนวน','Quantity'],['หน่วย','Unit'],['ราคาต่อหน่วย','Unit price'],['ราคารวม','Total']];
    const head=table.tHead.rows[0];head.replaceChildren();
    for(const title of headers){const cell=document.createElement('th');cell.scope='col';cell.textContent=wording(...title);head.append(cell)}
    const body=table.tBodies[0];body.replaceChildren();let number=0;
    if(data.deliveryDetails){
      const description=body.insertRow();
      description.dataset.splittable='true';
      const cell=description.insertCell();cell.colSpan=8;cell.className='delivery-detail';
      cell.textContent=wording('รายละเอียดส่งมอบ','Delivery details')+' · '+data.deliveryDetails;
    }
    for(const item of data.items){
      if(item.group){const cell=body.insertRow().insertCell();cell.colSpan=8;cell.className='group';cell.textContent=item.group}
      if(!['name','qty','unit','sale','material','labor','quotationRef','taxRef'].some(key=>item[key]))continue;
      const row=body.insertRow();
      for(const value of [++number,item.name,item.quotationRef,item.taxRef,item.qty,item.unit])
        row.insertCell().textContent=value??'';
      row.insertAdjacentHTML('beforeend',printAmount(saleRate(item))+printAmount(saleAmount(item)));
    }
    return;
  }
  const [from,by]={
    inspection:[['ผู้รับงาน','Received by'],['ผู้ส่งมอบงาน','Submitted by']],
    tax:[['ผู้รับเอกสาร','Received by'],['ผู้ออกใบกำกับภาษี','Issued by']],
    receipt:[['ผู้จ่ายเงิน','Paid by'],['ผู้รับเงิน','Received by']],
    purchaseOrder:[['ผู้ขายรับใบสั่งซื้อ','Accepted by vendor'],['ผู้สั่งซื้อ','Ordered by']],
    billing:[['ผู้รับวางบิล','Billing note received by'],['ผู้วางบิล','Billed by']]
  }[kind];
  receiver.querySelector('b').textContent=wording(...from);
  issuer.querySelector('b').textContent=wording(...by);
  if(!inspection)return;
  const third=receiver.cloneNode(true);third.querySelector('b').textContent=wording('ผู้ตรวจสอบงาน','Inspected by');
  third.querySelector('.signature-space').after(document.createTextNode(data.inspector));receiver.after(third);issuer.parentElement.prepend(issuer);
  const table=quote.querySelector('.qtable');table.classList.add('inspection-table');
  const headers=[['ลำดับ','No.'],['รายการงาน','Work item'],inspectionFields.code,['จำนวน','Qty'],['หน่วย','Unit'],inspectionFields.po,inspectionFields.accepted,inspectionFields.invoice];
  table.tHead.rows[0].innerHTML=headers.map(pair=>'<th>'+wording(...pair)+'</th>').join('');
  const body=table.tBodies[0];body.replaceChildren();const quantities=new Map();let number=0;
  for(const item of data.items){
    if(item.group){const cell=body.insertRow().insertCell();cell.colSpan=8;cell.className='group';cell.textContent=item.group}
    if(!['name','qty','unit','code','po','accepted','invoice'].some(key=>item[key]))continue;
    const row=body.insertRow();
    for(const value of [++number,item.name,item.code,item.qty,item.unit,item.po,item.accepted,item.invoice])row.insertCell().textContent=value??'';
    quantities.set(item.unit,(quantities.get(item.unit)||0n)+scaled(item.qty,3));
  }
  const totals=Array.from(quantities,([unit,total])=>{
    const fraction=String(total%1000n).padStart(3,'0').replace(/0+$/,'');
    return String(total/1000n)+(fraction?'.'+fraction:'')+' '+unit;
  });
  quote.querySelector('.closing').textContent=wording('จำนวนรวม · ','Total quantity · ')+totals.join(' / ');
}

function completeDocumentDetails(internal){
  const quote=el('quote'),kind=data.docType;
  const add=(target,label,value)=>{
    if(!value)return;
    const line=document.createElement('p');line.textContent=label+' · '+value;target.append(line);
  };
  const [left,right]=quote.querySelector('.qinfo').children;
  add(left,wording('อีเมล','Email'),data.customerEmail);
  if(internal||['quotation','detail'].includes(kind)){
    add(left,wording('เลขผู้เสียภาษี','Tax ID'),data.taxId);
    add(left,wording('สถานประกอบการ','Branch'),data.branch);
    add(right,wording('อ้างอิง','Reference'),data.reference);
    add(quote.querySelector('.document-footer > p'),wording('หมายเหตุ','Notes'),data.note);
  }else{
    add(left,wording('เรียน','Attention'),displayField('recipient'));
    if(!vendorForm(kind))add(left,'Vendor',data.vendor);
  }
  if(kind!=='inspection'&&!vendorForm(kind))add(right,wording('ใบสั่งซื้อ','PO'),data.poNumber);
  const signatures=quote.querySelector('.signatures');
  const sender=el('preparedSignature').closest('section');
  for(const section of signatures.querySelectorAll('section')){
    const inspector=kind==='inspection'&&!internal&&section===signatures.lastElementChild;
    const name=section===sender?wording('บริษัท ชาติชาย อินซูเลชั่น แอนด์ ดัคท์ จำกัด','Chatchai Insulation & Duct Co., Ltd.'):
      (inspector?data.inspectorCompany||data.customer:data.customer);
    if(name){
      const company=document.createElement('span');company.className='sign-company';company.textContent=signatureCompany(name);
      section.querySelector('b').after(company);
    }
    const recipient=kind==='workDelivery'?data.deliveryReceiver||data.clientSigner:data.clientSigner;
    if(section!==sender&&!inspector&&recipient){
      const person=document.createElement('span');person.textContent=recipient;
      section.querySelector('.signature-space').after(person);
    }
  }
}

function configureDetail(){
 const quote=el('quote'),table=quote.querySelector('.qtable');
 quote.querySelector('.qtitle b').textContent=formTitle();
 const columns=[['no',wording('ลำดับ','Item')],['name','Description / Type'],...Object.entries({size:'Size',insulation:'Insulation type',insulationThickness:'Insulation thickness (mm)',jacket:'Jacket type',jacketThickness:'Jacket thickness (mm)'}),['qty',"Q'ty"],['unit','Unit'],['rate','Unit price'],['amount','Total']];
 table.classList.add('detail-table');table.tHead.replaceChildren();
 const h=table.tHead.insertRow();for(const [,label] of columns){const th=document.createElement('th');th.textContent=label;h.append(th)}
 table.tBodies[0].replaceChildren();let num=0;
 for(const item of data.items){
  if(!Object.values(item).some(Boolean))continue;
  if(item.group){const cell=table.tBodies[0].insertRow().insertCell();cell.colSpan=columns.length;cell.textContent=item.group;cell.className='group'}
  if(!['name','qty','unit','sale','material','labor','size','insulation','insulationThickness','jacket','jacketThickness'].some(key=>item[key]))continue;
  const row=table.tBodies[0].insertRow();
  for(const [key] of columns.slice(0,-2))row.insertCell().textContent=key==='no'?++num:item[key]||'';
  row.insertAdjacentHTML('beforeend',printAmount(saleRate(item))+printAmount(saleAmount(item)));
 }
 const summary=quote.querySelector('.closing');
 for(const [key,label] of [['pipeSpec','Material specification for pipe'],['equipmentSpec','Material specification for equipment']]){
  if(data[key]){const block=document.createElement('div');block.className='specification';const title=document.createElement('b');title.textContent=label;const text=document.createElement('p');text.textContent=data[key];block.append(title,text);summary.prepend(block)}
 }
}

const documentDefaults={website:'',header:'',footer:'',standardInfo:'',terms:'',bank:'',font:'Leelawadee UI',
 fontSize:'10.3',accent:'#A74717',layout:'auto',template:'classic'};
function applyIssuer(){
 let settings;
 try{settings=typeof companySettings!=='undefined'&&companySettings||JSON.parse(data.issuerSnapshot||'null')}catch{return}
 const quote=el('quote');
 quote.style.removeProperty('--document-font');quote.style.removeProperty('--document-size');quote.style.removeProperty('--document-accent');
 delete quote.dataset.template;
 if(!settings)return;
 const head=el('quote').querySelector('.qhead > div'),logo=head.querySelector('img');
 head.replaceChildren();
 if(logo){if(settings.logo&&/^data:image\/(png|jpeg);base64,/.test(settings.logo))logo.src=settings.logo;head.append(logo)}
 const title=document.createElement('b');title.textContent=language==='th'?settings.nameTh:settings.nameEn;head.append(title);
 for(const value of [language==='th'?settings.nameEn:'',settings.taxId,settings.address,settings.contact,settings.email]){
  if(!value)continue;head.append(document.createElement('br'),document.createTextNode(value));
 }
 const issuer=el('preparedSignature').closest('section').querySelector('.sign-company');
 if(issuer)issuer.textContent=signatureCompany(language==='th'?settings.nameTh:settings.nameEn);
 const config=settings.document;
 if(!config)return;
 const append=(parent,tag,text,style)=>{
  if(!text)return;
  const node=document.createElement(tag);node.className=style;node.textContent=text;parent.append(node);
 };
 append(head,'div',config.website,'document-website');
 append(quote.querySelector('.qtitle'),'div',config.header,'document-custom-header');
 append(quote.querySelector('.qinfo > div:last-child'),'p',config.standardInfo,'document-standard');
 const footer=quote.querySelector('.document-footer');
 // Company terms are sales terms, so they stay off a purchase order.
 if(!vendorForm(data.docType))append(footer.querySelector('.document-terms')||footer.querySelector('.form-notes'),'span',config.terms,'document-standard');
 append(footer,'p',config.footer,'document-custom-footer');
 if(config.bank&&footer.querySelector('.bank'))footer.querySelector('.bank').textContent=config.bank;
 if(['Leelawadee UI','Tahoma','Arial','Segoe UI'].includes(config.font))quote.style.setProperty('--document-font',`"${config.font}", Tahoma, sans-serif`);
 if(Number(config.fontSize)>=8&&Number(config.fontSize)<=15)quote.style.setProperty('--document-size',Number(config.fontSize)+'pt');
 if(/^#[0-9a-f]{6}$/i.test(config.accent))quote.style.setProperty('--document-accent',config.accent);
 if(config.template==='compact')quote.dataset.template='compact';
}
