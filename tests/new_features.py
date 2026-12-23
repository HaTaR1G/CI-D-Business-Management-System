"""Checks for paging, recycle permissions, delivery documents and area calculations."""
import io
import os
from pathlib import Path

import openpyxl
from pypdf import PdfReader


def dashboard(user,ceo,admin,get):
    totals=[]
    for page in (user,ceo,admin):
        old=[get(page,path+"?page=1&size=10") for path in ("documents","drafts","customers")]
        documents,drafts,customers=(response.json() for response in old)
        summary=get(page,"dashboard")
        result=summary.json()
        assert [result[key] for key in ("documentCount","draftCount","customerCount")]==[
            item["total"] for item in (documents,drafts,customers)]
        assert result["recentDocuments"]==[{k:doc[k] for k in ("id","title","kind","state","reason")}
                                           for doc in documents["items"][:8]]
        totals.append(result["draftCount"])
    assert totals[0]<totals[1]==totals[2],totals
    before=sum(len(response.body()) for response in old)
    after=len(summary.body())
    assert 0<after<before
    with admin.expect_request(lambda req:req.url.endswith("/api/dashboard")):
        admin.locator("[data-view=dashboard]").click()
    admin.locator(".metrics strong").last.wait_for()
    assert admin.locator(".metrics strong").all_text_contents()==[
        str(result[key]) for key in ("documentCount","draftCount","customerCount")]
    assert admin.evaluate("""async()=>{
        const original=window.fetch,existing=companySettings;
        let requestCount=0,finish;
        try{
            window.fetch=()=>{requestCount++;return new Promise(resolve=>{finish=resolve})};
            const first=fetchDocumentSettings(),second=fetchDocumentSettings();
            const saved={...existing,nameTh:'QA saved while loading'};
            companySettings=saved;
            finish(new Response(JSON.stringify(existing)));
            const result=await Promise.all([first,second]);
            return requestCount===1&&result.every(changed=>!changed)&&companySettings===saved;
        }finally{window.fetch=original;companySettings=existing}
    }""")
    print(f"PASS dashboard scope for all roles, 3 requests to 1, response {before} to {after} bytes; settings request coalescing",flush=True)


def cancel_search(browser):
    page=browser.new_page()
    try:
        page.set_content('<div id="controls"></div><div id="footer"></div><input type="search">')
        page.add_script_tag(content="""const wording=(th,en)=>en;
            const localize=(node,label)=>{node.textContent=Array.isArray(label)?label[1]:label;return node};
            function action(label,fn,parent){const node=localize(document.createElement('button'),label);parent.append(node);return node}""")
        page.add_script_tag(path=str(Path(__file__).resolve().parents[1]/"frontend/pagination.js"))
        assert page.evaluate("""async()=>{
            const search=document.querySelector('input');let started=0,aborted=0,errors=0,items;
            const load=pagedList({controls:document.querySelector('#controls'),footer:document.querySelector('#footer'),search,
              request:(query,signal)=>{started++;return new Promise((resolve,reject)=>{
                signal.addEventListener('abort',()=>{aborted++;reject(signal.reason)},{once:true});
                if(new URLSearchParams(query).get('q')==='latest')resolve({total:1,page:1,size:20,items:['latest']});
              })},draw:rows=>{items=rows},onError:()=>{errors++}});
            const old=load();search.value='latest';search.dispatchEvent(new Event('input'));
            await old;await load(1);
            return started===2&&aborted===1&&errors===0&&items.join()==='latest';
        }""")
    finally:
        page.close()
    print("PASS replaced search aborts stale requests and displays only the current results",flush=True)


