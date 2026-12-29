"""Use only with the disposable copy from restore_copy."""
import base64, io, threading, secrets, json, os
from pathlib import Path
from urllib.parse import urljoin
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from backend import server, database, auth, management
from desktop import DesktopHandler
from playwright.sync_api import expect, sync_playwright
from PIL import Image
import openpyxl
import win32crypt
from tests.visual import capture, check_icons, check_text_only_row_actions, review_pages
from tests import audit_behavior, new_features


def check_backup_dialog(page):
    dialog=page.locator("#backupDialog")
    status=dialog.locator("#storageInfo")
    retry=dialog.locator("#retryBackupStorage")
    button=page.locator("#manageBackup")
    page.evaluate("""() => {
        const get=Storage.prototype.getItem, set=Storage.prototype.setItem;
        const originalFetch=window.fetch, originalTimeout=AbortSignal.timeout;
        const state=window.backupDialogQA={mode:'normal',pending:[],timeouts:[]};
        Storage.prototype.getItem=function(key){
          if(key==='cid-boq-backup-time')throw new DOMException('Unavailable','SecurityError');
          return get.call(this,key);
        };
        Storage.prototype.setItem=function(key,value){
          if(key==='cid-boq-backup-time')throw new DOMException('Unavailable','QuotaExceededError');
          return set.call(this,key,value);
        };
        AbortSignal.timeout=function(ms){
          if(state.mode!=='timeout'||ms!==10000)return originalTimeout.call(this,ms);
          state.timeouts.push(ms);
          return originalTimeout.call(this,100);
        };
        window.fetch=function(url,options){
          if(url==='/api/storage'&&state.mode==='delay')
            return new Promise(resolve=>state.pending.push({resolve,signal:options.signal}));
          if(url==='/api/storage'&&state.mode==='timeout')
            return new Promise((_,reject)=>options.signal.addEventListener('abort',
              ()=>reject(options.signal.reason),{once:true}));
          return originalFetch.call(this,url,options);
        };
        state.restore=()=>{
          Storage.prototype.getItem=get;
          Storage.prototype.setItem=set;
          AbortSignal.timeout=originalTimeout;
          window.fetch=originalFetch;
          delete window.backupDialogQA;
        };
    }""")
    try:
        button.click()
        expect(dialog).to_be_visible()
        expect(status).to_contain_text("MySQL")
        with page.expect_download() as output:
            page.locator("#exportBackup").click()
        backup=json.loads(output.value.path().read_text(encoding="utf-8"))
        assert backup["format"]=="cid-boq-library-v1"
        expect(dialog.locator("#backupMessage")).to_have_attribute("data-lang-en","Backup sent to Downloads")
        dialog.locator("#closeBackup").click()

        page.evaluate("backupDialogQA.mode='delay'")
        button.click()
        expect(status).to_have_attribute("data-lang-en","Loading storage details from the host…")
        page.keyboard.press("Escape")
        expect(dialog).not_to_be_visible()
        page.wait_for_function("backupDialogQA.pending[0].signal.aborted")
        button.click()
        page.evaluate("""backupDialogQA.pending[1].resolve(new Response(JSON.stringify({
          engine:'MySQL',location:'current',canExport:false
        })))""")
        expect(status).to_contain_text("current")
        result=page.evaluate("""async () => {
          backupDialogQA.pending[0].resolve(new Response(JSON.stringify({
            engine:'MySQL',location:'obsolete',canExport:true
          })));
          await new Promise(requestAnimationFrame);
          return document.getElementById('storageInfo').textContent;
        }""")
        assert "current" in result
        expect(dialog.locator("#exportAccount")).not_to_be_visible()
        dialog.locator("#closeBackup").click()

        page.evaluate("backupDialogQA.mode='timeout'")
        button.click()
        expect(status).to_have_attribute("data-lang-en","The host took too long to respond. Please retry.")
        assert page.evaluate("backupDialogQA.timeouts")==[10000]
        expect(retry).to_be_enabled()
        page.evaluate("backupDialogQA.mode='normal'")
        retry.click()
        expect(status).to_contain_text("MySQL")
        expect(retry).not_to_be_visible()
        dialog.locator("#closeBackup").click()
        page.locator("#library").click()
        expect(page.locator("#archive")).to_be_visible()
        button.click()
        expect(dialog).to_be_visible()
        expect(status).to_contain_text("MySQL")
        dialog.locator("#closeBackup").click()
        expect(page.locator("#archive")).to_be_visible()
        page.locator("#closeArchive").click()
    finally:
        page.evaluate("""() => {
          const dialog=document.getElementById('backupDialog');
          if(dialog.open)dialog.close();
          backupDialogQA.restore();
        }""")
    print("PASS backup dialog opens and downloads with storage denied, cancels stale reads, times out and retries",flush=True)

