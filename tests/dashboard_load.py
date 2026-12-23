"""Reproducible report timing on a disposable MySQL restore. Never use a live cursor."""
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch
from uuid import UUID
from backend import business_reports, database, management
from tests import browser, restore_copy


def measure():
    assert database.CONFIG==database.HOME_DIR/"test.json" and database.HOME_DIR.name.startswith("cid-restore-")
    with database.cursor(None) as (cur,mysql):
        assert mysql
        cur.execute("SELECT id,account_key FROM app_identities WHERE role='admin' LIMIT 1")
        actor,account=cur.fetchone()
        admin=dict(role="admin",accountKey=account,id=actor)
        cur.executemany("INSERT INTO documents(title,payload) VALUES (%s,%s)",
                        [(f"Test {i}",'{"docType":"quotation","date":"2026-11-15","items":[]}') for i in range(6000)])
        cur.execute("SELECT MAX(id) FROM documents")
        last=cur.fetchone()[0]
        cur.executemany("INSERT INTO document_lifecycle(document_id,creator_id,state,changed) VALUES (%s,%s,%s,%s)",
                        [(last-i,actor,"cancelled" if i%4==0 else "active","2026-11-15") for i in range(6000)])
        cur.execute("SELECT id FROM app_identities WHERE role='standard' LIMIT 1")
        standard=dict(role="standard",id=cur.fetchone()[0],accountKey="unused")
        entries=[]
        for i in range(1,2001):
            invoice=str(UUID(int=i))
            entries.append((invoice,"invoice",None,10000,"2026-01-01",actor))
            entries.append((str(UUID(int=i+2000)),"payment",invoice,5000,"",actor))
        cur.executemany("INSERT INTO biz_entries(id,kind,invoice_id,amount,due,actor,qty,vat,note,updated,voided) "
                        "VALUES(%s,%s,%s,%s,%s,%s,0,0,'','2026-11-15',0)",entries)
        class Counter:
            count=0
            def execute(self,*args):
                self.count+=1
                return cur.execute(*args)
            def __getattr__(self,name):
                return getattr(cur,name)
        c=Counter()
        for name,task in [
                ("admin-dashboard",lambda:management.dashboard(c,True,admin)),
                ("standard-dashboard",lambda:management.dashboard(c,True,standard)),
                ("admin-alerts",lambda:business_reports.overview(c,True,admin,alerts=True))]:
            baseline=task()
            if "overview" in baseline:
                info=baseline["overview"]
                assert baseline["documentCount"]==sum(info["states"].values())
                assert info["pending"]==info["states"]["pending"]
                assert baseline["recentDocuments"][0]["id"]==last
                assert ("finance" in info)==name.startswith("admin")
                if name.startswith("admin"):
                    assert info["overdue"]>=2000 and info["finance"]["outstanding"]>=10000000
            times=[]
            for _ in range(11):
                c.count=0
                start=perf_counter()
                result=task()
                times.append((perf_counter()-start)*1000)
                assert result==baseline
            print(f"BENCH {name} median={median(times):.2f}ms queries={c.count}",flush=True)


if __name__=="__main__":
    import sys
    with patch.object(browser,"exercise",measure):
        restore_copy.check(Path(sys.argv[1]))
