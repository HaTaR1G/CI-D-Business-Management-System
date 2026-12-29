"""Windows desktop launcher for the quotation editor."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import threading
import secrets
import time
from http.cookies import SimpleCookie, CookieError

from backend import server, network
from backend.version import APP_NAME
import json


class DesktopHandler(server.Handler):
    def local_request(self):
        if not super().local_request():
            return False
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
            value = cookies["cid_session"].value
        except (CookieError, KeyError):
            return False
        return secrets.compare_digest(value.encode(), self.server.session.encode())

    def do_GET(self):
        if super().local_request() and self.path.startswith("/launch/"):
            with self.server.launch_lock:
                token = self.server.launch_token
                if not token or not secrets.compare_digest(self.path[8:].encode(), token.encode()):
                    return self.reply(403, {})
                self.server.launch_token = None
            self.send_response(303)
            self.send_header("Set-Cookie", "cid_session=" + self.server.session + "; HttpOnly; SameSite=Strict; Path=/")
            self.send_header("Location", "/")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            return
        if getattr(self.server,"upstream",None):
            return self.guarded(lambda: network.relay(self))
        super().do_GET()

    def do_POST(self):
        if getattr(self.server,"upstream",None):
            return self.guarded(lambda: network.relay(self))
        super().do_POST()

    def log_message(self, format, *args):
        # The windowed executable has no console for HTTP access logs.
        pass


class DesktopServer(server.ThreadingHTTPServer):
    def __init__(self,*args,**kwargs):
        self.workers=threading.BoundedSemaphore(48)
        super().__init__(*args,**kwargs)

    def process_request(self,request,address):
        if not self.workers.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,address)
        except BaseException:
            self.workers.release()
            raise

    def process_request_thread(self,request,address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.workers.release()


def run():
    browser = server.find_browser()
    user_dir = Path(os.environ["LOCALAPPDATA"]) / "ChatchaiQuotation"
    project = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    old_database = project / "data" / "boq.sqlite3"
    default_db = old_database if old_database.is_file() else user_dir / "data" / "boq.sqlite3"
    server.DB = Path(os.environ.get("BOQ_DB", default_db))
    server.PORT = int(os.environ.get("BOQ_PORT", "18765"))
    try:
        http = DesktopServer(("127.0.0.1", server.PORT), DesktopHandler)
    except OSError as error:
        raise RuntimeError("เปิดบริการไม่ได้ โปรดตรวจหน้าต่างใบเสนอราคาที่เปิดอยู่ หรือโปรแกรมที่ใช้พอร์ต " + str(server.PORT)) from error
    with http:
        launch_token = secrets.token_urlsafe(32)
        http.launch_token = launch_token
        http.launch_lock = threading.Lock()
        http.session = secrets.token_urlsafe(32)
        http.activation_file = project / "CI-D-BOQ.cidaccount"
        if sys.argv[1:]==["--local"]:
            server.initialize_database()
        else:
            profile=project/"cid-server.json"
            if not profile.is_file():
                profile=server.ROOT/"config"/"company-server.json"
            settings=json.loads(profile.read_text("utf-8-sig"))
            http.upstream=network.upstream(settings)
            http.office=network.discovery.for_profile(settings,http.upstream)
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            profile = user_dir / "browser"
            subprocess.run([str(browser), f"--app=http://127.0.0.1:{server.PORT}/launch/{launch_token}",
                            f"--user-data-dir={profile}", "--disable-background-mode",
                            "--no-first-run", "--no-default-browser-check",
                            "--disable-features=msEdgeStartupBoost,msEdgeFirstRunExperience"],
                           check=True)
        finally:
            http.shutdown()
            worker.join()


def verify_ui(work):
    """Serve the packaged UI exclusively in the disposable build test."""
    work=Path(work).resolve()
    if (work!=Path(os.environ["LOCALAPPDATA"]).resolve() or not (work/"test.json").is_file()
            or not server.database.CONFIG.is_file()):
        raise ValueError("The packaged UI check requires an isolated test configuration")
    if server.database.settings()!=json.loads((work/"test.json").read_text("utf-8")):
        raise ValueError("The packaged UI does not point to the test database")
    with DesktopServer(("127.0.0.1",0),DesktopHandler) as http:
        server.PORT=http.server_port
        http.timeout=.25
        http.launch_token=secrets.token_urlsafe(32)
        http.launch_lock=threading.Lock()
        http.session=secrets.token_urlsafe(32)
        (work/"packaged-ui.json").write_text(json.dumps({"port":server.PORT,"token":http.launch_token}),"utf-8")
        stop=work/"packaged-ui.stop"
        deadline=time.monotonic()+120
        while not stop.is_file() and time.monotonic()<deadline:
            http.handle_request()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--server"]:
            network.serve()
        elif len(sys.argv)==3 and sys.argv[1]=="--verify-ui":
            verify_ui(sys.argv[2])
        elif sys.argv[1:] == ["--check-mysql"]:
            cfg = server.database.settings()
            server.database.ready(cfg)
            with server.database.cursor(server.DB) as (cur, is_mysql):
                if not is_mysql:
                    raise RuntimeError("MySQL configuration missing")
                cur.execute("SELECT username FROM app_users WHERE active=1 LIMIT 1")
                cur.fetchone()
                cur.execute("SELECT COUNT(*) FROM documents")
                cur.fetchone()
                cur.execute("SELECT COUNT(*) FROM companies")
                cur.fetchone()
                cur.execute("SELECT MAX(version) FROM schema_versions")
                if cur.fetchone()[0] != server.management.SCHEMA_VERSION:
                    raise RuntimeError("BOQ schema version mismatch")
        else:
            run()
    except Exception as error:
        if sys.argv[1:] == ["--server"]:
            network.HOME.mkdir(parents=True,exist_ok=True)
            (network.HOME/"last-server-error.txt").write_text(str(error),"utf-8")
            sys.exit(1)
        if sys.argv[1:2] in (["--check-mysql"],["--verify-ui"]):
            sys.exit(1)
        ctypes.windll.user32.MessageBoxW(None, str(error), APP_NAME, 0x10)
        sys.exit(1)