def exercise(focused=None):
    assert database.CONFIG.name=="test.json"
    secret=secrets.token_urlsafe(20)
    img=io.BytesIO()
    Image.new("RGB",(24,24),"orange").save(img,format="PNG")
    sample="data:image/png;base64,"+base64.b64encode(img.getvalue()).decode()
    signature=database.HOME_DIR/"signature.bin"
    signature.write_bytes(win32crypt.CryptProtectData(f'<img class="signature-ink" src="{sample}">'.encode(),"QA",None,None,None,0))
    with database.cursor(None) as (c,m):
        c.execute("UPDATE app_users SET password_hash=%s",(auth.password_hash(secret),))
    with server.ThreadingHTTPServer(("127.0.0.1",0),DesktopHandler) as h,sync_playwright() as playwright, ExitStack() as stack:
        stack.callback(h.shutdown)
        server.PORT=h.server_port
        h.launch_lock=threading.Lock()
        h.session=secrets.token_urlsafe()
        threading.Thread(target=h.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{h.server_port}"
        browser=playwright.chromium.launch(executable_path=str(server.find_browser()))
        new_features.area_units(browser)
        new_features.cancel_search(browser)
        errors=[]
        def login(name,scale=1,width=1366,height=860,password=None):
            page=browser.new_page(viewport={"width":width,"height":height},device_scale_factor=scale)
            page.set_default_timeout(7000)
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("dialog",lambda d:d.accept())
            h.launch_token=secrets.token_urlsafe()
            page.goto(url+"/launch/"+h.launch_token)
            if name=="Admin01":capture(page,"source-login")
            page.fill("#username",name)
            page.fill("#password",password if password is not None else secret)
            page.locator("form button").click()
            try:page.wait_for_selector("#userIdentity:not(:empty)")
            except Exception:
                print("LOGIN",page.locator("body").inner_text()[:350],errors[:3],flush=True)
                raise
            return page
        def post(page,path,body,headers=None):
            generation=page.evaluate("typeof identity==='undefined'?'':identity?.documentGeneration||''")
            options={"X-CID-Document-Generation":generation} if generation else {}
            return page.request.post(url+"/api/"+path,data=body,headers={**options,**(headers or {})})
        def get(page,path):
            return page.request.get(url+"/api/"+path)
        anonymous=playwright.request.new_context()
        assert anonymous.get(url+"/api/employees").status==403
        assert anonymous.get(url+"/api/employees",headers={"Cookie":"cid_session="+h.session}).status==401
        assert anonymous.get(url+"/api/dashboard",headers={"Cookie":"cid_session="+h.session}).status==401
        assert anonymous.post(url+"/api/employees",headers={"Cookie":"cid_session="+h.session},data={"action":"status"}).status==401
        assert anonymous.post(url+"/api/customers",headers={"Cookie":"cid_session="+h.session},data={"action":"suspend"}).status==401
        anonymous.dispose()
        def concurrent_login(name):
            conn=HTTPConnection("127.0.0.1",h.server_port,timeout=15)
            try:
                conn.request("POST","/api/login",json.dumps(dict(username=name,password=secret)),
                             {"Content-Type":"application/json","Cookie":"cid_session="+h.session})
                response=conn.getresponse()
                response.read()
                return response.status
            finally:
                conn.close()
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert list(pool.map(concurrent_login,("Admin01","Chatchay","Office01","Office02")))==[204]*4
        print("PASS four simultaneous logins",flush=True)
        admin=login("Admin01")
        if os.environ.get("BOQ_QA_VISUAL"):
            review_pages(admin,"source")
        assert get(admin,"me").json()["role"]=="admin"
        system=get(admin,"system").json()
        assert system["schemaVersion"]==management.SCHEMA_VERSION and system["databaseReady"]
        assert not admin.is_visible("#useSignature")
        admin.locator("#sideNav button").first.click()
        admin.wait_for_selector("#workspace table tbody tr")
        admin.locator("#sideNav button").filter(has_text="จัดการผู้ใช้").click()
        admin.wait_for_selector("#workspace table tbody tr")
        user=login("Office01")
        ceo=login("Chatchay")
        other=login("Office02")
        check_backup_dialog(admin)
        for limited in (user,ceo):
            assert not limited.is_visible("#manageBackup")
            assert get(limited,"storage").status==403
        if focused:
            focused(user,ceo,admin,other,get,post)
            assert not errors,errors[:4]
            browser.close()
            return
        check_sidebar_pages(admin,"admin")
        check_sidebar_pages(ceo,"ceo")
        check_sidebar_pages(user,"standard")
        assert "จัดการผู้ใช้" not in user.locator("#sideNav").inner_text()
        assert get(user,"me").json()["role"]=="standard"
        assert get(ceo,"me").json()["role"]=="ceo"
        assert get(other,"me").json()["role"]=="standard"
        for page in [user,ceo,other]:
            for path in ["users","audit","diagnostics","system","settings","storage"]:
                assert get(page,path).status==403,path
            for path in ["users","settings","recovery","backup","restore","export-account"]:
                assert post(page,path,{}).status==403,path
        recovery={"passphrase":"temporary backup regression passphrase"}
        assert post(admin,"recovery",recovery).status==400
        assert post(admin,"recovery",{**recovery,"currentPassword":"incorrect password"}).status==403
        recovered=post(admin,"recovery",{**recovery,"currentPassword":secret})
        assert recovered.ok and recovered.body().startswith(b"CIDRECOVERY1")
        print("PASS recovery download requires the current administrator password",flush=True)
        assert get(ceo,"recycle-bin").ok and get(user,"recycle-bin").status==403
        assert post(admin,"users",dict(username="Admin01",active=False,create=False)).status==400
        new_password=secret[:12]
        assert post(admin,"users",dict(username="new_user",password=new_password,active=True,create=True)).ok
        assert post(admin,"users",dict(username="new_user",password=new_password,active=True,create=True)).status==409
        for size in (8,65):
            password=(secret*3)[:size]
            assert post(admin,"users",dict(username="length_probe",password=password,active=True,create=True)).status==400
            assert post(admin,"password",dict(current=secret,password=password)).status==400
        for size in (9,12,64):
            password=(secret*3)[:size]
            assert post(admin,"users",dict(username=f"length_{size}",password=password,active=True,create=True)).ok
            login(f"length_{size}",password=password).close()
        profile=get(user,"profile").json()
        assert post(user,"profile",{**profile,"role":"admin"}).status==400
        profile["avatar"]=sample
        assert post(user,"profile",profile).ok
        assert post(user,"profile",profile).status==409
        user.locator("#sideNav button").filter(has_text="โปรไฟล์").click()
        user.fill("[name=fullName]","QA Example")
        user.locator("#workspace button.primary").click()
        user.wait_for_selector("#userIdentity:has-text('QA Example')")
        assert user.locator("[data-view=profile] img").count()==1
        assert user.locator("#sideNav [aria-current=page]").count()==1
        user.click("#workspaceClose")
        assert user.input_value("#author")=="QA Example"
        assert user.locator("#signerImage").inner_html()==""
        assert user.is_visible("#useSignature")
        user.fill("#author","Prepared by QA Team")
        user.fill("#customer","<img src=x onerror=alert(1)>")
        for k,v in dict(name="Engineering\nSecond description line",qty="1.005",sale="100",material="10",labor="2").items():
            user.locator("[data-key="+k+"]").first.fill(v)
        user.fill("#discount","0.50")
        assert user.inner_text("#grand")=="107.00"
        assert user.inner_text("#profit")=="87.94",user.inner_text("#profit")
        user.evaluate("()=>autosave()")
        draft=get(user,"drafts").json()[0]
        assert draft["document"]["author"]=="Prepared by QA Team"
        assert any(row["id"]==draft["id"] and not row["owned"] for row in get(ceo,"drafts").json())
        assert any(row["id"]==draft["id"] and not row["owned"] for row in get(admin,"drafts").json())
        assert all(row["id"]!=draft["id"] for row in get(other,"drafts").json())
        resend=post(user,"drafts",dict(id=draft["id"],revision=draft["revision"]-1,document=draft["document"]))
        assert resend.ok and resend.json()["revision"]==draft["revision"]
        assert post(user,"drafts",dict(id=draft["id"],revision=0,document={**draft["document"],"author":"Other"})).status==409
        assert post(admin,"drafts",dict(id=draft["id"],revision=draft["revision"],document=draft["document"])).status==403
        doc=draft["document"]
        signed={**doc,"signatureMode":"chatchay"}
        for path,body in [("documents",signed),("drafts",{"document":signed}),("pdf",{"document":signed}),
                          ("excel",{"document":signed}),("signature/preview",{"document":signed})]:
            assert post(admin,path,body).status==403,path
        with user.expect_response(lambda r:r.url.endswith("/documents") and r.request.method=="POST") as saved:
            user.click("#storeDoc")
        assert saved.value.status==201,saved.value.text()
        assert saved.value.json()["document"]["recordedBy"]=="Office01"
        saved_id=saved.value.json()["id"]
        replay=post(user,"documents",saved.value.request.post_data_json,{"Idempotency-Key":saved.value.request.headers["idempotency-key"]})
        assert replay.json()["id"]==saved.value.json()["id"]
        user.click("#preview")
        assert user.locator(".qinfo img").count()==0
        assert "<img" in user.locator(".qinfo").first.inner_text()
        assert "Prepared by QA Team" in user.locator(".document-footer").inner_text()
        with user.expect_download() as download:user.click("#downloadExcel")
        sheet=openpyxl.load_workbook(io.BytesIO(download.value.path().read_bytes()),data_only=True).worksheets[0]
        assert 107 in [c.value for row in sheet for c in row]
        user.click("#back")
        capture(user,"source-editor-amounts")
        print("PASS four logins, RBAC, sidebar photo, editable author, signature denial, escaped text, autosave, retry, Excel, profit",flush=True)
        renamed=get(user,"me").json()["id"]
        assert post(admin,"users",dict(id=renamed,username="oFFICE02",active=True,create=False)).status==409
        assert post(admin,"users",dict(id=renamed,username="qa.office.renamed",active=True,create=False)).ok
        assert get(user,"me").json()["username"]=="qa.office.renamed"
        as_renamed=login("qa.office.renamed")
        assert get(as_renamed,"me").json()["id"]==renamed
        assert get(as_renamed,"profile").json()["fullName"]=="QA Example"
        assert draft["id"] in {item["id"] for item in get(as_renamed,"drafts").json()}
        replay=post(as_renamed,"documents",saved.value.request.post_data_json,{"Idempotency-Key":saved.value.request.headers["idempotency-key"]})
        assert replay.json()["id"]==saved_id
        updated=get(user,"profile").json()
        assert post(user,"profile",{**updated,"fullName":"Renamed QA Profile"}).ok
        assert get(user,f"documents/{saved_id}").json()["author"]=="Prepared by QA Team"
        admin_id=get(admin,"me").json()["id"]
        assert post(admin,"users",dict(id=admin_id,username="QAAdmin",active=True,create=False)).ok
        assert get(admin,"me").json()["role"]=="admin"
        assert get(login("QAAdmin"),"me").json()["id"]==admin_id
        print("PASS case-insensitive duplicate rejection and stable user/admin identity, profile, drafts and retry after rename",flush=True)
        assert post(user,"pdf",dict(document={**doc,"docType":"tax"},language="th",orientation="portrait",internal=False)).status==400
        doc.update(address="Test Office",quoteNo="QA-12345")
        # Purchase orders are manager-only and are covered by tests.accounting_documents.
        customer_kinds=[kind for kind in server.DOC_TYPES if kind!="purchaseOrder"]
        for kind in customer_kinds:
            for language,direction in (("th","portrait"),("en","landscape")):
                job=dict(document={**doc,"docType":kind},language=language,orientation=direction,internal=False,title=kind,details="Test",footer="Test",issuer="Test")
                pdf=post(user,"pdf",job)
                assert pdf.body().startswith(b"%PDF"),(kind,pdf.status)
                if os.environ.get("BOQ_QA_VISUAL"):
                    folder=Path(os.environ["BOQ_QA_VISUAL"])
                    (folder/f"{kind}-{direction}.pdf").write_bytes(pdf.body())
                from pypdf import PdfReader
                reader=PdfReader(io.BytesIO(pdf.body()))
                assert len(reader.pages)==1,(kind,direction,len(reader.pages))
                content=" ".join(page.extract_text() for page in reader.pages)
                assert "Engineering" in content and "QA-12345" in content and "127.0.0.1" not in content,(kind,content[:200])
                assert "Second description line" in content
                assert "Prepared by QA Team" in content
                for pg in reader.pages:
                    width,height=float(pg.mediabox.width),float(pg.mediabox.height)
                    assert abs(min(width,height)-595)<4 and abs(max(width,height)-842)<4
                    assert (width>height)==(direction=="landscape")
                if kind!="inspection":assert "107.00" in content,(kind,content[-250:])
                excel=post(user,"excel",job)
                book=openpyxl.load_workbook(io.BytesIO(excel.body()),data_only=True)
                assert len(book.worksheets)>=2
                assert len(book.worksheets[0]._images)==1
                assert any("Prepared by QA Team" in str(c.value) for row in book.worksheets[0] for c in row)
                if kind!="inspection":assert 107 in [c.value for row in book.worksheets[0] for c in row]
            print("PASS PDF / Excel",kind,flush=True)
        from tests.pdf_layout import exercise as exercise_pdf_layout
        exercise_pdf_layout(login("Office02"),post,doc)
        internal=post(user,"excel",{**job,"document":doc,"internal":True})
        book=openpyxl.load_workbook(io.BytesIO(internal.body()),data_only=True)
        assert 87.94 in [c.value for row in book.worksheets[0] for c in row]
        snapshot=post(admin,"backup",{}).json()
        assert post(admin,"restore",snapshot).json()=={"companies":0,"documents":0}
        next(row for row in snapshot["documents"] if row[0]==saved_id)[1]="Conflict"
        assert post(admin,"restore",snapshot).status==409
        reset_target=login("new_user",password=new_password)
        reset_password=secrets.token_urlsafe(20)[:9]
        assert post(admin,"users",dict(username="new_user",active=True,create=False,password=reset_password)).ok
        assert get(reset_target,"me").status==401
        reset_target.close()
        login("new_user",password=reset_password).close()
        assert get(admin,"audit").ok
        for kind in customer_kinds:
            user.evaluate("""kind=>{
              data.docType=kind;data.address='Test Office';data.items=Array.from({length:65},(_,i)=>({...data.items[0],name:'Test '+i}));
              render();showDocument(false)
            }""",kind)
            assert user.is_visible("#back"),kind
            assert user.locator(".quotation-sheet").count()>1
            assert user.locator(".quotation-sheet .document-footer").count()==1
            assert user.locator(".quotation-sheet").last.locator(".document-footer").count()==1
            assert user.locator(".quotation-sheet").first.locator(".qhead").count()==1
            user.click("#back")
        print("PASS 65-row previews, internal profit, restore conflict, reset and audit",flush=True)
        for signer in [ceo,other]:
            assert signer.is_visible("#useSignature")
            signer.check("#useSignature")
            signer.click("#preview")
            signer.wait_for_selector(".signature-space img")
            with signer.expect_download() as signed_download:signer.click("#downloadExcel")
            book=openpyxl.load_workbook(io.BytesIO(signed_download.value.path().read_bytes()))
            assert len(book.worksheets[0]._images)==2
            signer.click("#back")
        signed_job={**job,"document":{**doc,"docType":"quotation","signatureMode":"chatchay"},"intent":"print"}
        response=post(ceo,"pdf",signed_job)
        reader=PdfReader(io.BytesIO(response.body()))
        assert sum(len(page.images) for page in reader.pages)==2
        multi_doc={**doc,"docType":"detail","items":[{**doc["items"][0],"name":f"Item {n:02d}\nSecond line"} for n in range(65)]}
        multi_pdf=post(ceo,"pdf",{**job,"document":multi_doc}).body()
        multi=PdfReader(io.BytesIO(multi_pdf))
        assert len(multi.pages)>1
        text=[page.extract_text() for page in multi.pages]
        assert all(f"Item {n:02d}" in " ".join(text) for n in range(65))
        assert sum(part.count("Prepared by QA Team") for part in text)==1
        assert "Prepared by QA Team" in text[-1]
        assert "Item 64" in text[-1]
        paragraphs=[f"QA DETAIL LINE {i:02d} remains readable." for i in range(45)]
        long_doc={**doc,"docType":"detail","items":[{**doc["items"][0],"name":"\n".join(paragraphs)}]}
        long_pdf=post(ceo,"pdf",{**job,"orientation":"portrait","document":long_doc}).body()
        long_output=PdfReader(io.BytesIO(long_pdf))
        assert len(long_output.pages)>1
        long_text=" ".join(" ".join(part.extract_text() for part in long_output.pages).split())
        assert all(line in long_text for line in paragraphs)
        assert long_text.count("Prepared by QA Team")==1 and "107.00" in long_text
        long_excel=post(ceo,"excel",{**job,"document":long_doc,"title":"Long description"})
        long_sheet=openpyxl.load_workbook(io.BytesIO(long_excel.body()),data_only=True).worksheets[0]
        chunks=[cell.value for cell in long_sheet["B"] if isinstance(cell.value,str) and cell.value.startswith("QA DETAIL")]
        assert len(chunks)>1 and "".join(chunks)=="\n".join(paragraphs)
        assert 107 in [cell.value for row in long_sheet for cell in row]
        if os.environ.get("BOQ_QA_VISUAL"):
            (folder/"multi-page.pdf").write_bytes(multi_pdf)
            (folder/"long-description.pdf").write_bytes(long_pdf)
        print("PASS multipage PDF and Excel with an oversized description",flush=True)
        for event in ("signature.preview","signature.excel","signature.print"):
            assert any(r["action"]==event and r["actorId"]==get(ceo,"me").json()["id"] for r in get(admin,"audit").json())
        exercise_lifecycle(user,ceo,admin,get,post,doc,saved_id,draft)
        new_features.exercise(user,ceo,admin,get,post,doc)
        audit_behavior.retry_draft(login("Office02"),get)
        audit_behavior.correct_rejected_draft(login("Office02"),get)
        audit_behavior.recover_local_storage(login("Office02"),get)
        audit_behavior.issuer_history(admin,user,get,post,doc)
        from tests.engineering import exercise as exercise_engineering
        exercise_engineering(user,admin,other,get,post,doc)
        from tests.customer_directory import exercise as exercise_customers
        exercise_customers(user,ceo,admin,other,get,post)
        exercise_employees(user,ceo,admin,other,get,post)
        from tests.payroll import exercise as exercise_payroll
        exercise_payroll(user,ceo,admin,get,post)
        check_account_badges(admin,get,post)
        new_features.dashboard(user,ceo,admin,get)
        audit_behavior.audit_limit_mysql(admin,get)
        user.set_viewport_size({"width":390,"height":800})
        user.locator("#sideNav button").filter(has_text="โปรไฟล์").click()
        user.wait_for_selector("[name=fullName]")
        assert user.evaluate("document.documentElement.scrollWidth<=innerWidth"),user.evaluate("document.documentElement.scrollWidth")
        for scale,width,height in [(1.25,1093,688),(1.5,911,573)]:
            scaled=login("Office02",scale=scale,width=width,height=height)
            scaled.locator("#languageSwitch summary").click()
            scaled.locator("#languageSwitch [data-language=en]").click()
            scaled.locator("[data-view=history]").click()
            scaled.wait_for_selector("#results table")
            assert scaled.locator("#sideNav [aria-current=page]").inner_text()=="Document history"
            assert scaled.evaluate("document.documentElement.scrollWidth<=innerWidth")
            scaled.close()
        assert post(admin,"users",dict(id=renamed,username="qa.office.renamed",active=False,create=False)).ok
        assert get(user,"me").status==401
        assert post(user,"customers",{"action":"suspend"}).status==401
        assert post(admin,"password",dict(current=secret,password=secrets.token_urlsafe(21)[:12])).ok
        assert get(admin,"me").status==401
        assert not errors,errors[:4]
        browser.close()
        h.shutdown()
        print("PASS signer, mobile layout, suspension and session revocation")


def verify_employee_totals(page):
    assert database.CONFIG.name=="test.json"
    with database.cursor(None) as (cur,mysql):
        assert mysql
        cur.execute("SELECT COUNT(*),COALESCE(SUM(status='working'),0),COALESCE(SUM(status='suspended'),0),"
                    "COALESCE(SUM(status='resigned'),0) FROM employees e WHERE NOT EXISTS "
                    "(SELECT 1 FROM employee_details d WHERE d.employee_id=e.id AND d.archived=1)")
        expected=list(map(int,cur.fetchone()))
    assert expected[0]==sum(expected[1:])
    page.wait_for_function("""counts=>JSON.stringify([...document.querySelectorAll('.staff-metrics strong')]
        .map(n=>Number(n.innerText)))===JSON.stringify(counts)""",arg=expected)
    api=page.request.get(urljoin(page.url,"/api/employees?q=QA-no-such-code")).json()
    assert api["total"]==0 and api["directoryTotal"]==expected[0] and api["unknownStatusCount"]==0
    assert [api["counts"][status] for status in ("working","suspended","resigned")]==expected[1:]
    return expected


def exercise_employees(user,ceo,admin,other,get,post):
    from datetime import datetime, timedelta, timezone

    draft=dict(id=None,code="QA-001",name="QA Employee",position="Designer",department="Fabrication",status="working",revision=0)
    assert get(user,"employees").ok and get(ceo,"employees").ok
    assert not get(user,"employees").json()["canManage"]
    assert post(user,"employees",draft).status==403
    assert post(ceo,"employees",draft).status==403
    for page,code in ((user,"QA-STD-ADD"),(ceo,"QA-CEO-ADD"),(admin,"QA-ADM-ADD")):
        create={**draft,"position":"QA technician","action":"create","code":code}
        assert post(page,"employees",{**create,"name":""}).status==400
        created=post(page,"employees",create)
        assert created.ok and created.json()["code"]==code
        assert post(page,"employees",create).status==409
        assert get(page,"employees?q="+code).json()["total"]==1
    assert post(user,"employees",{**draft,"action":"create","salary":10000}).status==400
    concurrent={**draft,"position":"QA technician","action":"create","code":"QA-ADD-RACE"}
    sessions=["; ".join(f'{cookie["name"]}={cookie["value"]}' for cookie in page.context.cookies()) for page in (user,ceo)]
    def add(cookie):
        conn=HTTPConnection("127.0.0.1",server.PORT,timeout=10)
        try:
            conn.request("POST","/api/employees",json.dumps(concurrent),{"Content-Type":"application/json","Cookie":cookie})
            result=conn.getresponse();result.read()
            return result.status
        finally:
            conn.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(add,sessions))==[200,409]
    other.locator("[data-view=employees]").click()
    before=verify_employee_totals(other)
    other.locator(".staff-overview [data-symbol=userAdd]").click()
    form=other.locator(".employee-form")
    form.locator("input").nth(0).fill("QA-UI-ADD")
    form.locator("input").nth(1).fill("QA added via UI")
    form.locator("button.primary").click()
    other.locator('[data-employee="QA-UI-ADD"]').wait_for()
    assert verify_employee_totals(other)==[before[0]+1,before[1]+1,*before[2:]]
    assert get(admin,"users?page=1&q=QA-UI-ADD").json()["total"]==0
    assert get(admin,"audit?q=QA-UI-ADD&filter=directory").json()["items"][0]["actorId"]==get(other,"me").json()["id"]
    assert post(admin,"employees",{**draft,"status":"unknown"}).status==400
    saved=post(admin,"employees",draft).json()
    assert saved["status"]=="working"
    visible={k:saved[k] for k in ("id","revision","code","name","position","department","status")}
    assert get(user,"employees?q=Designer").json()["items"]==[visible]
    assert post(admin,"employees",{**draft,"code":"qa-001"}).status==409
    assert post(user,"employees",{**draft,"id":saved["id"],"revision":1,"name":"Another name"}).status==403
    admin.locator("[data-view=employees]").click()
    admin.locator('[data-employee="QA-001"] [data-symbol=edit]').click()
    dialog=admin.locator(".employee-form")
    dialog.locator("select").select_option("suspended")
    dialog.locator("button[type=submit],button.primary").click()
    admin.locator('[data-employee="QA-001"] .suspended').wait_for()
    assert post(admin,"employees",{**draft,"id":saved["id"],"revision":1}).status==409
    latest=get(admin,"employees?filter=suspended&q=QA-001").json()
    assert latest["total"]==1 and latest["counts"]["suspended"]==before[2]+1
    assert verify_employee_totals(admin)==[before[0]+2,before[1]+1,before[2]+1,before[3]]
    user.locator("[data-view=employees]").click()
    user.locator("#workspaceContent select").first.select_option("suspended")
    user.locator("#workspaceContent input[type=search]").fill("Designer")
    row=user.locator('[data-employee="QA-001"]')
    row.locator('.suspended').wait_for()
    assert row.get_by_text("Designer",exact=True).is_visible() and row.locator("button").count()==1

    def status_from_ui(page,status):
        page.locator('[data-employee="QA-001"] [data-symbol=status]').click()
        dialog=page.locator(".employee-form")
        assert dialog.get_by_text("QA-001 · QA Employee",exact=True).is_visible()
        assert dialog.locator("input").count()==0
        dialog.locator("select").select_option(status)
        with page.expect_response(lambda response:response.url.endswith("/api/employees") and response.request.method=="POST") as result:
            dialog.locator("button.primary").click()
        assert result.value.ok
        dialog.wait_for(state="hidden")

    status_from_ui(user,"working")
    assert verify_employee_totals(user)==[before[0]+2,before[1]+2,*before[2:]]
    ceo.locator("[data-view=employees]").click()
    status_from_ui(ceo,"suspended")
    verify_employee_totals(ceo)
    latest=get(other,"employees?q=QA-001").json()["items"][0]
    change={"id":latest["id"],"revision":latest["revision"],"action":"status","status":"resigned"}
    assert post(other,"employees",{**change,"department":"another department"}).status==400
    assert post(other,"employees",{**change,"status":"unknown"}).status==400
    assert post(other,"employees",change).ok
    assert post(ceo,"employees",{**change,"status":"working"}).status==409
    final=get(admin,"employees?q=QA-001").json()["items"][0]
    assert final["status"]=="resigned" and final["name"]==saved["name"] and final["department"]==saved["department"]
    assert post(admin,"employees",{**change,"revision":final["revision"]}).ok
    local_date=datetime.now(timezone(timedelta(hours=7))).date().isoformat()
    history=get(admin,f"audit?filter=directory&from={local_date}&to={local_date}&q=QA-001").json()
    assert history["total"]==5
    assert {event["action"] for event in history["items"]}=={"employee.status_change","employee.create"}
    assert {event["actorId"] for event in history["items"] if event["action"]=="employee.status_change"}=={
        get(page,"me").json()["id"] for page in (admin,ceo,user,other)}
    assert get(ceo,"audit?filter=directory").status==403
    admin.locator("[data-view=audit]").click()
    admin.locator("#workspaceContent select").first.select_option("directory")
    admin.locator("#workspaceContent input[type=search]").fill("QA-001")
    admin.get_by_text("employee.status_change",exact=True).first.wait_for()
    archive={"id":saved["id"],"revision":final["revision"],"action":"archive"}
    assert get(ceo,"employees?state=archived").status==403
    assert post(user,"employees",archive).status==403
    archived=post(admin,"employees",archive).json()
    assert archived["archived"] and archived["status"]=="resigned"
    assert get(user,"employees?q=QA-001").json()["total"]==0
    assert get(admin,"employees?state=archived&q=QA-001").json()["items"]==[archived]
    assert post(admin,"employees",archive).status==409
    assert post(user,"employees",{**change,"revision":archived["revision"],"status":"working"}).status==409
    restored=post(admin,"employees",{**archive,"action":"restore","revision":archived["revision"]}).json()
    assert not restored["archived"] and restored["status"]=="resigned"
    assert get(user,"employees?filter=resigned&q=QA-001").json()["items"]==[
        {**visible,"revision":restored["revision"],"status":"resigned"}]
    events=get(admin,"audit?filter=directory&q=QA-001").json()["items"]
    assert {"employee.archive","employee.restore"} <= {event["action"] for event in events}
    print("PASS employment status changes across four accounts and all roles, scoped permissions, archived records, conflicts and Audit Log",flush=True)


