"""Scheduled encrypted backups and portable recovery bundles."""
import base64
from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
import time
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import pywintypes
import win32crypt
from . import database, mysql_backup, operations

CONFIG=database.HOME_DIR/"backup-plan.json"
STATE=database.HOME_DIR/"backup-status.json"
BACKUP_NAME=re.compile(r"cid-boq-\d{8}-\d{6}-[0-9a-f]{8}\.cidsql")
RETRY_SECONDS=600
RECHECK_SECONDS=600
_verified=None


def write_state(state):
    pending=STATE.with_suffix(".new")
    pending.write_text(json.dumps(state,ensure_ascii=False),"utf-8")
    pending.replace(STATE)


def read_state():
    try:
        state=json.loads(STATE.read_text("utf-8"))
        if not isinstance(state,dict):
            return {}
        day=state.get("day")
        if isinstance(day,str):
            try:
                day=datetime.strptime(day,"%Y-%m-%d").date().isoformat()
                state["day"]=day
            except ValueError:
                state.pop("day")
        else:
            state.pop("day",None)
        for field in ("attempt","lastSuccess"):
            value=state.get(field)
            if type(value) not in (int,float) or not 0<=value<math.inf:
                state.pop(field,None)
        return state
    except (OSError,ValueError):
        return {}


def due_day(plan,now):
    when=datetime.strptime(plan["time"],"%H:%M").time()
    return (now.date() if now.time()>=when else now.date()-timedelta(days=1)).isoformat()


def backup_state(current,directory,*,background=False):
    """Only the 30-second scheduler may reuse a recent check of the same file."""
    global _verified
    try:
        path=Path(current["file"])
        if (path.parent.resolve()!=directory.resolve() or not BACKUP_NAME.fullmatch(path.name)
                or path.is_symlink() or not path.is_file()):
            return "missing"
        stat=path.stat()
        if not stat.st_size or stat.st_size!=current.get("size",stat.st_size):
            return "missing"
    except (OSError,KeyError,TypeError,ValueError):
        return "missing"
    key_stat=mysql_backup.KEY.stat()
    stamp=(path,stat.st_ino,stat.st_size,stat.st_mtime_ns,key_stat.st_ino,key_stat.st_mtime_ns)
    checked=_verified
    if background and checked and checked[0]==stamp and time.monotonic()-checked[1]<RECHECK_SECONDS:
        return "ok"
    key=mysql_backup.local_key()
    try:
        mysql_backup.read_backup(path,key)
    except (InvalidTag,ValueError):
        _verified=None
        return "invalid"
    _verified=(stamp,time.monotonic())
    return "ok"


def status(now=None):
    if not CONFIG.exists():
        return {"state":"not_configured"}
    try:
        plan,directory,keep=read_plan()
        current=read_state()
        if current.get("state")=="failed" or missing_existing_key(current,directory):
            state="failed"
        elif not current.get("day"):
            state="pending"
        else:
            state=backup_state(current,directory)
            if state=="ok":
                if current["day"]<due_day(plan,now or datetime.now()):
                    state="overdue"
                elif current.get("rotationWarning"):
                    state="rotation_warning"
        return {**current,"state":state,"time":plan["time"],"keep":keep,"destination":str(directory),
                "lastSuccess":current.get("lastSuccess",current.get("attempt") if current.get("day") else None)}
    except (OSError,ValueError,KeyError,TypeError,OverflowError,pywintypes.error):
        return {"state":"failed"}


def read_plan():
    plan=json.loads(CONFIG.read_text("utf-8-sig"))
    datetime.strptime(plan["time"],"%H:%M")
    directory,keep=Path(plan["destination"]),int(plan["keep"])
    if not directory.is_absolute() or not 2<=keep<=365:
        raise ValueError("Invalid backup plan")
    return plan,directory,keep


def rotate(directory,keep,latest):
    files=sorted((p for p in directory.glob("cid-boq-*.cidsql")
                  if p!=latest and BACKUP_NAME.fullmatch(p.name) and not p.is_symlink() and p.is_file()),
                 reverse=True)
    if len(files)<keep:
        return False
    key=mysql_backup.local_key()
    retained=1  # The new backup was verified before rotation.
    corrupt=False
    obsolete=[]
    for path in files:
        try:
            mysql_backup.read_backup(path,key)
        except (InvalidTag,ValueError):
            corrupt=True
            operations.log.warning("Keeping an unreadable automatic backup: %s",path.name)
            continue
        if retained<keep:
            retained+=1
        else:
            obsolete.append(path)
    for path in obsolete:
        path.unlink()
    return corrupt


def missing_existing_key(current,directory):
    if mysql_backup.KEY.is_file():
        return False
    if current.get("day") or current.get("file") or current.get("lastSuccess"):
        return True
    # A missing/truncated status file must not turn an existing set into a first run.
    return any(BACKUP_NAME.fullmatch(p.name) for p in directory.iterdir()) if directory.exists() else False


