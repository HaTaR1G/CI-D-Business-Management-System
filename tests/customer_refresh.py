"""Additional UI and export checks using only an isolated restore_copy database."""
from io import BytesIO
from pathlib import Path
import sys

from openpyxl import load_workbook
from tests import browser, restore_copy


def exercise(user,ceo,admin,other,get,post):
    user.locator("[data-view=quotation]").click()
    user.fill("#project","Keep my input")
    before=user.evaluate("JSON.stringify(data)")
    user.context.set_offline(True)
    try:
        user.locator("#refreshData").click()
        user.wait_for_selector('#notice[data-kind=error]')
        assert before==user.evaluate("JSON.stringify(data)")
    finally:
        user.context.set_offline(False)
    print("PASS offline refresh keeps draft",flush=True)
    single=post(user,"customers",dict(action="save",profile={"customerEn":"QA English only"})).json()
    dual=post(user,"customers",dict(action="save",profile={"customerTh":"บริษัท ทดสอบภาษา จำกัด","customerEn":"QA Dual Ltd."})).json()
    calls=[]
    user.on("request",lambda request:calls.append(request.url) if request.url.endswith("/companies") else None)
    user.evaluate("()=>{const b=el('refreshData');b.click();b.click()}")
    user.wait_for_function("()=>!el('refreshData').disabled")
    assert len(calls)==1 and user.input_value("#project")=="Keep my input"
    user.locator("#companyList").select_option(single["id"])
    assert user.input_value("#customer")==single["customerEn"]
    user.locator("#companyList").select_option(dual["id"])
    assert user.input_value("#customer")==dual["customerTh"]
    doc=user.evaluate("()=>({...data,items:[],quoteNo:'',archiveId:'',sourceId:''})")
    saved=post(user,"documents",doc)
    assert saved.status==201,saved.text()
    user.locator("#preview").click()
    user.wait_for_selector("#quote .qinfo")
    for lang,expected,other_name in [("th",dual["customerTh"],dual["customerEn"]),("en",dual["customerEn"],dual["customerTh"])]:
        if lang=="en":
            user.locator("#previewLanguage summary").click()
            user.locator("#previewLanguage [data-language=en]").click()
        preview=user.locator("#quote").inner_text()
        assert expected in preview and other_name not in preview
    print("PASS double-click, single-language fallback and bilingual preview",flush=True)
    assert post(ceo,"customers",dict(action="save",id=dual["id"],revision=dual["revision"],
                                    profile={"customerEn":"Changed QA Dual"})).ok
    job=dict(document={**doc,"archiveId":str(saved.json()["id"])},language="en",
             orientation="portrait",internal=False,title="QA",details="",footer="",issuer="")
    for edition,expected in [("original",dual["customerTh"]),("current",dual["customerEn"])]:
        response=post(user,"excel",{**job,"edition":edition})
        assert response.ok,response.status
        sheet=load_workbook(BytesIO(response.body())).worksheets[0]
        text=" ".join(str(cell.value) for row in sheet for cell in row)
        assert expected in text and "Changed QA Dual" not in text
    print("PASS issued name preserved after directory edit and language switch",flush=True)
    admin.locator("[data-view=profile]").click()
    admin.fill("[name=fullName]","QA Unsaved")
    admin.locator("#refreshData").click()
    assert admin.input_value("[name=fullName]")=="QA Unsaved"
    print("PASS refresh preserves profile edits",flush=True)


if __name__=="__main__":
    from unittest.mock import patch
    run=browser.exercise
    with patch.object(browser,"exercise",lambda:run(exercise)):
        restore_copy.check(Path(sys.argv[1]))