def check_account_badges(admin,get,post):
    target=get(admin,"users?page=1&q=new_user").json()["items"][0]
    admin.locator("[data-view=users]").click()
    row=admin.locator("#workspaceContent tbody tr").filter(has_text="new_user")
    row.locator(".account-status .active").wait_for()
    assert post(admin,"users",{**target,"active":False,"create":False}).ok
    admin.locator("[data-view=users]").click()
    badge=row.locator(".account-status .inactive")
    badge.wait_for()
    assert badge.evaluate("node=>getComputedStyle(node).backgroundColor!=='rgba(0, 0, 0, 0)'&&getComputedStyle(node.parentElement).textAlign==='center'")
    contrast="""node=>{
      const light=c=>c.match(/[\\d.]+/g).slice(0,3).map(v=>Number(v)/255)
        .map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
        .reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
      const css=getComputedStyle(node),a=light(css.color),b=light(css.backgroundColor);
      return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    }"""
    for _ in range(2):
        assert badge.evaluate(contrast)>=4.5
        assert admin.locator(".account-status .active").first.evaluate(contrast)>=4.5
        admin.locator("#themeToggle").click()
    print("PASS account status badges match database before and after suspension",flush=True)


def check_sidebar_pages(page,role):
    from playwright.sync_api import expect
    editors={"quotation","detail","billing","tax","receipt","inspection","workDelivery"}
    if role in {"admin","ceo"}:
        editors.add("purchaseOrder")
    workspace={"dashboard","customers","drafts","profile","area","projects","materials","tracking","employees","payroll"}
    if role in {"admin","ceo"}:
        workspace|={"finance","recycle"}
    if role=="admin":
        workspace|={"users","settings","audit","system"}
    nav=page.locator("#sideNav button[data-view]")
    views=nav.evaluate_all("buttons=>buttons.map(button=>button.dataset.view)")
    assert set(views)==editors|workspace|{"history"},(role,views)
    for key in views:
        button=page.locator(f'#sideNav button[data-view="{key}"]')
        button.click()
        expect(button).to_have_attribute("aria-current","page")
        expect(page.locator("#sideNav [aria-current=page]")).to_have_count(1)
        if key in editors:
            expect(page.locator("#docType")).to_have_value(key)
        elif key=="history":
            expect(page.locator("#archive")).to_be_visible()
            expect(page.locator("#archivePages [aria-current=page]")).to_have_count(1)
        else:
            view=page.locator("#workspaceContent")
            expect(view).to_be_visible()
            expect(view).to_have_attribute("data-page",key)
            expect(page.locator("#workspace[aria-busy=true]")).to_have_count(0)
            expect(view.locator(".pagination[aria-busy=true]")).to_have_count(0)
            expect(page.locator("#workspaceMessage")).to_have_text("")
            assert view.evaluate("node=>node.children.length>0"),(role,key)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(role,key)
        check_icons(page)
    if role=="admin":
        check_text_only_row_actions(page)
    page.locator('#sideNav button[data-view="quotation"]').click()
    expect(page.locator("#docType")).to_have_value("quotation")
    print(f"PASS all {len(views)} sidebar pages for {role}, permissions, active state and desktop layout",flush=True)


