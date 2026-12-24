'use strict';
const translations = {
 'บริษัทลูกค้า':'Customer company','ผู้ติดต่อ ภาษี และผู้ลงนาม':'Contacts, tax and signatory','รายละเอียดเฉพาะเอกสาร':'Document-specific details','เลขที่ใบสั่งซื้อ (PO)':'Purchase order no.','ชื่อผู้ลงนามฝั่งลูกค้า':'Customer signatory','บริษัทผู้ตรวจงาน':'Inspection company',
 'ดาวน์โหลด Excel':'Download Excel','คัดลอกบรรทัด':'Duplicate row','ทุกประเภท':'All types',
 'ผลตรวจ':'Inspection result','รอตรวจ':'Pending','ผ่าน':'Accepted','ให้แก้ไข':'Rework required',
 'ประเภทเอกสาร':'Document type','ใบวางบิล':'Billing Note','ใบกำกับภาษี':'Tax Invoice','ใบเสร็จรับเงิน':'Receipt','ใบสั่งซื้อ':'Purchase Order','ฝ่ายขาย':'Sales department','ใบขอให้ตรวจสอบงาน':'Work Inspection Request','ข้อมูลเอกสาร':'Document details','วันที่เอกสาร':'Document date','เลขที่เอกสาร':'Document number','เลขผู้เสียภาษีลูกค้า':'Customer tax ID','สำนักงานใหญ่ / สาขา':'Head office / branch','เลขที่อ้างอิง':'Reference','วันที่ครบกำหนด':'Due date','สถานที่ตรวจงาน':'Inspection location','วันที่นัดตรวจ':'Requested inspection date','ผู้ตรวจสอบงาน':'Inspector','หมายเหตุ':'Notes','ฉบับเอกสาร':'Document version','ต้นฉบับ':'Original','สำเนา':'Copy','รหัสสินค้า':'Item code','เลขใบสั่งซื้อ':'PO number','จำนวนที่ผ่านตรวจ':'Accepted quantity','เลขใบแจ้งหนี้':'Invoice number',
  'ลายเซ็นผู้เสนอราคา':'Quotation signature','ลายเซ็น Chatchay Saetan':'Chatchay Saetan’s signature','เว้นช่องเซ็นด้วยมือ':'Leave blank for signing',
  'ใบเสนอราคา':'Quotation','เอกสารใหม่':'New document','คลังเอกสาร':'Document library','ดู BOQ ภายใน':'Internal BOQ','ดูใบเสนอราคา':'Preview quotation','บันทึกเป็นฉบับใหม่':'Save a new copy','รายการงาน':'Items','ต้นทุนวัสดุและแรง (บาท)':'Material and labour cost (THB)','ยอดสุทธิรวมภาษี (บาท)':'Total including VAT (THB)','ปิด':'Close','ปิดคลังเอกสาร':'Close library','ค้นหาเลขที่เอกสาร โครงการ หรือลูกค้า':'Search by quotation number, project or customer','ข้อมูลโครงการ':'Project details','ชื่อโครงการ':'Project name','ระบุชื่อโครงการ':'Enter project name','ผู้จัดทำ':'Prepared by','ชื่อผู้จัดทำ':'Name of preparer','วันที่เสนอราคา':'Quotation date','ข้อมูลใบเสนอราคา':'Quotation details','เลขที่ใบเสนอราคา':'Quotation number','เรียน / TO':'Attention','ชื่อลูกค้า / บริษัท':'Customer / company','รหัส Vendor':'Vendor code','ที่อยู่ลูกค้า':'Customer address','โทรศัพท์ / โทรสาร':'Phone / fax','เรื่อง':'Subject','ผู้ขอราคา':'Requested by','รายการสินค้าและงานบริการ':'Products and services','เพิ่มรายการ':'Add item','ราคาขายต่อหน่วยที่เว้นว่างจะใช้ค่าวัสดุรวมกับค่าแรงต่อหน่วย กรอกชื่อกลุ่มที่รายการแรกของแต่ละหมวด':'Leave the sale price blank to use material plus labour cost. Enter a group name on the first item of each group.','ลำดับ':'No.','กลุ่มสินค้า':'Group','หน่วย':'Unit','ปริมาณ':'Quantity','ค่าวัสดุ/หน่วย':'Material / unit','ค่าแรง/หน่วย':'Labour / unit','ราคาขาย/หน่วย':'Sale price / unit','ยอดขาย (บาท)':'Amount (THB)','เงื่อนไขใบเสนอราคา':'Quotation terms','ยืนราคา / Validity':'Validity','ส่งสินค้า / Delivery':'Delivery','ชำระเงิน / Payment':'Payment','สรุปค่าใช้จ่าย (บาท)':'Totals (THB)','ค่าวัสดุรวม':'Materials','ค่าแรงรวม':'Labour','ยอดขายก่อนส่วนลด':'Subtotal','ส่วนลด (บาท)':'Discount (THB)','ยอดหลังส่วนลด':'After discount','ภาษีมูลค่าเพิ่ม':'VAT','ยอดสุทธิ':'Grand total','กลับไปแก้ไข':'Back to editor','กระดาษ A4':'A4 paper','แนวตั้ง':'Portrait','แนวนอน':'Landscape','พิมพ์ / บันทึก PDF':'Print / Save PDF','บริษัทที่บันทึกไว้':'Saved companies','บันทึกข้อมูลบริษัท':'Save company','ค่าวัสดุต่อหน่วย':'Material per unit','ค่าแรงต่อหน่วย':'Labour per unit','ราคาขายต่อหน่วย':'Sale price per unit','อัตโนมัติ':'Auto','ฉบับร่างจะบันทึกในเบราว์เซอร์นี้เมื่อแก้ไข':'Changes are saved as a local draft','บันทึกฉบับร่างในเบราว์เซอร์นี้แล้ว':'Local draft saved','ตรวจสอบช่องตัวเลขก่อนบันทึก':'Check numeric fields before saving','บันทึกฉบับร่างไม่ได้ กรุณาพิมพ์หรือบันทึก PDF เพื่อเก็บสำเนา':'Draft could not be saved. Print or save a PDF copy.','ส่วนลดเกินยอดขาย':'Discount exceeds subtotal','เปิดฉบับร่างเดิมไม่ได้ โปรดตรวจสอบพื้นที่จัดเก็บของเบราว์เซอร์':'Could not load the previous draft. Check browser storage.',
  'ฝ่ายจัดซื้อ':'Purchasing department','เสนอราคา':'Quotation','15 วันนับจากวันที่ในใบเสนอราคา':'15 days from the quotation date','2 สัปดาห์หลังได้รับใบสั่งซื้อ':'2 weeks after receiving the purchase order','เครดิต 30 วัน หลังส่งมอบสินค้า':'Net 30 days after delivery',
  'เลือกบริษัท':'Select company','กรอกชื่อบริษัทก่อนบันทึก':'Enter a company name first','บันทึกข้อมูลบริษัทแล้ว':'Company saved','ใช้ข้อมูลบริษัทแล้ว':'Company details applied','อัปเดตข้อมูลบริษัทเดิมหรือไม่?':'Update the saved company details?','ติดต่อสมุดรายชื่อไม่ได้':'Company directory unavailable',
  'เปิดเอกสารนี้แทนฉบับร่างบนหน้าจอ?':'Replace the current draft with this document?','เปิดเอกสารฉบับที่':'Opened document','เปิดเอกสารไม่ได้':'Could not open document','ไม่พบเอกสารตามคำค้น':'No matching documents','ยังไม่มีเอกสารที่บันทึก':'No saved documents yet','กำลังอ่านเอกสาร…':'Loading documents…','ติดต่อคลังเอกสารไม่ได้':'Document library unavailable','เริ่มเอกสารใหม่แทนฉบับร่างบนหน้าจอ? เอกสารในคลังจะยังเปิดได้':'Start a new document and replace the current draft? Saved documents remain available.','บันทึกเข้าคลังแล้ว':'Saved to library','บันทึกเข้าคลังไม่ได้':'Could not save to library'
};
let language='th';
try{if(localStorage.getItem('quotation-language')==='en')language='en'}catch{}
function t(text){return language==='en'?(translations[text]||text):text}
function wording(th,en){return language==='en'?en:th}
Object.assign(translations,{"สำรองและกู้คืนข้อมูล":"Backup and restore","สร้างเอกสารต่อ":"Create related document","ประเภทเอกสารใหม่":"New document type","รายการที่จะนำไปใช้":"Items to include","ยกเลิก":"Cancel","สร้างฉบับร่าง":"Create draft","ดาวน์โหลดเอกสารในคลังและรายชื่อบริษัทเป็นไฟล์ JSON":"Download archived documents and companies as a JSON file.","ดาวน์โหลดไฟล์สำรอง":"Download backup","เลือกไฟล์สำรอง JSON":"Choose a JSON backup","กู้เฉพาะรายการที่ยังไม่มี หากข้อมูลเดิมขัดกัน ระบบจะยกเลิกการกู้คืนทั้งชุด":"Only missing records will be added. Any conflict cancels the entire restore.","กู้คืนจากไฟล์":"Restore from file","เว้นว่างเพื่อออกเลขเมื่อบันทึก":"Leave blank for auto-numbering"});
translations["ประวัติเอกสาร"]="Document history";
translations["ออกจากระบบ"]="Sign out";
translations["รีเฟรช"]="Refresh";
Object.assign(translations,{'รูปแบบปุ่ม':'Button style','ข้อความ':'Text','ไอคอน':'Icons','ส่งออกบัญชีสำหรับเครื่องใหม่':'Export account for another PC'});
Object.assign(translations,{
 'ใบเสนอราคาแบบละเอียด':'Detailed quotation','กลับ':'Back','เลือกผู้ติดต่อ':'Select contact','อีเมลลูกค้า':'Customer email',
 'ใช้ภาพลายเซ็นบริษัท / Include signature':'Include company signature','กำไรก่อน VAT / Profit':'Profit before VAT',
 'รายละเอียดงานฉนวน':'Insulation details','ชื่อบริษัทภาษาไทย':'Company name (Thai)',
 'กลับไปหน้าลูกค้า':'Back to customers','ขนาด':'Size','ชนิดฉนวน':'Insulation type',
 'ความหนาฉนวน (มม.)':'Insulation thickness (mm)','วัสดุหุ้ม':'Jacket type','ความหนาวัสดุหุ้ม (มม.)':'Jacket thickness (mm)',
 'ข้อกำหนดวัสดุสำหรับอุปกรณ์':'Material specification for equipment',
 'ข้อกำหนดวัสดุสำหรับท่อ':'Material specification for pipe'
});
function localize(node,text){
  if(Array.isArray(text)){
    [node.dataset.langTh,node.dataset.langEn]=text;
    node.textContent=wording(...text);
  }else{
    delete node.dataset.langTh;delete node.dataset.langEn;
    node.textContent=text;
  }
  return node;
}
const fixedText=[];
const walker=document.createTreeWalker(document.documentElement,NodeFilter.SHOW_TEXT);
while(walker.nextNode()){
  const node=walker.currentNode,original=node.textContent;
  if(Object.hasOwn(translations,original.trim()))fixedText.push([node,original]);
}
function updateLanguage(){
  document.documentElement.lang=language;
  for(const [node,original] of fixedText)node.textContent=original.replace(original.trim(),t(original.trim()));
  for(const [id,txt] of [['quoteNo','เว้นว่างเพื่อออกเลขเมื่อบันทึก'],['project','ระบุชื่อโครงการ'],['author','ชื่อผู้จัดทำ']]){
    const input=document.getElementById(id);
    if(input)input.placeholder=t(txt);
  }
  document.getElementById('closeArchive')?.setAttribute('aria-label',t('ปิดคลังเอกสาร'));
  document.querySelectorAll('[data-lang-th]').forEach(node=>{
    node.textContent=wording(node.dataset.langTh,node.dataset.langEn);
  });
}
updateLanguage();

