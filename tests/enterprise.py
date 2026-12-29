"""v5 integration checks: run only inside restored QA database."""
from pathlib import Path
import uuid
from unittest.mock import patch

from backend import database


def exercise(user,ceo,admin,other,get,post):
    assert database.CONFIG==database.HOME_DIR/"test.json"
    def request(action,**fields):
        return dict(action=action,requestId=str(uuid.uuid4()),**fields)
    def save(page,action,**fields):
        response=post(page,"business",request(action,**fields))
        assert response.status==200,(action,response.status,response.text()[:200])
        return response.json()["id"]
    def items(page,tab):
        response=get(page,"business?filter="+tab)
        assert response.ok,(tab,response.status,response.text()[:100])
        return response.json()["items"]
    assert get(user,"business?filter=finance").status==403
    assert "finance" not in get(user,"dashboard").json()["overview"]
    assert post(user,"business",request("cost")).status==403
    assert post(user,"business",request("material",buy="1")).status==403
    project=save(user,"project",code="T500",name="Test project",progress=35,due="2020-01-01")
    assert post(other,"business",request("project",code="t500",name="duplicate",progress=9)).status==409
    vendor=save(other,"vendor",code="T500",name="QA vendor")
    material=save(ceo,"material",code="T500",name="Test steel",sell="45",buy="20.55",unit="m²",minimum="5",vendorId=vendor)
    assert "buy" not in items(user,"materials")[0]
    assert "buy" not in items(user,"prices&customer="+material)[0]
    assert items(admin,"prices&customer="+material)[0]["buy"]==2055
    receipt=request("receive",materialId=material,quantity="10",revision=1,note="receipt")
    assert post(user,"business",receipt).json()["created"]
    assert not post(user,"business",receipt).json()["created"]
    assert post(other,"business",request("receive",materialId=material,quantity="10",revision=1,note="stale")).status==409
    assert post(other,"business",request("issue",materialId=material,quantity="11",revision=2,projectId=project)).status==409
    save(other,"issue",materialId=material,quantity="5.5",projectId=project,revision=2)
    assert items(user,"materials")[0]["balance"]==4500
    assert all("amount" not in row for row in items(user,"movements"))
    assert post(user,"business",request("void",id=receipt["requestId"])).status==409
    assert get(user,"alerts").json()["low"]>=1
    doc=items(user,"tracking&state=pending")[0]
    save(user,"link",documentId=doc["id"],projectId=project,revision=doc["revision"])
    assert items(user,"tracking&customer="+project)[0]["id"]==doc["id"]
    save(admin,"cost",projectId=project,amount="15.50",note="cost")
    invoice=save(ceo,"invoice",projectId=project,documentId=doc["id"],reference="T500",amount="1000",vat="70",due="2020-01-01")
    assert post(user,"business",request("void",id=invoice)).status==403
    payment=save(admin,"payment",invoiceId=invoice,amount="300",note="cash")
    assert post(ceo,"business",request("payment",invoiceId=invoice,amount="771",note="excess")).status==409
    assert post(admin,"business",request("void",id=invoice)).status==409
    report=items(ceo,"projects&q=T500")[0]["finance"]
    assert report==dict(revenue=100000,cost=12853,profit=87147,outstanding=77000,unpriced=0),report
    assert items(admin,"finance&state=overdue")[0]["outstanding"]==77000
    assert "finance" not in items(user,"projects")[0]
    assert "overdue" not in get(other,"alerts").json()
    save(ceo,"void",id=payment)
    assert items(ceo,"finance&state=open")[0]["outstanding"]==107000
    second=save(other,"project",code="QA-ALT",name="Separate job",progress=10)
    save(admin,"invoice",projectId=second,reference="ALT-501",amount="150",vat="0",due="2030-01-01")
    assert get(ceo,"business?filter=finance&customer="+project).json()["finance"]["outstanding"]==107000
    assert get(admin,"business?filter=finance").json()["finance"]["outstanding"]==122000
    assert post(user,"business",request("material",amount=5)).status==403
    assert post(ceo,"business",request("link",documentId=doc["id"],revision=True,projectId=second)).status==409
    assert post(ceo,"business",request("vendor",id=False,name="bad",code="bad")).status==400
    matches=get(user,"find?q=T500").json()
    assert {"projects","vendors","materials"}<=matches.keys(),matches
    assert get(user,"find?q=x").status==400
    assert get(user,"find?q=%25%25").json()=={}
    print("PASS v5 write replay, stale stock, permissions, cost, VAT, receivables, reversal, links, alerts, search",flush=True)
    check_pages(user,ceo,admin,project)
    assert get(admin,"business?filter=finance&customer="+project).json()["finance"]["cost"]==12953
    assert sum(i["note"]=="QA response loss" for i in items(admin,"finance"))==1
    assert get(user,"find?q=Test%20steel").json()["materials"][0][0]=="T500"
    from concurrent.futures import ThreadPoolExecutor
    import json
    from http.client import HTTPConnection
    from urllib.parse import urlsplit
    url=urlsplit(user.url)
    def client(page):
        return ("; ".join(k["name"]+"="+k["value"] for k in page.context.cookies()),page.evaluate("identity.documentGeneration"))
    def withdraw(credentials):
        cookie,gen=credentials
        conn=HTTPConnection(url.hostname,url.port,timeout=15)
        try:
            data=request("issue",materialId=material,projectId=project,revision=3,quantity="4")
            conn.request("POST","/api/business",json.dumps(data),{"Cookie":cookie,"Content-Type":"application/json","X-CID-Document-Generation":gen})
            response=conn.getresponse()
            response.read()
            return response.status
        finally:
            conn.close()
    with ThreadPoolExecutor(max_workers=2) as workers:
        codes=sorted(workers.map(withdraw,[client(user),client(other)]))
    assert codes==[200,409],codes
    assert items(admin,"materials&q=T500")[0]["balance"]==500
    print("PASS simultaneous stock issue from two sessions, one accepted, one stale, 0.5 on hand",flush=True)


