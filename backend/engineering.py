"""Millimetre-based flange geometry and material estimates."""
import math
from functools import lru_cache

from shapely.geometry import LineString, Point, Polygon
from shapely.strtree import STRtree

UNITS = {"mm": 1, "cm": 10, "m": 1000, "inch": 25.4}
MATERIALS = {"galvanized": 7850, "mild": 7850, "ss304": 7930, "ss316": 7980, "aluminum": 2700}
SHAPES = ("circular", "square", "rectangular", "oval", "blind", "ring", "polygon", "custom")
SEGMENTS = 128


def number(value, field, minimum=0, maximum=1000000):
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise ValueError("Invalid " + field)
    return float(value)


def integer(value, field, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("Invalid " + field)
    return value


def points(raw, scale, maximum=120):
    if not isinstance(raw, list) or not 3 <= len(raw) <= maximum:
        raise ValueError("Enter at least three polygon vertices")
    return [tuple(number(v, "coordinate", -1000000)*scale for v in pair)
            if isinstance(pair, list) and len(pair)==2 else invalid_point() for pair in raw]


def invalid_point():
    raise ValueError("Invalid coordinate pair")


def material(data):
    key=data.get("material","galvanized")
    if not isinstance(key,str) or key not in (*MATERIALS,"custom"):
        raise ValueError("Invalid material")
    return number(data.get("density"),"material density",1,50000) if key=="custom" else MATERIALS[key]


def material_result(gross, opening, holes, thickness, density, quantity, allowance, data):
    net=gross-opening-holes
    if not 0 < net <= 1e6:
        raise ValueError("Net area must be positive and within range")
    volume=net*thickness/1000
    weight=volume*density
    result=dict(gross=gross,cutout=opening,holeArea=holes,net=net,quantity=quantity,thickness=thickness,
                density=density,allowance=allowance,volume=volume,totalVolume=volume*quantity,
                weight=weight,totalWeight=weight*quantity,
                totalArea=net*quantity,required=net*quantity*(1+allowance/100))
    price=number(data.get("unitCost",0),"price per square metre",0,1e9)
    if price:
        result["estimatedCost"]=price*result["required"]
    width=number(data.get("sheetWidth",0),"sheet width")
    length=number(data.get("sheetLength",0),"sheet length")
    if bool(width)!=bool(length) or (width and min(width,length)<.001):
        raise ValueError("Enter both sheet dimensions")
    if width:
        scale=UNITS[data["unit"]]/1000
        result["minimumSheets"]=math.ceil(result["required"]/(width*length*scale**2))
    return result


def polygon_profile(vertices, outline=None):
    shape=Polygon(vertices)
    if len(set(vertices))!=len(vertices) or not shape.is_valid or shape.area<=0:
        raise ValueError("Profile must be a closed polygon without intersecting edges")
    return shape,outline or {"type":"polygon","points":vertices},shape.area


@lru_cache(maxsize=32)
def ellipse_boundary(w,h):
    # Immutable Shapely geometry only. Never cache a user's mutable result or parameters.
    return Polygon([(w/2*math.cos(i*math.tau/512),h/2*math.sin(i*math.tau/512)) for i in range(512)])


def ellipse_profile(w,h):
    profile={"type":"circle","radius":w/2} if w==h else {"type":"ellipse","width":w,"height":h}
    return ellipse_boundary(w,h),profile,math.pi*w*h/4


def rectangle_profile(w,h,r):
    if r>=min(w,h)/2:
        raise ValueError("Corner radius must be less than half the short side")
    x,y=w/2,h/2
    if not r:
        return polygon_profile([(-x,-y),(x,-y),(x,y),(-x,y)])
    corners=[(x-r,y-r),(-x+r,y-r),(-x+r,-y+r),(x-r,-y+r)]
    vertices=[(cx+r*math.cos(a),cy+r*math.sin(a))
              for i,(cx,cy) in enumerate(corners)
              for j in range(SEGMENTS+1) for a in ((i+j/SEGMENTS)*math.pi/2,)]
    return Polygon(vertices),{"type":"rounded","width":w,"height":h,"radius":r},w*h-(4-math.pi)*r*r


def outline(data,scale):
    kind=data.get("shape")
    if kind not in SHAPES:
        raise ValueError("Invalid flange type")
    def size(key,default=None,minimum=.001):
        return number(data.get(key,default),key,minimum)*scale
    border=size("flangeWidth",0,0)
    inner=None
    if kind in ("circular","ring","blind"):
        w=size("outerDiameter") if data.get("outerDiameter") else 2*size("outerRadius")
        bore=size("innerDiameter",0,0) or 2*size("innerRadius",0,0)
        if not bore and border:
            if 2*border>=w:
                raise ValueError("Flange width must leave a positive opening")
            bore=w-2*border
        outside=ellipse_profile(w,w)
        if kind=="blind" and bool(bore):
            raise ValueError("Blind flange must not have a centre opening")
        if kind=="ring" and not bore:
            raise ValueError("Ring flange requires an opening")
        if bore:
            if not 0<bore<w:
                raise ValueError("Inner diameter must be smaller than outer diameter")
            inner=ellipse_profile(bore,bore)
    elif kind in ("square","rectangular","oval"):
        w=size("width")
        h=w if kind=="square" else size("length")
        r=size("cornerRadius",0,0)
        if kind=="oval" and r:
            raise ValueError("Oval profile has no corner radius")
        outside=ellipse_profile(w,h) if kind=="oval" else rectangle_profile(w,h,r)
        if border:
            if border>=min(w,h)/2:
                raise ValueError("Flange width must leave a positive opening")
            inner=ellipse_profile(w-2*border,h-2*border) if kind=="oval" else rectangle_profile(w-2*border,h-2*border,max(r-border,0))
    elif kind=="polygon":
        radius=size("outerRadius")
        sides=integer(data.get("sides"),"side count",3,36)
        outside=polygon_profile([(radius*math.cos(i*math.tau/sides),radius*math.sin(i*math.tau/sides)) for i in range(sides)])
        if border:
            aperture=outside[0].buffer(-border,join_style=2)
            if aperture.is_empty or aperture.geom_type!="Polygon":
                raise ValueError("Flange width must leave a positive opening")
            inner=polygon_profile(list(aperture.exterior.coords)[:-1])
    else:
        outside=polygon_profile(points(data.get("outline"),scale))
        if data.get("inner"):
            inner=polygon_profile(points(data["inner"],scale))
    if inner:
        if outside[1]["type"]==inner[1]["type"]=="circle":
            fits=outside[1]["radius"]-inner[1]["radius"]>1e-7
        else:
            fits=outside[0].contains(inner[0]) and outside[0].boundary.distance(inner[0])>1e-7
        if not fits:
            raise ValueError("Opening must be completely inside the outer profile")
    return outside,inner


def hole_centres(data,scale,bounds):
    mode=data.get("holeMode","none")
    if mode=="none":
        return [],0
    if mode=="custom":
        raw=data.get("holes")
        if not isinstance(raw,list) or not 1<=len(raw)<=96:
            raise ValueError("Enter 1 to 96 custom holes")
        return [(number(p.get("x"),"hole X",-1000000)*scale,
                 number(p.get("y"),"hole Y",-1000000)*scale,
                 number(p.get("angle",0),"hole angle",-360,360))
                if isinstance(p,dict) else invalid_point() for p in raw],0
    count=integer(data.get("holeCount"),"hole count",1,96)
    start=number(data.get("start",0),"starting angle",-360,360)
    if mode=="pcd":
        method=data.get("pcdMethod","diameter")
        if method=="spacing":
            if count<2:
                raise ValueError("Hole spacing requires at least two holes")
            spacing=number(data.get("holeSpacing"),"hole spacing",.001)
            diameter=spacing/math.sin(math.pi/count)
        elif method=="diameter":
            diameter=data.get("pcd")
        else:
            raise ValueError("Invalid pitch circle input method")
        pcd=number(diameter,"PCD",.001)*scale
        return [(pcd/2*math.cos(math.radians(start)+i*math.tau/count),
                 pcd/2*math.sin(math.radians(start)+i*math.tau/count),start+i*360/count)
                for i in range(count)],pcd
    if mode!="pitch":
        raise ValueError("Invalid hole pattern")
    if count<2 or count%2:
        raise ValueError("Two-row pitch requires an even number of holes")
    count//=2
    pitch=number(data.get("pitch"),"hole pitch",.001)*scale
    offset=number(data.get("holeOffset"),"edge offset",.001)*scale
    x0,y0,x1,y1=bounds
    # Offset locates the two rows on Y only. Actual hole/slot clearance on X
    # is checked against the full outline and opening in flange().
    if 2*offset>=y1-y0 or (count-1)*pitch>=x1-x0:
        raise ValueError("Hole pitch and offset exceed the profile dimensions")
    x=(x0+x1-(count-1)*pitch)/2
    return [(x+i*pitch,y,start) for y in (y0+offset,y1-offset) for i in range(count)],0


def millimetres(value):
    text=f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("","-0") else text


def specification(data,scale,shape,path,inner,holes,pcd):
    """What a workshop reads off the drawing, as (Thai, English, value) rows in millimetres."""
    mm=millimetres
    x0,y0,x1,y1=shape.bounds
    rows=[("ขนาดรวม กว้าง × ยาว","Overall width × length",f"{mm(x1-x0)} × {mm(y1-y0)} mm")]
    round_outside=path["type"]=="circle"
    round_inside=bool(inner) and inner[1]["type"]=="circle"
    if round_outside:
        rows.append(("Ø วงนอก","Outer Ø",f"{mm(2*path['radius'])} mm"))
    elif path["type"]=="rounded" and path["radius"]:
        rows.append(("รัศมีมุม","Corner radius",f"R {mm(path['radius'])} mm"))
    elif data.get("shape")=="polygon":
        rows.append(("จำนวนด้าน","Sides",str(int(float(data["sides"])))))
    if inner:
        if round_inside:
            rows.append(("Ø รูใน","Bore Ø",f"{mm(2*inner[1]['radius'])} mm"))
        else:
            a,b,c,d=inner[0].bounds
            rows.append(("ช่องเปิด กว้าง × ยาว","Opening width × length",f"{mm(c-a)} × {mm(d-b)} mm"))
        border=(path["radius"]-inner[1]["radius"] if round_outside and round_inside
                else float(data.get("flangeWidth") or 0)*scale)
        if border:
            rows.append(("ความกว้างหน้าแปลน","Flange width",f"{mm(border)} mm"))
    if not holes:
        return rows
    first=holes[0]
    rows.append(("รูเจาะ","Drill holes",f"{len(holes)} × Ø {mm(2*first['radius'])} mm"))
    if first["travel"]:
        rows.append(("ความยาวสล็อต","Slot length",f"{mm(first['travel']+2*first['radius'])} mm"))
    if pcd:
        rows.append(("วงศูนย์กลางรู PCD","Pitch circle PCD",f"{mm(pcd)} mm"))
        if len(holes)>1:
            rows.append(("มุมระหว่างรู","Angle between holes",f"{mm(360/len(holes))}°"))
            rows.append(("ระยะศูนย์รูถึงศูนย์รู","Adjacent hole centres",f"{mm(pcd*math.sin(math.pi/len(holes)))} mm"))
        rows.append(("มุมรูแรก","First hole angle",f"{mm(first['angle'])}°"))
    elif data.get("holeMode")=="pitch":
        rows.append(("ระยะ Pitch","Pitch",f"{mm(float(data['pitch'])*scale)} mm"))
        rows.append(("ระยะระหว่างแถว","Row spacing",f"{mm(abs(holes[-1]['y']-first['y']))} mm"))
        rows.append(("ศูนย์รูถึงขอบ","Row offset",f"{mm(float(data['holeOffset'])*scale)} mm"))
    # Material left between each hole (or slot) and the nearest edge.
    outside_gap,inside_gap=[],[]
    for hole in holes:
        radians=math.radians(hole["angle"])
        dx,dy=hole["travel"]/2*math.cos(radians),hole["travel"]/2*math.sin(radians)
        ends=[(hole["x"]-dx,hole["y"]-dy),(hole["x"]+dx,hole["y"]+dy)]
        axis=LineString(ends) if hole["travel"] else Point(hole["x"],hole["y"])
        outside_gap.append((path["radius"]-max(math.hypot(*end) for end in ends) if round_outside
                            else shape.boundary.distance(axis))-hole["radius"])
        if inner:
            inside_gap.append((Point(0,0).distance(axis)-inner[1]["radius"] if round_inside
                               else inner[0].distance(axis))-hole["radius"])
    rows.append(("เนื้อจากรูถึงขอบนอก","Hole to outer edge",f"{mm(min(outside_gap))} mm"))
    if inside_gap:
        rows.append(("เนื้อจากรูถึงช่องเปิด","Hole to opening",f"{mm(min(inside_gap))} mm"))
    return rows


def flange(data):
    if not isinstance(data,dict) or not isinstance(data.get("unit"),str) or data["unit"] not in UNITS:
        raise ValueError("Invalid drawing units")
    scale=UNITS[data["unit"]]
    outside,inner=outline(data,scale)
    shape,outer_path,gross=outside
    opening=inner[2] if inner else 0
    thickness=number(data.get("thickness"),"thickness",.001)*scale
    quantity=integer(data.get("quantity",1),"quantity",1,1000000)
    allowance=number(data.get("allowance",0),"allowance",0,1000)
    edge=number(data.get("edge",0),"edge distance",0)*scale
    centres,pcd=hole_centres(data,scale,shape.bounds)
    holes=[]
    hole_area=0
    if centres:
        d=number(data.get("holeDiameter"),"hole diameter",.001)*scale
        length=number(data.get("slotLength",0),"slot length",0)*scale
        if length and length<d:
            raise ValueError("Slot length must be at least its diameter")
        travel=max(0,length-d)
        radius=d/2
        opening_margin=0
        if inner and inner[1]["type"]=="ellipse":
            opening_margin=max(inner[0].bounds[2:])*0.00002
        elif inner and inner[1]["type"]=="rounded":
            opening_margin=inner[1]["radius"]*(1-math.cos(math.pi/(4*SEGMENTS)))
        outside_circle=outer_path["type"]=="circle"
        boundary=None if outside_circle else shape.boundary
        inner_circle=inner and inner[1]["type"]=="circle"
        origin=Point(0,0)
        clearance=radius+edge+1e-7
        # Equal radial slots on concentric circles share the same limiting radii.
        # The closest pair is adjacent, at the chord joining their inner tips.
        radial=bool(pcd and outside_circle and inner_circle)
        if radial:
            tip=(pcd-travel)/2
            if outer_path["radius"]-(pcd+travel)/2<=clearance:
                raise ValueError("Hole 1 exceeds the outside edge clearance")
            if tip-inner[1]["radius"]<=clearance:
                raise ValueError("Hole 1 exceeds the opening clearance")
            if len(centres)>1 and 2*tip*math.sin(math.pi/len(centres))<=d+1e-7:
                raise ValueError("Holes 1 and 2 overlap")
        axes=[]
        for i,(x,y,angle) in enumerate(centres,1):
            holes.append({"x":x,"y":y,"radius":radius,"travel":travel,"angle":angle})
            if radial:
                continue
            radians=math.radians(angle)
            dx,dy=travel/2*math.cos(radians),travel/2*math.sin(radians)
            axis=LineString([(x-dx,y-dy),(x+dx,y+dy)]) if travel else Point(x,y)
            if outside_circle:
                distance=outer_path["radius"]-max(math.hypot(x-dx,y-dy),math.hypot(x+dx,y+dy))
            else:
                distance=boundary.distance(axis) if shape.contains(axis) else 0
            if distance<=clearance:
                raise ValueError(f"Hole {i} exceeds the outside edge clearance")
            if inner:
                distance=(origin.distance(axis)-inner[1]["radius"] if inner_circle else inner[0].distance(axis))
                if distance<=clearance+opening_margin:
                    raise ValueError(f"Hole {i} exceeds the opening clearance")
            axes.append(axis)
        if len(axes)>1:
            pairs=STRtree(axes).query(axes,predicate="dwithin",distance=d+1e-7)
            collision=min(((int(i),int(j)) for i,j in zip(*pairs) if i<j),default=None)
            if collision:
                raise ValueError(f"Holes {collision[0]+1} and {collision[1]+1} overlap")
        hole_area=len(centres)*(math.pi*radius**2+travel*d)
    result=material_result(gross/1e6,opening/1e6,hole_area/1e6,thickness,material(data),quantity,allowance,data)
    if pcd and len(holes)>1:
        result["holeSpacing"]=pcd*math.sin(math.pi/len(holes))
    return {**result,"bounds":shape.bounds,"outline":outer_path,"opening":inner[1] if inner else None,
            "holes":holes,"pcd":pcd,
            "specification":specification(data,scale,shape,outer_path,inner,holes,pcd)}


def area(data):
    if not isinstance(data,dict) or not isinstance(data.get("unit"),str) or data["unit"] not in UNITS:
        raise ValueError("Invalid dimensions unit")
    scale=UNITS[data["unit"]]/1000
    kind=data.get("shape")
    values=data.get("dimensions",{})
    if not isinstance(values,dict):
        raise ValueError("Invalid dimensions")
    def size(key,minimum=.001):
        return number(values.get(key),key,minimum)*scale
    section=duct_volume=length=blank_width=None
    if kind in ("rectangle","wall","sandwich","endCap"):
        gross=size("w")*size("h")
        if kind=="endCap":section=gross
    elif kind=="circle":
        gross=math.pi*(size("d")/2)**2
    elif kind in ("roundDuct","tank","insulation","flexibleDuct","branchDuct"):
        d,l=size("d"),size("l")
        gross=math.pi*d*l
        if kind=="tank":
            gross+=math.pi*d*d/2
        if kind=="insulation":
            gross+=2*math.pi*size("t")*l
        else:
            section,length=math.pi*d*d/4,l
            duct_volume=section*length
            if kind in ("roundDuct","branchDuct"):blank_width=math.pi*d
    elif kind in ("rectangularDuct","rectangularInsulation","ovalDuct","offsetDuct"):
        w,h,length=size("w"),size("h"),size("l")
        perimeter=2*(w+h)
        section=w*h
        if kind=="rectangularInsulation":
            perimeter+=8*size("t")
        if kind=="ovalDuct":
            major,minor=max(w,h),min(w,h)
            perimeter=2*(major-minor)+math.pi*minor
            section=(major-minor)*minor+math.pi*minor**2/4
        gross=perimeter*length
        duct_volume=section*length
        if kind=="offsetDuct":
            dx,dy=size("dx",-1000000),size("dy",-1000000)
            gross=2*(w*math.hypot(length,dy)+h*math.hypot(length,dx))
            length=math.hypot(length,dx,dy)
        if kind in ("rectangularDuct","ovalDuct"):blank_width=perimeter
    elif kind=="elbow":
        d,r=size("d"),size("r")
        if r<d/2:
            raise ValueError("Elbow centreline radius must be at least half its diameter")
        length=r*math.radians(number(values.get("angle"),"bend angle",.01,180))
        section=math.pi*d*d/4
        gross=math.pi*d*length
        duct_volume=section*length
    elif kind=="reducer":
        a,b,l=size("d")/2,size("d2")/2,size("l")
        gross=math.pi*(a+b)*math.hypot(l,a-b)
        section,length=math.pi*a*a,l
        duct_volume=math.pi*l*(a*a+a*b+b*b)/3
    elif kind=="tee":
        gross=math.pi*(size("d")*size("l")+size("d2")*size("l2"))
    elif kind=="transition":
        w,h,w2,h2,l=size("w"),size("h"),size("w2"),size("h2"),size("l")
        gross=(w+w2)*math.hypot(l,(h-h2)/2)+(h+h2)*math.hypot(l,(w-w2)/2)
        section,length=w*h,l
        duct_volume=l*(w*h+(w+w2)*(h+h2)+w2*h2)/6
    elif kind=="custom":
        _,_,gross=polygon_profile(points(data.get("outline"),scale))
    else:
        raise ValueError("Invalid calculation shape")
    cutout=number(data.get("cutout",0),"cutout area",0,1e6)
    holes=number(data.get("holesArea",0),"drilled area",0,1e6)
    thickness=number(data.get("thickness",0),"material thickness",0)*UNITS[data["unit"]]
    qty=integer(data.get("quantity",1),"quantity",1,1000000)
    allowance=number(data.get("allowance",0),"allowance",0,1000)
    result=material_result(gross,cutout,holes,thickness,material(data),qty,allowance,data)
    if section is not None:result["sectionArea"]=section
    if duct_volume is not None:result["ductVolume"]=duct_volume
    if length is not None:result["runLength"]=length*qty
    if blank_width is not None:result.update(blankWidth=blank_width*1000,blankLength=length*1000)
    return result


def nest(data):
    """Grid layout for equal rectangular parts using one orientation per sheet."""
    if not isinstance(data,dict) or not isinstance(data.get("unit"),str) or data["unit"] not in UNITS:
        raise ValueError("Invalid sheet units")
    scale=UNITS[data["unit"]]
    sw,sl,pw,pl=(number(data.get(key),key,.001)*scale for key in ("sheetWidth","sheetLength","partWidth","partLength"))
    gap=number(data.get("gap",0),"gap")*scale
    margin=number(data.get("margin",0),"edge margin")*scale
    count=integer(data.get("quantity"),"quantity",1,1000000)
    rotate=data.get("rotate",False)
    if type(rotate) is not bool or 2*margin>=min(sw,sl):
        raise ValueError("Invalid sheet margin or rotation")

    def capacity(width,length):
        cols=math.floor((sw-2*margin+gap)/(width+gap)+1e-10)
        rows=math.floor((sl-2*margin+gap)/(length+gap)+1e-10)
        return cols*rows,cols,rows

    direct=capacity(pw,pl)
    rotated=capacity(pl,pw) if rotate else direct
    turned=rotated[0]>direct[0]
    per_sheet,cols,rows=rotated if turned else direct
    if not per_sheet:raise ValueError("Part does not fit on the sheet with these margins")
    sheets=(count+per_sheet-1)//per_sheet
    sheet_area,used=sheets*sw*sl/1e6,count*pw*pl/1e6
    return dict(sheetWidth=sw,sheetLength=sl,partWidth=pl if turned else pw,partLength=pw if turned else pl,
                sheets=sheets,perSheet=per_sheet,columns=cols,rows=rows,margin=margin,gap=gap,rotated=turned,
                waste=max(0,sheet_area-used),utilization=100*used/sheet_area,quantity=count)
