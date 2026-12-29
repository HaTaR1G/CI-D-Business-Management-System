"""Private HTTPS host and connection profiles for CI&D BOQ."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPSConnection, HTTPException
from http.cookies import CookieError, SimpleCookie
from ipaddress import ip_address, ip_interface
import json
from pathlib import Path
from shutil import copyfileobj
import socket
import win32event
import win32api
import winerror
import ssl
import tempfile
import threading
import time
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
import win32crypt
from . import server, database, http_input, operations, maintenance, secondary_backup, discovery

HOME = database.HOME_DIR / "network"
PORT = discovery.PORT


def write_json(path, value):
    pending = path.with_suffix(".new")
    pending.write_text(json.dumps(value,ensure_ascii=False,indent=2),"utf-8")
    pending.replace(path)


def provision(address, prefix, interface, network, output):
    ip = ip_address(address)
    HOME.mkdir(parents=True,exist_ok=True)
    key_path = HOME/"tls.key"
    if key_path.exists():
        pem=win32crypt.CryptUnprotectData(key_path.read_bytes(),None,None,None,0)[1]
        key=serialization.load_pem_private_key(pem,None)
    else:
        key=ec.generate_private_key(ec.SECP256R1())
        pem=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
        with key_path.open("xb") as f:
            f.write(win32crypt.CryptProtectData(pem,"CI&D BOQ HTTPS",None,None,None,0))
    cert_path=HOME/"server.pem"
    hostname=socket.gethostname()
    now=datetime.now(timezone.utc)
    cert=x509.load_pem_x509_certificate(cert_path.read_bytes()) if cert_path.exists() else None
    if cert is None or ip not in cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress) or cert.not_valid_after_utc < now+timedelta(days=60):
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,hostname)])
        cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
              .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=10))
              .not_valid_after(now+timedelta(days=365)).add_extension(x509.BasicConstraints(ca=False,path_length=None),True)
              .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip),x509.DNSName(hostname)]),False)
              .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),False)
              .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),False)
              .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()),False)
              .sign(key,hashes.SHA256()))
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    write_json(HOME/"host.json",dict(address=address,prefix=int(prefix),interface=int(interface),network=network))
    write_json(output,{"url":f"https://{address}:{PORT}","certificate":cert_path.read_text("ascii")})


def upstream(profile):
    url=urlsplit(profile["url"])
    if url.scheme!="https" or not url.hostname or url.username or url.password or url.path not in ("","/") or url.query or url.fragment:
        raise ValueError("Invalid HTTPS address in cid-server.json")
    if profile.get("certificate"):
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.load_verify_locations(cadata=profile["certificate"])
    else:
        ctx=ssl.create_default_context()
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    return url.hostname,url.port or 443,ctx


def relay(request):
    if not request.local_request():
        return request.reply(403,{})
    if not request.path.startswith("/") or request.path.startswith("//"):
        return request.reply(400,{})
    body=None
    headers={"X-CID-Version":server.management.VERSION}
    if request.headers.get("Idempotency-Key"):
        headers["Idempotency-Key"]=request.headers["Idempotency-Key"]
    if request.headers.get("X-CID-Document-Generation"):
        headers["X-CID-Document-Generation"]=request.headers["X-CID-Document-Generation"]
    if request.command=="GET" and not request.path.startswith("/api/"):
        # Let the host answer "not changed" or send program files compressed.
        if request.headers.get("If-None-Match"):
            headers["If-None-Match"]=request.headers["If-None-Match"]
        if "gzip" in request.headers.get("Accept-Encoding",""):
            headers["Accept-Encoding"]="gzip"
    if request.command=="POST":
        limit=100_000_000 if request.path=="/api/restore" else 2_000_000
        try:
            body=http_input.body(request,limit)
        except http_input.RequestError as error:
            return request.reply(error.status,{"error":str(error)})
        headers["Content-Type"]=request.headers.get("Content-Type","")
    cookie=SimpleCookie()
    try:cookie.load(request.headers.get("Cookie",""))
    except CookieError:return request.reply(400,{})
    if "cid_login" in cookie:
        headers["Cookie"]=cookie["cid_login"].OutputString(attrs=[])
    host,port,ctx=request.server.upstream
    with closing(HTTPSConnection(host,port,context=ctx,timeout=4)) as conn:
        try:
            endpoint = getattr(request.server, "office", None)
            if endpoint:
                conn.sock = endpoint.connect()
                conn.auto_open = False
            else:
                conn.connect()
            conn.sock.settimeout(90)
            conn.request(request.command,request.path,body,headers)
            response=conn.getresponse()
        except (OSError,HTTPException):
            if request.path.startswith("/api/"):return request.reply(503,{"error":"Server offline · กรุณาตรวจการเชื่อมต่อ"})
            return request.reply(503,(
                "<meta charset=utf-8><meta http-equiv=refresh content='8;url=/'>"
                "<title>CI&amp;D Business Management System</title>"
                "<h2>CI&amp;D Business Management System</h2>"
                "<p>ยังติดต่อเครื่องกลางไม่ได้ ตรวจสอบ Wi-Fi และเปิดเครื่องกลางไว้ ระบบจะลองเชื่อมต่อใหม่อัตโนมัติ</p>"
                "<p>Host unavailable. Check office Wi-Fi and the host. Retrying automatically.</p>"
                "<a href='/'>ลองอีกครั้ง · Retry</a>").encode(),"text/html")
        with closing(response):
            request.send_response(response.status)
            request.send_header("Content-Type",response.getheader("Content-Type","application/json"))
            if response.length is not None and response.status!=304:
                request.send_header("Content-Length",str(response.length))
            request.send_header("Connection","close")
            request.send_header("Cache-Control","no-cache" if response.getheader("Cache-Control")=="no-cache" else "no-store")
            for name in ("ETag","Vary","Content-Encoding"):
                if response.getheader(name):request.send_header(name,response.getheader(name))
            request.send_header("Referrer-Policy","no-referrer")
            policy=response.getheader("Content-Security-Policy")
            if policy:request.send_header("Content-Security-Policy",policy)
            version=response.getheader("X-CID-Version")
            if version:request.send_header("X-CID-Version",version)
            request.send_header("X-Frame-Options","DENY")
            request.send_header("X-Content-Type-Options","nosniff")
            session_cookie=response.getheader("Set-Cookie")
            if session_cookie and session_cookie.startswith("cid_login="):
                request.send_header("Set-Cookie",session_cookie.replace("; Secure",""))
            request.end_headers()
            request.close_connection=True
            try:
                copyfileobj(response,request.wfile,length=64*1024)
            except (OSError,HTTPException):
                operations.log.info("Desktop response was interrupted")


class NetworkHandler(server.Handler):
    def local_request(self):
        host=self.headers.get("Host","")
        return host==self.server.authority and self.headers.get("Origin","https://"+host)=="https://"+host

    def log_message(self,format,*args):
        pass

    def do_POST(self):
        if self.path=="/api/export-account":
            return self.reply(403,{})
        super().do_POST()


PER_ADDRESS=24  # open connections one computer may hold, so that it cannot take every worker


class OfficeServer(server.ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False

    def __init__(self,*args,**kwargs):
        self.workers=threading.BoundedSemaphore(48)
        self.peers,self.peers_lock={},threading.Lock()
        super().__init__(*args,**kwargs)

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()

    def handle_error(self, request, client_address):
        operations.configure()
        operations.log.error("Request failed",exc_info=True)

    def verify_request(self, sock, address):
        return ip_address(address[0]) in self.subnet and self.allowed.is_set()

    def process_request_thread(self, sock, address):
        try:
            try:
                sock.settimeout(15)
                secure=self.context.wrap_socket(sock,server_side=True)
            except OSError:
                sock.close()
                return
            super().process_request_thread(secure,address)
        finally:
            self.leave(address[0])

    def admit(self,host):
        with self.peers_lock:
            if self.peers.get(host,0)>=PER_ADDRESS or not self.workers.acquire(blocking=False):
                return False
            self.peers[host]=self.peers.get(host,0)+1
            return True

    def leave(self,host):
        with self.peers_lock:
            self.peers[host]-=1
            if not self.peers[host]:
                del self.peers[host]
        self.workers.release()

    def process_request(self,sock,address):
        if not self.admit(address[0]):
            self.shutdown_request(sock)
            return
        try:
            super().process_request(sock,address)
        except BaseException:
            self.leave(address[0])
            raise


def trusted_network(cfg):
    return discovery.current_address(cfg) is not None


def serve():
    mutex=win32event.CreateMutex(None,False,"Local\\CI_D_BOQ_OfficeServer")
    if win32api.GetLastError()==winerror.ERROR_ALREADY_EXISTS:
        mutex.Close()
        return
    stop=threading.Event()
    backups=[threading.Thread(target=job,args=(stop,),daemon=True)
             for job in (maintenance.scheduled,secondary_backup.scheduled)]
    try:
        _serve(backups)
    finally:
        stop.set()
        mutex.Close()


def _serve(backups):
    cfg=json.loads((HOME/"host.json").read_text("utf-8"))
    if not database.CONFIG.is_file():
        raise RuntimeError("Configure MySQL on the central host before starting the server")
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    with tempfile.NamedTemporaryFile(dir=HOME,delete=False) as f:
        keyfile=Path(f.name)
    try:
        keyfile.write_bytes(win32crypt.CryptUnprotectData((HOME/"tls.key").read_bytes(),None,None,None,0)[1])
        ctx.load_cert_chain(HOME/"server.pem",keyfile)
    finally:
        keyfile.unlink(missing_ok=True)
    server.initialize_database()
    with database.cursor(server.DB) as (cur,_):
        cur.execute("SELECT 1 FROM app_users WHERE active=1 LIMIT 1")
        if cur.fetchone() is None:raise RuntimeError("An active MySQL application account is required")
    for worker in backups:
        worker.start()
    watch = discovery.AddressWatch()
    while True:
        address = discovery.current_address(cfg)
        if not address:
            watch.wait()
            continue
        try:http=OfficeServer((address,PORT),NetworkHandler)
        except OSError as err:
            if getattr(err,"winerror",0)==10049:
                time.sleep(8)
                continue
            raise
        with http:
            http.hosted=True
            http.context=ctx
            http.authority=f'{cfg["address"]}:{PORT}'
            http.subnet=ip_interface(f'{cfg["address"]}/{cfg["prefix"]}').network
            http.allowed=threading.Event()
            http.allowed.set()
            worker=threading.Thread(target=http.serve_forever,daemon=True)
            worker.start()
            responder = None
            if http.subnet == discovery.LAN:
                responder = threading.Thread(target=discovery.respond, args=(http.allowed,), daemon=True)
                responder.start()
            try:
                while True:
                    watch.wait()
                    if discovery.current_address(cfg) != address:
                        watch.settle()
                        break
            finally:
                http.allowed.clear()
                http.shutdown()
                worker.join()
                if responder:
                    responder.join()