def exercise(user,ceo,admin,get,post,document):
    first=get(user,"documents?page=1&size=10&sort=asc").json()
    second=get(user,"documents?page=2&size=10&sort=asc").json()
    assert first["total"]==second["total"]>10
    assert len(first["items"])==10 and second["page"]==2
    assert {row["id"] for row in first["items"]}.isdisjoint(row["id"] for row in second["items"])
    assert get(user,"documents?page=1&size=1000").status==400
    assert get(user,"documents?page=1&filter=invalid").status==400
    assert get(ceo,"users?page=1").status==403
    assert get(user,"recycle-bin?page=1").status==403
    assert get(ceo,"recycle-bin?page=1&filter=document").ok
    assert get(admin,"users?page=1&filter=ceo").json()["total"]==1
    assert get(user,"drafts?page=1&q=missing%21%25").json()["total"]==0
    user.locator("[data-view=history]").click()
    user.locator("#archiveFilters label").filter(has_text="รายการต่อหน้า").locator("select").select_option("10")
    user.locator("#archivePages [aria-current=page]").wait_for()
    with user.expect_response(lambda res:"/api/documents?page=2" in res.url):
        user.locator("#archivePages").get_by_role("button",name="2",exact=True).click()
    assert user.locator("#archivePages [aria-current=page]").inner_text()=="2"

    mode="both" if user.locator("body").get_attribute("data-button-mode")=="icon" else "icon"
    ceo_mode=get(ceo,"me").json()["buttonMode"]
    user.locator("#buttonMode summary").click()
    with user.expect_response(lambda res:res.url.endswith("/api/preferences")) as saved:
        user.locator(f"#buttonMode button[value={mode}]").click()
    assert saved.value.ok
    assert user.locator("body").get_attribute("data-button-mode")==mode
    assert get(user,"me").json()["buttonMode"]==mode and get(ceo,"me").json()["buttonMode"]==ceo_mode

    source={**document,"docType":"quotation","quoteNo":"QA-DELIVERY-SOURCE","archiveId":"","sourceId":"",
            "signatureMode":"manual","companyId":""}
    saved_quote=post(user,"documents",source)
    assert saved_quote.status==201,saved_quote.text()
    tax=post(user,"documents",{**source,"docType":"tax","quoteNo":"QA-DELIVERY-TAX"})
    assert tax.status==201,tax.text()
    item={**source["items"][0],"quotationRef":"QA-DELIVERY-SOURCE","taxRef":"QA-DELIVERY-TAX","qty":"1"}
    delivery={**source,"docType":"workDelivery","quoteNo":"","deliveryDept":"QA Engineering",
              "deliveryReceiver":"QA Receiver","deliveredOn":"2026-12-09","receivedOn":"2026-12-10",
              "deliveryDetails":"QA Delivery description","sourceId":str(saved_quote.json()["id"]),"items":[item]}
    issued=post(user,"documents",delivery)
    assert issued.status==201,issued.text()
    issued=issued.json()
    assert issued["quoteNo"].startswith("WD-")
    delivery=issued["document"]
    assert get(user,"documents?page=1&filter=workDelivery&q=not-a-number").json()["total"]==0
    result=get(user,"documents?page=1&filter=workDelivery&q="+issued["quoteNo"]).json()
    assert result["items"][0]["id"]==issued["id"]
    revision=post(user,"documents",{**delivery,"archiveId":str(issued["id"])})
    assert revision.status==201 and revision.json()["quoteNo"].endswith("-R1")
    assert get(user,"documents/"+str(issued["id"])).json()["items"][0]["taxRef"]=="QA-DELIVERY-TAX"

    long_form={**delivery,"items":[{**item,"name":f"Delivered work item {n:02d}"} for n in range(36)]}
    job=dict(document=long_form,language="en",orientation="landscape",internal=False,
             title="Work Delivery Note",details="QA Engineering",footer="",issuer="Issuer")
    pdf=post(user,"pdf",{**job,"intent":"print"})
    assert pdf.ok,pdf.text()[:220] if not pdf.ok else ""
    pages=PdfReader(io.BytesIO(pdf.body())).pages
    assert len(pages)>1
    text=" ".join(page.extract_text() for page in pages)
    assert "Delivered work item 35" in text and "QA Delivery description" in text
    assert "QA Receiver" in text and "QA-DELIVERY-TAX" in text and "Page " in text
    assert sum("Delivered by" in page.extract_text() for page in pages)==1
    book=openpyxl.load_workbook(io.BytesIO(post(user,"excel",job).body()),data_only=True)
    cells=[cell.value for row in book.worksheets[0] for cell in row]
    assert all(value in cells for value in ("Quotation no.","Tax invoice no.","QA-DELIVERY-TAX","Delivered work item 35"))
    assert any("QA Receiver" in str(value) and "2026-12-10" in str(value) for value in cells)
    if os.environ.get("BOQ_QA_VISUAL"):
        (Path(os.environ["BOQ_QA_VISUAL"])/"delivery-multipage.pdf").write_bytes(pdf.body())

    def state(ident,action):
        return post(user,"lifecycle",dict(entity="document",id=ident,action=action))

    unused=post(user,"documents",{**source,"quoteNo":"QA-EMPTY-UNUSED"}).json()
    assert state(unused["id"],"delete").ok and state(saved_quote.json()["id"],"delete").ok
    entries=[entry for entry in get(ceo,"recycle-bin?page=1&filter=document").json()["items"]
             if entry["id"] in (unused["id"],saved_quote.json()["id"])]
    assert len(entries)==2
    assert post(user,"lifecycle/batch",dict(action="empty",items=entries)).status==403
    empty=post(ceo,"lifecycle/batch",dict(action="empty",items=entries))
    assert empty.ok,empty.text()
    assert empty.json()["changed"]==1 and empty.json()["skipped"][0]["id"]==saved_quote.json()["id"]
    protected=next(entry for entry in entries if entry["id"]==saved_quote.json()["id"])
    assert post(ceo,"lifecycle/batch",dict(action="restore",items=[protected])).json()["changed"]==1
    by_number=post(user,"documents",{**source,"quoteNo":"QA-REF-NUMBER-ONLY"}).json()
    typed={**delivery,"quoteNo":"","sourceId":"","items":[{**item,"quotationRef":"qa-ref-number-only"}]}
    assert post(user,"documents",typed).status==201 and state(by_number["id"],"delete").ok
    assert post(ceo,"lifecycle",dict(entity="document",id=by_number["id"],action="purge")).status==409
    assert any(event["actorId"] and event["action"]=="recycle.empty" for event in get(admin,"audit").json())
    print("PASS server-side paging, per-account button mode, delivery revision and PDF/Excel print, CEO bulk rights",flush=True)

    user.locator("[data-view=quotation]").click()
    user.locator("[data-view=area]").click()
    panel=user.locator(".engineering-grid")
    panel.get_by_label("ประเภทชิ้นงาน").select_option("rectangle")
    panel.get_by_label("หน่วยขนาดและความหนา").select_option("cm")
    panel.get_by_label("w · ความกว้าง").fill("200")
    panel.get_by_label("h · ความสูง").fill("100")
    panel.get_by_label("จำนวนชิ้น").fill("2")
    panel.get_by_label("เผื่อวัสดุ (%)").fill("10")
    panel.get_by_role("textbox",name="ชื่อชิ้นงาน",exact=True).fill("Area QA 4.4")
    panel.get_by_role("button",name="เพิ่มในรายการคำนวณ").click()
    user.locator("#workspace").get_by_role("button",name="ส่งไป BOQ").click()
    assert user.evaluate("data.items.at(-1).qty")=="4.400"
    assert user.evaluate("data.items.at(-1).unit")=="m²"