def exercise_lifecycle(user,ceo,admin,get,post,doc,saved_id,draft):
    def change(page,entity,ident,action,**extra):
        return post(page,"lifecycle",dict(entity=entity,id=ident,action=action,**extra))

    user.locator("[data-view=history]").click()
    row=user.locator(f'#results tr[data-document-id="{saved_id}"]')
    active_snapshot=post(admin,"backup",{}).json()
    assert str(saved_id) not in active_snapshot["documentStates"]
    row.locator('button[data-symbol="more"]').click()
    menu=user.locator(".document-actions-dialog")
    assert menu.locator('[data-symbol="history"]').is_visible()
    assert menu.locator('[data-symbol="check"]').count()==0
    menu.locator("button.danger-action").click()
    dialog=user.locator(".lifecycle-dialog")
    assert str(saved_id) in dialog.inner_text()
    assert get(user,f"documents/{saved_id}").json()["quoteNo"] in dialog.inner_text()
    with user.expect_response(lambda r:r.url.endswith("/lifecycle")) as deleted:
        dialog.locator('button[data-symbol="trash"]').click()
    assert deleted.value.ok
    assert user.locator("[data-view=history][aria-current=page]").count()==1
    assert user.locator("#sideNav [aria-current=page]").count()==1
    assert get(user,f"documents/{saved_id}").status==404
    assert post(admin,"restore",active_snapshot).status==409
    assert get(user,f"documents/{saved_id}").status==404
    print("PASS JSON restore rejects conflicting document state without changing the recycle bin",flush=True)
    assert change(user,"document",saved_id,"restore").status==403
    assert change(admin,"document",saved_id,"restore").ok
    assert change(user,"document",saved_id,"approve").status==403
    assert change(ceo,"document",saved_id,"approve").ok
    assert change(user,"document",saved_id,"delete").ok
    assert change(admin,"document",saved_id,"restore").ok
    assert change(ceo,"draft",draft["id"],"delete").status==403
    user.locator("[data-view=drafts]").click()
    draft_row=user.locator(f'#workspace tbody tr:has([title="{draft["id"]}"])')
    draft_row.locator("button.danger-action").click()
    assert draft["document"]["customer"] in dialog.inner_text()
    with user.expect_response(lambda r:r.url.endswith("/lifecycle")) as deleted_draft:
        dialog.locator('button[data-symbol="trash"]').click()
    assert deleted_draft.value.ok
    assert deleted_draft.value.request.post_data_json["id"]==draft["id"]
    assert change(admin,"draft",draft["id"],"restore").ok
    assert change(user,"draft",draft["id"],"delete").ok
    assert change(admin,"draft",draft["id"],"purge").ok
    assert post(user,"drafts",dict(id=draft["id"],revision=0,document=doc)).status==409
    new_doc={**doc,"quoteNo":"QA-PURGE","archiveId":"","sourceId":""}
    created=post(user,"documents",new_doc)
    ident=created.json()["id"]
    assert change(ceo,"document",ident,"approve").ok
    assert change(admin,"document",ident,"purge").status==409
    from urllib.parse import urlsplit
    port=urlsplit(user.url).port
    cookie="; ".join(f"{item['name']}={item['value']}" for item in user.context.cookies())
    generation=get(user,"me").json()["documentGeneration"]
    def simultaneous_delete(_):
        conn=HTTPConnection("127.0.0.1",port,timeout=15)
        try:
            conn.request("POST","/api/lifecycle",json.dumps(dict(entity="document",id=ident,action="delete")),
                         {"Content-Type":"application/json","Cookie":cookie,"X-CID-Document-Generation":generation})
            response=conn.getresponse()
            response.read()
            return response.status
        finally:
            conn.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(simultaneous_delete,range(2)))==[200,409]
    assert change(admin,"document",ident,"purge").ok
    assert get(user,f"documents/{ident}").status==404
    assert post(user,"documents",new_doc).status==409
    tax={**new_doc,"docType":"tax","quoteNo":"QA-TAX-LIFECYCLE","address":"Test Office"}
    saved=post(user,"documents",tax).json()
    assert change(user,"document",saved["id"],"delete").status==409
    assert change(admin,"document",saved["id"],"purge").status==409
    assert change(user,"document",saved["id"],"cancel",reason="Duplicate request").status==403
    assert change(ceo,"document",saved["id"],"cancel").status==400
    assert change(ceo,"document",saved["id"],"cancel",reason="Duplicate request").ok
    assert get(user,f"documents/{saved['id']}").json()==saved["document"]
    assert post(user,"pdf",dict(document=tax,language="en",orientation="portrait",internal=False)).status==409
    assert post(user,"excel",dict(document=tax)).status==409
    user.locator("[data-view=history]").click()
    user.locator(f'#results tr[data-document-id="{saved["id"]}"] [data-symbol="eye"]').click()
    user.locator("#serverStatus").filter(has_text="เอกสารถูกยกเลิก").wait_for()
    check_cancelled_recycle(user,ceo,admin,get,post,new_doc,saved)
    check_issued_draft_lifecycle(user,ceo,get,post,new_doc)
    snapshot=post(admin,"backup",{}).json()
    assert snapshot["documentStates"][str(saved["id"])][0]=="cancelled"
    assert snapshot["documentStates"][str(ident)][0]=="purged" and snapshot["documentStates"][str(ident)][2]
    assert post(admin,"restore",snapshot).json()=={"companies":0,"documents":0}
    audit=get(admin,"audit").json()
    assert any(e["action"]=="document.cancel" and e["reference"]==str(saved["id"]) and e["actorId"] for e in audit)
    print("PASS archive confirmation, active menu, delete/restore/purge, protected numbering, CEO approval, cancellation and lifecycle audit",flush=True)


