"""Editable DXF and printable material schedules from validated geometry."""
from html import escape
from io import BytesIO, StringIO
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import xlsxwriter

DXF_MIME="application/dxf"
DWG_MIME="application/acad"
LAYERS={"OUTLINE":7,"INNER_PROFILE":4,"DRILL_HOLES":1,"CENTERLINE":8,"DIMENSIONS":2,"CONSTRUCTION":3}
METRICS={
    "gross":("พื้นที่ก่อนหัก (m²)","Gross area (m²)"),"net":("พื้นที่สุทธิต่อชิ้น (m²)","Net area per piece (m²)"),
    "cutout":("ช่องเปิด (m²)","Cutout area (m²)"),"holeArea":("รูเจาะ (m²)","Hole area (m²)"),
    "quantity":("จำนวนชิ้น","Quantity"),"totalArea":("พื้นที่สุทธิรวม (m²)","Total net area (m²)"),
    "thickness":("ความหนา (mm)","Thickness (mm)"),"density":("ความหนาแน่น (kg/m³)","Density (kg/m³)"),
    "volume":("ปริมาตรสุทธิต่อชิ้น (m³)","Net volume per piece (m³)"),"totalVolume":("ปริมาตรสุทธิรวม (m³)","Total net volume (m³)"),
    "weight":("น้ำหนักต่อชิ้น (kg)","Weight per piece (kg)"),"totalWeight":("น้ำหนักรวม (kg)","Total weight (kg)"),
    "allowance":("เผื่อวัสดุ (%)","Material allowance (%)"),"required":("พื้นที่รวมเผื่อ (m²)","Material required (m²)"),
    "sectionArea":("พื้นที่หน้าตัดอ้างอิง (m²)","Reference cross-section (m²)"),
    "ductVolume":("ปริมาตรภายในต่อชิ้น (m³)","Enclosed volume per piece (m³)"),
    "runLength":("ความยาวแนวศูนย์กลางรวม (m)","Total centreline length (m)"),
    "blankWidth":("ความกว้างแผ่นคลี่ (mm)","Developed width (mm)"),
    "blankLength":("ความยาวแผ่นคลี่ (mm)","Developed length (mm)"),
    "minimumSheets":("จำนวนแผ่นขั้นต่ำตามพื้นที่","Minimum sheets by area"),
    "estimatedCost":("ค่าวัสดุประมาณ (บาท)","Estimated material cost (THB)"),
    "pcd":("เส้นผ่านศูนย์กลางวงรู PCD (mm)","Pitch circle diameter (mm)"),
    "holeSpacing":("ระยะศูนย์รูถึงศูนย์รู (mm)","Adjacent hole centres (mm)"),
}


def metrics(result):
    return ((key,names) for key,names in METRICS.items() if key in result and (key!="pcd" or result[key]>0))


def developed_blank(result):
    width,length=result["blankWidth"],result["blankLength"]
    vertices=[(0,0),(width,0),(width,length),(0,length)]
    return {"outline":{"type":"polygon","points":vertices},"opening":None,"holes":[],
            "bounds":(0,0,width,length),"pcd":0}


def slot(hole):
    """Four tangent points, with two counter-clockwise semicircular ends."""
    d=hole["travel"]/2
    r=hole["radius"]
    angle=math.radians(hole["angle"])
    c,s=math.cos(angle),math.sin(angle)
    x,y=hole["x"],hole["y"]
    return [(x+u*c-v*s,y+u*s+v*c,bulge)
            for u,v,bulge in [(-d,-r,0),(d,-r,1),(d,r,0),(-d,r,1)]]


def rounded(profile):
    x,y,r=profile["width"]/2,profile["height"]/2,profile["radius"]
    q=math.tan(math.pi/8)
    return [(x,-y+r,0),(x,y-r,q),(x-r,y,0),(-x+r,y,q),(-x,y-r,0),(-x,-y+r,q),(-x+r,-y,0),(x-r,-y,q)]


