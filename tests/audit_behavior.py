"""Regression checks for request contracts and recovery after normal service failures."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from email.message import Message
from io import BytesIO
import gzip
import json
import re
import sqlite3
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from backend import auth, customers, database, employees, http_input, management, network, pagination, server, workflow


def audit_limit_mysql(admin,get):
    assert database.CONFIG.name=="test.json"
    operator=get(admin,"me").json()
    moment=datetime.now(timezone.utc)-timedelta(seconds=1)
    with database.cursor(None) as (cur,mysql):
        assert mysql
        cur.execute("SELECT COUNT(*) FROM app_audit")
        before=cur.fetchone()[0]
        cur.executemany("INSERT INTO app_audit VALUES (%s,%s,'QA','employee.create',%s)",[
            (str(uuid4()),(moment+timedelta(microseconds=i)).isoformat(),f"AUD380-{i:04}") for i in range(1000)])
        ref=str(uuid4())+" · เอกสารทดสอบ " + "EXAMPLE-"*8
        actor="ฝ่ายผลิต-Production-"*5
        management.mark(cur,mysql,{**operator,"username":actor},"employee.status_change",ref)
        management.mark(cur,mysql,operator,"employee.create","AUD380-new")
        cur.execute("SELECT COUNT(*) FROM app_audit")
        assert cur.fetchone()[0]==before+1002
    first=get(admin,"audit?page=1&size=20").json()
    last=get(admin,"audit?page=26&size=20").json()
    assert first["total"]==last["total"]==500 and last["page"]==25
    assert first["items"][0]["reference"]=="AUD380-new"
    assert not {item["reference"] for item in first["items"]}&{item["reference"] for item in last["items"]}
    assert get(admin,"audit?q=AUD380-0000").json()["total"]==0
    admin.locator("[data-view=audit]").click()
    admin.locator("[data-page=audit] tbody tr").first.locator("td").first.filter(has_text=re.compile(r"^1$")).wait_for()
    assert first["items"][1]["reference"]==ref
    cells=admin.locator("[data-page=audit] tbody tr").nth(1).locator("td")
    assert cells.nth(4).locator("span").get_attribute("title")==ref
    assert actor in cells.nth(2).locator("span").get_attribute("title")
    viewport=admin.viewport_size
    for width,lang in ((1920,"th"),(1366,"en"),(1093,"th"),(911,"en"),(390,"th")):
        admin.set_viewport_size({"width":width,"height":800})
        admin.locator("#languageSwitch summary").click()
        admin.locator(f"#languageSwitch [data-language={lang}]").click()
        admin.locator("#themeToggle").click()
        assert admin.evaluate("document.documentElement.scrollWidth<=innerWidth"),width
        assert cells.first.bounding_box()["width"]<86
        assert cells.nth(1).locator("time").evaluate("t=>t.scrollWidth<=t.clientWidth"),width
        assert cells.nth(4).locator("span").evaluate("s=>s.scrollWidth>s.clientWidth")
        assert cells.first.bounding_box()["height"]<=90
    admin.locator("#themeToggle").click()
    admin.set_viewport_size(viewport)
    print("PASS MySQL audit capped at 500; newest activity visible, full history retained",flush=True)


class RequestTests(TestCase):
    def test_library_restore_detects_active_snapshot_conflict_with_deleted_target(self):
        row=[5,"QA",{"docType":"quotation"}]
        snapshot={"companies":[],"documents":[row],"customerStates":{},"customerLinks":{},
                  "documentStates":{"5":["deleted","2026-12-23",None,None]}}
        incoming={"format":"cid-boq-library-v1","companies":[],"documents":[row]}
        with patch.object(workflow,"snapshot",return_value=snapshot):
            with self.assertRaisesRegex(workflow.Conflict,"Conflicting document state"):
                workflow.restore(None,False,{**incoming,"documentStates":{}},lambda _:True,lambda _:True,locked=True)
            self.assertEqual(workflow.restore(None,False,incoming,lambda _:True,lambda _:True,locked=True),
                             {"companies":0,"documents":0})

    def test_static_snapshot_is_complete_and_only_caches_packaged_assets(self):
        with patch.object(server,"_static_content",{}):
            server.preload_assets()
            original=dict(server._static_content)
            self.assertEqual(set(original),server.STATIC_FILES)
            with patch.object(server.Path,"read_bytes",side_effect=FileNotFoundError):
                with self.assertRaises(FileNotFoundError):
                    server.preload_assets()
                for file,content in original.items():
                    self.assertEqual(server.asset_bytes(file),content)
                with self.assertRaises(FileNotFoundError):
                    server.asset_bytes(server.DB)
                self.assertIn("function showDocument",server.print_template.__wrapped__())

    def test_customer_names(self):
        for name,expected in [("บริษัท ทดสอบ จำกัด (QA Ltd.)",("บริษัท ทดสอบ จำกัด","QA Ltd.")),
                              ("บริษัท ทดสอบ (สำนักงานใหญ่)",("บริษัท ทดสอบ (สำนักงานใหญ่)","")),
                              ("QA (North)",("","QA (North)"))]:
            self.assertEqual(customers.names({"customer":name}),expected)
        for bad in ({"customerTh":" "},{"customerEn":123},{"customerEn":"a"*301}):
            with self.assertRaises(ValueError):
                customers.profile_fields(bad)
        profile=customers.profile_fields({"customerTh":"ไทย","customerEn":"Thai","branch":"2"})
        self.assertTrue(customers.matches_profile({"customer":"Thai","branch":"2"},profile))
        self.assertFalse(customers.matches_profile({"customer":"Thai","branch":"3"},profile))
        self.assertTrue(customers.backup_profile(profile))
        self.assertFalse(customers.backup_profile({"customerTh":"ไทย"}))
        self.assertFalse(customers.backup_profile({**profile,"customerEn":"Other"}))

    def test_customer_status_is_a_separate_grant(self):
        for role in ("standard","ceo","admin"):
            self.assertTrue(customers.can_change_status({"role":role}))
        self.assertFalse(customers.can_change_status({"role":"unregistered"}))
        for role,action in (("unregistered","suspend"),("unregistered","reactivate"),
                            ("standard","delete"),("ceo","delete")):
            with self.subTest(role=role,action=action),self.assertRaises(PermissionError):
                customers.save(None,False,{"role":role},{"action":action})

    def test_employee_totals_include_unmapped_records_without_misclassification(self):
        conn=self.enterContext(closing(sqlite3.connect(":memory:")))
        cur=conn.cursor()
        for table,columns in (employees.TABLES|employees.DETAIL_TABLES).items():
            cur.execute(f"CREATE TABLE {table}({columns})")
        empty=employees.directory(cur,False,pagination.Page(""))
        self.assertEqual(empty["directoryTotal"],0)
        self.assertEqual(empty["counts"],dict(working=0,suspended=0,resigned=0))
        for i,status in enumerate(("working","working","unexpected","resigned")):
            cur.execute("INSERT INTO employees VALUES (?,?,?,?,?,1,'')",(str(i),f"E{i}","Same name","",status))
        cur.execute("INSERT INTO employee_details VALUES ('3','',1)")
        result=employees.directory(cur,False,pagination.Page("filter=suspended"))
        self.assertEqual(result["total"],0)
        self.assertEqual(result["directoryTotal"],3)
        self.assertEqual(result["unknownStatusCount"],1)
        self.assertEqual(result["counts"],dict(working=2,suspended=0,resigned=0))
        archived=employees.directory(cur,False,pagination.Page("state=archived"),True)
        self.assertEqual(archived["directoryTotal"],archived["counts"]["resigned"])
        self.assertEqual(archived["directoryTotal"],1)
        with self.assertRaises(PermissionError):
            employees.directory(cur,False,pagination.Page("state=archived"))

    def test_audit_window_limits_before_filtering_and_preserves_rows(self):
        conn=self.enterContext(closing(sqlite3.connect(":memory:")))
        conn.execute(f"CREATE TABLE app_audit({management.TABLES['app_audit']})")
        conn.execute("CREATE TABLE app_audit_actors(audit_id TEXT PRIMARY KEY,user_id TEXT)")
        user={"role":"admin","id":"test-admin","username":"QA"}
        base=datetime(2025,1,1,tzinfo=timezone.utc)

        @contextmanager
        def cursor(_):
            yield conn.cursor(),False

        start=0
        with patch.object(management.database,"cursor",cursor):
            for size in (499,500,501,1000):
                conn.executemany("INSERT INTO app_audit VALUES (?,?,?,?,?)",[(str(i),(base+timedelta(seconds=i)).isoformat(),
                    "QA","employee.create",f"ACT-{i:04}") for i in range(start,size)])
                start=size
                first=management.get("/api/audit",None,user,pagination.Page("size=20"))
                last=management.get("/api/audit",None,user,pagination.Page("page=999&size=20"))
                assert first["total"]==min(size,500) and last["page"]==25
                assert first["items"][0]["reference"]==f"ACT-{size-1:04}"
                assert last["items"][-1]["reference"]==f"ACT-{max(0,size-500):04}"
            old=management.get("/api/audit",None,user,pagination.Page("q=ACT-0000"))
            assert old["total"]==0
            ascending=management.get("/api/audit",None,user,pagination.Page("sort=asc&filter=directory"))
            assert ascending["items"][0]["reference"]=="ACT-0500"
            management.mark(conn.cursor(),False,user,"employee.create","NEW")
            items=management.get("/api/audit",None,user)
            assert len(items)==500 and items[0]["reference"]=="NEW" and items[-1]["reference"]=="ACT-0501"
            assert conn.execute("SELECT COUNT(*) FROM app_audit").fetchone()[0]==1001

    def test_empty_list_skips_loading_rows(self):
        conn=self.enterContext(closing(sqlite3.connect(":memory:")))
        conn.execute("CREATE TABLE items(name TEXT)")
        conn.execute("INSERT INTO items VALUES ('present')")
        queries=[]
        conn.set_trace_callback(queries.append)
        rows,meta=pagination.Page("page=4&q=missing").read(
            conn.cursor(),False,"SELECT name","FROM items WHERE 1=1",(),("name",),("name",))
        self.assertEqual((rows,meta),([],dict(total=0,page=1,size=20)))
        self.assertEqual(len(queries),1)

    def parse(self,body):
        headers=Message()
        headers["Content-Type"]="application/json"
        headers["Content-Length"]=str(len(body))
        return http_input.json_body(SimpleNamespace(headers=headers,rfile=BytesIO(body)),1000)

    def test_json_field_and_number_contract(self):
        self.assertEqual(self.parse(b'{"scale":1.25,"number":"101"}'),{"scale":1.25,"number":"101"})
        for body in (b'{"scale":1,"scale":2}',b'{"scale":NaN}',b'{"scale":1e9999}'):
            with self.subTest(body=body),self.assertRaises(http_input.RequestError) as error:
                self.parse(body)
            self.assertEqual(error.exception.status,400)

    def test_json_unicode_contract(self):
        self.assertEqual(self.parse(br'{"name":"\u0e44\u0e17\u0e22 \ud83d\ude00"}'),{"name":"ไทย 😀"})
        for body in (br'{"\ud800":1}',br'{"names":["\udfff"]}'):
            with self.subTest(body=body),self.assertRaises(http_input.RequestError) as error:
                self.parse(body)
            self.assertEqual(error.exception.status,400)

    def test_logout_still_revokes_session_if_mysql_is_unavailable(self):
        headers=Message()
        headers["Content-Type"]="application/json"
        headers["Cookie"]="cid_login=qa-session"
        request=SimpleNamespace(headers=headers)
        with patch.dict(auth._sessions,{"qa-session":(float("inf"),"synthetic-id","",0)},clear=True), \
             patch.object(server.database,"cursor",side_effect=OSError("MySQL unavailable")), \
             patch.object(auth,"respond") as respond:
            server.Handler.sign_out(request)
            self.assertIsNone(auth.session_for(request))
            respond.assert_called_once_with(request,204,"; Max-Age=0")

    def test_offline_proxy_replies_without_exposing_upstream_errors(self):
        class Request(SimpleNamespace):
            def local_request(self):return True
            def reply(self,status,payload):
                self.reply_status=status
                self.payload=payload
        request=Request(path="/api/me",command="GET",headers=Message(),
                        server=SimpleNamespace(upstream=("127.0.0.1",18443,None)))
        with patch.object(network.HTTPSConnection,"connect",side_effect=OSError("private diagnostic")):
            network.relay(request)
        self.assertEqual(request.reply_status,503)
        self.assertNotIn("private diagnostic",request.payload["error"])

    def test_proxy_streams_download_in_bounded_chunks(self):
        payload=b"test data\n"*30000
        buffer=BytesIO(payload)
        def read(size):
            self.assertLessEqual(size,64*1024)
            return buffer.read(size)
        response=SimpleNamespace(status=200,length=len(payload),read=read,close=lambda:None,
            getheader=lambda name,default=None:{"Content-Type":"application/pdf","X-CID-Version":"test"}.get(name,default))
        conn=SimpleNamespace(connect=lambda:None,request=lambda *a:None,getresponse=lambda:response,
                             close=lambda:None,sock=SimpleNamespace(settimeout=lambda seconds:None))
        headers={}
        statuses=[]
        request=SimpleNamespace(path="/api/pdf",command="GET",headers=Message(),
            server=SimpleNamespace(upstream=("127.0.0.1",18443,None)),local_request=lambda:True,
            send_response=statuses.append,send_header=headers.__setitem__,end_headers=lambda:None,wfile=BytesIO())
        with patch.object(network,"HTTPSConnection",return_value=conn):
            network.relay(request)
        self.assertEqual(statuses,[200])
        self.assertEqual(request.wfile.getvalue(),payload)
        self.assertEqual(headers["Content-Length"],str(len(payload)))
        self.assertEqual(headers["X-CID-Version"],"test")


class ConnectionReuseTests(TestCase):
    class Connection:
        def __init__(self):
            self.statements,self.closed,self.alive=[],False,True
        def cursor(self):
            run=SimpleNamespace(execute=lambda sql,*a:self.statements.append(sql),fetchall=lambda:(),close=lambda:None)
            return run
        def commit(self):self.statements.append("COMMIT")
        def ping(self,reconnect):
            if not self.alive:raise OSError("server restarted")
        def close(self):self.closed=True

    def setUp(self):
        self.made=[]
        def connect(cfg):
            self.made.append(self.Connection())
            return self.made[-1]
        for item in (patch.object(database,"mysql",side_effect=connect),patch.dict(database._idle,clear=True),
                     patch.object(database,"settings",return_value={"port":1,"secret":"s"}),
                     patch.object(database,"CONFIG",SimpleNamespace(exists=lambda:True))):
            item.start()
            self.addCleanup(item.stop)

    def use(self,statement="SELECT 1"):
        with database.cursor(None) as (cur,mysql):
            self.assertTrue(mysql)
            cur.execute(statement)

    def test_one_connection_serves_later_requests_and_drops_its_locks(self):
        self.use("first")
        self.use("second")
        self.assertEqual(len(self.made),1)
        self.assertEqual(self.made[0].statements,["first","COMMIT","SELECT RELEASE_ALL_LOCKS()",
                                                  "second","COMMIT","SELECT RELEASE_ALL_LOCKS()"])

    def test_failure_closes_the_connection_instead_of_keeping_it(self):
        with self.assertRaises(ValueError),database.cursor(None):
            raise ValueError("write refused")
        self.assertTrue(self.made[0].closed)
        self.assertNotIn("COMMIT",self.made[0].statements)
        self.use()
        self.assertEqual(len(self.made),2)

    def test_dead_connection_is_replaced(self):
        self.use()
        self.made[0].alive=False
        self.use()
        self.assertEqual([c.closed for c in self.made],[True,False])

    def test_idle_connections_are_limited(self):
        key=(1,"s")
        for _ in range(database.IDLE_LIMIT+3):
            database.checkin(key,self.Connection())
        self.assertEqual(len(database._idle[key]),database.IDLE_LIMIT)


class StaticFileTests(TestCase):
    def fetch(self,path,**headers):
        sent=[]
        request=SimpleNamespace(headers=headers,send_response=lambda status:sent.append(("status",status)),
            send_header=lambda name,value:sent.append((name,value)),end_headers=lambda:None,wfile=BytesIO())
        request.reply=lambda *a:server.Handler.reply(request,*a)
        server.Handler.static_reply(request,server.PUBLIC_ASSETS[path])
        return dict(sent),request.wfile.getvalue()

    def test_program_files_are_compressed_and_revalidated(self):
        source=server.PUBLIC_ASSETS["/frontend/payroll.js"].read_bytes()
        headers,body=self.fetch("/frontend/payroll.js",**{"Accept-Encoding":"gzip, br"})
        self.assertEqual((headers["status"],headers["Cache-Control"],headers["Content-Encoding"]),(200,"no-cache","gzip"))
        self.assertEqual(gzip.decompress(body),source)
        self.assertLess(len(body),len(source)//2)
        plain,body=self.fetch("/frontend/payroll.js")
        self.assertNotIn("Content-Encoding",plain)
        self.assertEqual(body,source)
        again,body=self.fetch("/frontend/payroll.js",**{"If-None-Match":headers["ETag"]})
        self.assertEqual((again["status"],body),(304,b""))
        self.assertNotIn("Content-Length",again)

    def test_business_data_is_still_never_stored(self):
        sent={}
        request=SimpleNamespace(send_response=lambda status:None,send_header=sent.__setitem__,
                                end_headers=lambda:None,wfile=BytesIO())
        server.Handler.reply(request,200,{"total":1})
        self.assertEqual(sent["Cache-Control"],"no-store")
        self.assertNotIn("ETag",sent)


def retry_draft(page,get):
    page.locator("#project").fill("QA Draft before interruption")
    def lose_reply(route):
        response=route.fetch()
        assert response.ok,response.text()
        route.abort("failed")
    route_pattern="**/api/drafts"
    page.route(route_pattern,lose_reply,times=1)
    page.evaluate("()=>autosave()")
    assert page.evaluate("!!draftPending")
    page.reload()
    page.wait_for_selector("#userIdentity:not(:empty)")
    assert page.evaluate("!!draftPending && data.project==='QA Draft before interruption'")
    page.locator("#project").fill("QA Draft after interruption")
    page.evaluate("()=>autosave()")
    assert page.evaluate("draftPending===null && draftSaved===JSON.stringify(data)")
    ident=page.evaluate("draftId")
    saved=next(item for item in get(page,"drafts").json() if item["id"]==ident)
    assert saved["revision"]==2 and saved["document"]["project"]=="QA Draft after interruption"
    print("PASS lost draft response, reopen and save latest edit without duplicate revision",flush=True)


def correct_rejected_draft(page,get):
    route_pattern="**/api/drafts"
    page.evaluate("()=>{data.companyId=crypto.randomUUID()}")
    page.locator("#project").fill("QA draft with missing customer")
    with page.expect_response(lambda response:response.url.endswith("/drafts")) as rejected:
        page.evaluate("()=>autosave()")
    assert rejected.value.status==400,rejected.value.text()
    assert page.evaluate("!draftPending && !readLocal(key+'-draft-pending')")
    assert page.evaluate("JSON.parse(readLocal(key)).project==='QA draft with missing customer'")

    requests=[]
    page.route(route_pattern,lambda route:(requests.append(route.request),route.continue_()))
    page.evaluate("()=>autosave()")
    assert not requests
    page.evaluate("()=>{data.companyId=''}")
    page.locator("#project").fill("QA draft after correcting the customer")
    page.evaluate("()=>autosave()")
    assert len(requests)==1
    ident=page.evaluate("draftId")
    saved=next(item for item in get(page,"drafts").json() if item["id"]==ident)
    assert saved["revision"]==1 and saved["document"]["project"]=="QA draft after correcting the customer"
    page.close()
    print("PASS corrected draft syncs after a rejected customer without retrying unchanged data",flush=True)


def recover_local_storage(page,get):
    identifier=page.evaluate("draftId")
    page.evaluate("""()=>{
        localStorage.setItem(key,JSON.stringify({...data,items:[{qty:'broken'}]}));
        localStorage.setItem(key+'-draft',JSON.stringify({id:draftId,revision:0}));
        localStorage.setItem(key+'-draft-pending',JSON.stringify({id:draftId,revision:0,snapshot:'{'}));
        localStorage.setItem(key+'-pending','{');
    }""")
    page.reload()
    page.wait_for_selector("#userIdentity:not(:empty)")
    assert page.evaluate("""()=>{
        const stored=Object.keys(localStorage);
        return [key,key+'-draft-pending'].every(k=>stored.some(s=>s.startsWith(k+'-recovery-')));
    }""")
    assert page.evaluate("draftId")!=identifier
    page.locator("#project").fill("QA recovered local storage")
    page.evaluate("()=>autosave()")
    assert any(row["document"]["project"]=="QA recovered local storage" for row in get(page,"drafts").json())

    def lose_reply(route):
        response=route.fetch()
        assert response.status==201,response.text()
        route.abort("failed")

    page.route("**/api/documents",lose_reply,times=1)
    page.locator("#quoteNo").fill("QA-LOCAL-RECOVERY")
    page.evaluate("""()=>{
        Storage.prototype.setItem=()=>{throw new DOMException('Storage unavailable','QuotaExceededError')};
    }""")
    page.locator("#storeDoc").click()
    page.wait_for_function("()=>!document.getElementById('storeDoc').disabled&&!!inMemoryDocumentSave")
    expected=page.evaluate("inMemoryDocumentSave.id")
    with page.expect_response(lambda response:response.url.endswith("/documents")) as retried:
        page.locator("#storeDoc").click()
    assert retried.value.ok,retried.value.text()
    assert retried.value.request.headers["idempotency-key"]==expected
    page.wait_for_function("()=>!!data.archiveId&&!document.getElementById('storeDoc').disabled")
    archived=page.evaluate("data.archiveId")
    page.reload()
    page.wait_for_selector("#userIdentity:not(:empty)")
    page.evaluate("""()=>{
        draftSaved=JSON.stringify(data);
        draftPending=null;
        const doc={...data,project:'QA draft from pending snapshot'};
        const id=crypto.randomUUID();
        localStorage.setItem(key,'{');
        localStorage.setItem(key+'-draft',JSON.stringify({id,revision:0}));
        localStorage.setItem(key+'-draft-pending',JSON.stringify({id,revision:0,snapshot:JSON.stringify(doc)}));
    }""")
    page.reload()
    page.wait_for_selector("#userIdentity:not(:empty)")
    assert page.evaluate("data.project==='QA draft from pending snapshot'&&!!draftPending")
    assert get(page,f"documents/{archived}").ok
    page.close()
    print("PASS malformed local draft and save metadata, storage denial and duplicate-safe issue retry",flush=True)


def issuer_history(admin,user,get,post,template):
    previous=get(user,"company-info").json()
    first={**template,"quoteNo":"QA-LEGAL-ISSUER","archiveId":"","sourceId":"","companyId":"","signatureMode":"manual"}
    saved=post(user,"documents",first)
    assert saved.status==201,saved.text()
    original=saved.json()
    initial=json.loads(original["document"]["issuerSnapshot"])
    assert initial==previous
    updated={**previous,"nameEn":"QA Updated Company"}
    assert post(admin,"settings",updated).ok
    try:
        from io import BytesIO
        import openpyxl
        from pypdf import PdfReader
        job=dict(document={**original["document"],"archiveId":str(original["id"])},language="en",
                 orientation="portrait",internal=False,title="QA",details="",footer="",issuer="")
        live=post(user,"pdf",job)
        assert live.ok and updated["nameEn"] in PdfReader(BytesIO(live.body())).pages[0].extract_text()
        evidence=post(user,"pdf",{**job,"edition":"original"})
        assert evidence.ok and initial["nameEn"] in PdfReader(BytesIO(evidence.body())).pages[0].extract_text()
        excel=post(user,"excel",job)
        assert excel.ok and updated["nameEn"] in openpyxl.load_workbook(BytesIO(excel.body())).worksheets[0]["A3"].value
        revision=post(user,"documents",{**original["document"],"archiveId":str(original["id"])})
        assert revision.status==201,revision.text()
        assert json.loads(revision.json()["document"]["issuerSnapshot"])==initial
        new=post(user,"documents",{**first,"quoteNo":"QA-LEGAL-ISSUER-NEW"})
        assert new.status==201,new.text()
        assert json.loads(new.json()["document"]["issuerSnapshot"])==updated
    finally:
        assert post(admin,"settings",previous).ok
    print("PASS authoritative issuer snapshot for new documents and preserved issuer for revisions",flush=True)


class SignInLimitTests(TestCase):
    def attempt(self,address,name,password="wrong-password",verifier=""):
        body=json.dumps({"username":name,"password":password}).encode()
        headers=Message()
        headers["Content-Type"],headers["Content-Length"]="application/json",str(len(body))
        answered=[]
        request=SimpleNamespace(headers=headers,rfile=BytesIO(body),client_address=(address,50000),
            server=SimpleNamespace(hosted=True),send_response=answered.append,
            send_header=lambda *values:None,end_headers=lambda:None)
        row=(verifier,"synthetic-id",name,0) if verifier else None
        with patch.object(auth,"lookup_account",return_value=row), patch.object(management,"mark"):
            auth.login(request,lambda db:closing_cursor(),None,None)
        return answered[0]

    def reset(self):
        for store in (auth._failures,auth._pending,auth._sessions,auth._known):
            store.clear()

    def setUp(self):
        self.reset()
        self.addCleanup(self.reset)
        patcher=patch.object(auth,"ITERATIONS",1)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_guessing_from_one_computer_does_not_lock_the_account_elsewhere(self):
        verifier=auth.password_hash("correct-password")
        self.assertEqual(self.attempt("192.0.2.9","Office01","correct-password",verifier),204)
        self.assertEqual([self.attempt("192.0.2.66","Office01") for _ in range(9)],[401]*8+[429])
        self.assertEqual(self.attempt("192.0.2.9","Office01","correct-password",verifier),204)
        self.assertEqual(self.attempt("192.0.2.10","Office01","correct-password",verifier),204)

    def test_one_computer_and_many_computers_are_both_limited(self):
        self.assertEqual([self.attempt("192.0.2.66",f"user{n}") for n in range(41)],[401]*40+[429])
        verifier=auth.password_hash("correct-password")
        self.assertEqual(self.attempt("192.0.2.9","Office01","correct-password",verifier),204)
        results=[self.attempt(f"192.0.2.{100+n}","Office01") for n in range(31)]
        self.assertEqual(results,[401]*30+[429])
        # The computer that signed in before is not blocked by the others.
        self.assertEqual(self.attempt("192.0.2.9","Office01","correct-password",verifier),204)

    def test_a_full_failure_table_never_refuses_a_new_computer(self):
        with patch.object(auth,"FAILURE_KEYS",4):
            self.assertEqual([self.attempt(f"192.0.2.{n}","Office01") for n in range(1,10)],[401]*9)
            self.assertLessEqual(len(auth._failures),4)

    def test_one_computer_cannot_take_every_connection(self):
        host=network.OfficeServer(("127.0.0.1",0),None,bind_and_activate=False)
        self.addCleanup(host.server_close)
        admitted=[host.admit("192.0.2.66") for _ in range(network.PER_ADDRESS+5)]
        self.assertEqual(sum(admitted),network.PER_ADDRESS)
        self.assertTrue(host.admit("192.0.2.9"))
        host.leave("192.0.2.66")
        self.assertTrue(host.admit("192.0.2.66"))


@contextmanager
def closing_cursor():
    yield None,False