def check_issued_draft_lifecycle(user,ceo,get,post,template):
    from uuid import uuid4
    from playwright.sync_api import expect

    draft_id=str(uuid4())
    doc={**template,"quoteNo":"","project":"QA issued draft lifecycle"}
    created=post(user,"drafts",dict(id=draft_id,revision=0,document=doc))
    assert created.ok,created.text()
    issued=post(user,"documents",{**doc,"_draftIssue":{"id":draft_id,"revision":created.json()["revision"]}})
    assert issued.status==201,issued.text()
    target={"entity":"document","id":issued.json()["id"]}
    row=user.locator(f'#workspace tbody tr:has([title="{draft_id}"])')
    button=row.locator('button[data-symbol="record"]')
    for command,expected in (("delete","deleted"),("restore","active"),("delete","deleted"),("purge","purged")):
        assert post(ceo,"lifecycle",{**target,"action":command}).ok
        user.locator("[data-view=drafts]").click()
        expect(row).to_be_visible()
        expect(button).to_have_count(int(expected=="active"))
        result=get(user,"drafts?page=1&q=QA%20issued%20draft%20lifecycle").json()["items"][0]
        assert result["state"]=="issued" and result["issuedDocumentState"]==expected
    print("PASS issued draft action follows deleted, restored and permanently deleted document states",flush=True)


