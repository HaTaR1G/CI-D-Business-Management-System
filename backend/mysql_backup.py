"""Manual encrypted logical backups of the CI&D BOQ MySQL database."""
import argparse
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import secrets
import subprocess
import tempfile

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
import win32crypt

if __package__:
    from . import database
else:
    import database

ROOT = Path(__file__).resolve().parent.parent
KEY = database.HOME_DIR / "database-backup.key"
MAGIC = b"CIDBOQSQL1"
BLOCK = 1024 * 1024


def local_key(create=False):
    if create and not KEY.exists():
        secret = secrets.token_bytes(32)
        wrapped = win32crypt.CryptProtectData(secret,"CI&D MySQL backup key",None,None,None,0)
        with tempfile.NamedTemporaryFile(dir=KEY.parent, delete=False) as f:
            temp=Path(f.name)
            f.write(wrapped)
        try:
            # On Windows rename refuses to overwrite a key created concurrently.
            try:temp.rename(KEY)
            except FileExistsError:pass
        finally:
            temp.unlink(missing_ok=True)
    return win32crypt.CryptUnprotectData(KEY.read_bytes(),None,None,None,0)[1]


def read_backup(path, key, output=None):
    with path.open("rb") as src:
        header=src.read(len(MAGIC)+12)
        size=os.fstat(src.fileno()).st_size-len(header)-16
        if not header.startswith(MAGIC) or len(header)!=len(MAGIC)+12 or size<=0:
            raise ValueError("Invalid CI&D SQL backup")
        src.seek(-16,2)
        cipher=Cipher(algorithms.AES(key),modes.GCM(header[-12:],src.read(16))).decryptor()
        cipher.authenticate_additional_data(header)
        src.seek(len(header))
        while size:
            block=src.read(min(BLOCK,size))
            if not block:raise ValueError("Incomplete backup")
            plain=cipher.update(block)
            if output is not None:output.write(plain)
            size-=len(block)
        cipher.finalize()


def existing_set(directory):
    """A failed first attempt without a key is different from losing an existing key."""
    if directory.exists() and any(p.suffix.lower()==".cidsql" for p in directory.iterdir()):
        return True
    state=KEY.with_name("backup-status.json")
    if not state.exists():
        return False
    import json
    try:
        record=json.loads(state.read_text("utf8"))
    except ValueError:
        return True
    return not isinstance(record,dict) or bool(record.get("lastSuccess") or record.get("file") or record.get("day"))


def backup(directory):
    cfg=database.settings()
    database.ready(cfg)
    with closing(database.mysql(cfg)) as conn, conn.cursor() as cur:
        cur.execute("SHOW FULL TABLES")
        tables={name for name,kind in cur.fetchall() if kind=="BASE TABLE"}
        if not {"documents","companies","app_users"}<=tables:
            raise RuntimeError("Missing BOQ tables")
    exe=Path(cfg["server"]).with_name("mysqldump.exe")
    if not KEY.is_file() and existing_set(directory):
        raise FileNotFoundError("Existing backups detected. Restore the original backup key first.")
    key=local_key(create=True)
    directory.mkdir(parents=True,exist_ok=True)
    nonce=secrets.token_bytes(12)
    header=MAGIC+nonce
    cipher=Cipher(algorithms.AES(key),modes.GCM(nonce)).encryptor()
    cipher.authenticate_additional_data(header)
    args=[str(exe),"--no-defaults","--protocol=TCP","-h127.0.0.1","-P"+str(cfg["port"]),"-ucid_app",
          "--default-character-set=utf8mb4","--single-transaction","--quick","--no-tablespaces",
          "--set-gtid-purged=OFF","--skip-add-drop-table","--skip-add-locks","--hex-blob","cid_boq"]
    import base64
    password=win32crypt.CryptUnprotectData(base64.b64decode(cfg["secret"]),None,None,None,0)[1].decode()
    with tempfile.NamedTemporaryFile(dir=directory,suffix=".partial",delete=False) as file:
        pending=Path(file.name)
    try:
        with pending.open("wb") as out,tempfile.TemporaryFile() as err:
            out.write(header)
            with subprocess.Popen(args,env={**os.environ,"MYSQL_PWD":password},stdout=subprocess.PIPE,
                                  stderr=err,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
                try:
                    while block:=proc.stdout.read(BLOCK):
                        out.write(cipher.update(block))
                except BaseException:
                    proc.kill()
                    raise
                if proc.wait()!=0:
                    err.seek(0)
                    raise RuntimeError(err.read(2048).decode(errors="replace"))
            out.write(cipher.finalize()+cipher.tag)
        read_backup(pending,key)
        stamp=datetime.now().strftime("%Y%m%d-%H%M%S")
        target=directory/f"cid-boq-{stamp}-{nonce.hex()[:8]}.cidsql"
        pending.rename(target)
        return target
    finally:
        pending.unlink(missing_ok=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="action",required=True)
    commands.add_parser("backup")
    export=commands.add_parser("export-key")
    export.add_argument("destination",type=Path)
    restore=commands.add_parser("decrypt")
    restore.add_argument("source",type=Path)
    restore.add_argument("destination",type=Path)
    restore.add_argument("--key",type=Path)
    args=parser.parse_args()
    if args.action=="backup":
        print(backup(ROOT/"backups"/"mysql"))
    elif args.action=="export-key":
        key=local_key()
        with args.destination.open("xb") as file:file.write(key)
    else:
        key=args.key.read_bytes() if args.key else local_key()
        with tempfile.NamedTemporaryFile(dir=args.destination.parent,delete=False) as f:
            temp=Path(f.name)
        try:
            with temp.open("wb") as f:read_backup(args.source,key,f)
            temp.rename(args.destination)
        finally:
            temp.unlink(missing_ok=True)


if __name__=="__main__":
    main()

