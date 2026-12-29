"""Geometry, engineering records and release regression fixtures."""
from io import BytesIO, StringIO
import json
import math
import re
from time import perf_counter
from unittest import TestCase
from uuid import uuid4

import ezdxf
import openpyxl
from pypdf import PdfReader

from backend import engineering, engineering_export, engineering_library


FLANGE=dict(shape="ring",unit="mm",outerDiameter=300,innerDiameter=200,thickness=5,
            material="galvanized",quantity=3,allowance=10,holeMode="pcd",holeCount=8,
            holeDiameter=10,pcd=250,edge=2)


class GeometryTests(TestCase):
    def test_ring_spacing_resolves_pcd_and_checks_clearance_in_every_unit(self):
        distance=650*math.sin(math.pi/14)
        for unit,scale in engineering.UNITS.items():
            params={**FLANGE,"unit":unit,"outerDiameter":700/scale,"innerDiameter":600/scale,
                    "thickness":5/scale,"holeDiameter":10/scale,"edge":2/scale,"holeCount":14,
                    "pcdMethod":"spacing","holeSpacing":distance/scale,"pcd":1}
            result=engineering.flange(params)
            self.assertAlmostEqual(result["pcd"],650)
            self.assertAlmostEqual(result["holeSpacing"],distance)
            holes=result["holes"]
            self.assertEqual(len(holes),14)
            for a,b in zip(holes,holes[1:]+holes[:1]):
                self.assertAlmostEqual(math.hypot(a["x"]-b["x"],a["y"]-b["y"]),distance)
            for values,message in [(dict(holeCount=1),"at least two"),(dict(holeSpacing=0),"hole spacing"),
                                   (dict(holeSpacing=601*math.sin(math.pi/14)/scale),"opening clearance"),
                                   (dict(holeSpacing=699*math.sin(math.pi/14)/scale),"outside edge clearance"),
                                   (dict(holeCount=96,holeSpacing=650*math.sin(math.pi/96)/scale,
                                         holeDiameter=22/scale),"overlap")]:
                with self.subTest(values=values,unit=unit),self.assertRaisesRegex(ValueError,message):
                    engineering.flange({**params,**values})

    def test_saved_spacing_design_has_a_canonical_pcd_for_older_readers(self):
        spacing=650*math.sin(math.pi/14)
        parameters={**FLANGE,"outerDiameter":700,"innerDiameter":600,"holeCount":14,
                    "pcdMethod":"spacing","holeSpacing":spacing,"pcd":260}
        prepared=engineering_library.prepare({"id":"qa-user","role":"standard"},
            {"kind":"project","name":"QA spacing","design":{"mode":"flange","parameters":parameters}})
        saved=json.loads(prepared[6])["parameters"]
        self.assertAlmostEqual(saved["pcd"],650)
        self.assertEqual(saved["holeSpacing"],spacing)
        self.assertEqual(parameters["pcd"],260)

    def test_pitch_offset_only_controls_rows(self):
        plate={**FLANGE,"shape":"rectangular","width":300,"length":200,"flangeWidth":60,
               "holeMode":"pitch","holeOffset":30,"pitch":90}
        holes=engineering.flange(plate)["holes"]
        self.assertEqual({h["x"] for h in holes},{-135,-45,45,135})
        self.assertEqual({h["y"] for h in holes},{70,-70})
        for values in (dict(pitch=99),dict(holeOffset=59),dict(holeCount=5),dict(holeOffset=100)):
            with self.assertRaises(ValueError):
                engineering.flange({**plate,**values})

    def test_radial_slots_match_independent_coordinate_checks(self):
        for count in (1,2,8,48,96):
            for length in (0,12,32,46):
                for pcd in (210,240,250,270,290):
                    params={**FLANGE,"holeCount":count,"pcd":pcd,"slotLength":length,"start":-37}
                    centres,_=engineering.hole_centres(params,1,())
                    custom={**params,"holeMode":"custom","holes":[dict(x=x,y=y,angle=a) for x,y,a in centres]}
                    try:
                        expected=engineering.flange(custom)
                    except ValueError:
                        with self.assertRaises(ValueError):
                            engineering.flange(params)
                    else:
                        result=engineering.flange(params)
                        self.assertEqual(result["holes"],expected["holes"])
                        self.assertEqual(result["net"],expected["net"])

    def test_ring_clearances_500_400(self):
        for unit,scale in engineering.UNITS.items():
            params={**FLANGE,"unit":unit,"outerDiameter":500/scale,"innerDiameter":400/scale,
                    "pcd":450/scale,"holeDiameter":10/scale,"edge":2/scale,"thickness":5/scale}
            ring=engineering.flange(params)
            self.assertEqual(len(ring["holes"]),8)
            for hole in ring["holes"]:
                self.assertAlmostEqual(math.hypot(hole["x"],hole["y"]),225)
            self.assertAlmostEqual(ring["net"],math.pi*(250**2-200**2-8*5**2)/1e6)
            for pcd in (260,414,486,500):
                with self.assertRaises(ValueError):
                    engineering.flange({**params,"pcd":pcd/scale})
            for slot in (46,50):
                with self.assertRaises(ValueError):
                    engineering.flange({**params,"slotLength":slot/scale})
            with self.assertRaisesRegex(ValueError,"overlap"):
                engineering.flange({**params,"holeCount":96,"holeDiameter":16/scale})

    def test_dimensions_and_coordinates(self):
        for unit,scale in engineering.UNITS.items():
            for shape,expected in (("endCap",.12),("branchDuct",math.pi*.4*2),("flexibleDuct",math.pi*.4*2)):
                dims={"w":400/scale,"h":300/scale,"d":400/scale,"l":2000/scale}
                self.assertAlmostEqual(engineering.area(dict(shape=shape,unit=unit,dimensions=dims))["gross"],expected)
        for invalid in (0,-1,False,None,float("nan")):
            with self.assertRaises(ValueError):
                engineering.area(dict(shape="rectangle",unit="mm",dimensions=dict(w=invalid,h=50)))
        with self.assertRaises(ValueError):
            engineering.flange({**FLANGE,"shape":"circular","innerDiameter":0,"flangeWidth":150,"holeMode":"none"})
        for x in (123,129):
            with self.assertRaises(ValueError):
                engineering.flange({**FLANGE,"holeMode":"custom","holes":[dict(x=120,y=0),dict(x=x,y=0)]})
        custom=engineering.flange({**FLANGE,"holeMode":"custom","holes":[dict(x=120,y=0),dict(x=-125,y=20)]})
        model=ezdxf.read(StringIO(engineering_export.drawing(custom).decode())).modelspace()
        self.assertEqual([(c.dxf.center.x,c.dxf.center.y) for c in model.query('CIRCLE[layer=="DRILL_HOLES"]')],
                         [(120,0),(-125,20)])
        pitched=engineering.flange({**FLANGE,"shape":"rectangular","width":300,"length":200,"flangeWidth":30,
                                    "holeMode":"pitch","pitch":50,"holeOffset":15})
        self.assertEqual({h["y"] for h in pitched["holes"]},{-85,85})
        self.assertEqual({h["x"] for h in pitched["holes"]},{-75,-25,25,75})

    def test_advanced_duct_shapes_and_rectangular_layout(self):
        oval=engineering.area(dict(shape="ovalDuct",unit="m",dimensions=dict(w=.5,h=.3,l=2),quantity=3,
                                    unitCost=120,sheetWidth=1,sheetLength=2,allowance=10))
        self.assertAlmostEqual(oval["gross"],(.4+math.pi*.3)*2)
        self.assertAlmostEqual(oval["sectionArea"],.2*.3+math.pi*.3**2/4)
        self.assertAlmostEqual(oval["ductVolume"],oval["sectionArea"]*2)
        self.assertAlmostEqual(oval["estimatedCost"],oval["gross"]*3.3*120)
        self.assertEqual(oval["minimumSheets"],math.ceil(oval["required"]/2))
        drawing=ezdxf.read(StringIO(engineering_export.drawing(engineering_export.developed_blank(oval)).decode()))
        self.assertEqual(drawing.units,4)
        blank=drawing.modelspace().query('LWPOLYLINE[layer=="OUTLINE"]')[0]
        self.assertAlmostEqual(max(p[0] for p in blank.get_points()),oval["blankWidth"])
        offset=engineering.area(dict(shape="offsetDuct",unit="m",dimensions=dict(w=.5,h=.3,l=2,dx=-.2,dy=.1)))
        self.assertAlmostEqual(offset['gross'],math.hypot(2,.1)+.6*math.hypot(2,.2))
        self.assertAlmostEqual(offset['ductVolume'],.3)
        with self.assertRaises(ValueError):engineering.area(dict(shape="endCap",unit="mm",dimensions=dict(w=5,h=5),sheetWidth=10))
        request=dict(unit="mm",sheetWidth=100,sheetLength=230,partWidth=90,partLength=40,quantity=11,gap=0,margin=5)
        self.assertEqual(engineering.nest(request)['perSheet'],5)
        rotated=engineering.nest({**request,"partWidth":80,"partLength":40,"rotate":True})
        self.assertGreater(rotated['utilization'],0)
        other=engineering.nest(dict(unit="mm",sheetWidth=120,sheetLength=90,partWidth=45,partLength=60,quantity=5,rotate=True))
        self.assertTrue(other['rotated'])
        self.assertEqual((other['perSheet'],other['sheets']),(4,2))
        with self.assertRaises(ValueError):engineering.nest({**request,"margin":51})

    def test_area_formulas_and_units(self):
        cases=(
            ("rectangle",{"w":2,"h":3},6),("wall",{"w":2,"h":3},6),
            ("sandwich",{"w":2,"h":3},6),("circle",{"d":2},math.pi),
            ("roundDuct",{"d":1,"l":2},math.tau),("rectangularDuct",{"w":2,"h":1,"l":3},18),
            ("tank",{"d":2,"l":1},4*math.pi),("insulation",{"d":1,"t":.5,"l":1},math.tau),
            ("rectangularInsulation",{"w":1,"h":2,"t":.25,"l":3},24),
            ("elbow",{"d":1,"r":2,"angle":90},math.pi**2),
            ("reducer",{"d":2,"d2":1,"l":2},1.5*math.pi*math.hypot(2,.5)),
            ("tee",{"d":2,"l":1,"d2":1,"l2":2},4*math.pi),
            ("transition",{"w":2,"h":1,"w2":2,"h2":1,"l":2},12),
            ("custom",{},6),
        )
        for shape,dims,expected in cases:
            with self.subTest(shape=shape):
                for unit,scale in engineering.UNITS.items():
                    values={k:v if k=="angle" else v*1000/scale for k,v in dims.items()}
                    points=[[x*1000/scale,y*1000/scale] for x,y in ((0,0),(2,0),(2,3),(0,3))]
                    part=engineering.area(dict(shape=shape,unit=unit,dimensions=values,outline=points,
                                               thickness=2/scale,quantity=3,cutout=.1,holesArea=.02,allowance=10))
                    self.assertAlmostEqual(part["gross"],expected)
                    self.assertAlmostEqual(part["required"],(expected-.12)*3.3)
                    self.assertAlmostEqual(part["totalWeight"],(expected-.12)*.002*7850*3)
                    self.assertAlmostEqual(part["totalVolume"],(expected-.12)*.002*3)

    def test_profiles_and_editable_lookup(self):
        for shape in engineering.SHAPES:
            data={**FLANGE,"shape":shape,"holeMode":"none","width":300,"length":280,"outerRadius":150,
                  "sides":6,"cornerRadius":10,"flangeWidth":20,"outline":[[-150,-90],[150,-90],[150,90],[-150,90]]}
            if shape=="blind":data.update(innerDiameter=0,flangeWidth=0)
            if shape=="oval":data["cornerRadius"]=0
            with self.subTest(shape=shape):
                self.assertGreater(engineering.flange(data)["net"],0)
        for data in (FLANGE,{**FLANGE,"slotLength":17}):
            flange=engineering.flange(data)
            self.assertEqual(len(flange["holes"]),8)
            self.assertAlmostEqual(flange["gross"],math.pi*.15**2)
            self.assertAlmostEqual(flange["holeArea"],8*(math.pi*.005**2+(.007*.01 if data.get("slotLength") else 0)))
            self.assertAlmostEqual(flange["volume"],flange["net"]*.005)
            book=ezdxf.read(StringIO(engineering_export.drawing(flange).decode()))
            self.assertFalse(book.audit().errors)
            self.assertEqual(book.units,4)
            model=book.modelspace()
            self.assertEqual(model.query('CIRCLE[layer=="OUTLINE"]')[0].dxf.radius,150)
            self.assertEqual(len(model.query("DIMENSION")),2)
            self.assertEqual(len(model.query('*[layer=="DRILL_HOLES"]')),8)
            self.assertTrue(set(engineering_export.LAYERS) <= {layer.dxf.name for layer in book.layers})

    def test_rejects_bad_geometry(self):
        for values in (dict(innerDiameter=300),dict(pcd=195),dict(pcd=298),dict(slotLength=7),
                       dict(holeDiameter=130),dict(holeMode="pitch",holeCount=3),
                       dict(shape="custom",outline=[[0,0],[100,100],[100,0],[0,100]])):
            with self.subTest(values=values),self.assertRaises(ValueError):
                engineering.flange({**FLANGE,**values})
        with self.assertRaises(ValueError):
            engineering.flange({**FLANGE,"holeMode":"custom","holes":[{"x":125,"y":0},{"x":126,"y":0}]})
        self.assertEqual(len(engineering.flange({**FLANGE,"outerDiameter":1600,"innerDiameter":400,
                         "holeCount":96,"pcd":1300,"slotLength":20})["holes"]),96)


