"""Rehearse the approved document reset on a disposable, restored MySQL database."""
from concurrent.futures import ThreadPoolExecutor
import json
import secrets
import threading
import uuid

from playwright.sync_api import sync_playwright

from backend import auth, database, server, workflow
from deployment import document_reset
from desktop import DesktopHandler, DesktopServer


def read_tables(conn,tables):
    with conn.cursor() as cur:
        result={}
        for table in tables:
            cur.execute(f"SELECT * FROM {table} ORDER BY 1")
            result[table]=cur.fetchall()
        return result


def exercise(admin,root,plan_file):
    assert database.CONFIG==root/"test.json"
    approved=json.loads(plan_file.read_text("utf-8"))
    settings=("app_users","app_identities","companies","customer_accounts","app_profiles","schema_versions")
    preserved=read_tables(admin,settings)
    with admin.cursor() as cur:
        cur.execute("SELECT * FROM documents WHERE id NOT IN ("+",".join(["%s"]*len(approved["documents"]))+") ORDER BY id",
                    tuple(item["id"] for item in approved["documents"]))
        remaining=cur.fetchall()
        cur.execute("SELECT COUNT(*) FROM app_audit")
        audits=cur.fetchone()[0]
        cur.execute("SELECT payload FROM app_settings WHERE name='company'")
        company=cur.fetchone()
        cur.execute("SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='documents'")
        auto_increment=cur.fetchone()[0]
        cur.execute("SELECT i.username FROM app_identities i JOIN app_users u ON i.account_key=u.username "
                    "WHERE i.role='admin' AND u.active=1 LIMIT 1")
        actor=cur.fetchone()[0]
        cur.execute("SELECT d.id FROM documents d WHERE JSON_UNQUOTE(JSON_EXTRACT(d.payload,'$.docType')) IN ('billing','tax') LIMIT 1")
        tax=cur.fetchone()[0]
        try:
            document_reset.preview(cur,[tax],(),approved["year"],approved["series"])
        except ValueError as error:
            assert "protected" in str(error)
        else:
            raise AssertionError("An accounting document was accepted for reset")
        admin.begin()
        try:
            result=document_reset.apply(cur,approved,root/"cutover-backup",actor)
            admin.commit()
        except BaseException:
            admin.rollback()
            raise
        finally:
            cur.execute("SELECT RELEASE_ALL_LOCKS()")
        assert result["counts"]==approved["counts"]
        cur.execute("SELECT * FROM documents ORDER BY id")
        assert cur.fetchall()==remaining
        cur.execute("SELECT COUNT(*) FROM app_drafts")
        assert cur.fetchone()[0]==approved["remainingDrafts"]
        cur.execute("SELECT COUNT(*) FROM app_audit")
        assert cur.fetchone()[0]==audits+1
        cur.execute("SELECT payload FROM app_settings WHERE name='company'")
        assert cur.fetchone()==company
        cur.execute("SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='documents'")
        assert cur.fetchone()[0]==auto_increment
    assert read_tables(admin,settings)==preserved
    print("PASS checked reset plan, preserved accounting documents, customer/user rows, audit and AUTO_INCREMENT",flush=True)

    template=dict.fromkeys(server.FIELDS,"")
    template.update(date=f'{approved["year"]}-12-10',vat="7",items=[])
    assert server.valid_document(template)
    jobs=list(workflow.PREFIX)+["quotation"]*4
    def save(kind):
        with database.cursor(None) as (cur,mysql):
            workflow.lock(cur,mysql)
            state=workflow.check_generation(cur,result["generation"])
            return kind,workflow.add_document(cur,mysql,{**template,"docType":kind},
                                              server.DOC_TYPES,locked=True,ledger=state)
    with ThreadPoolExecutor(max_workers=6) as pool:
        saved=list(pool.map(save,jobs))
    assert len({item["quoteNo"] for _,item in saved})==10
    assert all(item["id"]>=auto_increment for _,item in saved)
    for kind,first in approved["starts"].items():
        numbers=sorted(item["quoteNo"] for doc_type,item in saved if doc_type==kind)
        assert numbers[0]==first,(kind,numbers,first)
        assert [int(value.rsplit("-",1)[-1]) for value in numbers]==list(range(1,len(numbers)+1))
    print("PASS 10 concurrent test documents on isolated MySQL, one sequence per document type",flush=True)
    reopen_after_reset(admin,actor,template,result["generation"])


def reopen_after_reset(admin,actor,template,generation):
    password=secrets.token_urlsafe(20)
    with admin.cursor() as cur:
        cur.execute("UPDATE app_users SET password_hash=%s WHERE username=(SELECT account_key FROM app_identities WHERE username=%s)",
                    (auth.password_hash(password),actor))
    with DesktopServer(("127.0.0.1",0),DesktopHandler) as http,sync_playwright() as playwright:
        server.PORT=http.server_port
        http.launch_lock=threading.Lock()
        http.launch_token=secrets.token_urlsafe(32)
        http.session=secrets.token_urlsafe(32)
        worker=threading.Thread(target=http.serve_forever,daemon=True)
        worker.start()
        try:
            browser=playwright.chromium.launch(executable_path=str(server.find_browser()))
            page=browser.new_page()
            url=f"http://127.0.0.1:{http.server_port}"
            page.goto(url+"/launch/"+http.launch_token)
            page.fill("#username",actor)
            page.fill("#password",password)
            page.locator("form button").click()
            page.wait_for_selector("#userIdentity:not(:empty)")
            assert page.evaluate("identity.documentGeneration")==generation
            draft={"id":str(uuid.uuid4()),"revision":0,"document":template}
            stale=page.request.post(url+"/api/drafts",data=draft)
            assert stale.status==409,stale.text()
            accepted=page.request.post(url+"/api/drafts",data=draft,headers={"X-CID-Document-Generation":generation})
            assert accepted.status==200,accepted.text()
            legacy_relay=page.request.post(url+"/api/drafts",data={**draft,"_documentGeneration":generation})
            assert legacy_relay.status==200 and legacy_relay.json()["revision"]==1
            user_id=page.evaluate("identity.id")
            page.evaluate("(id)=>localStorage.setItem('thai-boq-v1-user-'+id, JSON.stringify({project:'Retired local draft'}))",user_id)
            page.reload()
            page.wait_for_selector("#userIdentity:not(:empty)")
            assert page.input_value("#project")!="Retired local draft"
            browser.close()
        finally:
            http.shutdown()
            worker.join()
    print("PASS server rejects stale writes and the app quarantines drafts from the retired ledger",flush=True)
