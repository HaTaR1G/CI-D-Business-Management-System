"""Isolate backup health and scheduler checks from Windows production data."""
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from backend import database, maintenance, mysql_backup, secondary_backup as secondary


def check_backup_ui(user,ceo,admin,other,get,post):
    """Use only the disposable keys, files and SQL server from restore_copy."""
    from tests.visual import capture
    root=database.HOME_DIR
    assert database.CONFIG==root/"test.json" and maintenance.STATE.parent==root
    assert mysql_backup.KEY==root/"backup.key"
    directory=root/"ui-backups"
    maintenance.CONFIG.write_text(json.dumps(dict(destination=str(directory),time="18:00",keep=30)),"utf8")
    maintenance.write_state({})
    assert maintenance.scheduled_once()
    path=Path(maintenance.read_state()["file"])
    assert path.parent==directory
    path.write_bytes(bytes(path.stat().st_size))
    assert get(admin,"system").json()["backup"]["state"]=="invalid"
    admin.locator("[data-view=system]").click()
    admin.get_by_text("ไฟล์ล่าสุดไม่ผ่านการตรวจสอบ",exact=False).wait_for()
    capture(admin,"backup-invalid")
    admin.locator("#languageSwitch summary").click()
    admin.locator("#languageSwitch [data-language=en]").click()
    admin.get_by_text("Latest backup failed verification",exact=False).wait_for()
    assert maintenance.scheduled_once()
    admin.locator("[data-view=system]").click()
    admin.get_by_text("A failed backup was replaced",exact=False).wait_for()
    assert get(admin,"system").json()["backup"]["state"]=="ok"
    capture(admin,"backup-replaced")
    print("PASS backup status API, TH and EN warning, replacement notification",flush=True)
    assert secondary.status({})["state"]=="not_configured"
    with patch.object(secondary,"check_location",return_value=root):
        target=secondary.configure(root)
    cfg=secondary.plan()
    source=Path(maintenance.status()["file"])
    dest=target/source.name
    with patch.object(secondary.shutil,"copyfileobj",side_effect=OSError("interrupted")):
        assert secondary.sync_once(cfg)=="unavailable"
    assert not dest.exists() and not list(target.glob("*.partial"))
    assert secondary.sync_once(cfg)=="ok"
    assert dest.read_bytes()==source.read_bytes()
    with patch.object(secondary.shutil,"copyfileobj",side_effect=AssertionError("duplicate write")):
        assert secondary.sync_once(cfg)=="ok"
    marker=target/".cid-target"
    marker.write_text("wrong disk","ascii")
    assert secondary.sync_once(cfg)=="unavailable"
    marker.write_text(cfg["token"],"ascii")
    dest.write_bytes(b"conflict")
    assert secondary.sync_once(cfg)=="conflict" and dest.read_bytes()==b"conflict"
    system=get(admin,"system").json()
    assert system["backup"]["state"]=="ok" and system["secondaryBackup"]["state"]=="conflict"
    assert all(get(page,"system").status==403 for page in (ceo,user))
    admin.locator("[data-view=system]").click()
    admin.locator(".health-card").get_by_text("File conflict",exact=False).wait_for()
    admin.locator("#themeToggle").click()
    admin.set_viewport_size({"width":390,"height":844})
    assert admin.evaluate("document.documentElement.scrollWidth<=innerWidth")
    admin.locator("#notifications").click()
    admin.locator(".alert-feed").get_by_text("File conflict",exact=False).wait_for()
    assert admin.locator(".alert-dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
    capture(admin,"mobile-alerts")
    admin.keyboard.press("Escape")
    user.context.set_offline(True)
    try:
        user.locator("#notifications").click()
        assert user.locator(".alert-feed [data-level=bad]").count()>=1
        assert not user.locator(".alert-dialog button.primary").count()
        user.keyboard.press("Escape")
    finally:
        with user.expect_response(lambda res:res.url.endswith("/api/me") and res.status==200):
            user.context.set_offline(False)
    user.locator("#notifications").click()
    assert not user.locator(".alert-feed [data-level=bad]").count()
    user.keyboard.press("Escape")
    print("PASS simulated secondary storage, interruption, conflict, role privacy, offline and mobile alerts",flush=True)


class BackupHealthTests(TestCase):
    def setUp(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        self.now=datetime(2026,12,21,19)
        self.enterContext(patch.object(maintenance,"CONFIG",root/"plan.json"))
        self.enterContext(patch.object(maintenance,"STATE",root/"status.json"))
        self.enterContext(patch.object(maintenance,"_verified",None))
        self.enterContext(patch.object(mysql_backup,"KEY",root/"key"))
        self.plan=dict(destination=str(root),time="18:00",keep=30)
        maintenance.CONFIG.write_text(json.dumps(self.plan),"utf8")
        self.path=root/"cid-boq-20261221-180000-11111111.cidsql"
        self.path.write_bytes(b"fixture")
        maintenance.write_state(dict(file=str(self.path),size=7,day="2026-12-21",state="ok"))
        self.create=self.enterContext(patch.object(mysql_backup,"backup",side_effect=AssertionError("unexpected backup")))

    def test_bad_plan_cannot_look_pending(self):
        maintenance.STATE.unlink()
        for value in ("25:01",None,""):
            maintenance.CONFIG.write_text(json.dumps({**self.plan,"time":value}),"utf8")
            self.assertEqual(maintenance.status(self.now)["state"],"failed")

    def test_secondary_status_is_local_and_expires(self):
        with patch.object(database,"HOME_DIR",self.path.parent):
            secondary.save_json(secondary.PLAN,dict(directory="relative",token="bad"))
            self.assertEqual(secondary.status({})["state"],"failed")
            cfg=dict(directory=str(self.path.parent/"missing"),token="b"*32)
            secondary.save_json(secondary.PLAN,cfg)
            self.assertEqual(secondary.status({})["state"],"pending")
            record=dict(token=cfg["token"],state="ok",source="test")
            secondary.save_json(secondary.STATE,dict(record,checked=secondary.time.time()-1300))
            self.assertEqual(secondary.status({"file":"test"})["state"],"stale")
            secondary.save_json(secondary.STATE,dict(record,checked=secondary.time.time()))
            self.assertEqual(secondary.status({"file":"test"})["state"],"ok")
            self.assertEqual(secondary.status({"file":"next"})["state"],"pending")

    def test_missing_key_cannot_replace_recovery_key(self):
        self.assertEqual(maintenance.status(self.now)["state"],"failed")
        with self.assertRaises(FileNotFoundError):
            maintenance.scheduled_once(self.now)
        self.assertFalse(maintenance.scheduled_once(self.now))
        self.create.assert_not_called()
        self.assertFalse(mysql_backup.KEY.exists())

    def test_missing_key_and_damaged_state_preserve_existing_backup_set(self):
        self.assertTrue(mysql_backup.existing_set(self.path.parent))
        maintenance.STATE.write_text("{","utf8")
        self.assertEqual(maintenance.status(self.now)["state"],"failed")
        with self.assertRaises(FileNotFoundError):
            maintenance.scheduled_once(self.now)
        self.create.assert_not_called()
        self.assertEqual(self.path.read_bytes(),b"fixture")
        self.assertFalse(mysql_backup.KEY.exists())

    def test_first_run_without_prior_backup_can_retry(self):
        empty=self.path.parent/"empty"
        empty.mkdir()
        status=self.path.parent/"backup-status.json"
        status.write_text('{"state":"failed","lastSuccess":null}',"utf8")
        self.assertFalse(mysql_backup.existing_set(empty))
        status.write_text('{"state":"ok","day":"2026-12-21"}',"utf8")
        self.assertTrue(mysql_backup.existing_set(empty))

    def test_rotation_keeps_corrupt_file_and_configured_number_of_verified_backups(self):
        corrupt,retained,overflow=paths=[self.path.with_name(f"cid-boq-20261221-{hour:02d}0000-22222222.cidsql")
                                         for hour in (17,16,15)]
        for path in paths:
            path.write_bytes(b"fixture")

        def verify(path,key):
            if path==corrupt:
                raise ValueError("damaged copy")

        with patch.object(mysql_backup,"local_key",return_value=b"test"), \
             patch.object(mysql_backup,"read_backup",side_effect=verify):
            self.assertTrue(maintenance.rotate(self.path.parent,2,self.path))
        self.assertEqual(corrupt.read_bytes(),b"fixture")
        self.assertTrue(self.path.exists() and retained.exists())
        self.assertFalse(overflow.exists())

    def test_status_always_checks_and_background_verification_expires(self):
        mysql_backup.KEY.touch()
        self.enterContext(patch.object(mysql_backup,"local_key",return_value=b"test"))
        verify=self.enterContext(patch.object(mysql_backup,"read_backup"))
        clock=self.enterContext(patch.object(maintenance.time,"monotonic",return_value=10))
        self.assertFalse(maintenance.scheduled_once(self.now))
        self.assertFalse(maintenance.scheduled_once(self.now))
        self.assertEqual(verify.call_count,1)
        clock.return_value+=maintenance.RECHECK_SECONDS
        self.assertFalse(maintenance.scheduled_once(self.now))
        self.assertEqual(verify.call_count,2)
        self.assertEqual(maintenance.status(self.now)["state"],"ok")
        self.assertEqual(verify.call_count,3)
        verify.side_effect=ValueError("invalid fixture")
        self.assertEqual(maintenance.status(self.now)["state"],"invalid")
        self.assertIsNone(maintenance._verified)


if __name__=="__main__":
    import sys
    from tests import browser, restore_copy
    run=browser.exercise
    with patch.object(browser,"exercise",lambda:run(check_backup_ui)):
        restore_copy.check(Path(sys.argv[1]))
