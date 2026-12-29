"""Upgrade the existing private BOQ host after testing the migration on a copy."""
from contextlib import closing
import hashlib
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile
import win32con
import win32event
from backend import database, maintenance, management, mysql_backup, network
from database.migrate import statements

LEGACY_TABLES=("app_users","companies","documents","app_profiles","app_drafts","app_audit",
               "save_requests","app_settings","document_numbers")
BOOT_TASK=r"-TaskName 'CI&D BOQ Server' -TaskPath '\'"

def powershell(script):
    return subprocess.check_output(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],text=True,creationflags=subprocess.CREATE_NO_WINDOW).strip()

def listening(port):
    out=powershell(f"$ports=@(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess | Select-Object -Unique); $ports; exit 0")
    return int(out) if out else None


def boot_task_for(host):
    out=powershell(fr"""
$ErrorActionPreference='Stop'
$task=Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -eq 'CI&D BOQ Server'
if ($task) {{
    if ($task.State -eq 'Disabled' -or @($task.Actions).Count -ne 1 -or
        $task.Actions.Execute -ne '{str(host).replace("'", "''")}' -or $task.Actions.Arguments -ne '--server') {{
        throw 'Review the BOQ boot task before upgrading.'
    }}
    'registered'
}}
exit 0
""")
    return out=="registered"


def start_host(host,scheduled):
    if scheduled:
        powershell(f"$ErrorActionPreference='Stop'; Enable-ScheduledTask {BOOT_TASK} | Out-Null; Start-ScheduledTask {BOOT_TASK}")
    else:
        subprocess.Popen([str(host),"--server"],creationflags=subprocess.CREATE_NO_WINDOW)

def replace(source,target):
    pending=target.with_suffix(".pending")
    shutil.copy2(source,pending)
    os.replace(pending,target)


def migrate(cfg,monitor,state):
    with tempfile.NamedTemporaryFile(dir=state,suffix=".sql",delete=False) as f:
        ddl=Path(f.name)
    try:
        event=win32event.OpenEvent(win32con.EVENT_MODIFY_STATE,False,f"mysqld{monitor}_shutdown")
        try:
            win32event.SetEvent(event)
        finally:
            event.Close()
        for _ in range(30):
            if not listening(cfg["port"]):break
            time.sleep(.5)
        else:raise RuntimeError("MySQL did not shut down")
        ddl.write_text(";\n".join(statements())+";\n","utf8")
        database.ready(cfg,ddl)
        management.initialize(None)
    finally:
        ddl.unlink(missing_ok=True)