def scheduled_once(now=None):
    if not CONFIG.exists():
        return False
    plan,directory,keep=read_plan()
    due=due_day(plan,now or datetime.now())
    current=read_state()
    attempt=time.time()
    if current.get("state")=="failed" and 0<=attempt-current.get("attempt",0)<RETRY_SECONDS:
        return False
    try:
        # Don't generate a different recovery key for an existing backup set.
        if missing_existing_key(current,directory):
            raise FileNotFoundError("Backup key unavailable")
        replacing=False
        if current.get("day")==due and current.get("state")!="failed":
            state=backup_state(current,directory,background=True)
            if state=="ok":
                return False
            replacing=state=="invalid"
            if replacing:
                operations.log.warning("Latest automatic backup failed verification. Creating a replacement.")
        path=mysql_backup.backup(directory)
        size=path.stat().st_size
    except Exception:
        last_success=current.get("lastSuccess",current.get("attempt") if current.get("day") else None)
        write_state({**current,"state":"failed","lastSuccess":last_success,"attempt":attempt})
        raise
    latest={"state":"ok","day":due,"file":str(path),"size":size,"attempt":attempt,"lastSuccess":time.time()}
    if replacing:
        latest["replacedInvalid"]=True
    write_state(latest)
    try:
        rotation_warning=rotate(directory,keep,path)
    except Exception:
        operations.log.exception("Backup retention failed")
        rotation_warning=True
    if rotation_warning:
        write_state({**latest,"rotationWarning":True})
    operations.log.info("Scheduled backup verified")
    return True


def scheduled(stop):
    while not stop.wait(30):
        try:
            scheduled_once()
        except Exception:
            operations.log.exception("Scheduled backup failed")
            stop.wait(RETRY_SECONDS)


def recovery(passphrase,destination):
    if not isinstance(passphrase,str) or not 12<=len(passphrase)<=256:
        raise ValueError("Recovery password must be 12–256 characters")
    source=mysql_backup.backup(destination)
    cfg=database.settings()
    secrets_map={"backup_key":base64.b64encode(mysql_backup.local_key()).decode(),
                 "mysql_password":win32crypt.CryptUnprotectData(base64.b64decode(cfg["secret"]),None,None,None,0)[1].decode()}
    for name,path in (("signature",database.HOME_DIR/"signature.bin"),("tls_key",database.HOME_DIR/"network/tls.key"),("transfer_key",database.HOME_DIR/"account-transfer.key")):
        if path.exists():
            secrets_map[name]=base64.b64encode(win32crypt.CryptUnprotectData(path.read_bytes(),None,None,None,0)[1]).decode()
    public={}
    for path in ("network/host.json","network/server.pem"):
        file=database.HOME_DIR/path
        if file.exists():public[path]=file.read_text("utf-8")
    payload=json.dumps({"format":"cid-recovery-v1","backupName":source.name,"backup":base64.b64encode(source.read_bytes()).decode(),
                        "secrets":secrets_map,"public":public,"database":{k:v for k,v in cfg.items() if k!="secret"}}).encode()
    salt=secrets.token_bytes(16);nonce=secrets.token_bytes(12)
    key=hashlib.pbkdf2_hmac("sha256",passphrase.encode(),salt,600000)
    header=b"CIDRECOVERY1"+salt+nonce
    return header+AESGCM(key).encrypt(nonce,payload,header)


def unpack(source,passphrase,destination):
    blob=source.read_bytes();prefix=b"CIDRECOVERY1";offset=len(prefix)
    if not blob.startswith(prefix):raise ValueError("Invalid recovery bundle")
    header=blob[:offset+28];salt=blob[offset:offset+16];nonce=blob[offset+16:offset+28]
    key=hashlib.pbkdf2_hmac("sha256",passphrase.encode(),salt,600000)
    data=json.loads(AESGCM(key).decrypt(nonce,blob[len(header):],header))
    if data.get("format")!="cid-recovery-v1" or destination.exists():raise ValueError("Use a new destination directory")
    backup=base64.b64decode(data.pop("backup"),validate=True)
    backup_key=base64.b64decode(data["secrets"].pop("backup_key"),validate=True)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".cid-recovery-",dir=destination.parent) as temp:
        staged=Path(temp)/"verified"
        staged.mkdir()
        backup_path=staged/"database.cidsql"
        backup_path.write_bytes(backup)
        mysql_backup.read_backup(backup_path,backup_key)
        (staged/"database-backup.key").write_bytes(backup_key)
        (staged/"host-recovery.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),"utf-8")
        staged.rename(destination)


if __name__=="__main__":
    import argparse
    from getpass import getpass
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path);parser.add_argument("destination",type=Path)
    args=parser.parse_args()
    unpack(args.source,getpass("Recovery password: "),args.destination)