def check_removal(user,other,admin,get,post,project):
    """Deleting hides a record everywhere, keeps its history and can be undone."""
    def listed(page,query):
        return [row["id"] for row in get(page,"engineering/library?size=100&"+query).json()["items"]]
    record=post(user,"engineering/library",{**project,"name":"QA Removal"}).json()
    ident,revisions=record["id"],"engineering/revisions/"+record["id"]
    change=lambda page,action,revision=1:post(page,"engineering/library",{"action":action,"id":ident,"revision":revision})
    assert change(other,"remove").status==403 and change(admin,"remove").status==403
    assert change(user,"remove",2).status==409
    assert post(user,"engineering/library",{"action":"purge","id":ident,"revision":1}).status==400
    assert change(user,"remove").ok and change(user,"remove").ok
    assert ident not in listed(user,"q=QA+Removal")
    assert listed(user,"filter=removed&q=QA+Removal")==[ident]
    assert ident not in listed(other,"filter=removed")
    assert get(user,revisions).status==403
    assert not get(user,"find?q=QA+Removal").json().get("area",{}).get("items")
    assert post(user,"engineering/library",{**project,"name":"QA Removal","id":ident,"revision":1}).status==409
    # The name is free again, and restoring beside its new holder numbers the old record.
    second=post(user,"engineering/library",{**project,"name":"QA Removal"})
    assert second.ok,second.text()
    assert change(user,"restore").ok
    names={row["id"]:row["name"] for row in get(user,"engineering/library?q=QA+Removal").json()["items"]}
    assert names[ident]=="QA Removal (2)" and names[second.json()["id"]]=="QA Removal",names
    assert [entry["revision"] for entry in get(user,revisions).json()["items"]]==[1]
    # Administrators may delete a company template; other accounts may not.
    shared=post(admin,"engineering/library",{**project,"name":"QA Shared","kind":"template","shared":True}).json()
    body={"action":"remove","id":shared["id"],"revision":shared["revision"]}
    assert post(user,"engineering/library",body).status==403
    assert post(admin,"engineering/library",body).ok
    assert shared["id"] not in listed(user,"q=QA+Shared")
    assert shared["id"] not in listed(user,"filter=removed")
    assert post(admin,"engineering/library",{**body,"action":"restore"}).ok
    assert shared["id"] in listed(user,"q=QA+Shared")
    user.locator("[data-view=area]").click()
    user.locator("[data-engineering-tab=library]").click()
    row=user.locator(".engineering-library tbody tr").filter(has_text="QA Removal (2)")
    # tests.browser accepts confirmation dialogs on every page.
    row.locator("button.danger-action").click()
    row.wait_for(state="detached")
    kind=user.locator(".engineering-library .list-controls select").first
    kind.select_option("removed")
    row.wait_for()
    row.locator("button").click()
    row.wait_for(state="detached")
    kind.select_option("all")
    row.wait_for()
    print("PASS engineering delete and restore: permissions, revision, reused name, history, search and screen",flush=True)