function mountLanguageSwitcher(control=document.getElementById('languageSwitch'),signal){
  if(!control)return;
  const choices={th:{code:'TH',flag:'th',name:'ไทย'},en:{code:'EN',flag:'gb',name:'English'}};
  const summary=document.createElement('summary');
  const image=document.createElement('img');image.alt='';
  const code=document.createElement('b');
  const menu=document.createElement('div');
  summary.append(image,code);control.append(summary,menu);
  function paint(){
    const current=choices[language];
    image.src='/assets/flag-'+current.flag+'.svg';code.textContent=current.code;
    summary.title=wording('เปลี่ยนภาษา','Change language');
    summary.setAttribute('aria-label',summary.title+' · '+current.name);
    for(const option of menu.children)option.setAttribute('aria-current',String(option.dataset.language===language));
  }
  for(const [value,choice] of Object.entries(choices)){
    const option=document.createElement('button');option.type='button';option.dataset.language=value;
    const flag=document.createElement('img');flag.src='/assets/flag-'+choice.flag+'.svg';flag.alt='';
    option.append(flag,document.createTextNode(choice.name));
    option.onclick=()=>{
      control.open=false;summary.focus();
      if(language===value)return;
      language=value;
      try{localStorage.setItem('quotation-language',language)}catch{}
      updateLanguage();
      document.dispatchEvent(new Event('languagechange'));
    };
    menu.append(option);
  }
  control.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&control.open){control.open=false;summary.focus()}
  });
  document.addEventListener('pointerdown',event=>{if(!control.contains(event.target))control.open=false},{signal});
  document.addEventListener('languagechange',paint,{signal});
  paint();
}
mountLanguageSwitcher();
mountLanguageSwitcher(document.getElementById('previewLanguage'));
function englishAmount(amount){
  const ones='zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(' ');
  const tens='  twenty thirty forty fifty sixty seventy eighty ninety'.split(' ');
  function small(n){
    if(n<20)return ones[n];
    if(n<100)return tens[Math.floor(n/10)]+(n%10?'-'+ones[n%10]:'');
    return ones[Math.floor(n/100)]+' hundred'+(n%100?' '+small(n%100):'');
  }
  let whole=amount/100n,parts=[],i=0;
  const scales=['',' thousand',' million',' billion',' trillion',' quadrillion',' quintillion'];
  while(whole){const group=Number(whole%1000n);if(group)parts.unshift(small(group)+scales[i]);whole/=1000n;i++}
  const satang=Number(amount%100n);
  return (parts.join(' ')||'zero')+' baht'+(satang?' and '+small(satang)+' satang':' only');
}