def install(stage, rehearsal):
    exe=stage/"CI&D BOQ.exe"
    bundle=stage/"Release/CI-D-BOQ-Shared-Windows.zip"
    tested=json.loads((rehearsal/"migration-tested.json").read_text("utf-8"))
    with exe.open("rb") as binary:
        digest=hashlib.file_digest(binary,"sha256").hexdigest()
    if tested["testedVersion"]!=management.VERSION or tested["releaseSha256"]!=digest:
        raise RuntimeError("Rehearsal and release do not match")
    mysql_backup.read_backup(rehearsal/Path(tested["databaseBackup"]).name,mysql_backup.local_key())
    with ZipFile(bundle) as z:
        if z.testzip():raise RuntimeError("ZIP verification failed")
        with z.open("CI&D BOQ.exe") as client:
            if hashlib.file_digest(client,"sha256").hexdigest()!=digest:
                raise RuntimeError("Client and host releases differ")
        profile=json.loads(z.read("cid-server.json").decode("utf-8-sig"))
        if profile!=json.loads((stage/"config/company-server.json").read_text("utf-8-sig")):
            raise RuntimeError("Client connection profile differs from the deployment configuration")
    address,port,ssl=network.upstream(profile)
    endpoint=network.discovery.for_profile(profile,(address,port,ssl))
    cfg=database.settings()
    with database.cursor(None) as (c,_):
        c.execute("SELECT MAX(version) FROM schema_versions")
        schema_version=c.fetchone()[0]
        c.execute("SHOW TABLES")
        installed={row[0] for row in c.fetchall()}
    if schema_version is None or schema_version>management.SCHEMA_VERSION:
        raise RuntimeError("Unsupported database schema")
    needs_migration=schema_version<management.SCHEMA_VERSION
    known=set(LEGACY_TABLES)|set(management.TABLES)
    preserved=tuple(sorted((known & installed)-{"schema_versions"}))
    host=network.HOME/"service/CI&D BOQ Server.exe"
    scheduled=boot_task_for(host)
    previous=rehearsal/"previous-server.rollback"
    shutil.copy2(host,previous)
    state=database.HOME_DIR
    archive=Path("backups/mysql")
    def snapshot():
        with database.cursor(None) as (c,_):
            rows={}
            for table in preserved:
                c.execute("SELECT * FROM "+table+(" ORDER BY 1,2" if table in ("document_numbers","payroll_months") else " ORDER BY 1"))
                rows[table]=c.fetchall()
            return rows
    host_pid=listening(network.PORT)
    mysql_pid=listening(cfg["port"])
    if not host_pid or not mysql_pid:raise RuntimeError("Expected running private BOQ server and MySQL")
    query=f"""
$service=(Get-Process -Id {host_pid}).Path
$db=Get-CimInstance Win32_Process -Filter 'ProcessId={mysql_pid}'
$parent=Get-CimInstance Win32_Process -Filter "ProcessId=$($db.ParentProcessId)"
[pscustomobject]@{{Host=$service;Database=$db.CommandLine;Monitor=$parent.ProcessId;ParentCommand=$parent.CommandLine}} | ConvertTo-Json -Compress
"""
    check=json.loads(powershell(query))
    if Path(check["Host"]).resolve()!=host.resolve() or not all(cfg["data"].lower() in check[k].lower() for k in ("Database","ParentCommand")):
        raise RuntimeError("Process paths do not match BOQ")
    ports=f"{network.PORT},{cfg['port']}" if needs_migration else str(network.PORT)
    busy=powershell(f"(Get-NetTCPConnection -LocalPort {ports} -State Established -ErrorAction SilentlyContinue | Measure-Object).Count")
    if busy!="0":raise RuntimeError("Connections are active; try again after requests finish")
    stopped=False
    try:
        if scheduled:
            powershell(f"$ErrorActionPreference='Stop'; Disable-ScheduledTask {BOOT_TASK} | Out-Null")
        host_path=str(host).replace("'","''")
        powershell(f"Get-Process | Where-Object {{ $_.Path -eq '{host_path}' }} | Stop-Process -Force")
        stopped=True
        backup=mysql_backup.backup(rehearsal/"cutover")
        print("Verified cutover backup",backup,flush=True)
        before=snapshot()
        if needs_migration:
            migrate(cfg,check["Monitor"],state)
        if snapshot()!=before:raise RuntimeError("Data comparison failed")
        print("Verified production data", {k:len(v) for k,v in before.items()},flush=True)
        backup_plan={"destination":str((archive/"automatic").resolve()),"time":"18:00","keep":30}
        if not maintenance.CONFIG.exists():
            maintenance.CONFIG.write_text(json.dumps(backup_plan,indent=2),"utf8")
        replace(exe,host)
        start_host(host,scheduled)
        for _ in range(22):
            try:
                with closing(HTTPSConnection(address,port,context=ssl,timeout=2)) as conn:
                    if endpoint:
                        conn.sock=endpoint.connect()
                        conn.sock.settimeout(3)
                        conn.auto_open=False
                    conn.request("GET","/")
                    res=conn.getresponse()
                    assert res.status==200 and res.getheader("X-CID-Version")==management.VERSION
                    assert b"/api/login" in res.read()
                    break
            except OSError:
                time.sleep(1)
        else:raise RuntimeError("New HTTPS host did not start")
        print(f"HTTPS {management.VERSION} verified on the central host.",flush=True)
    except Exception:
        if stopped:
            if scheduled:
                powershell(f"$ErrorActionPreference='Stop'; Disable-ScheduledTask {BOOT_TASK} | Out-Null")
            host_path=str(host).replace("'","''")
            powershell(f"Get-Process | Where-Object {{ $_.Path -eq '{host_path}' }} | Stop-Process -Force")
            if not listening(cfg["port"]):database.ready(cfg)
            replace(previous,host)
            start_host(host,scheduled)
        elif scheduled:
            powershell(f"$ErrorActionPreference='Stop'; Enable-ScheduledTask {BOOT_TASK} | Out-Null")
        raise

if __name__=="__main__":
    install(Path(sys.argv[1]),Path(sys.argv[2]))