def exercise(user,admin,other,get,post,document):
    payload={"mode":"flange","parameters":FLANGE,"name":"QA Ring flange","reference":"CI&D-QA / 1","language":"en"}
    start=perf_counter()
    expected=post(user,"engineering/calculate",payload)
    assert expected.ok,expected.text()
    assert math.isclose(expected.json()["net"],engineering.flange(FLANGE)["net"])
    verify_drill_exports(user,post,payload)
    verify_spacing_project(user,get,post,payload)
    formats=("dxf","pdf","xlsx")
    if get(user,"engineering/capabilities").json()["dwg"]:
        formats+=("dwg",)
    for format in formats:
        response=post(user,"engineering/export",{**payload,"format":format})
        assert response.ok,(format,response.status,response.text()[:300] if not response.ok else "")
        if format=="dxf":
            cad=ezdxf.read(StringIO(response.body().decode()))
            assert cad.units==4 and not cad.audit().errors
        elif format=="dwg":
            assert response.body().startswith(b"AC1032")
        elif format=="pdf":
            pdf=PdfReader(BytesIO(response.body()))
            assert "QA Ring flange" in pdf.pages[0].extract_text()
            assert any("Total net volume" in page.extract_text() for page in pdf.pages)
        else:
            sheet=openpyxl.load_workbook(BytesIO(response.body()),data_only=True)
            assert sheet["Drill holes"].max_row==9
            material=dict((row[0],row[1]) for row in sheet["Material"].values if row[0] and row[1] is not None)
            assert math.isclose(material["Total net volume (m³)"],expected.json()["totalVolume"])
    outputs={item["action"] for item in get(admin,"audit?filter=engineering").json()["items"]}
    assert all("engineering.export."+format in outputs for format in formats)
    print("PASS verified engineering formats and export audit:",formats,flush=True)
    report={k:payload[k] for k in ("mode","parameters","reference")}
    project=dict(kind="project",name="QA Ring project",design=report)
    record=post(user,"engineering/library",project).json()
    assert record["revision"]==1
    assert post(user,"engineering/library",project).status==409
    assert post(other,"engineering/library",{**project,"id":record["id"],"revision":1}).status==403
    assert get(other,"engineering/library?filter=project&q=QA+Ring+project").json()["total"]==0
    update={**project,"id":record["id"],"revision":1,"design":{**report,"reference":"Revised reference"}}
    assert post(user,"engineering/library",update).json()["revision"]==2
    assert post(user,"engineering/library",update).status==409
    revisions=f'engineering/revisions/{record["id"]}'
    assert [entry["revision"] for entry in get(user,revisions).json()["items"]]==[2,1]
    assert get(other,revisions).status==403
    reopened=get(user,"engineering/library?filter=project&q=QA+Ring+project").json()["items"][0]
    assert reopened["design"]==update["design"]
    assert post(user,"engineering/library",{**project,"name":"QA Ring copy","design":reopened["design"]}).json()["id"]!=record["id"]
    assert post(user,"engineering/library",{**project,"kind":"template","shared":True}).status==403
    assert post(admin,"engineering/library",{**project,"kind":"template","shared":True}).ok
    assert get(user,"engineering/library?filter=template&q=QA+Ring+project").json()["total"]==1
    check_removal(user,other,admin,get,post,project)
    ident=str(uuid4())
    draft={**document,"docType":"quotation","quoteNo":"","archiveId":"","sourceId":"","companyId":"","signatureMode":"manual"}
    response=post(user,"drafts",dict(id=ident,revision=0,document=draft))
    assert response.ok,response.text()
    finalized={**draft,"_draftIssue":{"id":ident,"revision":1}}
    assert post(other,"documents",finalized).status==403
    key={"Idempotency-Key":str(uuid4())}
    issue=post(user,"documents",finalized,key)
    assert issue.status==201,issue.text()
    assert post(user,"documents",finalized,key).json()["id"]==issue.json()["id"]
    assert post(user,"documents",finalized).status==409
    issued=get(user,f"drafts?page=1&state=issued&q={ident}").json()
    assert issued["items"][0]["issuedDocument"]==issue.json()["id"]
    cutoff=draft["date"]
    documents=get(user,f"documents?page=1&from={cutoff}&to={cutoff}&filter=quotation&state=active&by=date").json()
    assert issue.json()["id"] in [row["id"] for row in documents["items"]]
    user.locator("[data-view=area]").click()
    user.locator("[data-engineering-tab=flange]").click()
    user.locator(".engineering-results dd").first.wait_for()
    user.locator(".engineering-results dd").filter(has_text=re.compile(r"[0-9]")).first.wait_for()
    assert user.locator(".engineering-grid canvas").is_visible()
    user.locator(".engineering-fields [name=outerDiameter]").fill("326")
    user.locator("[data-engineering-tab=area]").click()
    units=user.locator(".engineering-inputs label").filter(has_text=re.compile("Dimensions and thickness unit|หน่วยขนาดและความหนา")).locator("select")
    units.select_option("mm")
    user.locator(".engineering-fields [name=w]").fill("517")
    user.locator("[data-engineering-tab=flange]").click()
    assert user.locator(".engineering-fields [name=outerDiameter]").input_value()=="326"
    user.locator("[data-engineering-tab=area]").click()
    assert user.locator(".engineering-fields [name=w]").input_value()=="517"
    units.select_option("m")
    assert float(user.locator(".engineering-fields [name=w]").input_value())==.517
    user.locator("select[name=engineeringShape]").select_option("circle")
    assert float(user.locator(".engineering-fields [name=d]").input_value())==.4
    user.locator(".engineering-arrangement [data-symbol=undo]").click()
    assert float(user.locator(".engineering-fields [name=w]").input_value())==.517
    user.locator(".engineering-arrangement [data-symbol=redo]").click()
    assert float(user.locator(".engineering-fields [name=d]").input_value())==.4
    assert user.evaluate("JSON.parse(readLocal(engineeringDraftKey('area'))).raw.shape")=="circle"
    user.locator("[data-engineering-tab=flange]").click()
    canvas=user.locator(".engineering-grid canvas[data-validated]")
    canvas.wait_for()
    tools=user.locator(".engineering-drawing-tools")
    assert tools.locator("button").evaluate_all("""buttons=>new Set(buttons.map(b=>b.dataset.symbol)).size===buttons.length
        &&buttons.every(b=>b.title&&b.title===b.getAttribute('aria-label'))""")
    assert user.evaluate("""()=>{try{engineeringPairs('10,,20',true);return false}catch{return true}}""")
    assert tools.locator('[data-drawing-tool=snap]').is_disabled()
    assert tools.locator('[data-drawing-tool=holes]').is_disabled()
    user.locator("[data-engineering-tab=flange]").click()
    assert user.locator(".engineering-grid canvas[data-validated]").count()==1
    user.locator(".engineering-arrangement [aria-expanded=true]").click()
    assert user.locator(".engineering-inputs").is_hidden()
    user.locator(".engineering-arrangement [aria-expanded=false]").click()
    full=tools.locator("[data-symbol=fullscreen]")
    if full.is_enabled():
        full.click()
        user.wait_for_function("()=>!!document.fullscreenElement")
        full.click()
        user.wait_for_function("()=>!document.fullscreenElement")
    pattern=user.locator(".engineering-fields [name=holeMode]")
    pattern.select_option("pcd")
    check_ring(user)
    user.locator(".engineering-grid canvas[data-validated]").wait_for()
    holes=tools.locator("[data-drawing-tool=holes]")
    with_holes=canvas.evaluate("node=>node.toDataURL()")
    holes.click()
    assert canvas.evaluate("node=>node.toDataURL()")!=with_holes
    holes.click()
    pattern.select_option("none")
    canvas.wait_for()
    image=canvas.evaluate("node=>node.toDataURL()")
    user.locator("#themeToggle").click()
    user.wait_for_function("image=>document.querySelector('.engineering-grid canvas').toDataURL()!==image",arg=image)
    user.locator("#themeToggle").click()
    user.locator(".engineering-grid canvas").evaluate("node=>node.dispatchEvent(new Event('redraw'))")
    image=canvas.evaluate("node=>node.toDataURL()")
    for key in ("grid","dimensions","centre"):
        control=tools.locator(f"[data-drawing-tool={key}]")
        control.click()
        assert canvas.evaluate("node=>node.toDataURL()")!=image
        control.click()
    for symbol in ("zoomIn","zoomOut","fit"):
        tools.locator(f"[data-symbol={symbol}]").click()
    assert canvas.evaluate("node=>node.toDataURL()")==image
    canvas.press("+")
    assert canvas.evaluate("node=>node.toDataURL()")!=image
    canvas.press("ArrowRight")
    canvas.press("Home")
    assert canvas.evaluate("node=>node.toDataURL()") == image
    tilt=user.locator('[data-drawing-tool="isometric"]')
    tilt.click()
    assert tilt.get_attribute("aria-pressed")=="true" and canvas.evaluate("node=>node.toDataURL()")!=image
    assert tools.locator('[data-drawing-tool=measure]').is_disabled()
    tilt.click()
    user.locator('[data-drawing-tool="measure"]').click()
    tools.locator("[data-drawing-tool=snap]").click()
    assert tools.locator("[data-drawing-tool=snap]").get_attribute("aria-pressed")=="true"
    box=canvas.bounding_box()
    canvas.click(position={"x":box["width"]*.4,"y":box["height"]*.45})
    canvas.click(position={"x":box["width"]*.6,"y":box["height"]*.45})
    user.locator('.engineering-drawing p[role="status"]').filter(has_text=re.compile(r"\d+.* mm")).wait_for()
    tools.locator("[data-drawing-tool=pan]").click()
    assert tools.locator("[data-drawing-tool=snap]").is_disabled()
    reference=user.locator('.engineering-inputs input[maxlength="240"]')
    reference.fill("QA latest drawing reference")
    with user.expect_download() as exported:
        user.get_by_role("button",name="XLSX",exact=True).click()
    with open(exported.value.path(),"rb") as workbook:
        assert openpyxl.load_workbook(workbook,data_only=True)["Material"]["A2"].value=="QA latest drawing reference"
    name=user.locator('.engineering-inputs input[maxlength="160"]')
    name.fill("QA flange from UI")
    material=user.locator(".engineering-inputs>label select").nth(2)
    material.select_option("aluminum")
    canvas.wait_for()
    with user.expect_response(lambda r:r.url.endswith("/api/engineering/library") and r.request.method=="POST") as material_save:
        user.locator(".engineering-inputs>button").click()
    assert material_save.value.json()["design"]["density"]==2700
    actions=user.locator(".engineering-task-actions button")
    with user.expect_response(lambda r:r.url.endswith("/api/engineering/library") and r.request.method=="POST") as saved:
        actions.nth(0).click()
    assert saved.value.ok
    with user.expect_response(lambda r:r.url.endswith("/api/engineering/library") and r.request.method=="POST") as copied:
        actions.nth(2).click()
    assert copied.value.ok and copied.value.json()["id"]!=saved.value.json()["id"]
    assert copied.value.json()["name"].startswith("QA flange from UI ")
    from tests.visual import capture
    capture(user,"source-flange")
    user.set_viewport_size({"width":390,"height":800})
    assert user.evaluate("document.documentElement.scrollWidth<=innerWidth")
    size=canvas.bounding_box()
    assert abs(size["width"]/size["height"]-840/640)<.025
    capture(user,"source-flange-mobile")
    user.set_viewport_size({"width":1366,"height":860})
    actions.last.click()
    user.locator(".engineering-estimate .actions button.primary").click()
    user.locator("#workspace").wait_for(state="hidden")
    added=user.evaluate("data.items.at(-1)")
    assert added["name"]==copied.value.json()["name"] and added["unit"]=="m²"
    assert math.isclose(float(added["qty"]),round(math.pi*((.326/2)**2-(.220/2)**2),3))
    check_engineering_layout(user)
    print(f"PASS engineering exports, projects/templates, account isolation, BOQ transfer and draft issue filters ({perf_counter()-start:.2f}s including PDF)",flush=True)


