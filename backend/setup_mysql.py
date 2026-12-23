"""One-time migration into a dedicated MySQL 8 data directory on this PC."""
import base64
import json
import os
import secrets
import socket
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from backend import database as db
from database.migrate import statements as migrations


def install(source):
    root = db.HOME_DIR / "mysql-local"
    root.mkdir(parents=True, exist_ok=True)
    pending = root / "pending.json"
    if db.CONFIG.exists():
        db.initialize(source)
        print("MySQL already configured.")
        return
    data = root / "data"
    sql = root / "bootstrap.sql"
    if pending.exists():
        cfg = json.loads(pending.read_text("utf-8"))
    else:
        server = Path(os.environ["ProgramFiles"]) / "MySQL/MySQL Server 8.0/bin/mysqld.exe"
        if not server.is_file():
            raise RuntimeError("MySQL Server 8.0 executable missing")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
        password = secrets.token_urlsafe(40)
        cfg = dict(server=str(server), data=str(data), port=port,
                   secret=base64.b64encode(db.win32crypt.CryptProtectData(password.encode(), "CI&D BOQ",None,None,None,0)).decode())
        pending.write_text(json.dumps(cfg), "utf-8")
    if not (data/"mysql").is_dir():
        subprocess.run([cfg["server"], "--no-defaults", "--initialize", "--datadir="+str(data)], check=True)
    password = db.win32crypt.CryptUnprotectData(base64.b64decode(cfg["secret"]),None,None,None,0)[1].decode()
    # Only the one-time bootstrap runs with schema privileges.
    statements = ["CREATE DATABASE IF NOT EXISTS cid_boq CHARACTER SET utf8mb4 COLLATE utf8mb4_bin"]
    statements += [s.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS cid_boq.") for s in db.SCHEMA]
    statements += list(migrations())
    statements += ["CREATE USER IF NOT EXISTS 'cid_app'@'127.0.0.1' IDENTIFIED BY '"+password+"'",
                   "GRANT SELECT, INSERT, UPDATE ON cid_boq.* TO 'cid_app'@'127.0.0.1'"]
    try:
        sql.write_text(";\n".join(statements)+";\n", "utf-8")
        db.ready(cfg, sql)
    finally:
        sql.unlink(missing_ok=True)
    with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True)) as src, closing(db.mysql(cfg)) as target:
        src.execute("BEGIN")
        with target.cursor() as cur:
            for table, columns in (("companies","name,payload"),("documents","id,title,payload")):
                expected = src.execute(f"SELECT {columns} FROM {table}").fetchall()
                cur.execute("SELECT COUNT(*) FROM "+table)
                if cur.fetchone()[0]==0 and expected:
                    cur.executemany(f"INSERT INTO {table} ({columns}) VALUES ("+",".join(["%s"]*len(expected[0]))+")",expected)
                cur.execute(f"SELECT {columns} FROM {table}")
                def normalized(rows):
                    return {r[0].decode() if isinstance(r[0],bytes) else r[0]:(r[1:-1],json.loads(r[-1])) for r in rows}
                if normalized(expected)!=normalized(cur.fetchall()):
                    raise RuntimeError("Migration verification failed: "+table)
                print(table,len(expected))
            if src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_users'").fetchone():
                for name, verifier, active in src.execute("SELECT username,password_hash,active FROM app_users"):
                    cur.execute("SELECT password_hash,active FROM app_users WHERE username=%s",(name,))
                    found=cur.fetchone()
                    if found and found!=(verifier,active):
                        raise RuntimeError("Account conflict: "+name)
                    if not found:
                        cur.execute("INSERT INTO app_users(username,password_hash,active) VALUES(%s,%s,%s)",(name,verifier,active))
        target.commit()
    pending.replace(db.CONFIG)
    print("Verified and activated MySQL",cfg["port"])


if __name__=="__main__":
    import sys
    install(Path(sys.argv[1]))

