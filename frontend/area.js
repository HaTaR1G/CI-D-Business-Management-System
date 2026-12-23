'use strict';

const areaShapes={
  rectangle:{title:['สี่เหลี่ยม','Rectangle'],dims:['w','h'],formula:'w × h',area:({w,h})=>w*h},
  circle:{title:['วงกลม','Circle'],dims:['d'],formula:'π × (d ÷ 2)²',area:({d})=>Math.PI*(d/2)**2},
  roundDuct:{title:['ท่อกลม','Round duct'],dims:['d','l'],formula:'π × d × L',area:({d,l})=>Math.PI*d*l,
    note:['พื้นที่ผิวด้านข้าง ไม่รวมหน้าตัดปลายท่อ','Lateral surface, excluding both ends']},
  rectangularDuct:{title:['ท่อเหลี่ยม','Rectangular duct'],dims:['w','h','l'],formula:'2 × (w + h) × L',area:({w,h,l})=>2*(w+h)*l,
    note:['พื้นที่ผิวสี่ด้าน ไม่รวมปลายท่อ','Four lateral surfaces, excluding both ends']},
  tank:{title:['ถังทรงกระบอก','Cylindrical tank'],dims:['d','l'],formula:'π × d × L + 2π × (d ÷ 2)²',
    area:({d,l})=>Math.PI*d*l+2*Math.PI*(d/2)**2,
    note:['สมมติฝาแบนทั้งสองด้าน ไม่รวมขาและหัวต่อ','Assumes two flat ends. Excludes supports and nozzles.']},
  wall:{title:['ผนัง','Wall'],dims:['w','h'],formula:'w × h',area:({w,h})=>w*h,
    note:['หนึ่งด้าน ใช้ขนาดสุทธิของแต่ละช่วงเพื่อหักช่องเปิด','One face. Measure net sections separately to exclude openings.']},
  insulation:{title:['ฉนวนท่อกลม','Round pipe insulation'],dims:['d','t','l'],formula:'π × (d + 2t) × L',
    area:({d,t,l})=>Math.PI*(d+2*t)*l,
    note:['พื้นที่ผิวภายนอกฉนวนท่อตรง ใช้เส้นผ่านศูนย์กลางท่อก่อนหุ้ม ไม่รวมปลายและรอยซ้อน',
          'External surface of straight insulation. Use bare pipe diameter. Excludes ends and overlaps.']},
  rectangularInsulation:{title:['ฉนวนท่อเหลี่ยม','Rectangular duct insulation'],dims:['w','h','t','l'],
    formula:'2 × [(w + 2t) + (h + 2t)] × L',area:({w,h,t,l})=>2*(w+h+4*t)*l,
    note:['สมมติฉนวนหนาเท่ากันสี่ด้านและเข้ามุมฉาก ไม่รวมปลายและรอยซ้อน',
          'Assumes equal thickness on four sides and square corners. Excludes ends and overlaps.']}
};
const areaDimensions={
  w:['w · ความกว้าง','w · Width'],h:['h · ความสูง','h · Height'],
  d:['d · เส้นผ่านศูนย์กลาง','d · Diameter'],l:['L · ความยาว','L · Length'],t:['t · ความหนาฉนวน','t · Insulation thickness']
};

function calculateArea(kind,unit,values,count,allowance){
  const shape=areaShapes[kind];
  const factors={mm:.001,cm:.01,m:1};
  if(!Object.hasOwn(areaShapes,kind)||!Object.hasOwn(factors,unit)||
     !Number.isSafeInteger(count)||count<1||!Number.isFinite(allowance)||allowance<0)
    throw new RangeError('Invalid calculation parameters');
  const sizes=Object.fromEntries(shape.dims.map(key=>{
    const value=Number(values[key]);
    if(!Number.isFinite(value)||value<=0)throw new RangeError('Dimensions must be positive');
    return [key,value*factors[unit]];
  }));
  const perPiece=shape.area(sizes),net=perPiece*count,total=net*(1+allowance/100);
  if(!Number.isFinite(total)||perPiece<=0)throw new RangeError('Area is outside the supported range');
  return {perPiece,net,total};
}

if(typeof module!=='undefined'&&module.exports)module.exports={calculateArea};