def verify_drill_exports(user,post,payload):
    base={**FLANGE,"outerDiameter":500,"innerDiameter":400}
    for params,expected in [
        (dict(holeMode="pitch",pitch=50,holeOffset=25),[(x,y) for y in (-225,225) for x in (-75,-25,25,75)]),
        (dict(holeMode="custom",holes=[dict(x=225,y=0),dict(x=0,y=-225)]),[(225,0),(0,-225)])
    ]:
        job={**payload,"parameters":{**base,**params}}
        model=post(user,"engineering/calculate",job).json()
        assert [(p["x"],p["y"]) for p in model["holes"]]==expected
        book=post(user,"engineering/export",{**job,"format":"xlsx"})
        points=openpyxl.load_workbook(BytesIO(book.body()),data_only=True)["Drill holes"]
        assert [row[1:3] for row in list(points.values)[1:]]==expected
        drawing=post(user,"engineering/export",{**job,"format":"dxf"})
        cad=ezdxf.read(StringIO(drawing.body().decode())).modelspace()
        assert [(c.dxf.center.x,c.dxf.center.y) for c in cad.query('CIRCLE[layer=="DRILL_HOLES"]')]==expected
        invalid={**job,"parameters":{**job["parameters"],"holeDiameter":100}}
        assert post(user,"engineering/export",{**invalid,"format":"dxf"}).status==400
    print("PASS 500/400 Pitch and XY geometry matches XLSX and DXF; invalid export denied",flush=True)