def drawing(result):
    import ezdxf
    doc=ezdxf.new("R2013",setup=True,units=4)
    for name,color in LAYERS.items():
        doc.layers.new(name,dxfattribs={"color":color})
    model=doc.modelspace()

    def add_profile(path,layer):
        attrs={"layer":layer}
        if path["type"]=="circle":
            model.add_circle((0,0),path["radius"],dxfattribs=attrs)
        elif path["type"]=="ellipse":
            w,h=path["width"],path["height"]
            model.add_ellipse((0,0),(w/2,0) if w>=h else (0,h/2),ratio=min(w,h)/max(w,h),dxfattribs=attrs)
        elif path["type"]=="rounded":
            model.add_lwpolyline(rounded(path),format="xyb",close=True,dxfattribs=attrs)
        else:
            model.add_lwpolyline(path["points"],format="xy",close=True,dxfattribs=attrs)

    add_profile(result["outline"],"OUTLINE")
    if result["opening"]:
        add_profile(result["opening"],"INNER_PROFILE")
    for hole in result["holes"]:
        if hole["travel"]:
            verts=slot(hole)
            model.add_lwpolyline(verts,format="xyb",close=True,dxfattribs={"layer":"DRILL_HOLES"})
        else:
            model.add_circle((hole["x"],hole["y"]),hole["radius"],dxfattribs={"layer":"DRILL_HOLES"})
    x0,y0,x1,y1=result["bounds"]
    scale=max(x1-x0,y1-y0)
    gap=scale*.12
    middle_x,middle_y=(x0+x1)/2,(y0+y1)/2
    model.add_line((x0-gap,middle_y),(x1+gap,middle_y),dxfattribs={"layer":"CENTERLINE","linetype":"CENTER"})
    model.add_line((middle_x,y0-gap),(middle_x,y1+gap),dxfattribs={"layer":"CENTERLINE","linetype":"CENTER"})
    if result["pcd"]:
        model.add_circle((0,0),result["pcd"]/2,dxfattribs={"layer":"CONSTRUCTION","linetype":"CENTER"})
    for base,p1,p2,angle in [
        ((x0,y0-gap),(x0,y0),(x1,y0),0),((x1+gap,y0),(x1,y0),(x1,y1),90)
    ]:
        dimension=model.add_linear_dim(base,p1,p2,angle=angle,dimstyle="EZDXF",
            override={"dimtxt":scale*.025,"dimasz":scale*.015,"dimlfac":1,"dimdec":3},
            dxfattribs={"layer":"DIMENSIONS"})
        dimension.render()
    buffer=StringIO()
    doc.write(buffer)
    return buffer.getvalue().encode("utf-8")


def autocad_console():
    program_files=os.environ.get("ProgramFiles")
    if not program_files:
        return None
    folder=Path(program_files)/"Autodesk"
    options=sorted(folder.glob("AutoCAD 20*/accoreconsole.exe"),reverse=True)
    return next((path for path in options if path.is_file()),None)


def dwg(result):
    program=autocad_console()
    if program is None:
        raise ValueError("AutoCAD Core Console is unavailable on this host")
    with TemporaryDirectory(prefix="cid-dwg-") as temporary:
        folder=Path(temporary)
        source,target,script=(folder/name for name in ("drawing.dxf","drawing.dwg","convert.scr"))
        source.write_bytes(drawing(result))
        script.write_text('_AUDIT\n_N\n_SAVEAS\n2018\n"'+str(target)+'"\n_QUIT\n',"utf-8")
        try:
            run=subprocess.run([str(program),"/i",str(source),"/s",str(script),"/l","en-US"],
                               cwd=folder,capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError,subprocess.TimeoutExpired) as error:
            raise ValueError("AutoCAD conversion did not finish on the host") from error
        raw=run.stdout
        transcript=raw.decode("utf-16-le" if b"\x00" in raw[:80] else "utf-8",errors="replace")
        if run.returncode or not target.is_file() or "Total errors found 0 fixed 0" not in transcript:
            raise ValueError("AutoCAD could not audit and convert the drawing")
        result=target.read_bytes()
        if not result.startswith(b"AC1032"):
            raise ValueError("AutoCAD did not produce a valid 2018 DWG header")
        return result


