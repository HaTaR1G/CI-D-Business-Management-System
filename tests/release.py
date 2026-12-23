"""Check release replacement and rollback using dummy files in a temporary directory."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main, mock
from zipfile import ZipFile

from deployment import package_windows as release


class ReleaseTests(TestCase):
    def setUp(self):
        work=self.enterContext(TemporaryDirectory(prefix="cid-release-test-"))
        self.root=Path(work)
        self.stage=self.root/"build"
        self.stage.mkdir()
        self.output=self.root/"Release"
        self.output.mkdir()
        (self.root/release.EXE).write_bytes(b"old exe")
        (self.output/release.BUNDLE).write_bytes(b"old zip")
        (self.stage/release.EXE).write_bytes(b"new exe")
        (self.stage/release.BUNDLE).write_bytes(b"new zip")
        self.enterContext(mock.patch.object(release,"check_app_closed"))

    def test_verified_archive_and_replacement(self):
        legacy=self.output/"v3.2.0"
        legacy.mkdir()
        (legacy/release.EXE).write_bytes(b"older exe")
        release.publish(self.root,self.stage)
        self.assertEqual((self.root/release.EXE).read_bytes(),b"new exe")
        self.assertEqual((self.output/release.BUNDLE).read_bytes(),b"new zip")
        self.assertFalse(legacy.exists())
        with ZipFile(next((self.root/"backups"/"releases").glob("*.zip"))) as archive:
            self.assertEqual(archive.read(release.EXE),b"old exe")
            self.assertEqual(archive.read(f"Release/v3.2.0/{release.EXE}"),b"older exe")

    def test_bundle_failure_restores_the_existing_executable(self):
        replace=os.replace
        def fail_bundle(source,target):
            if Path(target).name==release.BUNDLE:
                raise OSError("simulated file lock")
            return replace(source,target)
        with mock.patch.object(release.os,"replace",side_effect=fail_bundle),self.assertRaises(OSError):
            release.publish(self.root,self.stage)
        self.assertEqual((self.root/release.EXE).read_bytes(),b"old exe")
        self.assertEqual((self.output/release.BUNDLE).read_bytes(),b"old zip")

    def test_rollback_retries_a_transient_windows_sharing_violation(self):
        replace=os.replace
        attempts=0
        def fail_once(source,target):
            nonlocal attempts
            if Path(target).name==release.BUNDLE:
                raise OSError("simulated bundle failure")
            if Path(source).name=="previous.exe":
                attempts+=1
                if attempts==1:
                    error=PermissionError("simulated transient Windows lock")
                    error.winerror=32
                    raise error
            return replace(source,target)
        with mock.patch.object(release.os,"replace",side_effect=fail_once),mock.patch.object(release,"sleep"):
            with self.assertRaisesRegex(OSError,"simulated bundle failure"):
                release.publish(self.root,self.stage)
        self.assertEqual(attempts,2)
        self.assertEqual((self.root/release.EXE).read_bytes(),b"old exe")
        self.assertEqual((self.output/release.BUNDLE).read_bytes(),b"old zip")


if __name__=="__main__":
    main()