def check_ring(page):
    from tests.visual import capture
    def field(key):
        return page.locator(f".engineering-fields [name={key}]")
    valid=page.locator(".engineering-grid canvas[data-validated]")
    field("outerDiameter").fill("500")
    field("innerDiameter").fill("400")
    valid.wait_for()
    assert field("pcd").input_value()=="450"
    assert "414 < PCD < 486" in page.locator(".pcd-guide").inner_text()
    field("pcd").fill("260")
    page.locator(".engineering-fields .engineering-status").wait_for()
    assert not valid.count() and page.locator(".engineering-task-actions button").first.is_disabled()
    field("outerDiameter").fill("510")
    assert field("pcd").input_value()=="260"
    field("outerDiameter").fill("500")
    page.locator(".pcd-guide button").click()
    valid.wait_for()
    assert field("pcd").input_value()=="450"
    page.locator(".engineering-arrangement [data-symbol=undo]").click()
    assert field("pcd").input_value()=="260"
    page.locator(".engineering-arrangement [data-symbol=redo]").click()
    valid.wait_for()
    assert field("pcd").input_value()=="450"
    page.locator(".pcd-guide").evaluate("node=>node.scrollIntoView({block:'center'})")
    capture(page,"ring-500")
    check_drilling(page)
    check_spacing_controls(page)
    for width in (390,911,1152,1366):
        page.set_viewport_size({"width":width,"height":860})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),width
        assert page.locator(".engineering-grid button:visible").evaluate_all(
            "buttons=>buttons.every(b=>b.scrollWidth<=b.clientWidth+1)"),width
    field("innerDiameter").fill("220")
    field("outerDiameter").fill("326")
    valid.wait_for()
    print("PASS 500/400 PCD 450, manual override, invalid drawing lock, undo, redo and responsive controls",flush=True)


