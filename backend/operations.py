"""Operational status and bounded diagnostic logging."""
from datetime import datetime,timezone
import logging
from logging.handlers import RotatingFileHandler
import shutil
from cryptography import x509
from . import database

LOG_DIR=database.HOME_DIR/"logs"
log=logging.getLogger("cid_boq")


def configure():
    if log.handlers:return
    LOG_DIR.mkdir(parents=True,exist_ok=True)
    handler=RotatingFileHandler(LOG_DIR/"server.log",maxBytes=1_000_000,backupCount=4,encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler);log.setLevel(logging.INFO)


def status(browser,db):
    from .management import STAGE,VERSION,SCHEMA_VERSION
    from .maintenance import status as backup_status
    from .secondary_backup import status as secondary_status
    cert=database.HOME_DIR/"network"/"server.pem"
    expires=None;days=None
    if cert.exists():
        expiry=x509.load_pem_x509_certificate(cert.read_bytes()).not_valid_after_utc
        expires=expiry.isoformat();days=(expiry-datetime.now(timezone.utc)).days
    try:
        available=browser().is_file()
    except RuntimeError:
        available=False
    try:
        with database.cursor(db) as (cur,_):
            cur.execute("SELECT MAX(version) FROM schema_versions")
            schema_version=cur.fetchone()[0]
    except (database.pymysql.Error,database.sqlite3.Error):
        log.exception("Database status unavailable")
        schema_version=None
    backup=backup_status()
    usage=shutil.disk_usage(database.HOME_DIR)
    return {"version":VERSION,"stage":STAGE,"schemaVersion":schema_version,"databaseReady":schema_version==SCHEMA_VERSION,
            "pdfAvailable":available,
            "certificateExpires":expires,"certificateDays":days,"certificateWarning":days is not None and days<=60,
            "backup":backup,"secondaryBackup":secondary_status(backup),
            "freeDiskGB":round(usage.free/1024**3,1),"totalDiskGB":round(usage.total/1024**3,1),
            "storageLevel":"critical" if usage.free<5*1024**3 else "low" if usage.free<10*1024**3 else "normal",
            "checkedAt":datetime.now(timezone.utc).isoformat()}

