'use strict';

const engineeringShapes={
 ...areaShapes,
 ovalDuct:{title:['ท่อวงรีแบน','Flat oval duct'],dims:['w','h','l'],formula:'[2 × (a − b) + π × b] × L',note:['a คือด้านยาว b คือด้านสั้น หน้าตัดเป็นสองครึ่งวงกลมเชื่อมด้วยช่วงตรง','a is the larger dimension and b is the smaller. The section has semicircular ends.']},
 offsetDuct:{title:['ท่อเหลี่ยมเยื้องศูนย์','Rectangular offset duct'],dims:['w','h','l','dx','dy'],formula:'2w × √(L² + ΔY²) + 2h × √(L² + ΔX²)',note:['ท่อช่วงตรงเยื้องสองแกน หน้าตัดทั้งสองปลายมีขนาดเท่ากัน','Straight offset with equal rectangular end sections.']},
 endCap:{title:['ฝาปิดท่อเหลี่ยม','Rectangular end cap'],dims:['w','h'],formula:'w × h',note:['ขนาดแผ่นราบก่อนเผื่อขอบพับ','Flat face area before folding allowances.']},
 flexibleDuct:{title:['ท่ออ่อนกลม','Flexible round duct'],dims:['d','l'],formula:'π × d × L',note:['ประมาณจากผิวท่อเรียบตามเส้นผ่านศูนย์กลางที่ระบุ','Nominal smooth envelope area.']},
 branchDuct:{title:['คอท่อแยกกลม','Straight branch collar'],dims:['d','l'],formula:'π × d × L',note:['คำนวณคอท่อแยกช่วงตรง ระบุพื้นที่ตัดจริงที่ช่องเปิด','Calculates a straight collar. Enter the measured trim as a cutout.']},
 elbow:{title:['ข้องอกลม','Round elbow'],dims:['d','r','angle'],formula:'π × d × R × θ',note:['θ เป็นเรเดียน ใช้รัศมีแนวศูนย์กลาง','Angle in radians, using the centreline radius.']},
 reducer:{title:['ข้อลดกลม','Round reducer'],dims:['d','d2','l'],formula:'π × (r₁ + r₂) × √[L² + (r₁ − r₂)²]',note:['ข้อลดร่วมศูนย์ ไม่รวมหน้าปลาย','Concentric reducer without end faces.']},
 tee:{title:['สามทางกลม','Round tee'],dims:['d','l','d2','l2'],formula:'π × (d₁ × L₁ + d₂ × L₂)',note:['ประมาณจากผิวท่อตรงสองชิ้น ระบุช่องตัดจริงเพื่อหักรอยต่อ','Estimate from two straight tubes. Enter the measured junction cutout.']},
 transition:{title:['ข้อต่อเปลี่ยนขนาดเหลี่ยม','Rectangular transition'],dims:['w','h','w2','h2','l'],formula:'(w₁ + w₂) × sₕ + (h₁ + h₂) × s𝑤',note:['สมมติหน้าตัดเหลี่ยมร่วมศูนย์ทั้งสองด้าน','Assumes centred rectangular ends. Slant lengths are calculated on each axis.']},
 sandwich:{title:['แซนด์วิชพาเนล','Sandwich panel'],dims:['w','h'],formula:'w × h',note:['คำนวณต่อหนึ่งชั้นวัสดุ ระบุความหนาและความหนาแน่นของชั้นที่กำลังประมาณ','One material layer. Enter that layer’s thickness and density.']},
 custom:{title:['รูปทรงกำหนดเอง','Custom polygon'],dims:[],formula:'½ × |Σ(xᵢyᵢ₊₁ − xᵢ₊₁yᵢ)|'}
};
const engineeringDimensions={...areaDimensions,
 r:['R · รัศมีแนวศูนย์กลาง','R · Centreline radius'],angle:['มุม (°)','Angle (°)'],
 d2:['d₂ · เส้นผ่านศูนย์กลางปลายที่สอง','d₂ · Second diameter'],l2:['L₂ · ความยาวแขนง','L₂ · Branch length'],
 w2:['w₂ · ความกว้างปลายที่สอง','w₂ · Second width'],h2:['h₂ · ความสูงปลายที่สอง','h₂ · Second height'],
 dx:['ΔX · ระยะเยื้องแนวนอน','ΔX · Horizontal offset'],dy:['ΔY · ระยะเยื้องแนวตั้ง','ΔY · Vertical offset']
};
engineeringShapes.wall={...areaShapes.wall,note:['วัดหนึ่งด้าน หักพื้นที่ช่องเปิดที่ด้านขวา','One face. Enter the measured opening area.']};
const flangeTypes={
 circular:['วงกลม','Circular'],square:['สี่เหลี่ยมจัตุรัส','Square'],rectangular:['สี่เหลี่ยมผืนผ้า','Rectangular'],
 oval:['วงรี','Oval'],blind:['หน้าแปลนทึบ','Blind'],ring:['แหวน','Ring'],polygon:['หลายเหลี่ยม','Polygon'],custom:['กำหนดเอง','Custom']
};
const engineeringMaterials={
 galvanized:['เหล็กชุบสังกะสี','Galvanized steel'],mild:['เหล็กกล้า','Mild steel'],ss304:['สเตนเลส 304','Stainless steel 304'],
 ss316:['สเตนเลส 316','Stainless steel 316'],aluminum:['อะลูมิเนียม','Aluminum'],custom:['กำหนดความหนาแน่นเอง','Custom material']
};
const engineeringMetrics={
 gross:['ก่อนหักต่อชิ้น (m²)','Gross per piece (m²)'],cutout:['ช่องเปิด (m²)','Cutout area (m²)'],
 holeArea:['รูเจาะ (m²)','Hole area (m²)'],net:['สุทธิต่อชิ้น (m²)','Net per piece (m²)'],
 totalArea:['พื้นที่สุทธิรวม (m²)','Total net area (m²)'],required:['พื้นที่รวมเผื่อ (m²)','Area with allowance (m²)'],
 quantity:['จำนวนชิ้น','Quantity'],thickness:['ความหนาวัสดุ (mm)','Thickness (mm)'],
 density:['ความหนาแน่น (kg/m³)','Density (kg/m³)'],weight:['น้ำหนักต่อชิ้น (kg)','Weight per piece (kg)'],
 volume:['ปริมาตรสุทธิต่อชิ้น (m³)','Net volume per piece (m³)'],totalVolume:['ปริมาตรสุทธิรวม (m³)','Total net volume (m³)'],
 totalWeight:['น้ำหนักรวม (kg)','Total weight (kg)'],sectionArea:['หน้าตัดอ้างอิง (m²)','Reference cross-section (m²)'],
 ductVolume:['ปริมาตรภายในต่อชิ้น (m³)','Enclosed volume per piece (m³)'],runLength:['ความยาวแนวศูนย์กลางรวม (m)','Total centreline length (m)'],
 blankWidth:['กว้างแผ่นคลี่ (mm)','Developed width (mm)'],blankLength:['ยาวแผ่นคลี่ (mm)','Developed length (mm)'],
 minimumSheets:['จำนวนแผ่นขั้นต่ำตามพื้นที่','Minimum sheets by area'],estimatedCost:['ค่าวัสดุประมาณ (บาท)','Estimated material cost (THB)']
};
const baseMetrics=new Set(['gross','cutout','holeArea','net','totalArea','required','quantity','thickness','density','weight','volume','totalVolume','totalWeight']);
const engineeringQueue=[];
const engineeringSession={mode:'area',work:{},records:{},allowance:true};
const engineeringMillimetres={mm:1,cm:10,m:1000,inch:25.4};
const engineeringDraftKey=mode=>'cid-engineering-draft:'+identity.id+':'+mode;

// A deleted record must not stay linked to an open design; the next save creates a new record.
function forgetEngineeringRecord(id){
 for(const mode of ['area','flange']){
  if(engineeringSession.records[mode]?.id===id)delete engineeringSession.records[mode];
  const work=engineeringSession.work[mode]||readLocalJSON(engineeringDraftKey(mode),value=>value&&value.raw);
  if(work?.record?.id===id){work.record=null;writeLocal(engineeringDraftKey(mode),JSON.stringify(work))}
 }
}

function engineeringNumber(parent,title,value=0){
 const field=input(parent,title,String(value),'number');field.step='any';return field;
}
function engineeringPairs(value,asHoles=false){
 return value.split(/\r?\n/).map((line,index)=>{
  if(!line.trim())return null;
  const fields=line.trim().split(/\s*[,;]\s*|\s+/);
  const values=fields.map(field=>/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(field)?Number(field):NaN);
  if(values.length<2||values.length>(asHoles?3:2)||values.some(n=>!Number.isFinite(n)))
   throw Error(wording('ตรวจพิกัดบรรทัดที่ ','Check coordinates on line ')+(index+1)+(asHoles?' · X, Y [, °]':' · X, Y'));
  return asHoles?{x:values[0],y:values[1],angle:values[2]||0}:values;
 }).filter(Boolean);
}
const engineeringNumberFormats=Object.fromEntries(['th','en'].map(lang=>[lang,new Intl.NumberFormat(
 lang==='th'?'th-TH':'en-GB',{maximumFractionDigits:6}
)]));
const engineeringFormat=value=>engineeringNumberFormats[language].format(value);

function drawingError(message){
 const messages={
  'Invalid hole pitch':'ระบุระยะ Pitch มากกว่า 0',
  'Invalid edge offset':'กรอกระยะศูนย์รูจากขอบบนและล่างมากกว่า 0',
  'Invalid hole angle':'มุมรูต้องอยู่ระหว่าง −360° ถึง 360°',
  'Enter 1 to 96 custom holes':'กรอกพิกัดรู 1 ถึง 96 จุด จุดละหนึ่งบรรทัด',
  'Inner diameter must be smaller than outer diameter':'วงในต้องเล็กกว่าวงนอก',
  'Ring flange requires an opening':'ระบุขนาดช่องเปิดของแปลนวงแหวน',
  'Invalid PCD':'ระบุเส้นผ่านศูนย์กลางวงรู PCD มากกว่า 0',
  'Invalid hole spacing':'ระบุระยะศูนย์รูถึงศูนย์รูที่ถูกต้อง',
  'Hole spacing requires at least two holes':'การกำหนดระยะศูนย์รูถึงศูนย์รูต้องมีอย่างน้อย 2 รู',
  'Invalid pitch circle input method':'เลือกวิธีกำหนดวงรูใหม่',
  'Invalid hole count':'ระบุจำนวนรูเป็นจำนวนเต็ม 1 ถึง 96',
  'Invalid hole diameter':'ระบุเส้นผ่านศูนย์กลางรูมากกว่า 0',
  'Invalid edge distance':'ระยะเนื้อวัสดุขั้นต่ำต้องไม่ติดลบ',
  'Invalid slot length':'ความยาวสล็อตต้องไม่ติดลบ',
  'Slot length must be at least its diameter':'ความยาวสล็อตต้องไม่น้อยกว่าขนาดรู หรือกรอก 0 สำหรับรูกลม',
  'Two-row pitch requires an even number of holes':'การเจาะสองแถวต้องใช้จำนวนรูเป็นเลขคู่',
  'Hole pitch and offset exceed the profile dimensions':'ระยะห่างหรือระยะจากขอบเกินขนาดชิ้นงาน'
 };
 const hit=message.match(/^Hole (\d+) exceeds the (opening|outside edge) clearance$/);
 const pair=message.match(/^Holes (\d+) and (\d+) overlap$/);
 if(hit)return ['รูที่ '+hit[1]+' ชิด'+(hit[2]==='opening'?'ช่องเปิดด้านใน':'ขอบนอก')+' เกินไป ตรวจตำแหน่งและขนาดรู',message];
 if(pair)return ['รูที่ '+pair[1]+' และ '+pair[2]+' ทับกัน ลดจำนวนรูหรือขนาดรู',message];
 return [messages[message]||message,message];
}

