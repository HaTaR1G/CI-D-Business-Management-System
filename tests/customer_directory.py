"""Customer directory regression on the disposable MySQL test instance."""
import os
import json
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

from backend import server


def exercise(user,ceo,admin,other,get,post):
    name = "QA Directory Company"
    thai = "บริษัท ทดสอบสองภาษา จำกัด"
    combined = f"{thai} ({name})"
    user.locator("[data-view=customers]").click()
    user.locator("#customerSearch").wait_for()
    user.get_by_role("button",name="เพิ่มลูกค้า",exact=True).click()
    dialog = user.locator(".customer-dialog")
    dialog.locator("[name=customerTh]").fill(thai)
    dialog.locator("[name=customerEn]").fill(name)
    if os.environ.get("BOQ_QA_VISUAL"):
        dialog.screenshot(path=str(Path(os.environ["BOQ_QA_VISUAL"])/"customer-names-th.png"))
    for key,value in {"address":"98 QA Lane","taxId":"0123456789012","branch":"QA Branch",
                      "contact":"020000000","vendor":"QA-V01","email":"office@example.test","notes":"Office notes"}.items():
        dialog.locator(f"[name={key}]").first.fill(value)
    for index,person in enumerate([
        ("QA Accounts","Accounts","020000001","accounts@example.test"),
        ("QA Site","Engineer","020000002","site@example.test"),
    ]):
        dialog.get_by_role("button",name="เพิ่มผู้ติดต่อ",exact=True).click()
        contact = dialog.locator(".customer-contacts fieldset").nth(index)
        for field,value in zip(("name","position","phone","email"),person):
            contact.locator(f"[name={field}]").fill(value)
    dialog.locator(".language-switch summary").click()
    dialog.locator("[data-language=en]").click()
    assert dialog.locator("h2").inner_text()=="Add customer"
    assert dialog.locator("[name=customerTh]").input_value()==thai
    assert dialog.locator("[name=customerEn]").input_value()==name
    if os.environ.get("BOQ_QA_VISUAL"):
        dialog.evaluate("node=>node.scrollTop=0")
        dialog.screenshot(path=str(Path(os.environ["BOQ_QA_VISUAL"])/"customer-names.png"))
    assert dialog.locator("fieldset [name=name]").last.input_value()=="QA Site"
    assert user.locator("#languageSwitch summary img").get_attribute("src")=="/assets/flag-gb.svg"
    with user.expect_response(lambda res:res.url.endswith("/customers") and res.request.method=="POST") as saved:
        dialog.get_by_role("button",name="Save customer",exact=True).click()
    assert saved.value.ok,saved.value.text()
    profile = saved.value.json()
    ident = profile["id"]
    assert len(profile["contacts"])==2
    user.locator("#customerSearch").fill("site@example.test")
    user.get_by_role("button",name=combined,exact=True).wait_for()
    with user.expect_response(lambda r:"/customers?" in r.url and "site%40example.test" in r.url):
        user.locator("#refreshData").click()
    assert user.input_value("#customerSearch")=="site@example.test"
    user.get_by_role("button",name=combined,exact=True).click()
    assert dialog.locator("h2").inner_text()=="Customer details"
    dialog.locator("tbody").first.get_by_text("QA Site").wait_for()
    dialog.get_by_role("button",name="Close",exact=True).click()

    for page in (user,ceo,admin,other):
        assert any(row["id"]==ident for row in get(page,"customers").json())
        assert page.locator("[data-view=customers]").count()==1
    profile_fields = {k:v for k,v in profile.items() if k not in ("id","state","revision","customerTh","customerEn")}
    assert post(other,"customers",dict(action="save",profile={**profile_fields,"customer":"  ＱＡ Directory  Company "})).status==409
    assert post(other,"customers",dict(action="save",profile={**profile_fields,"email":"invalid"})).status==400
    assert post(other,"customers",dict(action="delete",id=ident,revision=1)).status==403
    assert post(ceo,"customers",dict(action="delete",id=ident,revision=1)).status==403
    for page in (other,ceo,admin):
        extra = post(page,"customers",dict(action="save",profile=dict(customer=f"QA Prospect {get(page,'me').json()['role']}")))
        assert extra.ok,extra.text()
        prospect=extra.json()
        assert get(page,"me").json()["canChangeCustomerStatus"]
        change=dict(action="suspend",id=prospect["id"],revision=1)
        assert post(page,"customers",{**change,"profile":{}}).status==400
        assert post(page,"customers",change).json()["state"]=="suspended"
        assert post(page,"customers",change).status==409
        assert post(page,"customers",{**change,"action":"reactivate","revision":2}).json()["state"]=="active"
    cookies=["; ".join(c["name"]+"="+c["value"] for c in page.context.cookies()) for page in (other,ceo)]
    def race(cookie):
        conn=HTTPConnection("127.0.0.1",server.PORT,timeout=10)
        try:
            conn.request("POST","/api/customers",json.dumps({**change,"revision":3}),{"Content-Type":"application/json","Cookie":cookie})
            result=conn.getresponse();result.read()
            return result.status
        finally:
            conn.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(race,cookies))==[200,409]
    assert get(admin,"customers/"+prospect["id"]).json()["customer"]["revision"]==4
    assert post(admin,"customers",dict(action="delete",id=prospect["id"],revision=4)).ok
    assert get(admin,"customers/"+prospect["id"]).status==404

    ids=[]
    for kind in [k for k in server.DOC_TYPES if k!="purchaseOrder"]:
        user.locator(f"[data-view={kind}]").click()
        user.locator("#companyList").select_option(ident)
        user.locator("#companyContact").select_option("1")
        assert user.input_value("#customer")==name
        user.locator("#languageSwitch summary").click()
        user.locator("#languageSwitch [data-language=th]").click()
        assert user.input_value("#customer")==thai
        if not ids:
            with user.expect_response(lambda r:r.url.endswith("/companies")):
                user.locator("#refreshData").click()
            assert user.input_value("#customer")==thai
        user.locator("#languageSwitch summary").click()
        user.locator("#languageSwitch [data-language=en]").click()
        assert user.input_value("#customer")==name
        assert user.input_value("#address")=="98 QA Lane"
        doc=user.evaluate("""()=>({...data,items:[],discount:'',quoteNo:'',archiveId:'',sourceId:'',project:'QA Customer Project'})""")
        assert doc["recipient"]=="QA Site" and doc["customerEmail"]=="site@example.test"
        assert doc["contact"]=="020000002" and doc["vendor"]=="QA-V01" and doc["taxId"]=="0123456789012"
        result=post(user,"documents",doc)
        assert result.status==201,(kind,result.text())
        ids.append(result.json()["id"])
    archived=get(user,f"documents/{ids[0]}").json()
    assert archived["companyId"]==ident
    assert archived["customerEn"]==name and archived["customerTh"]==thai
    from io import BytesIO
    from openpyxl import load_workbook
    from pypdf import PdfReader
    job=dict(document={**archived,"archiveId":str(ids[0])},language="th",
             orientation="portrait",internal=False,title="QA",details="",footer="",issuer="")
    for lang,expected,excluded in (("th",thai,name),("en",name,thai)):
        response=post(user,"excel",{**job,"language":lang})
        assert response.ok,response.status
        sheet=load_workbook(BytesIO(response.body())).worksheets[0]
        text=" ".join(str(cell.value) for row in sheet for cell in row)
        assert expected in text and excluded not in text
    response=post(user,"pdf",{**job,"language":"en"})
    assert response.ok and name in PdfReader(BytesIO(response.body())).pages[0].extract_text()
    print("PASS bilingual Excel names and English PDF",flush=True)
    assert post(user,"documents",{**doc,"customerTh":"Unrelated"}).status==409
    assert post(user,"documents",{**doc,"customer":"Incorrect association"}).status==400
    assert post(user,"documents",{**doc,"branch":"Incorrect association"}).status==409
    renamed=post(other,"customers",dict(action="save",id=ident,revision=1,
                 profile={**profile_fields,"customer":name+" Renamed","address":"New address"}))
    assert renamed.ok,renamed.text()
    assert post(other,"customers",dict(action="save",id=ident,revision=1,profile=profile_fields)).status==409
    assert get(user,f"documents/{ids[0]}").json()==archived
    details=get(user,"customers/"+ident).json()
    assert details["customer"]["customer"]==name+" Renamed"
    assert {row["id"] for row in details["documents"]}==set(ids)
    assert {row["project"] for row in details["documents"]}=={"QA Customer Project"}
    assert post(admin,"customers",dict(action="delete",id=ident,revision=2)).status==409
    def status_button(page,icon):
        page.locator("[data-view=customers]").click()
        row=page.locator(f'[data-customer-id="{ident}"]')
        row.wait_for()
        return row.locator(f'[data-symbol="{icon}"]')

    status_button(user,"pause").wait_for()
    status_button(admin,"pause").click()
    confirmation=admin.locator(".customer-dialog")
    assert name+" Renamed" in confirmation.inner_text()
    confirmation.locator('[data-symbol="back"]').click()
    assert get(user,"customers/"+ident).json()["customer"]["state"]=="active"
    status_button(admin,"pause").click()
    with admin.expect_response(lambda res:res.url.endswith("/customers") and res.request.method=="POST") as suspended:
        confirmation.locator('.customer-dialog-actions [data-symbol="pause"]').click()
    assert suspended.value.ok and suspended.value.json()["state"]=="suspended"
    admin.locator(f'[data-customer-id="{ident}"] [data-symbol="play"]').wait_for()
    assert all(row["id"]!=ident for row in get(user,"companies").json())
    assert post(user,"documents",doc).status==409
    user.locator("[data-view=customers]").click()
    user.locator("#customerFilter").select_option("suspended")
    user.get_by_role("button",name=name+" Renamed",exact=True).wait_for()
    assert user.locator(".customer-workspace td").first.bounding_box()["width"]>=190
    if os.environ.get("BOQ_QA_SCREENSHOTS"):
        folder=Path(os.environ["BOQ_QA_SCREENSHOTS"])
        folder.mkdir(parents=True,exist_ok=True)
        user.screenshot(path=str(folder/"customers.png"))
        user.set_viewport_size({"width":390,"height":800})
        assert user.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert not user.locator(".customer-workspace th").nth(1).is_visible()
        user.screenshot(path=str(folder/"customers-mobile.png"))
        user.set_viewport_size({"width":1366,"height":860})
    status_button(ceo,"play").click()
    confirmation=ceo.locator(".customer-dialog")
    with ceo.expect_response(lambda res:res.url.endswith("/customers") and res.request.method=="POST") as reactivated:
        confirmation.locator('.customer-dialog-actions [data-symbol="play"]').click()
    assert reactivated.value.ok and reactivated.value.json()["state"]=="active"
    assert any(row["id"]==ident for row in get(user,"companies").json())
    snapshot=post(admin,"backup",{}).json()
    assert all(snapshot["customerLinks"][str(document_id)]==ident for document_id in ids)
    assert post(admin,"restore",snapshot).json()=={"companies":0,"documents":0}
    events=[event for event in get(admin,"audit").json() if event["reference"].startswith(ident) and event["actorId"]]
    assert {event["action"] for event in events}=={"customer.create","customer.update","customer.suspend","customer.reactivate"}
    assert [event["reference"] for event in events if event["action"]=="customer.suspend"]==[ident+" · active → suspended"]
    assert [event["reference"] for event in events if event["action"]=="customer.reactivate"]==[ident+" · suspended → active"]
    for icon,state in (("pause","suspended"),("play","active")):
        status_button(other,icon).click()
        submit=other.locator(".customer-dialog-actions [data-symbol="+icon+"]")
        with other.expect_response(lambda res:res.url.endswith("/customers") and res.request.method=="POST") as changed:
            submit.evaluate("button=>{button.click();button.click()}")
        assert changed.value.json()["state"]==state
        other.locator(".customer-dialog").wait_for(state="detached")
        assert get(other,"customers/"+ident).json()["customer"]["state"]==state
    assert get(user,f"documents/{ids[0]}").json()==archived
    standard=get(other,"me").json()["id"]
    assert len([event for event in get(admin,"audit").json() if event["actorId"]==standard and
                event["reference"].startswith(ident+" · ")])==2

    user.locator("#languageSwitch summary").click()
    user.locator("#languageSwitch [data-language=th]").click()
    assert user.locator("#workspaceTitle").inner_text()=="ลูกค้า"
    assert user.locator("#customerFilter").input_value()=="suspended"
    assert user.evaluate("localStorage.getItem('quotation-language')")=="th"
    print("PASS bilingual customers, refresh, status all roles, concurrent updates, double click, filters, six linked document types, archive and audit",flush=True)