def verify_spacing_project(user,get,post,payload):
    distance=650*math.sin(math.pi/14)
    params={**FLANGE,"outerDiameter":700,"innerDiameter":600,"holeCount":14,
            "pcdMethod":"spacing","holeSpacing":distance}
    job={**payload,"parameters":params}
    project={"kind":"project","name":"QA flange spacing", "design":{"mode":"flange","parameters":params}}
    assert post(user,"engineering/library",project).ok
    saved=get(user,"engineering/library?filter=project&q=QA+flange+spacing").json()["items"][0]
    assert saved["design"]["parameters"]["pcdMethod"]=="spacing"
    assert saved["design"]["parameters"]["holeSpacing"]==distance
    report=post(user,"engineering/export",{**job,"format":"xlsx"})
    assert report.ok
    book=openpyxl.load_workbook(BytesIO(report.body()),data_only=True)
    material={row[0]:row[1] for row in book["Material"].values if row[0] and row[1] is not None}
    assert math.isclose(material["Pitch circle diameter (mm)"],650)
    assert math.isclose(material["Adjacent hole centres (mm)"],distance)
    assert book["Drill holes"].max_row==15
    drawing=post(user,"engineering/export",{**job,"format":"dxf"})
    assert drawing.ok
    model=ezdxf.read(StringIO(drawing.body().decode())).modelspace()
    centres=[c.dxf.center for c in model.query('CIRCLE[layer=="DRILL_HOLES"]')]
    assert len(centres)==14 and math.isclose(centres[0].distance(centres[1]),distance)
    preview=post(user,"engineering/export",{**job,"format":"pdf"})
    assert preview.ok and "Adjacent hole centres" in " ".join(p.extract_text() for p in PdfReader(BytesIO(preview.body())).pages)
    print("PASS saved 700/600 flange spacing and matching DXF, PDF and Excel outputs",flush=True)


