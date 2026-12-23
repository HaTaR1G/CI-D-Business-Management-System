"""Host-only enrolment and independent replication of encrypted MySQL snapshots."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time

from . import database, maintenance, mysql_backup, operations

INTERVAL=600
PLAN="secondary-backup.json"
STATE="secondary-status.json"


def save_json(name,record):
    target=database.HOME_DIR/name
    out=tempfile.NamedTemporaryFile(dir=target.parent,delete=False)
    temp=Path(out.name)
    try:
        with out:
            out.write(json.dumps(record,ensure_ascii=False,allow_nan=False).encode("utf8"))
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def disk(path):
    drive=path.drive.upper()
    if not re.fullmatch("[A-Z]:",drive):
        raise ValueError("Expected a local volume")
    # Only a validated drive letter reaches PowerShell. Refuse unknown mappings.
    code="(Get-Partition -ErrorAction Stop -DriveLetter "+drive[0]+").DiskNumber"
    return int(subprocess.check_output(["powershell.exe","-NoProfile","-NonInteractive","-Command",code],
               timeout=15,creationflags=subprocess.CREATE_NO_WINDOW,text=True).strip())


def check_location(path):
    if not path.is_absolute() or not path.is_dir():
        raise ValueError("Choose an existing absolute directory on a different disk or NAS")
    path=path.resolve(strict=True)
    if path.drive.startswith("\\\\"):
        if path.drive.startswith(("\\\\?\\","\\\\.\\")):
            raise ValueError("Use a standard UNC share")
        return path
    _,primary,_=maintenance.read_plan()
    local={Path(database.settings()["data"]).resolve().drive,primary.resolve().drive}
    if path.drive in local or disk(path) in {disk(Path(d+"/")) for d in local}:
        raise ValueError("The destination is on the same disk as MySQL or the primary backup")
    return path


def configure(path):
    parent=check_location(path)
    token=secrets.token_hex(16)
    target=parent/("CI-D-BOQ-"+token[:10])
    target.mkdir()
    (target/".cid-target").write_text(token,"ascii")
    save_json(PLAN,dict(directory=str(target),token=token))
    return target


def plan():
    config=database.HOME_DIR/PLAN
    if not config.exists():
        return None
    data=json.loads(config.read_text("utf8"))
    if (not isinstance(data,dict) or not isinstance(data.get("token"),str)
            or not re.fullmatch("[0-9a-f]{32}",data["token"])
            or not Path(data["directory"]).is_absolute()):
        raise ValueError("Invalid secondary backup plan")
    return data


def read_status():
    try:
        value=json.loads((database.HOME_DIR/STATE).read_text("utf8"))
        if not isinstance(value,dict):
            return {}
        for key in ("checked","lastSuccess"):
            stamp=value.get(key)
            if type(stamp) not in (int,float) or not 0<stamp<=time.time():
                value.pop(key,None)
        return value
    except (ValueError,OSError):
        return {}


def status(primary):
    # Never access the external device on the HTTP thread.
    try:
        cfg=plan()
    except (OSError,KeyError,TypeError,ValueError):
        return {"state":"failed"}
    if cfg is None:
        return {"state":"not_configured"}
    record=read_status()
    if record.get("token")!=cfg["token"]:
        return {"state":"pending"}
    state=record.get("state")
    checked=record.get("checked")
    if type(checked) not in (float,int) or not 0<=time.time()-checked<=INTERVAL*2:
        state="stale"
    elif state=="ok" and record.get("source")!=primary.get("file"):
        state="pending"
    elif state not in ("ok","waiting","unavailable","conflict","failed"):
        state="failed"
    return dict(state=state,lastSuccess=record.get("lastSuccess"),checked=checked)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").digest()


def copy_verified(source,folder):
    """Verify a staged copy, then rename without replacing existing files on Windows."""
    dest=folder/source.name
    expected=digest(source)
    key=mysql_backup.local_key()
    if dest.is_symlink():
        return "conflict"
    if dest.exists():
        if not dest.is_file() or digest(dest)!=expected:
            return "conflict"
        mysql_backup.read_backup(dest,key)
        return "ok"
    out=tempfile.NamedTemporaryFile(dir=folder,suffix=".partial",delete=False)
    temp=Path(out.name)
    try:
        with out as dst,source.open("rb") as src:
            shutil.copyfileobj(src,dst,1024*1024)
            dst.flush()
            os.fsync(dst.fileno())
        if digest(temp)!=expected:
            raise OSError("Secondary backup copy was incomplete")
        mysql_backup.read_backup(temp,key)
        temp.rename(dest)
        return "ok"
    finally:
        temp.unlink(missing_ok=True)


def sync_once(cfg):
    primary=maintenance.status()
    last=read_status()
    same=last.get("token")==cfg["token"]
    record=dict(token=cfg["token"],source=primary.get("file"),
                lastSuccess=last.get("lastSuccess") if same else None)
    state="waiting"
    if primary["state"] in ("ok","rotation_warning","overdue"):
        try:
            target=Path(cfg["directory"])
            marker=target/".cid-target"
            if (target.resolve(strict=True)!=target or marker.is_symlink()
                    or marker.read_text("ascii")!=cfg["token"]):
                state="unavailable"
            else:
                state=copy_verified(Path(primary["file"]),target)
        except OSError:
            state="unavailable"
        except Exception:
            operations.log.exception("Secondary backup verification failed")
            state="failed"
    if state=="ok":
        record["lastSuccess"]=time.time()
    if not same or last.get("state")!=state:
        log=operations.log.info if state=="ok" else operations.log.warning
        log("Secondary backup status: %s",state)
    save_json(STATE,dict(record,state=state,checked=time.time()))
    return state


def scheduled(stop):
    # A disconnected NAS cannot block primary backups, login, or the status page.
    last=None
    next_check=0
    while not stop.wait(30):
        try:
            cfg=plan()
            if cfg is None:
                last=None
                continue
            current=(cfg["token"],maintenance.read_state().get("file"))
            if current!=last or time.monotonic()>=next_check:
                last=current
                next_check=time.monotonic()+INTERVAL
                sync_once(cfg)
        except Exception:
            operations.log.exception("Secondary backup worker failed")
            stop.wait(INTERVAL)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--enable",type=Path,metavar="EXISTING_DIRECTORY")
    group.add_argument("--disable",action="store_true")
    args=parser.parse_args()
    if not database.CONFIG.is_file() or not maintenance.CONFIG.is_file():
        parser.error("Run on the configured central host")
    if args.disable:
        (database.HOME_DIR/PLAN).unlink(missing_ok=True)
        print("Secondary backup disabled. Existing copies retained.")
    else:
        try:
            print("Secondary backup registered:",configure(args.enable))
        except (ValueError,OSError,subprocess.SubprocessError) as error:
            parser.error(str(error))