def check_cancelled_recycle(user,ceo,admin,get,post,document,saved):
    from playwright.sync_api import expect
    ident=saved["id"]
    number=saved["document"]["quoteNo"]
    target={"entity":"document","id":ident}
    assert post(user,"lifecycle",{**target,"action":"delete"}).status==403
    ceo.locator("[data-view=history]").click()
    ceo.locator(f'#results tr[data-document-id="{ident}"] [data-symbol="more"]').click()
    ceo.locator(".document-actions-dialog [data-symbol=trash]").click()
    dialog=ceo.locator(".lifecycle-dialog")
    expect(dialog).to_contain_text(number)
    with ceo.expect_response(lambda r:r.url.endswith("/lifecycle")) as moved:
        dialog.locator("button[data-symbol=trash]").click()
    assert moved.value.ok
    expect(ceo.locator(f'#results tr[data-document-id="{ident}"]')).to_have_count(0)
    assert get(ceo,f"documents/{ident}").status==404
    archived=get(admin,"recycle-bin").json()
    entry=next(row for row in archived if row["entity"]=="document" and row["id"]==ident)
    assert entry["cancellationReason"]=="Duplicate request"
    assert entry["protection"]=="accounting"
    assert post(admin,"lifecycle",{**target,"action":"purge"}).status==409
    blocked=post(ceo,"lifecycle/batch",{"action":"empty","items":[entry]}).json()
    assert blocked["changed"]==0 and blocked["skipped"][0]["code"]=="accounting"
    assert get(ceo,f"recycle-bin?page=1&state=protected&q={number}").json()["items"]==[entry]
    assert get(ceo,f"recycle-bin?page=1&state=candidates&q={number}").json()["items"]==[]
    snapshot=post(admin,"backup",{}).json()
    assert snapshot["documentStates"][str(ident)][0]=="cancelled_bin"
    assert post(admin,"restore",snapshot).json()=={"companies":0,"documents":0}

    for i in range(10):
        row=post(user,"documents",{**document,"quoteNo":f"QA-SELECT-{i}"})
        assert row.status==201,row.text()
        assert post(user,"lifecycle",{"entity":"document","id":row.json()["id"],"action":"delete"}).ok
    ceo.locator("[data-view=recycle]").click()
    panel=ceo.locator("#workspace")
    checks=panel.locator("tbody input[type=checkbox]")
    header=panel.locator("thead input[type=checkbox]")
    size=panel.locator("label").filter(has_text="รายการต่อหน้า").locator("select")
    size.select_option("10")
    expect(checks).to_have_count(10)
    header.check()
    expect(panel.locator("tbody input:checked")).to_have_count(10)
    checks.first.uncheck()
    assert header.evaluate("(element) => element.indeterminate")
    header.check()
    expect(panel.locator("tbody input:checked")).to_have_count(10)
    header.uncheck()
    expect(panel.locator("tbody input:checked")).to_have_count(0)
    header.check()
    panel.locator(".page-numbers").get_by_role("button",name="2",exact=True).click()
    expect(panel.locator("tbody tr").filter(has_text=number)).to_be_visible()
    expect(header).not_to_be_checked()
    header.check()
    expect(panel.locator("tbody input:not(:checked)")).to_have_count(0)
    target_row=panel.locator("tbody tr").filter(has_text=number)
    expect(target_row.locator("button[data-symbol=purge]")).to_have_count(1)
    expect(target_row.locator(".recycle-retention")).to_contain_text("ต้องยืนยันรายฉบับ")
    panel.locator("label").filter(has_text="การเก็บรักษา").locator("select").select_option("protected")
    expect(panel.locator("tbody tr").filter(has_text=number)).to_be_visible()
    expect(panel.locator("tbody tr").filter(has_text="QA-SELECT")).to_have_count(0)
    header.check()
    expect(panel.locator(".list-controls > button[data-symbol=purge]").first).to_be_disabled()
    panel.locator("input[type=search]").fill("QA-SELECT-NONE")
    expect(header).to_be_disabled()
    panel.locator("label").filter(has_text="การเก็บรักษา").locator("select").select_option("candidates")
    panel.locator("input[type=search]").fill("QA-SELECT-0")
    disposable=panel.locator("tbody tr").filter(has_text="QA-SELECT-0")
    disposable.locator("button[data-symbol=purge]").click()
    confirm=ceo.locator(".lifecycle-dialog")
    expect(confirm).to_contain_text("QA-SELECT-0")
    with ceo.expect_response(lambda r:r.url.endswith("/lifecycle/batch")) as deleted:
        confirm.locator('button[value="confirmed"]').click()
    assert deleted.value.json()=={"changed":1,"skipped":[]}
    expect(disposable).to_have_count(0)
    assert post(user,"lifecycle/batch",{"action":"restore","items":[entry]}).status==403
    result=post(ceo,"lifecycle/batch",{"action":"restore","items":[entry]}).json()
    assert result=={"changed":1,"skipped":[]}
    assert get(ceo,f"document-state/{ident}").json()["state"]=="cancelled"
    assert get(ceo,f"document-state/{ident}").json()["reason"]=="Duplicate request"
    assert get(ceo,f"documents/{ident}").json()==saved["document"]
    assert post(admin,"lifecycle",{**target,"action":"delete"}).ok
    assert post(ceo,"lifecycle/batch",{"action":"restore","items":[entry]}).json()["changed"]==0
    assert post(admin,"lifecycle",{**target,"action":"restore"}).ok
    events={e["action"] for e in get(admin,"audit").json() if e["reference"]==str(ident) and e["actorId"]}
    assert {"document.cancel","document.delete","document.restore"}<=events

    tax={**document,"docType":"tax","quoteNo":"QA-TAX-PURGE-SAFE"}
    created=post(user,"documents",tax)
    assert created.status==201,created.text()
    test_id=created.json()["id"]
    test_item={"entity":"document","id":test_id}
    assert post(ceo,"lifecycle",{**test_item,"action":"cancel","reason":"Test fixture"}).ok
    assert post(ceo,"lifecycle",{**test_item,"action":"delete"}).ok
    record=next(row for row in get(ceo,"recycle-bin").json() if row["number"]==tax["quoteNo"])
    confirm_purge={**test_item,"action":"purge","changed":record["changed"]}
    evidence={"basis":"test","reason":"Never officially issued"}
    assert post(user,"lifecycle",{**confirm_purge,"retention":evidence}).status==403
    assert post(ceo,"lifecycle",{**confirm_purge,"retention":{"basis":"test","reason":" "}}).status==400
    assert post(ceo,"lifecycle",{**confirm_purge,"retention":{"basis":"retention_complete","reason":"Missing evidence"}}).status==400
    assert post(ceo,"lifecycle",{**confirm_purge,"changed":"stale","retention":evidence}).status==409
    panel.locator("label").filter(has_text="การเก็บรักษา").locator("select").select_option("protected")
    panel.locator("input[type=search]").fill(tax["quoteNo"])
    panel.locator("tbody tr").filter(has_text=tax["quoteNo"]).locator("button[data-symbol=purge]").click()
    expect(dialog).to_contain_text(tax["quoteNo"])
    dialog.locator("[name=retentionBasis]").select_option("test")
    dialog.locator("[name=retentionReason]").fill(evidence["reason"])
    with ceo.expect_response(lambda r:r.url.endswith("/api/lifecycle")) as purged:
        dialog.locator("button[data-symbol=purge]").click()
    assert purged.value.ok
    expect(panel.locator("tbody tr").filter(has_text=tax["quoteNo"])).to_have_count(0)
    snapshot=post(admin,"backup",{}).json()
    assert snapshot["documentStates"][str(test_id)][0]=="purged"
    assert snapshot["documentStates"][str(test_id)][3]=="test: Never officially issued"
    assert next(row[2] for row in snapshot["documents"] if row[0]==test_id)=={"docType":"tax","quoteNo":tax["quoteNo"]}
    assert post(user,"documents",tax).status==409
    assert any(e["action"]=="document.purge" and e["reference"]==str(test_id) and e["actorId"] for e in get(admin,"audit").json())
    print("PASS approved purge, cancelled accounting confirmation and audit, protected bulk skip, backup and paged selection",flush=True)
