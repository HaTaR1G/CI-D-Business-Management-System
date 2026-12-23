"""Round trip the seven v5 tables through two disposable MySQL hosts."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import uuid

from backend import business, database, mysql_backup, workflow
from tests import browser, restore_copy


def verify(source):
    def snapshot():
        assert database.CONFIG==database.HOME_DIR/"test.json"
        rows={}
        with database.cursor(None) as (cur,mysql):
            assert mysql
            for table in business.TABLES:
                cur.execute("SELECT * FROM "+table+" ORDER BY 1")
                rows[table]=cur.fetchall()
                assert rows[table],table
        return rows

    with TemporaryDirectory(prefix="qa-v5-roundtrip-") as temp:
        data={}
        def seed():
            assert database.CONFIG==database.HOME_DIR/"test.json"
            assert mysql_backup.KEY==database.HOME_DIR/"backup.key"
            with database.cursor(None) as (cur,mysql):
                assert mysql
                workflow.lock(cur,mysql)
                cur.execute("SELECT id FROM app_identities WHERE role='admin' LIMIT 1")
                actor=dict(id=cur.fetchone()[0],role="admin")
                def save(action,**kwargs):
                    return business.write(cur,mysql,actor,dict(requestId=str(uuid.uuid4()),action=action,**kwargs))[0]
                code=str(uuid.uuid4())
                project=save("project",code=code,name="QA",progress=10)
                vendor=save("vendor",code=code,name="QA")
                material=save("material",code=code,name="QA",unit="kg",sell=50,buy=25,minimum=2,vendorId=vendor)
                save("receive",materialId=material,quantity=20,note="test",revision=1)
                save("issue",materialId=material,projectId=project,quantity=5,revision=2)
                cur.execute("SELECT MAX(id) FROM documents")
                save("link",documentId=cur.fetchone()[0],projectId=project,revision=0)
                invoice=save("invoice",reference=code,amount=1000,vat=70,due="2027-01-01",projectId=project)
                save("payment",invoiceId=invoice,amount=100,note="test payment")
            data.update(rows=snapshot(),backup=mysql_backup.backup(Path(temp)),key=mysql_backup.local_key())

        with patch.object(browser,"exercise",seed):
            restore_copy.check(source)
        def check():
            assert snapshot()==data["rows"]
            print("PASS encrypted backup restored on second MySQL copy, all seven v5 tables match",flush=True)
        with patch.object(browser,"exercise",check):
            restore_copy.check(data["backup"],key=data["key"])


if __name__=="__main__":
    import sys
    verify(Path(sys.argv[1]))
