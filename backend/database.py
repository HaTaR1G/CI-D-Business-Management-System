"""Storage configuration for a private, loopback-only MySQL instance."""
import base64
import json
import os
import subprocess
import threading
import time
from contextlib import contextmanager, closing, suppress
from pathlib import Path
import sqlite3

if __package__:
    from . import auth
else:
    import auth

import pymysql
import win32crypt

HOME_DIR = Path(os.environ["LOCALAPPDATA"]) / "ChatchaiQuotation"
CONFIG = HOME_DIR / "mysql.json"
SCHEMA = (
    auth.USER_SCHEMA,
    "CREATE TABLE companies(name VARBINARY(3072) PRIMARY KEY, payload JSON NOT NULL) ENGINE=InnoDB",
    "CREATE TABLE documents(id BIGINT PRIMARY KEY AUTO_INCREMENT, title LONGTEXT NOT NULL, payload JSON NOT NULL) ENGINE=InnoDB",
)


def settings():
    return json.loads(CONFIG.read_text("utf-8"))


def mysql(cfg):
    password = win32crypt.CryptUnprotectData(base64.b64decode(cfg["secret"]), None, None, None, 0)[1].decode()
    return pymysql.connect(host="127.0.0.1", port=cfg["port"], user="cid_app", password=password,
                           database="cid_boq", charset="utf8mb4", connect_timeout=3, read_timeout=30, write_timeout=30)


def start(cfg, bootstrap=None):
    args = [cfg["server"], "--no-defaults", "--datadir="+cfg["data"], "--bind-address=127.0.0.1",
            "--port="+str(cfg["port"]), "--mysqlx=OFF", "--local-infile=0", "--skip-name-resolve",
            "--log-error="+str(Path(cfg["data"])/"cid-mysql.err")]
    if bootstrap:
        args.append("--init-file="+str(bootstrap))
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW)


def ready(cfg, bootstrap=None):
    try:
        with closing(mysql(cfg)):
            return
    except pymysql.OperationalError as error:
        if error.args[0] != 2003:
            raise
    proc = start(cfg, bootstrap)
    for _ in range(120):
        time.sleep(.5)
        try:
            with closing(mysql(cfg)):
                return
        except pymysql.OperationalError:
            if proc.poll() is not None:
                break
    raise RuntimeError("Cannot open the BOQ MySQL database. Check cid-mysql.err in "+cfg["data"])


# Signing in to MySQL costs about 25 ms while a query costs well under 1 ms, so connections are reused.
IDLE_LIMIT = 8
_idle = {}
_idle_lock = threading.Lock()


def checkout(cfg):
    key = (cfg["port"], cfg["secret"])
    while True:
        with _idle_lock:
            conn = _idle[key].pop() if _idle.get(key) else None
        if conn is None:
            return key, mysql(cfg)
        try:
            conn.ping(reconnect=False)
            return key, conn
        except (pymysql.Error, OSError):
            discard(conn)


def checkin(key, conn):
    with _idle_lock:
        waiting = _idle.setdefault(key, [])
        if len(waiting) < IDLE_LIMIT:
            waiting.append(conn)
            return
    discard(conn)


def discard(conn):
    with suppress(pymysql.Error, OSError):
        conn.close()


@contextmanager
def cursor(db):
    if not CONFIG.exists():
        with closing(sqlite3.connect(db)) as conn:
            with closing(conn.cursor()) as cur:
                yield cur, False
            conn.commit()
        return
    key, conn = checkout(settings())
    try:
        with closing(conn.cursor()) as cur:
            yield cur, True
        conn.commit()
        # Named locks end with a session, and this one goes on serving other requests.
        with closing(conn.cursor()) as cur:
            cur.execute("SELECT RELEASE_ALL_LOCKS()")
            cur.fetchall()
    except BaseException:
        # A connection that saw a failure is closed, which also rolls back and unlocks.
        discard(conn)
        raise
    checkin(key, conn)


def initialize(db):
    if CONFIG.exists():
        ready(settings())
        with cursor(db) as (cur, _):
            for table in ("documents", "companies", "app_users"):
                cur.execute("SELECT 1 FROM "+table+" LIMIT 0")
        return
    db.parent.mkdir(parents=True, exist_ok=True)
    with cursor(db) as (cur, _):
        cur.execute("CREATE TABLE IF NOT EXISTS companies(name TEXT PRIMARY KEY,payload TEXT NOT NULL)")
        cur.execute("CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY, title TEXT NOT NULL,payload TEXT NOT NULL)")

        cur.execute("CREATE TABLE IF NOT EXISTS app_users(username TEXT PRIMARY KEY,password_hash TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1)")