def check_spacing_controls(page):
    from playwright.sync_api import expect
    fields=page.locator(".engineering-fields")
    def field(key):
        return fields.locator(f"[name={key}]")
    valid=page.locator(".engineering-grid canvas[data-validated]")
    units=page.locator(".engineering-inputs label").filter(
        has_text=re.compile("Dimensions and thickness unit|หน่วยขนาดและความหนา")).locator("select")
    method,diameter,spacing=map(field,("pcdMethod","pcd","holeSpacing"))
    originals={key:field(key).input_value() for key in ("outerDiameter","innerDiameter","holeCount")}
    units.select_option("cm")
    field("outerDiameter").fill("70")
    field("innerDiameter").fill("60")
    field("holeCount").fill("14")
    page.locator(".pcd-guide button").click()
    valid.wait_for()
    assert diameter.input_value()=="65"
    assert math.isclose(float(spacing.input_value()),65*math.sin(math.pi/14))
    assert spacing.evaluate("node=>node.readOnly")
    method.select_option("spacing")
    assert diameter.evaluate("node=>node.readOnly")
    spacing.fill("15")
    valid.wait_for()
    assert math.isclose(float(diameter.input_value()),15/math.sin(math.pi/14))
    spacing.fill("18")
    expect(page.locator(".engineering-fields .engineering-status")).to_contain_text(re.compile("ขอบนอก|outside edge"))
    assert page.locator(".engineering-file-actions button").first.is_disabled()
    page.locator(".engineering-arrangement [data-symbol=undo]").click()
    valid.wait_for()
    assert spacing.input_value()=="15"
    page.locator("[data-engineering-tab=area]").click()
    page.locator("[data-engineering-tab=flange]").click()
    valid.wait_for()
    assert method.input_value()=="spacing" and spacing.input_value()=="15"
    units.select_option("mm")
    valid.wait_for()
    assert spacing.input_value()=="150"
    page.locator(".pcd-guide button").click()
    assert method.input_value()=="diameter" and diameter.input_value()=="650"
    for key,value in originals.items():
        field(key).fill(value)
    valid.wait_for()
    print("PASS switching flange inputs, unit conversion, undo, draft reload and invalid spacing lock",flush=True)


