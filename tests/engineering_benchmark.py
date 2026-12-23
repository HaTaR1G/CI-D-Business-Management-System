"""Repeatable measurements for the same geometry and DXF across source versions."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter, process_time
import tracemalloc
from types import ModuleType
from zipfile import ZipFile

from backend import engineering, engineering_export


def measure(run, loops):
    run()
    durations, cpu = [], []
    for _ in range(loops):
        start, start_cpu = perf_counter(), process_time()
        run()
        durations.append((perf_counter()-start)*1000)
        cpu.append((process_time()-start_cpu)*1000)
    tracemalloc.start()
    run()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {"median_ms": round(median(durations), 3), "mean_cpu_ms": round(sum(cpu)/loops, 3),
            "python_peak_kib": round(peak/1024, 1)}


def example_flange():
    return dict(shape="ring",unit="mm",outerDiameter=1800,innerDiameter=1000,thickness=5,
                holeMode="pcd",holeCount=96,holeDiameter=12,pcd=1400,slotLength=22,edge=2)


def benchmark(engine):
    area = {"shape":"transition","unit":"mm","dimensions":{"w":300,"h":220,"w2":200,"h2":170,"l":600}}
    flange = example_flange()
    shape=engine.flange(flange)
    return {"transition":measure(lambda:engine.area(area),20000),
            "ring_96_slots":measure(lambda:engine.flange(flange),45),
            "dxf_96_slots":measure(lambda:engineering_export.drawing(shape),20),
            "net_m2":shape["net"],"slots":len(shape["holes"])}


def database_samples(baseline):
    """Compare on the isolated restore, excluding network, authentication and commit time."""
    from backend import database, employees, engineering_library, pagination
    from unittest.mock import patch
    from uuid import uuid4
    if database.CONFIG.name!="test.json" or not database.CONFIG.parent.name.startswith("cid-restore-"):
        raise RuntimeError("Requires a disposable restore")
    previous=ModuleType("backend.previous_engineering")
    directory=ModuleType("backend.previous_employees")
    directory.__package__="backend"
    with ZipFile(baseline) as files:
        for module,name in ((previous,"engineering"),(directory,"employees")):
            exec(compile(files.read(f"backend/{name}.py"),f"baseline/{name}.py","exec"),module.__dict__)
        if files.read("backend/engineering_library.py")!=Path("backend/engineering_library.py").read_bytes():
            raise RuntimeError("Library SQL differs from baseline")
    with database.mysql(database.settings()) as conn,conn.cursor() as cur:
        cur.execute("SELECT @@datadir")
        assert Path(cur.fetchone()[0]).resolve()==database.CONFIG.parent.resolve()/"data"
        cur.execute("SELECT id FROM app_identities ORDER BY id LIMIT 1")
        user=dict(id=cur.fetchone()[0],role="standard")
        page=pagination.Page("filter=project&q=Timing")
        def save():
            doc=dict(kind="project",name="Timing "+str(uuid4()),design=dict(mode="flange",parameters=example_flange()))
            return engineering_library.save(cur,True,engineering_library.prepare(user,doc))
        def load():
            return engineering_library.directory(cur,True,user,page)
        for label,engine,staff in (("before",previous,directory),("after",engineering,employees)):
            with patch.object(engineering_library,"engineering",engine):
                saved=measure(save,24)
                assert load()["total"]>=26
                print(label,"save",saved,"load",measure(load,24),"directory",
                      measure(lambda:staff.directory(cur,True,pagination.Page("sort=asc")),24),flush=True)
            conn.rollback()


def preview_samples(sources):
    from playwright.sync_api import sync_playwright
    from backend.server import find_browser

    result=engineering.flange(example_flange())
    measurement="""result=>{
        const canvas=document.querySelector('canvas');
        const draw=makeDrawing(canvas,document.querySelector('div'),()=>result,()=>({flange:true}));
        const context=canvas.getContext('2d');
        const paint=()=>{draw();context.getImageData(400,300,1,1)};
        for(let n=0;n<20;n++)paint();
        return Array.from({length:30},()=>{
            const start=performance.now();
            for(let n=0;n<8;n++)paint();
            return (performance.now()-start)/8;
        });
    }"""
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(executable_path=str(find_browser()))
        for title,script in sources.items():
            page=browser.new_page()
            page.set_content('<canvas width="840" height="640"></canvas><div></div>')
            page.add_script_tag(content="""const language='en',areaShapes={wall:{}},areaDimensions={};
                const customerHeading=(tag,text,parent)=>parent.appendChild(document.createElement(tag));
                const wording=(th,en)=>en,label=wording,action=()=>document.createElement('button');""")
            page.add_script_tag(content=script)
            yield title,round(median(page.evaluate(measurement,result)),3)
            page.close()
        browser.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline",type=Path,help="ZIP containing the baseline source")
    parser.add_argument("--preview",action="store_true",help="Also benchmark rendering on the installed browser")
    args=parser.parse_args()
    current_js=Path(__file__).resolve().parents[1]/"frontend"/"engineering.js"
    scripts={}
    results={}
    if args.baseline:
        previous=ModuleType("previous_engineering")
        with ZipFile(args.baseline) as source:
            exec(compile(source.read("backend/engineering.py"),"baseline/engineering.py","exec"),previous.__dict__)
            scripts["before"]=source.read("frontend/engineering.js").decode("utf-8-sig")
        results["before"]=benchmark(previous)
    results["after"]=benchmark(engineering)
    if args.baseline:
        assert results["before"]["net_m2"]==results["after"]["net_m2"]
        assert results["before"]["slots"]==results["after"]["slots"]
    if args.preview:
        scripts["after"]=current_js.read_text("utf-8-sig")
        for title,timing in preview_samples(scripts):
            results[title]["preview_96_slots_median_ms"]=timing
    print(json.dumps(results,indent=2))


if __name__=="__main__":
    main()