def area_units(browser):
    page=browser.new_page()
    try:
        page.add_script_tag(path=str(Path(__file__).resolve().parents[1]/"frontend/area.js"))
        cases=[
            ["rectangle","mm",{"w":2000,"h":1000},2],
            ["circle","cm",{"d":200},3.141592653589793],
            ["roundDuct","mm",{"d":500,"l":2000},3.141592653589793],
            ["rectangularDuct","cm",{"w":60,"h":40,"l":200},4],
            ["tank","m",{"d":2,"l":3},25.132741228718345],
            ["wall","m",{"w":5,"h":3},15],
            ["insulation","cm",{"d":40,"t":5,"l":200},3.141592653589793],
            ["rectangularInsulation","cm",{"w":60,"h":40,"t":5,"l":200},4.8],
        ]
        for kind,unit,dimensions,expected in cases:
            result=page.evaluate("args=>calculateArea(...args,3,10)",[kind,unit,dimensions])
            assert abs(result["perPiece"]-expected)<1e-10
            assert abs(result["net"]-expected*3)<1e-10 and abs(result["total"]-expected*3.3)<1e-10
        assert page.evaluate("""() => {
          try { calculateArea('wall','mm',{w:0,h:2000},2,0); return false }
          catch (error) { return error instanceof RangeError }
        }""")
    finally:
        page.close()
    print("PASS eight area formulas, mm/cm/m, quantities, allowance and invalid inputs",flush=True)