def check_pages(user,ceo,admin,project):
    import os
    from tests.visual import capture, check_icons
    os.environ["BOQ_QA_VISUAL"]="build/qa501/enterprise"
    user.set_default_timeout(6000)
    admin.set_default_timeout(6000)
    assert not user.locator("[data-view=finance]").count()
    assert ceo.locator("[data-view=finance]").count()
    def visit(page,key):
        page.locator("#sideNav [data-view="+key+"]").click()
        page.locator("#workspace:not([aria-busy=true])").wait_for()
        assert not page.locator("#workspaceMessage").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        check_icons(page)
    for tab in ("dashboard","projects","materials","tracking","finance"):
        visit(admin,tab)
        capture(admin,"v5-"+tab)
    visit(admin,"projects")
    admin.locator(f"tr[data-record='{project}'] [data-symbol=finance]").click()
    summary=admin.locator(".biz-totals .biz-stat b").last
    summary.wait_for()
    assert "1,070.00" in summary.inner_text()
    admin.locator(".biz-tools button[data-symbol=cost]").click()
    form=admin.locator(".biz-form[data-operation=cost]")
    assert form.locator("[name=projectId]").input_value()==project
    form.locator("[name=amount]").fill("1")
    form.locator("[name=note]").fill("QA response loss")
    sent=[]
    def drop_first_response(route):
        if route.request.method!="POST":
            return route.continue_()
        sent.append(route.request.post_data_json)
        response=route.fetch()
        assert response.ok
        if len(sent)==1:
            return route.fulfill(status=200,content_type="application/json",body='{"id":')
        if len(sent)==2:
            return route.abort("failed")
        assert response.json()["created"] is False
        route.fulfill(response=response)
    admin.route("**/api/business",drop_first_response)
    try:
        form.locator("button[type=submit]").click()
        form.locator("[role=alert]").wait_for()
        assert form.locator("[name=amount]").is_disabled()
        form.locator("button[type=submit]").click()
        form.locator("button[type=submit]:enabled").wait_for()
        assert form.locator("[name=amount]").is_disabled()
        form.locator("button[type=submit]").click()
        form.wait_for(state="detached")
        assert len(sent)==3 and sent[0]==sent[1]==sent[2]
    finally:
        admin.unroute("**/api/business",drop_first_response)
    print("PASS project scoped finance and lost-response retry with exactly one expense",flush=True)
    visit(user,"materials")
    user.locator(".biz-page button[data-symbol=edit]").first.click()
    assert not user.locator("form.biz-form [name=buy]").count()
    user.keyboard.press("Escape")
    user.keyboard.press("Control+k")
    user.locator(".biz-dialog input[type=search]").fill("T500")
    user.locator(".biz-match[data-target=projects]").click()
    user.locator(".biz-page[data-tab=projects] tr[data-record]").first.wait_for()
    user.locator(".biz-page button[data-symbol=edit]").first.click()
    user.locator("form.biz-form [name=progress]").fill("62")
    user.locator("form.biz-form button[type=submit]").click()
    user.locator("progress[value='62']").wait_for()
    visit(user,"area")
    user.locator(".engineering-task-actions [data-symbol=estimate]").click()
    select=user.locator("dialog[open] select[name=material]")
    select.locator("option").nth(1).wait_for(state="attached")
    select.select_option(index=1)
    user.locator("dialog[open] .customer-dialog-content button[data-symbol=estimate]").click()
    user.locator(".biz-dialog input[name=quantity]").fill("2.5")
    user.locator(".biz-dialog [data-symbol=follow]").click()
    user.locator("#workspace").wait_for(state="hidden")
    item=user.evaluate("data.items.at(-1)")
    assert item["sale"]=="45.00" and item["qty"]=="2.500" and not item["material"],item
    visit(user,"area")
    user.locator("[data-engineering-tab=cuts]").click()
    assert user.evaluate("""()=>{
      const plan=linearPlan('6000','3','3000 x 2');
      if(plan.bars.length!==2||plan.loss!==600)return false;
      const exact=linearPlan('6000','3','3000 x 1\\n2997 x 1');
      if(exact.bars.length!==1||exact.bars[0].left!==0||exact.loss!==300)return false;
      try{linearPlan('6','0','7 x 1');return false}catch{return true}
    }""")
    capture(user,"v5-cut")
    user.locator(".biz-cut textarea").fill("7000 x 1")
    assert user.locator(".biz-cut .biz-warn").is_visible()
    user.locator("#notifications").click()
    user.locator(".alert-feed button").first.wait_for()
    user.keyboard.press("Escape")
    user.locator("#languageSwitch summary").click()
    user.locator("#languageSwitch [data-language=en]").click()
    user.locator("#themeToggle").click()
    user.set_viewport_size({"width":390,"height":844})
    for tab in ("dashboard","projects","materials","tracking"):
        visit(user,tab)
        capture(user,"narrow-"+tab)
    print("PASS v5 navigation, Ctrl+K, edit progress, alerts, kerf, restricted views, TH/EN and 390px",flush=True)


if __name__=="__main__":
    import sys
    from tests import browser, restore_copy
    run=browser.exercise
    with patch.object(browser,"exercise",lambda:run(exercise)):
        restore_copy.check(Path(sys.argv[1]))