def schedule(name,result,language,reference=""):
    sink=BytesIO()
    with xlsxwriter.Workbook(sink,{"in_memory":True,"strings_to_formulas":False,"strings_to_urls":False}) as book:
        sheet=book.add_worksheet("Material")
        heading=book.add_format({"bold":True,"font_color":"#8E3F16","bg_color":"#FFF0E4"})
        decimal=book.add_format({"num_format":"0.000000"})
        sheet.set_column("A:A",44)
        sheet.set_column("B:B",38)
        sheet.write(0,0,name,heading)
        if reference:
            sheet.write(1,0,reference)
        for row,(key,names) in enumerate(metrics(result),3):
            sheet.write(row,0,names[language=="en"])
            sheet.write_number(row,1,result[key],decimal)
        if "holes" in result:
            points=book.add_worksheet("Drill holes")
            points.set_column("A:F",16)
            points.write_row(0,0,["No.","X (mm)","Y (mm)","Diameter (mm)","Length (mm)","Angle (°)"],heading)
            for i,hole in enumerate(result["holes"],1):
                d=hole["radius"]*2
                points.write_row(i,0,[i,hole["x"],hole["y"],d,d+hole["travel"],hole["angle"]],decimal)
    return sink.getvalue()


def vector(result):
    x0,y0,x1,y1=result["bounds"]
    gap=max(x1-x0,y1-y0)*.16
    span=max(x1-x0,y1-y0)
    width,height=x1-x0,y1-y0
    body=[]

    def profile(path,color):
        if path["type"]=="circle":
            tag=f'<circle cx="0" cy="0" r="{path["radius"]}"/>'
        elif path["type"]=="ellipse":
            tag=f'<ellipse cx="0" cy="0" rx="{path["width"]/2}" ry="{path["height"]/2}"/>'
        elif path["type"]=="rounded":
            w,h=path["width"],path["height"]
            tag=f'<rect x="{-w/2}" y="{-h/2}" width="{w}" height="{h}" rx="{path["radius"]}"/>'
        else:
            coords=" ".join(f"{x},{-y}" for x,y in path["points"])
            tag=f'<polygon points="{coords}"/>'
        body.append(f'<g stroke="{color}">{tag}</g>')

    profile(result["outline"],"#263440")
    if result["opening"]:
        profile(result["opening"],"#177185")
    if result["pcd"]:
        body.append(f'<circle cx="0" cy="0" r="{result["pcd"]/2}" stroke="#84919c" stroke-dasharray="{span*.02}"/>')
    for hole in result["holes"]:
        x,y,r,length=hole["x"],-hole["y"],hole["radius"],hole["travel"]
        if length:
            body.append(f'<rect x="{x-length/2-r}" y="{y-r}" width="{length+2*r}" height="{r*2}" rx="{r}" '
                        f'transform="rotate({-hole["angle"]} {x} {y})" stroke="#b04725"/>')
        else:
            body.append(f'<circle cx="{x}" cy="{y}" r="{r}" stroke="#b04725"/>')
    for a,b,c,d in [(x0,(-y0-y1)/2,x1,(-y0-y1)/2),((x0+x1)/2,-y1,(x0+x1)/2,-y0)]:
        body.append(f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}" stroke="#84919c" stroke-dasharray="{span*.02}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0-gap} {-y1-gap} {width+2*gap} {height+2*gap}" '
            f'fill="none" stroke-width="{span*.0025}">{"".join(body)}'
            f'<text x="{(x0+x1)/2}" y="{-y0+gap*.55}" fill="#263440" font-size="{span*.035}" '
            f'text-anchor="middle">{width:.3f} × {height:.3f} mm</text></svg>')


def report(name,result,language,reference=""):
    rows="".join(f"<tr><th>{x[language=='en']}</th><td>{result[k]:,.6f}</td></tr>" for k,x in metrics(result))
    geometry=vector(result) if "outline" in result else ""
    return f"""<!DOCTYPE html><html lang="{language}"><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<style>@page{{size:A4;margin:12mm}}body{{font:12pt 'Leelawadee UI',Tahoma,sans-serif;color:#263440}}
h1{{font-size:20pt;border-top:4px solid #df702f;padding-top:12px}}svg{{width:100%;max-height:340px}}
table{{width:100%;border-collapse:collapse}}th,td{{padding:4px 10px;border-bottom:1px solid #dfdbd8}}
th{{text-align:left}}td{{text-align:right}}</style>
<h1>{escape(name)}</h1><p>{escape(reference)}</p>{geometry}<table>{rows}</table></html>"""