def check_drilling(page):
    from tests.visual import capture
    valid=page.locator(".engineering-grid canvas[data-validated]")
    pattern=page.locator("[name=holeMode]")
    holes=page.locator("textarea[name=holes]")
    pattern.select_option("pitch")
    valid.wait_for()
    assert page.input_value("[name=holeOffset]")=="25"
    page.fill("[name=pitch]","50")
    valid.wait_for()
    page.locator(".pitch-guide").evaluate("node=>node.scrollIntoView({block:'center'})")
    capture(page,"pitch-500")
    page.fill("[name=holeCount]","7")
    page.locator(".engineering-fields .engineering-status").wait_for()
    assert not valid.count()
    page.fill("[name=holeCount]","8")
    valid.wait_for()
    pattern.select_option("custom")
    valid.wait_for()
    assert len(holes.input_value().splitlines())==8
    holes.fill("225, 0\n-225, 0\n0, 225, 90\n0, -225")
    valid.wait_for()
    assert "4 ×" in page.locator(".drawing-summary").inner_text()
    holes.evaluate("node=>node.scrollIntoView({block:'center'})")
    capture(page,"coordinates-500")
    for invalid in ("0,0","220,0\n221,0","10,,20"):
        holes.fill(invalid)
        page.locator(".engineering-fields .engineering-status").wait_for()
        assert not valid.count() and page.locator(".engineering-file-actions button").first.is_disabled()
    holes.fill("225,0\n-225,0")
    valid.wait_for()
    pattern.select_option("pitch")
    valid.wait_for()
    assert page.input_value("[name=pitch]")=="50"
    pattern.select_option("pcd")
    valid.wait_for()
    print("PASS Pitch and custom XY, editable coordinates, invalid geometry blocked, PCD retained",flush=True)


def check_drawing_details(page):
    """The drawing lists its own sizes and every hole centre under the canvas."""
    page.locator("[data-engineering-tab=flange]").click()
    page.locator(".engineering-grid canvas[data-validated]").wait_for()
    page.select_option("[name=holeMode]","pcd")
    data=page.locator(".drawing-data")
    data.locator("tbody tr").first.wait_for()
    text=data.inner_text()
    holes=data.locator("tbody tr").count()
    assert "PCD" in text and " × Ø " in text and holes>1,text
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")


def check_engineering_layout(page,prefix="source"):
    from tests.visual import capture, check_icons
    previous=page.locator("body").get_attribute("data-button-mode")
    page.locator("[data-view=area]").click()
    page.locator("[data-engineering-tab=area]").click()
    page.evaluate("document.body.dataset.buttonMode='icon'")
    page.locator(".engineering-grid canvas[data-validated]").wait_for()
    page.locator(".engineering-task-actions button[data-symbol]").last.wait_for()
    check_icons(page)
    assert page.locator(".engineering-task-actions button").evaluate_all("""buttons=>buttons.length===5&&buttons.every(button=>{
        const label=button.querySelector('span');
        return button.getAttribute('aria-label')&&parseFloat(getComputedStyle(label).fontSize)===0&&
            getComputedStyle(button,'::before').display!=='none'&&button.offsetWidth>=42;
    })""")
    assert page.locator(".engineering-inputs>button[data-symbol]").evaluate("node=>getComputedStyle(node).fontSize==='0px'")
    page.locator(".engineering-task-actions").scroll_into_view_if_needed()
    capture(page,prefix+"-engineering-action-icons")
    check_drawing_details(page)
    page.locator("[data-engineering-tab=library]").click()
    library=page.locator(".engineering-library")
    search=library.locator('input[type="search"]')
    search.fill("QA-does-not-match-72af8cb4")
    empty=library.locator(".engineering-library-empty")
    empty.wait_for()
    assert empty.get_attribute("colspan")=="5"
    assert empty.evaluate("node=>getComputedStyle(node).textAlign==='center'&&node.offsetWidth>=node.closest('table').clientWidth-2")
    assert not library.locator(".page-numbers").is_visible()
    capture(page,prefix+"-engineering-library-empty")
    page.set_viewport_size({"width":390,"height":800})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    search.fill("QA Ring project")
    library.get_by_text("QA Ring project",exact=True).first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert library.locator(".table-scroll").evaluate("node=>node.scrollWidth>node.clientWidth")
    page.set_viewport_size({"width":1366,"height":860})
    capture(page,prefix+"-engineering-library-records")
    library.locator('tbody [data-symbol="history"]').first.click()
    page.locator("dialog[open] tbody tr").first.wait_for()
    page.keyboard.press("Escape")
    page.locator('[data-engineering-tab="nest"]').click()
    page.locator(".engineering-nesting button.primary").click()
    page.locator(".engineering-nesting canvas").wait_for()
    assert page.locator(".engineering-nesting dd").count()==4
    nest=page.locator(".engineering-nesting")
    width=float(nest.locator("input").first.input_value())
    nest.locator("select").select_option("cm")
    assert not nest.locator("canvas").is_visible()
    assert math.isclose(float(nest.locator("input").first.input_value()),width/10)
    nest.locator("select").select_option("mm")
    nest.locator("button.primary").click()
    nest.locator("canvas").wait_for()
    capture(page,prefix+"-engineering-sheet-layout")
    page.evaluate("mode=>{document.body.dataset.buttonMode=mode}",previous)
    page.locator("#workspaceClose").click()
    print("PASS engineering action labels in icon mode and populated/empty library layout",flush=True)