async function downloadEngineering(request,format){
 const response=await fetch('/api/engineering/export',{
  method:'POST',headers:documentHeaders({'Content-Type':'application/json'}),
  body:documentBody({...request,format,language}),signal:AbortSignal.timeout(65000)
 });
 if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||'Export failed');
 saveDownload(await response.blob(),request.name,format);
}
function saveDownload(blob,name,extension){
 const url=URL.createObjectURL(blob);
 const link=document.createElement('a');
 link.href=url;link.download=(name||'CI&D').replace(/[<>:"/\\|?*\u0000-\u001f]/g,'-').slice(0,100)+'.'+extension;
 link.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
}

function engineeringPage(initialSearch=''){
 const view=showWorkspace(['งานวิศวกรรมและออกแบบ','Engineering workspace'],'area');
 const navigation=document.createElement('nav');navigation.className='engineering-tabs';
 navigation.setAttribute('aria-label',wording('เครื่องมืองานวิศวกรรม','Engineering tools'));
 const content=document.createElement('div');view.append(navigation,content);
 const tabs={};
 function show(mode){
  if(tabs[mode]?.getAttribute('aria-pressed')==='true'&&mode!=='library')return;
  for(const [key,button] of Object.entries(tabs))button.setAttribute('aria-pressed',String(mode===key));
  content.replaceChildren();
  if(mode==='nest')return engineeringNesting(content);
  if(mode==='cuts')return cutPlanner(content);
  if(mode==='library')return engineeringLibrary(content,record=>{
   const key=record.design.mode;
   engineeringSession.records[key]=record;
   engineeringSession.work[key]=record.design;
   show(key);
  },initialSearch);
  engineeringSession.mode=mode;
  if(!engineeringSession.work[mode]){
   const shapes=mode==='flange'?flangeTypes:engineeringShapes;
   const draft=readLocalJSON(engineeringDraftKey(mode),value=>value&&Object.hasOwn(shapes,value.parameters?.shape)&&
    Object.hasOwn(engineeringMillimetres,value.parameters?.unit)&&Object.hasOwn(engineeringMaterials,value.parameters?.material)&&
    value.raw?.shape===value.parameters.shape&&value.raw.units===value.parameters.unit&&value.raw.material===value.parameters.material&&
    Object.values(value.raw).every(entry=>typeof entry==='string'));
   if(draft){engineeringSession.work[mode]=draft;engineeringSession.records[mode]=draft.record}
  }
  engineeringDesigner(content,mode,engineeringSession.work[mode],engineeringSession.records[mode]);
 }
 for(const [key,title] of Object.entries({area:['คำนวณพื้นที่','Area calculator'],flange:['ออกแบบหน้าแปลน','Flange designer'],
  nest:['จัดวางชิ้นงาน','Sheet layout'],cuts:['วางแผนตัดแนวยาว','Linear cutting'],library:['โครงการและแม่แบบ','Projects and templates']})){
  tabs[key]=action(title,()=>show(key),navigation,['nest','cuts'].includes(key)?key:undefined);tabs[key].dataset.engineeringTab=key;
 }
 show(initialSearch?'library':engineeringSession.mode);
}

function engineeringDesigner(parent,mode,saved,record){
 const flange=mode==='flange',initial=saved?.parameters||{};
 const workspace=document.createElement('div');workspace.className='engineering-grid';parent.append(workspace);
 const arrangement=document.createElement('div');arrangement.className='actions engineering-arrangement';parent.prepend(arrangement);
 const editing=toolGroup(arrangement,'edit',['แก้ไข','Edit']);
 const collapse=action(['ย่อแผงพารามิเตอร์','Collapse parameters'],()=>{
  const closed=workspace.classList.toggle('engineering-parameters-collapsed');
  settings.hidden=closed;collapse.setAttribute('aria-expanded',String(!closed));
  localize(collapse.firstElementChild,closed?['เปิดแผงพารามิเตอร์','Show parameters']:['ย่อแผงพารามิเตอร์','Collapse parameters']);
 },arrangement,'panel');collapse.setAttribute('aria-expanded','true');
 const width=input(arrangement,['ขนาดพื้นที่แบบ','Drawing width'],'18','range');
 width.min=13;width.max=27;width.step=1;
 width.oninput=()=>workspace.style.setProperty('--drawing-weight',Number(width.value)/10+'fr');
 const makePanel=(title,style)=>{
  const panel=document.createElement('section');panel.className='engineering-panel '+style;
  customerHeading('h3',title,panel);workspace.append(panel);return panel;
 };
 const settings=makePanel(['กำหนดชิ้นงาน','Part setup'],'engineering-inputs');
 settings.dataset.toolGroup='drawing';
 const preview=makePanel(['แบบชิ้นงาน','Drawing'],'engineering-drawing');
 const summary=customerHeading('div','',preview);summary.className='drawing-summary';
 const results=makePanel(['สรุปวัสดุ','Material summary'],'engineering-results');
 const name=input(settings,['ชื่อชิ้นงาน','Part name'],saved?.name??record?.name??'');
 name.maxLength=160;
 const kinds=flange?flangeTypes:Object.fromEntries(Object.entries(engineeringShapes).map(([key,value])=>[key,value.title]));
 const shape=listControl(settings,['ประเภทชิ้นงาน','Part type'],Object.entries(kinds));shape.name='engineeringShape';
 shape.value=initial.shape||(flange?'circular':'rectangle');
 const units=listControl(settings,['หน่วยขนาดและความหนา','Dimensions and thickness unit'],['mm','cm','m','inch'].map(x=>[x,x]));
 units.value=initial.unit||'mm';
 let previousUnit=units.value;
 const dimensions=document.createElement('div');dimensions.className='engineering-fields';settings.append(dimensions);
 customerHeading('h4',['วัสดุและจำนวน','Material and quantity'],settings);
 const material=listControl(settings,['วัสดุ','Material'],Object.entries(engineeringMaterials));material.value=initial.material||'galvanized';
 const materialMenu=listControl(settings,['วัสดุที่บันทึก','Saved material'],[['',['เลือกวัสดุ','Select material']]]);
 const density=engineeringNumber(settings,['ความหนาแน่น (kg/m³)','Density (kg/m³)'],initial.density||7850);
 const thickness=engineeringNumber(settings,['ความหนาวัสดุ','Material thickness'],initial.thickness??(flange?5:0));
 const qty=engineeringNumber(settings,['จำนวนชิ้น','Quantity'],initial.quantity||1);qty.min=1;qty.step=1;
 const allowance=engineeringNumber(settings,['เผื่อวัสดุ (%)','Material allowance (%)'],initial.allowance||0);
 const costing=document.createElement('details');settings.append(costing);
 customerHeading('summary',['ประมาณราคาและจำนวนแผ่น','Material cost and sheet estimate'],costing);
 const unitCost=engineeringNumber(costing,['ราคาวัสดุ (บาท/m²)','Material price (THB/m²)'],initial.unitCost||0);
 const sheetWidth=engineeringNumber(costing,['ความกว้างแผ่นวัสดุ','Stock sheet width'],initial.sheetWidth||0);
 const sheetLength=engineeringNumber(costing,['ความยาวแผ่นวัสดุ','Stock sheet length'],initial.sheetLength||0);
 const reference=input(settings,['เอกสารอ้างอิงและรุ่น (ถ้ามี)','Reference and edition (optional)'],saved?.reference||'');
 reference.maxLength=240;
 if(flange)customerHeading('p',['กรอกขนาดจากแบบที่อนุมัติ ระบุเอกสารอ้างอิงและรุ่นเมื่อใช้ ANSI, ASME, JIS, DIN หรือ EN',
  'Enter dimensions from an approved drawing. Cite the standard and edition for ANSI, ASME, JIS, DIN or EN.'],settings).className='engineering-note';
 const drawingTools=document.createElement('div');drawingTools.className='actions engineering-drawing-tools';preview.append(drawingTools);
 const canvas=document.createElement('canvas');canvas.width=840;canvas.height=640;
 canvas.setAttribute('role','img');canvas.tabIndex=0;preview.append(canvas);
 const drawingDetails=customerHeading('div','',preview);drawingDetails.className='drawing-data';drawingDetails.hidden=true;
 const formula=customerHeading('code','',preview),assumption=customerHeading('p','',preview);
 const metrics=document.createElement('dl');metrics.className='engineering-metrics';results.append(metrics);
 const outputs={};
 for(const [key,title] of Object.entries(engineeringMetrics)){
  customerHeading('dt',title,metrics);outputs[key]=customerHeading('dd','—',metrics);
  outputs[key].dataset.metric=key;
 }
 const status=customerHeading('p','',results);status.setAttribute('role','status');status.className='engineering-status';
 const exportArea=document.createElement('div');exportArea.className='engineering-task-actions';results.append(exportArea);
 const downloads=toolGroup(results,'export',['ส่งออก','Export']);downloads.classList.add('engineering-file-actions');
 const fields={};
 let autoPCD=saved?.autoPCD??(saved?.raw?.holeMode!=='pcd'&&initial.holeMode!=='pcd');
 let autoPitch=saved?.autoPitch??(saved?.raw?.holeMode!=='pitch'&&initial.holeMode!=='pitch');
 const pitchGuide=document.createElement('div');pitchGuide.className='pitch-guide';
 const fitPitch=action(['จัดระยะสองแถว','Fit two rows'],()=>{autoPitch=true;changed()},pitchGuide,'pitch');
 const pitchHint=customerHeading('small','',pitchGuide);
 const xyGuide=document.createElement('div');xyGuide.className='xy-guide';
 customerHeading('small',['กรอก X, Y หรือ X, Y, มุม° ทีละบรรทัด · +X ไปขวา +Y ขึ้นบน อ้างอิงจุด (0,0) ของแบบ',
  'One X, Y or X, Y, angle° per line. +X right, +Y up from drawing origin (0,0).'],xyGuide);
 const example=action(['เติมพิกัดตัวอย่าง','Insert sample points'],()=>{seedCoordinates();changed()},xyGuide,'points');
 const pcdGuide=document.createElement('div');pcdGuide.className='pcd-guide';
 const centre=action(['จัดวงรูอัตโนมัติ','Auto-centre PCD'],()=>{
  fields.pcdMethod.value='diameter';autoPCD=true;changed();
 },pcdGuide,'centre');
 const range=customerHeading('small','',pcdGuide);
 const feedback=customerHeading('p','',dimensions);feedback.className='engineering-status';
 feedback.dataset.state='error';feedback.setAttribute('role','alert');
 let result=null,pending,ticket=0,loaded=record,request,controller;
 const past=[],future=[];
 let recent=null;
 const undo=action(['เลิกทำ','Undo'],()=>restoreInput(past,future),editing,'undo');
 const redo=action(['ทำซ้ำ','Redo'],()=>restoreInput(future,past),editing,'redo');
 canvas.addEventListener('keydown',event=>{
  if(!(event.ctrlKey||event.metaKey)||!['z','y'].includes(event.key.toLowerCase()))return;
  event.preventDefault();if(event.shiftKey||event.key.toLowerCase()==='y')redo.click();else undo.click();
 });
 const toVector=makeDrawing(canvas,drawingTools,()=>result,()=>({shape:shape.value,parameters:request?.parameters,flange}));
 canvas.addEventListener('redraw',toVector);
 const numeric=(key,title,dflt)=>{
  const field=engineeringNumber(dimensions,title,dflt);field.name=key;fields[key]=field;return field;
 };
 const coordinate=(key,title,preset)=>{
  const field=input(dimensions,title,preset,'textarea');fields[key]=field;field.name=key;field.maxLength=9000;
 };
 function dimensionFields(values={}){
  dimensions.replaceChildren();
  for(const key of Object.keys(fields))delete fields[key];
  const type=shape.value;
  const defaultSize=value=>value/engineeringMillimetres[units.value];
  if(!flange){
   const spec=engineeringShapes[type],defaults={w:500,h:300,d:400,l:1000,t:20,r:350,angle:90,d2:250,l2:400,w2:250,h2:200,dx:100,dy:0};
   for(const key of spec.dims)numeric(key,engineeringDimensions[key],values.dimensions?.[key]??(key==='angle'?defaults[key]:defaultSize(defaults[key])));
   if(type==='custom')coordinate('outline',['พิกัด X,Y ทีละบรรทัด','Polygon X,Y on separate lines'],
    values.outline?.join('\n')||[[0,0],[500,0],[500,300],[0,300]].map(pair=>pair.map(defaultSize).join(',')).join('\n'));
   numeric('cutout',['ช่องเปิด (m²/ชิ้น)','Cutouts (m² per piece)'],values.cutout||0);
   numeric('holesArea',['รูเจาะ (m²/ชิ้น)','Drilled area (m² per piece)'],values.holesArea||0);
   return;
  }
  if(['circular','ring','blind'].includes(type)){
   numeric('outerDiameter',['Ø วงนอก','Outer Ø'],values.outerDiameter??(values.outerRadius?0:defaultSize(300)));
   numeric('outerRadius',['รัศมีนอก (เมื่อขนาดวงนอกเป็น 0)','Outer radius (when diameter is 0)'],values.outerRadius||0);
   if(type!=='blind'){
    numeric('innerDiameter',['Ø วงใน','Inner Ø'],values.innerDiameter??(values.innerRadius||values.flangeWidth?0:defaultSize(220)));
    numeric('innerRadius',['รัศมีใน (เมื่อขนาดวงในเป็น 0)','Inner radius (when diameter is 0)'],values.innerRadius||0);
   }
  }else if(['square','rectangular','oval'].includes(type)){
   numeric('width',['ความกว้าง','Width'],values.width??defaultSize(300));
   if(type!=='square')numeric('length',['ความยาว','Length'],values.length??defaultSize(240));
   if(type!=='oval')numeric('cornerRadius',['รัศมีมุม','Corner radius'],values.cornerRadius??defaultSize(10));
  }else if(type==='polygon'){
   numeric('sides',['จำนวนด้าน','Sides'],values.sides??6);
   numeric('outerRadius',['รัศมีนอก','Outer radius'],values.outerRadius??defaultSize(150));
  }else{
   coordinate('outline',['ขอบนอก X,Y ทีละบรรทัด','Outline X,Y on separate lines'],
    values.outline?.join('\n')||[[-150,-120],[150,-120],[150,120],[-150,120]].map(pair=>pair.map(defaultSize).join(',')).join('\n'));
   coordinate('inner',['ช่องเปิด X,Y ทีละบรรทัด','Opening X,Y on separate lines'],values.inner?.join('\n')||'');
  }
  if(type!=='blind'&&type!=='custom')numeric('flangeWidth',['ความกว้างกรอบหน้าแปลน','Flange width'],values.flangeWidth??(['circular','ring'].includes(type)?0:defaultSize(25)));
  customerHeading('h4',['รูเจาะ','Drilling'],dimensions);
  fields.holeMode=listControl(dimensions,['รูปแบบรูเจาะ','Hole pattern'],[
   ['none',['ไม่มี','None']],['pcd',['วง PCD','Pitch circle']],['pitch',['สองแถวตามระยะ Pitch','Two rows by pitch']],['custom',['พิกัด X,Y','Custom coordinates']]]);
  fields.holeMode.name='holeMode';fields.holeMode.value=values.holeMode||'none';
  numeric('holeCount',['จำนวนรูรวม','Total holes'],values.holeCount??8);
  numeric('holeDiameter',['Ø รูเจาะ','Hole Ø'],values.holeDiameter??defaultSize(10));
  fields.pcdMethod=listControl(dimensions,['กำหนดวงรูจาก','Set pitch circle by'],[
   ['diameter',['เส้นผ่านศูนย์กลาง PCD','Pitch circle diameter']],['spacing',['ระยะศูนย์รูถึงศูนย์รู','Adjacent hole centres']]]);
  fields.pcdMethod.name='pcdMethod';fields.pcdMethod.value=values.pcdMethod==='spacing'?'spacing':'diameter';
  numeric('pcd',['วงศูนย์กลางรู (PCD)','Pitch circle diameter (PCD)'],values.pcd??defaultSize(260));
  numeric('holeSpacing',['ระยะศูนย์รูถึงศูนย์รู (เส้นตรง)','Adjacent hole centres (straight line)'],values.holeSpacing??'');
  dimensions.append(pcdGuide);
  numeric('pitch',['ระยะ Pitch','Pitch'],values.pitch??defaultSize(45));
  numeric('holeOffset',['ศูนย์รูถึงขอบ','Row offset'],values.holeOffset??defaultSize(15));
  dimensions.append(pitchGuide);
  numeric('edge',['เนื้อขอบขั้นต่ำ','Min. clearance'],values.edge??defaultSize(2));
  numeric('start',['มุมเริ่มต้น (°)','Starting angle (°)'],values.start||0);
  numeric('slotLength',['ความยาวสล็อต (0 สำหรับรูกลม)','Slot length (0 for round)'],values.slotLength||0);
  coordinate('holes',['พิกัดศูนย์รู X,Y','Hole centres X,Y'],
   values.holes?.map(h=>[h.x,h.y,h.angle??0].join(',')).join('\n')||'');
  dimensions.append(xyGuide);
  dimensions.append(feedback);
 }
 function layoutHints(){
  const v=key=>Number(fields[key]?.value||0);
  const diameter=v('outerDiameter')||2*v('outerRadius');
  const w=diameter||v('width'),h=v('length')||w;
  const round=['circular','ring','blind'].includes(shape.value);
  const bore=v('innerDiameter')||2*v('innerRadius')||(v('flangeWidth')?diameter-2*v('flangeWidth'):0);
  const offset=round?(diameter-bore)/4:(v('flangeWidth')/2||h/4);
  const y=h/2-offset;
  const clearance=Math.max(v('holeDiameter'),v('slotLength'))/2+v('edge');
  let span=w-2*Math.max(clearance,v('cornerRadius'));
  if(round||shape.value==='oval'){
   const ry=h/2-clearance;
   span=ry>y&&y>0?(w-2*clearance)*Math.sqrt(1-(y/ry)**2):0;
  }
  const columns=v('holeCount')/2;
  return {w,h,offset,y,columns,pitch:.85*span/Math.max(1,columns-1)};
 }
 function seedCoordinates(){
  if(fields.holes.value.trim())return;
  const scale=engineeringMillimetres[units.value];
  const {w,y}=layoutHints();
  const rows=result?.holes.length?result.holes.map(h=>[h.x/scale,h.y/scale,((h.angle%360)+360)%360]):
   shape.value==='polygon'?[[y,0]]:w>0&&y>0?[[0,y],[0,-y]]:[];
  fields.holes.value=rows.map(row=>row.map(n=>Number(n.toPrecision(12))).join(', ')).join('\n');
 }
 function updateDrilling(){
  if(!flange)return;
  const pattern=fields.holeMode.value;
  pitchGuide.hidden=pattern!=='pitch';xyGuide.hidden=pattern!=='custom';
  example.hidden=Boolean(fields.holes.value.trim())||shape.value==='custom';
  if(pattern==='pitch'){
   const {columns,pitch,offset}=layoutHints();
   fitPitch.hidden=['polygon','custom'].includes(shape.value);
   if(autoPitch&&!fitPitch.hidden){
    fields.pitch.value=Number(Math.max(0,pitch).toPrecision(6));
    fields.holeOffset.value=Number(Math.max(0,offset).toPrecision(9));
   }
   fitPitch.setAttribute('aria-pressed',String(autoPitch));
   localize(fitPitch.firstElementChild,autoPitch?['จัดระยะอัตโนมัติ','Auto spacing']:['จัดระยะสองแถว','Fit two rows']);
   const count=Number.isInteger(columns)&&columns>0?columns:'—';
   localize(pitchHint,['2 แถว × '+count+' รู · ใช้จำนวนคู่ วัด Pitch ระหว่างศูนย์รูในแถวเดียวกัน ระยะขอบวัดจากบนและล่าง',
    '2 rows × '+count+' holes. Use an even total. Pitch is centre to centre. Offset is from top and bottom.']);
  }
  localize(fields.start.closest('label').firstChild,pattern==='pitch'?['มุมสล็อต (°)','Slot angle (°)']:['มุมเริ่มต้น (°)','Start angle (°)']);
  const value=key=>Number(fields[key]?.value||0);
  const round=['circular','ring'].includes(shape.value);
  const od=value('outerDiameter')||2*value('outerRadius');
  const bore=value('innerDiameter')||2*value('innerRadius')||(value('flangeWidth')?od-2*value('flangeWidth'):0);
  if(fields.outerRadius&&fields.outerDiameter)fields.outerRadius.closest('label').hidden=value('outerDiameter')!==0;
  if(fields.innerRadius)fields.innerRadius.closest('label').hidden=value('innerDiameter')!==0;
  if(round)fields.flangeWidth.closest('label').hidden=Boolean(value('innerDiameter')||value('innerRadius'));
  pcdGuide.hidden=!round||pattern!=='pcd'||!(od>bore&&bore>0);
  if(pattern!=='pcd')return;
  const fromSpacing=fields.pcdMethod.value==='spacing';
  fields.pcd.readOnly=fromSpacing;
  fields.holeSpacing.readOnly=!fromSpacing;
  const count=value('holeCount');
  const factor=Number.isInteger(count)&&count>=2&&count<=96?Math.sin(Math.PI/count):0;
  const derived=num=>Number.isFinite(num)&&num>0?Number(num.toPrecision(14)):'';
  if(fromSpacing){
   fields.pcd.value=factor?derived(value('holeSpacing')/factor):'';
  }else{
   if(autoPCD&&!pcdGuide.hidden)fields.pcd.value=derived((od+bore)/2);
   fields.holeSpacing.value=derived(value('pcd')*factor);
  }
  if(pcdGuide.hidden)return;
  const centred=autoPCD&&!fromSpacing;
  centre.setAttribute('aria-pressed',String(centred));
  localize(centre.firstElementChild,centred?['จัดกึ่งกลางอัตโนมัติ','Auto-centred']:['จัดวงรูอัตโนมัติ','Auto-centre PCD']);
  const margin=Math.max(value('holeDiameter'),value('slotLength'))+2*value('edge');
  const lo=bore+margin,hi=od-margin;
  const limits=engineeringFormat(lo)+' < PCD < '+engineeringFormat(hi)+' '+units.value;
  pcdGuide.dataset.invalid=String(!(value('pcd')>lo&&value('pcd')<hi));
  localize(range,lo<hi?['ระยะจากขอบ · '+limits,'Edge limits · '+limits]:
   ['เนื้อแปลนไม่พอสำหรับขนาดรูและระยะขอบนี้','Insufficient ring width for this hole and clearance']);
 }
 function settingsForDrawing(){
  const parameters={shape:shape.value,unit:units.value,material:material.value,density:Number(density.value),
   thickness:Number(thickness.value),quantity:Number(qty.value),allowance:Number(allowance.value),
   unitCost:Number(unitCost.value),sheetWidth:Number(sheetWidth.value),sheetLength:Number(sheetLength.value)};
  if(!flange)parameters.dimensions={};
  for(const [key,field] of Object.entries(fields)){
   if(field.closest('label').hidden||(key==='holeSpacing'&&field.readOnly))continue;
   if(key==='holeMode'||key==='pcdMethod')parameters[key]=field.value;
   else if(field.tagName==='TEXTAREA')parameters[key]=engineeringPairs(field.value,key==='holes');
   else if(!flange&&engineeringShapes[shape.value].dims.includes(key))parameters.dimensions[key]=Number(field.value);
   else parameters[key]=Number(field.value);
  }
  return {mode,parameters,name:name.value.trim()||wording(...kinds[shape.value]),reference:reference.value.trim()};
 }
 const editable=()=>({name,shape,units,material,density,thickness,qty,allowance,unitCost,sheetWidth,sheetLength,reference,category,...fields});
 function restoreInput(from,to){
  if(!from.length)return;
  to.push(recent);
  const entry=from.pop();
  autoPCD=entry.autoPCD;
  autoPitch=entry.autoPitch;
  shape.value=entry.raw.shape;previousUnit=units.value=entry.raw.units;
  dimensionFields();
  for(const [key,node] of Object.entries(editable()))if(Object.hasOwn(entry.raw,key))node.value=entry.raw[key];
  if(shared)shared.checked=entry.shared;
  changed(false);
 }
 function remember(track=true){
  const entry={raw:Object.fromEntries(Object.entries(editable()).map(([key,field])=>[key,field.value])),shared:Boolean(shared?.checked),autoPCD,autoPitch};
  if(track&&recent&&JSON.stringify(entry)!==JSON.stringify(recent)){
   past.push(recent);if(past.length>40)past.shift();future.length=0;
  }
  recent=entry;undo.disabled=!past.length;redo.disabled=!future.length;
  engineeringSession.work[mode]={
   parameters:{...initial,shape:shape.value,unit:units.value,material:material.value},
   ...entry,record:loaded?{id:loaded.id,kind:loaded.kind,revision:loaded.revision,name:loaded.name,shared:loaded.shared}:null
  };
  writeLocal(engineeringDraftKey(mode),JSON.stringify(engineeringSession.work[mode]));
 }
 function visibility(){
  density.closest('label').hidden=material.value!=='custom';
  if(!flange)return;
  const pattern=fields.holeMode.value;
  for(const key of ['holeCount','holeDiameter','pcdMethod','pcd','holeSpacing','pitch','holeOffset','edge','start','slotLength','holes']){
   fields[key].closest('label').hidden=
    pattern==='none'||(key==='holes'&&pattern!=='custom')||(['pcdMethod','pcd','holeSpacing'].includes(key)&&pattern!=='pcd')||
    (['pitch','holeOffset'].includes(key)&&pattern!=='pitch')||(['holeCount','start'].includes(key)&&pattern==='custom');
  }
 }
 function renderResult(){
  const qty=result?.holes?.length;
  summary.hidden=!result;
  if(result){
   const details=qty?' · '+qty+' × Ø'+engineeringFormat(result.holes[0].radius*2)+' mm':'';
   localize(summary,kinds[shape.value].map(title=>title+details));
  }
  for(const [key,el] of Object.entries(outputs)){
   const available=result?.[key]!==undefined;
   el.hidden=el.previousElementSibling.hidden=!available&&!baseMetrics.has(key);
   el.textContent=available?engineeringFormat(result[key]):'—';
  }
  for(const button of gated)button.disabled=!result;
  if(!flange)dxfButton.hidden=!result?.blankWidth;
  canvas.toggleAttribute('data-validated',Boolean(result));
  drawingData(drawingDetails,result,result&&request.parameters);
  if(!flange){
   localize(formula,engineeringShapes[shape.value].formula);
   const note=engineeringShapes[shape.value].note;
   const fabrication=['ขนาดแผ่นคลี่อ้างอิงแนวผิวที่กรอก ก่อนเผื่อรอยต่อและขอบพับ',
    'Developed blank uses the entered reference surface before seams and folds.'];
   localize(assumption,result?.blankWidth?fabrication.map((line,i)=>[note?.[i],line].filter(Boolean).join(' · ')):note||'');
  }else{
   localize(formula,['พื้นที่สุทธิ = ขอบนอก − ช่องเปิด − รูเจาะ','Net area = outline − opening − holes']);
   localize(assumption,['ขนาดแบบเป็น mm · น้ำหนักใช้พื้นที่สุทธิ × ความหนา × ความหนาแน่น','Drawing in mm · Weight uses net area × thickness × density']);
  }
  toVector();
 }
 async function calculate(seq){
  if(!workspace.isConnected||seq!==ticket)return;
  controller=new AbortController();
  try{
   request=settingsForDrawing();
   const data=await api('engineering/calculate',request,AbortSignal.any([controller.signal,AbortSignal.timeout(25000)]));
   if(seq!==ticket||!workspace.isConnected)return;
   result=data;status.dataset.state='ready';
   localize(status,['พร้อมบันทึกและส่งออก','Ready to save and export']);
  }catch(error){
   if(seq!==ticket||!workspace.isConnected)return;
   result=null;status.dataset.state='error';localize(status,drawingError(error.message));
   if(flange)localize(feedback,drawingError(error.message));
  }
  renderResult();
 }
 function changed(track=true){
  controller?.abort();visibility();updateDrilling();remember(track);
  localize(feedback,'');
  if(result||!ticket){result=null;renderResult()}
  status.dataset.state='busy';
  localize(status,['กำลังคำนวณ…','Calculating…']);
  const seq=++ticket;clearTimeout(pending);pending=setTimeout(()=>calculate(seq),120);
 }
 const gated=[];
 let saving=false;
 const store=async(kind,asCopy=false)=>{
  if(!result||saving)return;
  const item=loaded?.kind===kind&&!asCopy?loaded:null;
  const title=name.value.trim()||request.name;
  const copySuffix=wording(' สำเนา',' copy');
  const saveName=asCopy&&(!loaded||title===loaded.name)?title.slice(0,160-copySuffix.length)+copySuffix:title;
  const submitted=recent;
  saving=true;exportArea.inert=true;
  try{
   const updated=await api('engineering/library',{kind,id:item?.id,revision:item?.revision,
    name:saveName,category:category.value,shared:!asCopy&&kind==='template'&&Boolean(shared?.checked),
    design:{mode,parameters:request.parameters,reference:reference.value.trim()}});
   if(!workspace.isConnected)return;
   loaded=updated;engineeringSession.records[mode]=updated;
   if(recent===submitted){
    name.value=updated.name;if(shared)shared.checked=updated.shared;
    localize(status,['บันทึกแล้ว','Saved']);
   }else toast(wording('บันทึกรุ่นก่อนหน้าแล้ว ยังมีการแก้ไขใหม่','Previous version saved. New edits are unsaved.'));
   remember(false);
  }finally{saving=false;exportArea.inert=false}
 };
 const category=input(results,['หมวดหมู่','Category'],loaded?.category||'');category.maxLength=100;
 const shared=identity.role==='admin'?input(results,['แม่แบบใช้ร่วมกันในบริษัท','Company template'],'','checkbox'):null;
 if(shared)shared.checked=saved?.shared??Boolean(loaded?.shared);
 for(const [key,title] of [['project',['บันทึกโครงการ','Save project']],['template',['บันทึกแม่แบบ','Save template']]])
  gated.push(action(title,()=>store(key),exportArea,key==='template'?'template':'save'));
 gated.push(action(['บันทึกเป็นสำเนา','Save as copy'],()=>store(loaded?.kind||'project',true),exportArea));
 const exportDesign=format=>downloadEngineering({...request,name:name.value.trim()||request.name,
   reference:reference.value.trim()},format);
 const dxfButton=action('DXF',()=>exportDesign('dxf'),downloads,'cad');dxfButton.hidden=!flange;gated.push(dxfButton);
 for(const format of ['pdf','xlsx'])gated.push(action(format.toUpperCase(),()=>exportDesign(format),downloads,format==='xlsx'?'sheet':'pdf'));
 if(flange)api('engineering/capabilities').then(({dwg})=>{
  if(!dwg||!workspace.isConnected)return;
  const button=action('DWG',()=>exportDesign('dwg'),downloads,'dwg');
  button.disabled=!result;gated.push(button);
 }).catch(error=>{if(workspace.isConnected)showError(error)});
 gated.push(action(['คำนวณจากคลังวัสดุ','Estimate from stock'],()=>estimateFromDesign(result),exportArea,'estimate'));
 const addToEstimate=action(['เพิ่มในรายการคำนวณ','Add to estimate'],()=>{
  engineeringQueue.push({name:name.value.trim()||request.name,total:result.required,net:result.totalArea,weight:result.totalWeight});
  redrawEstimate();
 },exportArea);
 addToEstimate.classList.add('primary');gated.push(addToEstimate);
 const queue=document.createElement('section');queue.className='engineering-panel engineering-estimate';parent.append(queue);
 customerHeading('h3',['รายการส่งไป BOQ','BOQ estimate'],queue);
 const selected=table(queue,[['รายการ','Item'],['พื้นที่สุทธิ','Net m²'],['รวมเผื่อ','With allowance m²'],['น้ำหนัก','kg'],['จัดการ','Actions']]);
 const tools=document.createElement('div');tools.className='actions';queue.append(tools);
 const withAllowance=input(tools,['ใช้พื้นที่รวมเผื่อ','Include allowance'],'','checkbox');
 withAllowance.checked=engineeringSession.allowance;
 withAllowance.onchange=()=>{engineeringSession.allowance=withAllowance.checked};
 const copy=action(['คัดลอกผล','Copy estimate'],async()=>{
  await navigator.clipboard.writeText(engineeringQueue.map(x=>[x.name,x.net,x.total,x.weight].join('\t')).join('\n'));
 },tools);
 const send=action(['ส่งไป BOQ','Send to BOQ'],async()=>{
  const selected=[...engineeringQueue];
  if(await sendEngineeringRows(selected,withAllowance.checked))engineeringQueue.splice(0,selected.length);
 },tools);send.className='primary';
 function redrawEstimate(){
  selected.replaceChildren();
  engineeringQueue.forEach((item,index)=>{
   const row=selected.insertRow();
   for(const itemValue of [item.name,...[item.net,item.total,item.weight].map(engineeringFormat)])row.insertCell().textContent=itemValue;
   action(['ลบ','Remove'],()=>{engineeringQueue.splice(index,1);redrawEstimate()},rowActions(row.insertCell())).classList.add('danger-action');
  });
  copy.disabled=send.disabled=!engineeringQueue.length;
 }
 let materialRequest=0;
 async function materials(){
  const current=++materialRequest;
  const records=(await api('engineering/library?filter=material&size=100')).items;
  if(!workspace.isConnected||current!==materialRequest)return;
  materialMenu.disabled=false;
  materialMenu.replaceChildren(localize(new Option('',''),['เลือกวัสดุ','Select material']));
  for(const item of records)materialMenu.add(new Option(item.name,String(item.design.density)));
 }
 materialMenu.onchange=()=>{
  if(!materialMenu.value)return;
  material.value='custom';density.value=materialMenu.value;changed();
 };
 const saveMaterial=action(['บันทึกวัสดุชื่อชิ้นงาน','Save custom material with this name'],async()=>{
  await api('engineering/library',{kind:'material',name:name.value.trim(),design:{density:result.density}});
  await materials();
 },settings);
 gated.push(saveMaterial);
 materials().catch(error=>{if(workspace.isConnected&&materialRequest===1){materialMenu.disabled=true;showError(error)}});
 shape.onchange=()=>{autoPCD=autoPitch=true;dimensionFields()};
 units.onchange=()=>{
  const ratio=engineeringMillimetres[previousUnit]/engineeringMillimetres[units.value];
  const convert=value=>String(Number((Number(value)*ratio).toPrecision(11)));
  const changes=new Map();
  try{
   for(const [key,field] of Object.entries({thickness,sheetWidth,sheetLength,...fields})){
    if(field.tagName==='TEXTAREA'&&field.value.trim()){
     changes.set(field,engineeringPairs(field.value,key==='holes').map(pair=>Array.isArray(pair)
      ?pair.map(convert).join(','):[convert(pair.x),convert(pair.y),pair.angle].join(',')).join('\n'));
    }else if(field.type==='number'&&field.value!==''&&!['cutout','holesArea','angle','sides','holeCount','start'].includes(key)){
     changes.set(field,convert(field.value));
    }
   }
  }catch(error){units.value=previousUnit;showError(error);return}
  previousUnit=units.value;
  for(const [field,value] of changes)field.value=value;
 };
 settings.addEventListener('input',event=>{
  if(event.target===fields.pcd||event.target===fields.pcdMethod)autoPCD=false;
  if(event.target===fields.pitch||event.target===fields.holeOffset)autoPitch=false;
  if(event.target===fields.holeMode&&fields.holeMode.value==='custom')seedCoordinates();
  if(event.target===name||event.target===reference)remember();
  else if(![shape,units,material,materialMenu].includes(event.target))changed();
 });
 settings.addEventListener('change',event=>{if(event.target===shape||event.target===material||event.target===units)changed()});
 category.addEventListener('input',remember);
 shared?.addEventListener('change',remember);
 dimensionFields(initial);
 if(saved?.raw){
  const controls={name,shape,units,material,density,thickness,qty,allowance,unitCost,sheetWidth,sheetLength,reference,category,...fields};
  for(const [key,value] of Object.entries(saved.raw))if(controls[key])controls[key].value=value;
 }
 redrawEstimate();changed();
}

function engineeringNesting(parent){
 const panel=document.createElement('section');panel.className='engineering-panel engineering-nesting';parent.append(panel);
 const form=document.createElement('div');form.className='engineering-nest-fields';panel.append(form);
 const saved=readLocalJSON(engineeringDraftKey('nest'),value=>value&&Object.hasOwn(engineeringMillimetres,value.unit))||{};
 const unit=listControl(form,['หน่วยขนาด','Dimensions unit'],Object.keys(engineeringMillimetres).map(key=>[key,key]));
 unit.value=saved.unit||'mm';
 const values={
  sheetWidth:[['กว้างแผ่นวัสดุ','Sheet width'],1220],sheetLength:[['ยาวแผ่นวัสดุ','Sheet length'],2440],
  partWidth:[['กว้างชิ้นงาน','Part width'],300],partLength:[['ยาวชิ้นงาน','Part length'],500],
  gap:[['ระยะห่างระหว่างชิ้น','Part spacing'],5],margin:[['ขอบเผื่อตัด','Edge allowance'],10],quantity:[['จำนวนชิ้น','Quantity'],10]
 };
 const fields=Object.fromEntries(Object.entries(values).map(([key,[title,value]])=>[key,engineeringNumber(form,title,saved[key]??value)]));
 fields.quantity.min=1;fields.quantity.step=1;
 const rotation=input(form,['อนุญาตให้หมุน 90°','Permit 90° rotation'],'','checkbox');rotation.checked=Boolean(saved.rotate);
 const result=document.createElement('dl');result.className='engineering-metrics';result.setAttribute('aria-live','polite');
 const canvas=document.createElement('canvas');canvas.width=800;canvas.height=480;canvas.setAttribute('role','img');
 let revision=0,previousUnit=unit.value;
 form.addEventListener('input',()=>{revision++;result.replaceChildren();canvas.hidden=true});
 unit.onchange=()=>{
  const ratio=engineeringMillimetres[previousUnit]/engineeringMillimetres[unit.value];
  for(const [key,field] of Object.entries(fields)){
   if(key!=='quantity'&&field.value!=='')field.value=Number((Number(field.value)*ratio).toPrecision(12));
  }
  previousUnit=unit.value;
 };
 canvas.setAttribute('aria-label',wording('ตัวอย่างการจัดชิ้นงานบนแผ่นแรก','Layout on the first sheet'));
 const info=customerHeading('p',['ประมาณด้วยแถวของชิ้นสี่เหลี่ยมเหมือนกัน เปิดอนุญาตหมุนเฉพาะเมื่อทิศทางวัสดุรองรับ',
  'Grid estimate for identical rectangular parts. Enable rotation only when the material direction permits it.'],panel);
 info.className='engineering-note';
 action(['คำนวณการจัดวาง','Calculate layout'],async()=>{
  const parameters={unit:unit.value,rotate:rotation.checked,...Object.fromEntries(Object.entries(fields).map(([k,field])=>[k,Number(field.value)]))};
  writeLocal(engineeringDraftKey('nest'),JSON.stringify(parameters));
  result.replaceChildren();canvas.hidden=true;
  const submitted=revision;
  const layout=await api('engineering/calculate',{mode:'nest',parameters});
  if(!panel.isConnected||submitted!==revision)return;
  for(const [title,value] of [[['จำนวนแผ่น','Sheets'],layout.sheets],[['ชิ้นต่อแผ่น','Parts per sheet'],layout.perSheet],
   [['เศษวัสดุ (m²)','Unused area (m²)'],layout.waste],[['การใช้วัสดุ (%)','Utilization (%)'],layout.utilization]]){
   customerHeading('dt',title,result);customerHeading('dd',engineeringFormat(value),result);
  }
  const {sheetWidth:sw,sheetLength:sl,partWidth:pw,partLength:pl,margin,gap,columns}=layout;
  const scale=Math.min(750/sw,430/sl),left=(800-sw*scale)/2,top=(480-sl*scale)/2;
  const context=canvas.getContext('2d');context.clearRect(0,0,800,480);
  context.fillStyle='#f9fafc';context.fillRect(left,top,sw*scale,sl*scale);
  context.strokeStyle='#798391';context.strokeRect(left,top,sw*scale,sl*scale);
  const count=Math.min(layout.quantity,layout.perSheet);
  context.fillStyle='#efd4bf';context.strokeStyle='#a64e1b';
  if(count>400){
   const full=Math.floor(count/columns),rest=count%columns;
   if(full)context.fillRect(left+margin*scale,top+margin*scale,((columns-1)*(pw+gap)+pw)*scale,((full-1)*(pl+gap)+pl)*scale);
   if(rest)context.fillRect(left+margin*scale,top+(margin+full*(pl+gap))*scale,((rest-1)*(pw+gap)+pw)*scale,pl*scale);
  }else for(let i=0;i<count;i++){
   const x=left+(margin+i%columns*(pw+gap))*scale,y=top+(margin+Math.floor(i/columns)*(pl+gap))*scale;
   context.fillRect(x,y,pw*scale,pl*scale);context.strokeRect(x,y,pw*scale,pl*scale);
  }
  canvas.hidden=false;
 },panel,'measure').classList.add('primary');
 canvas.hidden=true;panel.append(result,canvas);
}

function engineeringLibrary(container,loadRecord,initialSearch=''){
 const parent=document.createElement('section');parent.className='engineering-library';container.append(parent);
 const controls=document.createElement('div'),footer=document.createElement('div');
 parent.append(controls);
 const filter=listControl(controls,['ประเภท','Type'],[['all',['ทั้งหมด','All records']],['project',['โครงการ','Projects']],
  ['template',['แม่แบบ','Templates']],['material',['วัสดุ','Materials']],['removed',['ที่ลบแล้ว','Deleted']]]);
 const rows=table(parent,[['ชื่อ','Name'],['ประเภท','Type'],['หมวดหมู่','Category'],['แก้ไขล่าสุด','Updated'],['จัดการ','Actions']]);
 const columns=rows.parentElement.tHead.rows[0].cells.length;
 parent.append(footer);
 const reload=pagedList({initialSearch,controls,footer,filter,request:(q,signal)=>api('engineering/library'+q,undefined,signal),draw:items=>{
  rows.replaceChildren();
  if(!items.length){
   const cell=rows.insertRow().insertCell();cell.colSpan=columns;cell.className='engineering-library-empty';
   const message=localize(document.createElement('span'),['ไม่พบรายการ','No engineering records']);
   message.setAttribute('role','status');cell.append(message);
  }
  for(const item of items){
   const row=rows.insertRow();
   row.insertCell().textContent=item.name;
   listBadge(row.insertCell(),item.kind,{project:['โครงการ','Project'],template:['แม่แบบ','Template'],material:['วัสดุ','Material']});
   row.insertCell().textContent=item.category||'—';
   row.insertCell().textContent=businessDate(item.updated);
   const options=rowActions(row.insertCell());
   const change=async verb=>{
    await api('engineering/library',{action:verb,id:item.id,revision:item.revision});
    if(verb==='remove')forgetEngineeringRecord(item.id);
    toast(verb==='remove'?wording('ลบแล้ว กู้คืนได้จากประเภท “ที่ลบแล้ว”','Deleted. Restore it from the “Deleted” type.')
     :wording('กู้คืนแล้ว','Restored'));
    await reload();
   };
   if(filter.value==='removed'){
    action(['กู้คืน','Restore'],()=>change('restore'),options);
    continue;
   }
   if(item.kind==='material'){
    action(['แก้ไขวัสดุ','Edit material'],()=>{
     const {dialog,content}=customerDialog(['วัสดุ','Material']);
     const title=input(content,['ชื่อวัสดุ','Material name'],item.name);
     const density=engineeringNumber(content,['ความหนาแน่น (kg/m³)','Density (kg/m³)'],item.design.density);
     action(['บันทึก','Save'],async()=>{
      await api('engineering/library',{kind:'material',id:item.id,revision:item.revision,name:title.value,category:item.category,
       design:{density:Number(density.value)}});
      dialog.close();await reload();
     },content);
    },options);
   }else{
    if(item.owner===identity.id)action(['เปิดแก้ไข','Open and edit'],()=>loadRecord(item),options);
    if(item.owner===identity.id)action(['ประวัติรุ่น','Revision history'],()=>engineeringRevisions(item,loadRecord),options,'history');
    action(['เปิดเป็นสำเนา','Open copy'],()=>loadRecord({...item,id:undefined,revision:undefined,shared:false,name:item.name+wording(' สำเนา',' copy')}),options);
   }
   if(item.owner===identity.id||item.shared&&identity.role==='admin'){
    action(['ลบ','Delete'],()=>{
     if(confirm(wording('ลบรายการ “','Delete “')+item.name+wording('” หรือไม่? กู้คืนได้ภายหลัง','”? You can restore it later.')))
      return change('remove');
    },options).classList.add('danger-action');
   }
  }
 }});
 return reload(1);
}

function engineeringRevisions(item,loadRecord){
 const {dialog,content}=customerDialog(['ประวัติรุ่นงานวิศวกรรม','Engineering revisions']);
 customerHeading('p',item.name,content);
 const controls=document.createElement('div'),footer=document.createElement('div');content.append(controls);
 const body=table(content,[['รุ่น','Revision'],['แก้ไขล่าสุด','Updated'],['จัดการ','Actions']]);content.append(footer);
 return pagedList({controls,footer,request:(query,signal)=>api('engineering/revisions/'+item.id+query,undefined,signal),draw:items=>{
  body.replaceChildren();
  for(const entry of items){
   const row=body.insertRow();row.insertCell().textContent=entry.revision;row.insertCell().textContent=businessDate(entry.updated);
   action(['เปิดเป็นสำเนา','Open copy'],()=>{
    dialog.close();loadRecord({...entry,id:undefined,revision:undefined,shared:false,
      name:entry.name.slice(0,140)+wording(' · รุ่น ',' · Revision ')+entry.revision});
   },rowActions(row.insertCell()));
  }
 }})(1);
}

function toolGroup(parent,key,title){
 const group=document.createElement('div');
 group.className='engineering-tool-group';group.dataset.toolGroup=key;
 group.setAttribute('role','group');group.setAttribute('aria-label',title.join(' / '));
 customerHeading('small',title,group);parent.append(group);
 return group;
}
document.addEventListener('languagechange',()=>document.querySelector('.engineering-drawing canvas')?.dispatchEvent(new Event('redraw')));
function makeDrawing(canvas,toolbar,getResult,getMode){
 const context=canvas.getContext('2d');
 const state={zoom:1,x:0,y:0,grid:true,dimensions:true,holes:true,centre:true,snap:false,measure:false,isometric:false};
 const measurements=[];
 const readout=customerHeading('p','',toolbar.parentElement);readout.setAttribute('role','status');readout.hidden=true;
 const flange=getMode().flange,buttons={};
 const viewTools=toolGroup(toolbar,'view',['มุมมอง','View']);
 const full=action(['เต็มจอ','Full screen'],async()=>{
  if(document.fullscreenElement===panel)await document.exitFullscreen();else await panel.requestFullscreen();
 },viewTools,'fullscreen');
 const panel=toolbar.parentElement;
 full.disabled=!document.fullscreenEnabled;
 panel.addEventListener('fullscreenchange',()=>{
  const active=document.fullscreenElement===panel;
  full.setAttribute('aria-pressed',String(active));
  localize(full.firstElementChild,active?['ออกจากเต็มจอ','Exit full screen']:['เต็มจอ','Full screen']);
 });
 const fit=()=>{state.zoom=1;state.x=state.y=0;draw()};
 const zoom=factor=>{state.zoom=Math.max(.35,Math.min(8,state.zoom*factor));draw()};
 const fitButton=action(['พอดีจอ','Fit'],fit,viewTools,'fit');
 const zoomIn=action(['ซูมเข้า','Zoom in'],()=>zoom(1.2),viewTools,'zoomIn');
 const zoomOut=action(['ซูมออก','Zoom out'],()=>zoom(1/1.2),viewTools,'zoomOut');
 const layers=toolGroup(toolbar,'layers',['ชั้นแบบ','Layers']);
 const dimension=toolGroup(toolbar,'dimension',['ขนาด','Size']);
 const measurement=flange&&toolGroup(toolbar,'measure',['วัดระยะ','Measure']);
 for(const [group,key,title,icon] of [
  [flange&&viewTools,'pan',['เลื่อนแบบ','Pan'],'pan'],
  [flange&&viewTools,'isometric',['มุมมอง 3D','3D preview'],'cube'],
  [layers,'grid',['กริด','Grid'],'mesh'],[flange&&layers,'holes',['รูเจาะ','Holes'],'drill'],
  [flange&&layers,'centre',['แกนกลาง','Axes'],'axes'],
  [dimension,'dimensions',['เส้นบอกขนาด','Dimensions'],'dimension'],
  [measurement,'measure',['วัดระยะ 2D','Measure 2D'],'measure'],
  [measurement,'snap',['จับกริดหรือศูนย์รู','Snap to grid or hole centre'],'snap']]){
  if(!group)continue;
  const button=action(title,()=>{
   if(key==='pan')state.measure=false;
   else state[key]=!state[key];
   if(state.isometric||!state.measure){state.measure=false;state.snap=false;measurements.length=0}
   draw();
  },group,icon);
  buttons[key]=button;button.dataset.drawingTool=key;
 }
 function updateTools(result){
  zoomIn.disabled=!result||state.zoom>=8;zoomOut.disabled=!result||state.zoom<=.35;
  fitButton.disabled=!result;
  for(const [key,button] of Object.entries(buttons)){
   const selected=String(key==='pan'?!state.measure:state[key]);
   if(button.getAttribute('aria-pressed')!==selected)button.setAttribute('aria-pressed',selected);
   button.disabled=!result||(key==='measure'&&state.isometric)||(key==='snap'&&!state.measure)||
    (key==='holes'&&!result.holes.length);
  }
  canvas.style.cursor=state.measure?'crosshair':'grab';
 }
 function drawingView(result){
  const [x0,y0,x1,y1]=result.bounds,partW=x1-x0,partH=y1-y0;
  // Room is left around the part for the dimension on the left and the leader labels on the right.
  return {x0,y0,x1,y1,partW,partH,factor:Math.min((canvas.width-330)/partW,(canvas.height-190)/partH)*state.zoom,
   middleX:canvas.width/2+state.x,middleY:canvas.height/2+state.y-14,centerX:(x0+x1)/2,centerY:(y0+y1)/2};
 }
 function worldGrid(factor){return 10**Math.ceil(Math.log10(18/factor))}
 canvas.addEventListener('click',event=>{
  const result=getResult();
  if(!state.measure||state.isometric||!getMode().flange||!result)return;
  const view=drawingView(result),rect=canvas.getBoundingClientRect();
  let x=((event.clientX-rect.left)*canvas.width/rect.width-view.middleX)/view.factor+view.centerX;
  let y=(view.middleY-(event.clientY-rect.top)*canvas.height/rect.height)/view.factor+view.centerY;
  if(state.snap){
   const hole=state.holes&&result.holes.find(item=>Math.hypot(item.x-x,item.y-y)*view.factor<=9);
   const step=worldGrid(view.factor);
   x=hole?hole.x:Math.round(x/step)*step;y=hole?hole.y:Math.round(y/step)*step;
  }
  if(measurements.length===2)measurements.length=0;
  measurements.push([x,y]);draw();
 });
 let pointer=null;
 canvas.addEventListener('pointerdown',event=>{
  if(state.measure&&!state.isometric)return;
  pointer=[event.clientX,event.clientY];canvas.setPointerCapture(event.pointerId);
 });
 let drawingFrame,cachedGeometry,drillPath;
 canvas.addEventListener('pointermove',event=>{
  if(!pointer)return;
  state.x+=(event.clientX-pointer[0])*canvas.width/canvas.clientWidth;
  state.y+=(event.clientY-pointer[1])*canvas.height/canvas.clientHeight;
  pointer=[event.clientX,event.clientY];
  if(drawingFrame===undefined)drawingFrame=requestAnimationFrame(()=>{drawingFrame=undefined;draw()});
 });
 for(const event of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(event,()=>{pointer=null});
 canvas.addEventListener('wheel',event=>{
  if(!event.ctrlKey)return;
  event.preventDefault();zoom(event.deltaY<0?1.12:1/1.12);
 },{passive:false});
 canvas.addEventListener('keydown',event=>{
  if(['+','=','-','Home'].includes(event.key)){
   event.preventDefault();
   if(event.key==='Home')fit();else zoom(event.key==='-'?1/1.2:1.2);
   return;
  }
  const movement={ArrowLeft:[-24,0],ArrowRight:[24,0],ArrowUp:[0,-24],ArrowDown:[0,24]}[event.key];
  if(!movement)return;
  event.preventDefault();state.x+=movement[0];state.y+=movement[1];draw();
 });
 function draw(){
  if(drawingFrame!==undefined){cancelAnimationFrame(drawingFrame);drawingFrame=undefined}
  const {width,height}=canvas;
  const style=getComputedStyle(canvas),ink=style.color,accent=style.getPropertyValue('--engineering-orange').trim()||'#a74717';
  context.clearRect(0,0,width,height);
  const result=getResult(),mode=getMode();
  updateTools(result);
  if(result!==cachedGeometry){
   cachedGeometry=result;drillPath=null;measurements.length=0;
   if(result&&mode.flange){
    drillPath=new Path2D();
    for(const hole of result.holes){
     const path=new Path2D(),half=hole.travel/2,r=hole.radius;
     if(half){
      path.arc(half,0,r,-Math.PI/2,Math.PI/2);
      path.arc(-half,0,r,Math.PI/2,3*Math.PI/2);
     }else path.arc(0,0,r,0,2*Math.PI);
     path.closePath();
     drillPath.addPath(path,new DOMMatrix().translate(hole.x,hole.y).rotate(hole.angle));
    }
   }
  }
  const view=result&&mode.flange?drawingView(result):null;
  readout.hidden=!state.measure;
  if(!result)measurements.length=0;
  if(state.measure){
   const message=state.isometric?wording('สลับเป็นแบบ 2D เพื่อวัดระยะ','Switch to 2D to measure'):
    measurements.length===2?wording('ระยะที่วัดได้ ','Distance ')+engineeringFormat(Math.hypot(
     measurements[1][0]-measurements[0][0],measurements[1][1]-measurements[0][1]))+' mm':
     wording('คลิกสองจุดบนแบบเพื่อวัดระยะ','Click two points on the drawing to measure');
   readout.textContent=message;
  }
  const line=(x1,y1,x2,y2)=>{
   context.beginPath();context.moveTo(x1,y1);context.lineTo(x2,y2);context.stroke();
  };
  if(state.grid){
   const snapGrid=view&&state.snap&&!state.isometric;
   const step=snapGrid?worldGrid(view.factor)*view.factor:32*state.zoom;
   const gx=snapGrid?view.middleX-view.centerX*view.factor:state.x;
   const gy=snapGrid?view.middleY+view.centerY*view.factor:state.y;
   context.strokeStyle=style.getPropertyValue('--engineering-grid').trim()||'#dfdfdf';context.lineWidth=1;
   context.beginPath();
   for(let x=gx%step;x<width;x+=step){context.moveTo(x,0);context.lineTo(x,height)}
   for(let y=gy%step;y<height;y+=step){context.moveTo(0,y);context.lineTo(width,y)}
   context.stroke();
  }
  if(!result){
   canvas.setAttribute('aria-label',wording('ไม่มีแบบที่ผ่านการตรวจ','No validated drawing'));
   return;
  }
  canvas.setAttribute('aria-label',wording('แบบแสดงชิ้นงานและขนาด','Part drawing with dimensions'));
  if(!mode.flange){
   drawAreaProfile(context,mode.parameters,middle(width,state.x),middle(height,state.y)-10,
                   (Math.min(width,height)-150)*state.zoom,ink);
   if(state.dimensions){
    context.fillStyle=ink;context.font='18px system-ui';context.textAlign='center';
    context.fillText(Object.entries(mode.parameters.dimensions).map(([key,value])=>key+' = '+value+
                                      (key==='angle'?'°':' '+mode.parameters.unit)).join('   ·   '),width/2,height-32,width-24);
   }
   return;
  }
  const {x0,y0,x1,y1,partW,partH,factor,middleX,middleY,centerX,centerY}=view;
  const paths=(options={})=>{
   context.save();
   context.translate(middleX+(options.depth||0)*.32,middleY+(options.depth||0));
   if(state.isometric)context.transform(1,.16,-.45,.63,0,0);
   context.scale(factor,-factor);context.translate(-centerX,-centerY);context.lineWidth=2/factor;
   const profile=(path)=>{
    context.beginPath();
    const {width:w,height:h,radius:r}=path;
    if(path.type==='circle')context.arc(0,0,r,0,2*Math.PI);
    else if(path.type==='ellipse')context.ellipse(0,0,w/2,h/2,0,0,2*Math.PI);
    else if(path.type==='rounded')context.roundRect(-w/2,-h/2,w,h,r);
    else{
     path.points.forEach(([x,y],index)=>index?context.lineTo(x,y):context.moveTo(x,y));
     context.closePath();
    }
    context.stroke();
   };
   context.strokeStyle=options.depth?'#929da7':ink;profile(result.outline);
   if(result.opening)profile(result.opening);
   context.lineWidth=1.5/factor;
   if(!options.depth){
    context.strokeStyle=accent;
    if(state.holes)context.stroke(drillPath);
    if(state.centre){
     context.strokeStyle='#8795a3';context.setLineDash([7/factor,5/factor]);
     line(x0,centerY,x1,centerY);line(centerX,y0,centerX,y1);
     if(result.pcd)profile({type:'circle',radius:result.pcd/2});
    }
   }
   context.restore();
  };
  if(state.isometric)paths({depth:Math.max(5,result.thickness*factor)});
  paths();
  if(!state.isometric&&state.holes&&state.dimensions&&mode.parameters.holeMode==='custom'&&result.holes.length<=24){
   context.save();context.fillStyle=accent;context.font='bold 19px system-ui';context.textAlign='left';
   const labels=[];
   for(const [index,hole] of result.holes.entries()){
    const x=middleX+(hole.x-centerX+hole.radius+hole.travel/2)*factor+5;
    const y=middleY-(hole.y-centerY)*factor-5;
    if(x>width-30||y<20||y>height-65||labels.some(([a,b])=>Math.abs(a-x)<30&&Math.abs(b-y)<22))continue;
    context.fillText(index+1,x,y);labels.push([x,y]);
   }
   context.restore();
  }
  if(state.measure&&!state.isometric&&measurements.length){
   const screen=measurements.map(([x,y])=>[middleX+(x-centerX)*factor,middleY-(y-centerY)*factor]);
   context.strokeStyle=context.fillStyle=accent;
   if(screen.length===2)line(...screen[0],...screen[1]);
   for(const point of screen){context.beginPath();context.arc(...point,4,0,Math.PI*2);context.fill()}
  }
  if(state.dimensions){
   context.fillStyle=ink;context.font='20px system-ui';context.textAlign='center';
   const span=label('กว้าง × ยาว','Width × length')+'  '+engineeringFormat(partW)+' × '+engineeringFormat(partH)+' mm';
   const stock=[wording(...engineeringMaterials[mode.parameters.material]),
    wording('หนา ','Thickness ')+engineeringFormat(result.thickness)+' mm',
    engineeringFormat(result.quantity)+wording(' ชิ้น',' pcs'),
    wording('น้ำหนักรวม ','Total weight ')+engineeringFormat(result.totalWeight)+' kg'];
   if(!state.isometric)annotate(context,result,view,mode.parameters,{ink,accent,back:style.backgroundColor,line});
   context.fillStyle=ink;context.font='20px system-ui';context.textAlign='center';
   context.fillText(span,width/2,height-45,width-26);
   context.fillText(stock.join('  ·  '),width/2,height-17,width-26);
  }
 }
 return draw;
}

// Dimension values and leader labels on the flat drawing, so the sheet can be read without the side panels.
function annotate(context,result,view,parameters,{ink,accent,back,line}){
 const {partW,partH,factor,middleX,middleY,centerX,centerY}=view;
 const at=(x,y)=>[middleX+(x-centerX)*factor,middleY-(y-centerY)*factor];
 const left=middleX-partW*factor/2,right=middleX+partW*factor/2;
 const top=middleY-partH*factor/2,bottom=middleY+partH*factor/2;
 const number=value=>engineeringFormat(Math.round(value*1000)/1000);
 const write=(text,x,y,align='center',room)=>{
  context.textAlign=align;context.lineJoin='round';context.lineWidth=5;context.strokeStyle=back;
  context.strokeText(text,x,y,room);context.fillStyle=ink;context.fillText(text,x,y,room);
 };
 context.save();context.font='19px system-ui';
 const dimension=()=>{context.strokeStyle=accent;context.lineWidth=1.5};
 // Overall width below the part and overall height on its left.
 dimension();
 line(left,bottom+22,right,bottom+22);line(left,bottom+14,left,bottom+30);line(right,bottom+14,right,bottom+30);
 line(left-22,top,left-22,bottom);line(left-30,top,left-14,top);line(left-30,bottom,left-14,bottom);
 write(number(partW),middleX,bottom+16);
 context.save();context.translate(left-30,middleY);context.rotate(-Math.PI/2);write(number(partH),0,0);context.restore();
 const notes=[];
 const circle=(radius,degrees,text)=>notes.push({point:at(radius*Math.cos(degrees*Math.PI/180),radius*Math.sin(degrees*Math.PI/180)),text});
 const {outline,opening,holes,pcd}=result;
 if(outline.type==='circle')circle(outline.radius,50,'Ø '+number(2*outline.radius));
 else if(outline.type==='rounded'&&outline.radius){
  const inset=outline.radius*(1-Math.SQRT1_2);
  notes.push({point:at(outline.width/2-inset,outline.height/2-inset),text:'R '+number(outline.radius)});
 }
 if(opening?.type==='circle')circle(opening.radius,30,wording('รูใน Ø ','Bore Ø ')+number(2*opening.radius));
 else if(opening){
  const points=opening.points||[[opening.width/2,opening.height/2],[-opening.width/2,-opening.height/2]];
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
  notes.push({point:at(Math.max(...xs),Math.max(...ys)/2),
   text:wording('ช่อง ','Opening ')+number(Math.max(...xs)-Math.min(...xs))+' × '+number(Math.max(...ys)-Math.min(...ys))});
 }
 if(pcd)circle(pcd/2,10,'PCD '+number(pcd));
 if(holes.length){
  const hole=holes.reduce((best,item)=>item.x-item.y>best.x-best.y?item:best);
  notes.push({point:at(hole.x,hole.y),text:holes.length+' × Ø '+number(hole.radius*2)});
  // The angle between neighbouring holes, or the pitch along the lower row.
  if(pcd&&holes.length>1){
   const radius=Math.min(opening?.radius??pcd/2,pcd/2)*factor*.55;
   const start=holes[0].angle*Math.PI/180,step=2*Math.PI/holes.length,[cx,cy]=at(0,0);
   context.strokeStyle='#8795a3';context.lineWidth=1.2;
   for(const angle of [start,start+step])line(cx,cy,cx+radius*1.12*Math.cos(angle),cy-radius*1.12*Math.sin(angle));
   context.beginPath();context.arc(cx,cy,radius,-start-step,-start);context.stroke();
   const mid=start+step/2;
   write(number(360/holes.length)+'°',cx+(radius+24)*Math.cos(mid),cy-(radius+24)*Math.sin(mid)+7);
  }else if(parameters.holeMode==='pitch'&&holes.length>2){
   const [ax,ay]=at(holes[0].x,holes[0].y),[bx]=at(holes[1].x,holes[1].y),y=ay-26;
   dimension();line(ax,y,bx,y);line(ax,y-6,ax,ay-8);line(bx,y-6,bx,ay-8);
   write('P '+number(Math.abs(holes[1].x-holes[0].x)),(ax+bx)/2,y-6);
  }
 }
 notes.sort((a,b)=>a.point[1]-b.point[1]);
 const column=Math.min(right+34,context.canvas.width-150);
 const first=Math.max(34,top+8),gap=Math.max(34,(Math.max(bottom,first+120)-first)/Math.max(1,notes.length));
 notes.forEach(({point:[x,y],text},index)=>{
  const labelY=first+gap*(index+.5);
  context.strokeStyle='#8795a3';context.lineWidth=1.2;
  line(x,y,column,labelY);line(column,labelY,column+14,labelY);
  context.fillStyle=ink;context.beginPath();context.arc(x,y,3,0,Math.PI*2);context.fill();
  write(text,column+19,labelY+6,'left',context.canvas.width-column-25);
 });
 context.restore();
}
// The drawing's data block: every size in words, then where each hole centre goes.
function drawingData(parent,result,parameters){
 parent.replaceChildren();parent.hidden=!result;
 if(!result)return;
 const rows=(result.specification||[]).map(([th,en,value])=>[[th,en],value]);
 if(!result.specification){
  for(const [key,value] of Object.entries(parameters.dimensions||{}))
   rows.push([engineeringDimensions[key],key==='angle'?value+'°':value+' '+parameters.unit]);
 }
 rows.push([['วัสดุ','Material'],engineeringMaterials[parameters.material]],
  [['ความหนา','Thickness'],engineeringFormat(result.thickness)+' mm'],
  [['จำนวน','Quantity'],engineeringFormat(result.quantity)],
  [['น้ำหนักต่อชิ้น','Weight per piece'],engineeringFormat(result.weight)+' kg']);
 customerHeading('h4',['รายละเอียดแบบ','Drawing details'],parent);
 const list=customerHeading('dl','',parent);
 for(const [title,value] of rows){
  const pair=customerHeading('div','',list);customerHeading('dt',title,pair);
  customerHeading('dd',Array.isArray(value)?value:String(value),pair);
 }
 if(!result.holes?.length)return;
 const block=customerHeading('details','',parent);block.open=result.holes.length<=12;
 customerHeading('summary',['ตำแหน่งศูนย์รู (mm)','Hole centres (mm)'],block);
 const grid=customerHeading('table','',block),head=grid.createTHead().insertRow();
 for(const title of [['รู','No.'],['X','X'],['Y','Y']])customerHeading('th',title,head).scope='col';
 const body=grid.createTBody();
 result.holes.forEach((hole,index)=>{
  const row=body.insertRow();
  for(const value of [index+1,engineeringFormat(hole.x),engineeringFormat(hole.y)])row.insertCell().textContent=value;
 });
}

function middle(size,pan){return size/2+pan}
function drawAreaProfile(ctx,params,x,y,extent,ink){
 const values=params.dimensions,kind=params.shape;
 const {w=0,h=0,d=0,l=0,d2=0,l2=0,w2=0,h2=0,r=0,t=0,angle=0,dx=0,dy=0}=values;
 const vertices=params.outline||[];
 const lowX=vertices.length?Math.min(...vertices.map(p=>p[0])):0,highX=vertices.length?Math.max(...vertices.map(p=>p[0])):0;
 const lowY=vertices.length?Math.min(...vertices.map(p=>p[1])):0,highY=vertices.length?Math.max(...vertices.map(p=>p[1])):0;
 const wrap=kind==='rectangularInsulation'?2*t:0;
 const shift=['rectangularDuct','rectangularInsulation'].includes(kind)?Math.min(l*.25,(w+wrap)*.6):0;
 const scale=extent/Math.max(.00001,w+wrap+shift,h+wrap+shift,d+2*t,l,d2,l2+d,w2,h2,2*r+d,
  w+Math.abs(dx),h+Math.abs(dy),highX-lowX,highY-lowY);
 const polygon=points=>{
  ctx.beginPath();points.forEach(([a,b],i)=>i?ctx.lineTo(a,b):ctx.moveTo(a,b));ctx.closePath();ctx.stroke();
 };
 ctx.save();ctx.translate(x,y);ctx.scale(scale,scale);ctx.strokeStyle=ink;ctx.lineWidth=2/scale;
 if(kind==='custom'){
  polygon(vertices.map(([a,b])=>[a-(lowX+highX)/2,-b+(lowY+highY)/2]));
 }else if(kind==='circle'){
  ctx.beginPath();ctx.arc(0,0,d/2,0,Math.PI*2);ctx.stroke();
 }else if(kind==='elbow'){
  const sweep=angle*Math.PI/180;
  ctx.beginPath();ctx.arc(0,0,r+d/2,0,sweep);ctx.arc(0,0,Math.max(r-d/2,0),sweep,0,true);ctx.closePath();ctx.stroke();
 }else if(kind==='tee'){
  const y0=-(l2+d)/2,y1=y0+l2;
  polygon([[-d2/2,y0],[d2/2,y0],[d2/2,y1],[l/2,y1],[l/2,y1+d],[-l/2,y1+d],[-l/2,y1],[-d2/2,y1]]);
 }else if(kind==='ovalDuct'){
  ctx.beginPath();ctx.roundRect(-w/2,-h/2,w,h,Math.min(w,h)/2);ctx.stroke();
 }else if(kind==='offsetDuct'){
  polygon([[-l/2,-h/2-dy/2],[l/2,-h/2+dy/2],[l/2,h/2+dy/2],[-l/2,h/2-dy/2]]);
  if(dx){ctx.setLineDash([5/scale,5/scale]);polygon([[-l/2,-w/2-dx/2],[l/2,-w/2+dx/2],[l/2,w/2+dx/2],[-l/2,w/2-dx/2]])}
 }else if(['roundDuct','reducer','tank','insulation','flexibleDuct','branchDuct'].includes(kind)){
  const a=(d+(kind==='insulation'?2*t:0))/2,b=kind==='reducer'?d2/2:a;
  polygon([[-l/2,-a],[l/2,-b],[l/2,b],[-l/2,a]]);
  for(const [offset,radius] of [[-l/2,a],[l/2,b]]){
   ctx.beginPath();ctx.ellipse(offset,0,radius*.20,radius,0,0,Math.PI*2);ctx.stroke();
  }
 }else if(kind==='transition'){
  polygon([[-l/2,-h/2],[l/2,-h2/2],[l/2,h2/2],[-l/2,h/2]]);
  ctx.setLineDash([5/scale,5/scale]);
  polygon([[-l/2,-w/2],[l/2,-w2/2],[l/2,w2/2],[-l/2,w/2]]);
 }else if(['rectangularDuct','rectangularInsulation'].includes(kind)){
  const front=w+wrap,side=h+wrap;
  const left=-front/2-shift/2,top=-side/2+shift/2;
  ctx.strokeRect(left,top,front,side);
  ctx.beginPath();ctx.moveTo(left,top);ctx.lineTo(left+shift,top-shift);ctx.lineTo(left+front+shift,top-shift);
  ctx.lineTo(left+front+shift,top+side-shift);ctx.lineTo(left+front,top+side);
  ctx.moveTo(left+front,top);ctx.lineTo(left+front+shift,top-shift);ctx.stroke();
 }else ctx.strokeRect(-w/2,-h/2,w,h);
 ctx.restore();
}

async function sendEngineeringRows(items,allowance){
 const rows=items.map(item=>{
  const quantity=allowance?item.total:item.net;
  if(quantity>999999999||quantity<.0005)throw Error(wording('พื้นที่เกินช่วงปริมาณ BOQ','Area is outside the BOQ quantity range'));
  return {...blank(),name:item.name,unit:item.unit||'m²',qty:quantity.toFixed(3),...(item.price?{sale:item.price}:{})};
 });
 if(!['detail','quotation'].includes(data.docType)){
  if(!confirm(wording('เปิดใบเสนอราคาใหม่เพื่อรับรายการคำนวณหรือไม่?','Open a new quotation for these calculations?')))return;
  await autosave();
  if(JSON.stringify(data)!==draftSaved)throw Error(wording('บันทึกร่างปัจจุบันก่อน','Save the current draft first'));
  replaceDocument(newDocument());defaultAuthor=true;
 }
 const existing=data.items.length===1&&!Object.values(data.items[0]).some(Boolean)?[]:data.items;
 if(existing.length+rows.length>5000)throw Error(wording('จำนวนรายการ BOQ เกิน 5,000 รายการ','BOQ exceeds 5,000 items'));
 data.items=[...existing,...rows];render();save();exitWorkspace();
 el('serverStatus').textContent=wording('เพิ่มรายการใน BOQ แล้ว','Items added to BOQ');
 return true;
}
