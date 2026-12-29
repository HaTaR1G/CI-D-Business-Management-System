"""Restore a verified full backup to a new, isolated loopback MySQL instance."""
from pathlib import Path
import subprocess
import os
import secrets
import socket
import tempfile
import time
import json
import pymysql
import win32crypt
import base64
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from backend import database as db, mysql_backup, management, workflow, server
from database.migrate import statements

def check(source, key=None, reset_plan=None, mysql_server=None):
    cfg=db.settings()
    mysql=Path(mysql_server or cfg["server"]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="cid-restore-") as tmp:
        root=Path(tmp)
        data=root/"data"
        with (root/"dump.sql").open("wb") as out:
            mysql_backup.read_backup(source,key or mysql_backup.local_key(),out)
        subprocess.run([str(mysql),"--no-defaults","--initialize-insecure","--datadir="+str(data)],check=True,
                       creationflags=subprocess.CREATE_NO_WINDOW,timeout=120)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        assert port!=cfg["port"]
        password=secrets.token_hex(28)
        setup=root/"init.sql"
        setup.write_text("ALTER USER 'root'@'localhost' IDENTIFIED BY '"+password+"';\nCREATE DATABASE cid_boq CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;\nCREATE USER 'qa_owner'@'127.0.0.1' IDENTIFIED BY '"+password+"';\nGRANT ALL ON cid_boq.* TO 'qa_owner'@'127.0.0.1';\nGRANT SHUTDOWN ON *.* TO 'qa_owner'@'127.0.0.1';\nCREATE USER 'cid_app'@'127.0.0.1' IDENTIFIED BY '"+password+"';\nGRANT SELECT,INSERT,UPDATE ON cid_boq.* TO 'cid_app'@'127.0.0.1';\n","utf8")
        local={**cfg,"server":str(mysql),"data":str(data),"port":port,
               "secret":base64.b64encode(win32crypt.CryptProtectData(password.encode(),"Test",None,None,None,0)).decode()}
        proc=db.start(local,setup)
        admin=None
        original_config=db.CONFIG
        from backend import maintenance
        original_plan,original_status=maintenance.CONFIG,maintenance.STATE
        original_cache=maintenance._verified
        original_home=db.HOME_DIR
        original_key=mysql_backup.KEY
        try:
            for _ in range(100):
                try:
                    admin=pymysql.connect(host="127.0.0.1",port=port,user="qa_owner",connect_timeout=3,password=password,database="cid_boq",autocommit=True)
                    break
                except pymysql.OperationalError as err:
                    if err.args[0]!=2003:raise
                    if proc.poll() is not None:break
                    time.sleep(.3)
            if not admin:raise RuntimeError("Isolated MySQL startup failed")
            with admin.cursor() as c:
                c.execute("SELECT @@datadir")
                assert Path(c.fetchone()[0]).resolve()==data.resolve()
                with (root/"dump.sql").open("rb") as src:
                    subprocess.run([str(mysql.with_name("mysql.exe")),"--no-defaults","--protocol=TCP","-h127.0.0.1","-P"+str(port),"-uqa_owner","--default-character-set=utf8mb4","cid_boq"],stdin=src,env={**os.environ,"MYSQL_PWD":password},check=True,timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
                def rows():
                    result={}
                    preserved=set(("app_users","documents","companies","document_numbers",*management.TABLES))-{"schema_versions"}
                    c.execute("SHOW TABLES")
                    for table in sorted({row[0] for row in c.fetchall()}.intersection(preserved)):
                        c.execute("SELECT * FROM "+table+(" ORDER BY 1,2" if table in ("document_numbers","payroll_months") else " ORDER BY 1"))
                        result[table]=c.fetchall()
                    return result
                before=rows()
                assert any(r[0]=="Admin01" and r[2] for r in before["app_users"])
                for sql in statements():c.execute(sql)
                db.CONFIG=root/"test.json"
                db.CONFIG.write_text(json.dumps(local),"utf8")
                db.HOME_DIR=root
                mysql_backup.KEY=root/"backup.key"
                management.initialize(None)
                c.execute("SELECT * FROM app_identities ORDER BY id")
                identities=c.fetchall()
                c.execute("SELECT * FROM customer_accounts ORDER BY id")
                customers=c.fetchall()
                c.execute("SELECT * FROM customer_documents ORDER BY document_id")
                links=c.fetchall()
                management.initialize(None)
                after=rows()
                assert {k:after[k] for k in before}==before
                assert not (after.keys()-before.keys())-{"engineering_library","draft_issues","employees","employee_details","engineering_revisions","engineering_removed"}-set(management.business.TABLES)-set(management.payroll.TABLES)
                assert set(management.business.TABLES)<=after.keys()
                assert set(management.payroll.TABLES)<=after.keys()
                assert all(not after[t] for t in set(management.business.TABLES)-before.keys())
                assert {"employees","employee_details"} <= after.keys()
                c.execute("SELECT MAX(version) FROM schema_versions")
                assert c.fetchone()[0]==management.SCHEMA_VERSION
                c.execute("SELECT * FROM app_identities ORDER BY id")
                assert identities==c.fetchall()
                c.execute("SELECT * FROM customer_accounts ORDER BY id")
                assert customers==c.fetchall() and len(customers)==len(before["companies"])
                c.execute("SELECT * FROM customer_documents ORDER BY document_id")
                assert links==c.fetchall()
                print("PASS restore + migration twice, identical rows:",{k:len(v) for k,v in before.items()},flush=True)
                print("PASS stable customer IDs and historical links:",len(customers),len(links),flush=True)
                c.execute("SELECT document_id FROM document_lifecycle WHERE state='purged'")
                purged={row[0] for row in c.fetchall()}
                for ident,_,raw in before["documents"]:
                    payload=json.loads(raw)
                    if ident in purged:
                        assert set(payload)=={"docType","quoteNo"},ident
                        assert payload["docType"] in server.DOC_TYPES and isinstance(payload["quoteNo"],str),ident
                    else:
                        assert server.valid_document(payload),ident
                print("PASS restored document payloads, including retained records after permanent deletion",flush=True)
                from deployment.document_reset import DOCUMENT_TABLES, DRAFT_TABLES, verify_delete_access
                verify_delete_access(c,DOCUMENT_TABLES+DRAFT_TABLES)
                with db.cursor(None) as (restricted,_):
                    try:
                        verify_delete_access(restricted,DOCUMENT_TABLES+DRAFT_TABLES)
                    except PermissionError:
                        pass
                    else:
                        raise AssertionError("Reset preflight accepted an account without DELETE")
                print("PASS reset permission preflight for app account and maintenance account",flush=True)
                if reset_plan is not None:
                    from tests.document_reset import exercise
                    exercise(admin,root,reset_plan)
                    return
                fixture=dict.fromkeys(server.FIELDS,"")
                fixture.update(docType="quotation",date="2026-12-09",vat="7",discount="0",
                               items=[dict(name="QA",unit="EA",qty="1",material="10",labor="0")])
                assert server.valid_document(fixture)
                def save(i):
                    doc={**fixture,"items":[dict(fixture["items"][0])]}
                    with db.cursor(None) as (cur,m):
                        return workflow.add_document(cur,m,doc,server.DOC_TYPES)["quoteNo"]
                with ThreadPoolExecutor(max_workers=6) as pool:
                    assert len(set(pool.map(save,range(18))))==18
                with db.cursor(None) as (cur,m):
                    cur.execute("SELECT count(*) FROM documents")
                    assert cur.fetchone()[0]==len(before["documents"])+18
                print("PASS 18 concurrent saves, six connections")
                from datetime import datetime
                maintenance.CONFIG=root/"backup-plan.json"
                maintenance.STATE=root/"backup-status.json"
                destination=root/"auto"
                maintenance.CONFIG.write_text(json.dumps({"time":"18:00","keep":2,"destination":str(destination)}),"utf8")
                first_day=datetime(2026,12,9,18,0)
                next_day=datetime(2026,12,10,18,0)
                assert maintenance.status(first_day)["state"]=="pending"
                assert maintenance.scheduled_once(first_day)
                assert not maintenance.scheduled_once(first_day)
                first=maintenance.read_state()
                original=Path(first["file"])
                # Exercise the regular restore verifier on a damaged test file, even
                # if size and modification time are unchanged.
                metadata=original.stat()
                damaged=bytearray(original.read_bytes())
                damaged[-1]^=1
                original.write_bytes(damaged)
                os.utime(original,ns=(metadata.st_atime_ns,metadata.st_mtime_ns))
                assert maintenance.status(first_day)["state"]=="invalid"
                assert maintenance.scheduled_once(first_day)
                repaired=maintenance.status(first_day)
                assert repaired["state"]=="ok" and repaired["replacedInvalid"]
                assert original.read_bytes()==damaged and Path(repaired["file"])!=original
                mysql_backup.read_backup(Path(repaired["file"]),mysql_backup.local_key())
                assert not maintenance.scheduled_once(first_day)
                original.rename(root/"damaged.cidsql")
                original=Path(repaired["file"])
                print("PASS same-size corruption detected and replaced, damaged copy retained",flush=True)
                original.rename(root/"missing.cidsql")
                assert maintenance.status(first_day)["state"]=="missing"
                assert maintenance.scheduled_once(first_day)
                latest=maintenance.read_state()
                assert Path(latest["file"]).is_file()
                assert maintenance.status(next_day)["state"]=="overdue"
                with patch.object(mysql_backup,"backup",side_effect=OSError("simulated disk failure")):
                    try:
                        maintenance.scheduled_once(next_day)
                    except OSError:
                        pass
                    else:
                        raise AssertionError("Failed backup reported success")
                    assert not maintenance.scheduled_once(next_day)
                failed=maintenance.status(next_day)
                assert failed["state"]=="failed" and failed["lastSuccess"]==latest["lastSuccess"]
                assert failed["file"]==latest["file"]
                corrupt=destination/"cid-boq-20990101-000000-00000000.cidsql"
                corrupt.write_bytes(b"truncated file")
                failed["attempt"]=0
                maintenance.write_state(failed)
                assert maintenance.scheduled_once(next_day)
                assert maintenance.status(next_day)["state"]=="rotation_warning"
                assert corrupt.is_file() and Path(latest["file"]).is_file()
                maintenance.write_state({"state":"failed","day":None,"attempt":"invalid"})
                assert maintenance.scheduled_once(next_day)
                mysql_backup.read_backup(Path(maintenance.read_state()["file"]),mysql_backup.local_key())
                print("PASS automatic backup resumes after malformed status",flush=True)
                bundle=root/"test.cidrecovery"
                unlock=secrets.token_urlsafe(25)
                bundle.write_bytes(maintenance.recovery(unlock,root/"bundle"))
                maintenance.unpack(bundle,unlock,root/"verified")
                mysql_backup.read_backup(root/"verified/database.cidsql",(root/"verified/database-backup.key").read_bytes())
                with patch.object(mysql_backup,"backup",return_value=corrupt):
                    bundle.write_bytes(maintenance.recovery(unlock,root/"bundle"))
                try:
                    maintenance.unpack(bundle,unlock,root/"rejected")
                except ValueError:
                    assert not (root/"rejected").exists()
                else:
                    raise AssertionError("Corrupt inner database was published")
                print("PASS missing backup repair, retry, retention warning and recovery authentication",flush=True)
                from tests.browser import exercise
                exercise()
                if os.environ.get("BOQ_QA_EXE"):
                    from tests.packaged import exercise as packaged_ui
                    packaged_ui(Path(os.environ["BOQ_QA_EXE"]),root,local)
        finally:
            db.CONFIG=original_config
            maintenance.CONFIG,maintenance.STATE=original_plan,original_status
            maintenance._verified=original_cache
            db.HOME_DIR=original_home
            mysql_backup.KEY=original_key
            if admin:
                try:admin.cursor().execute("SHUTDOWN")
                except pymysql.Error:pass
                admin.close()
            if not admin and proc.poll() is None:
                import win32con,win32event
                ev=win32event.OpenEvent(win32con.EVENT_MODIFY_STATE,False,f"mysqld{proc.pid}_shutdown")
                win32event.SetEvent(ev)
            proc.wait(timeout=45)

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("key",type=Path,nargs="?")
    parser.add_argument("--reset-plan",type=Path)
    parser.add_argument("--mysql-server",type=Path,help="Alternative MySQL executable for the isolated test instance")
    options=parser.parse_args()
    check(options.source,options.key.read_bytes() if options.key else None,options.reset_plan,options.mysql_server)
