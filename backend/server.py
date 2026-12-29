"""BOQ HTTP handlers. Run this file to start the isolated development server."""

# VS Code's Run Python File can execute this path without package context.
# Import the development launcher before loading the shared HTTP handlers.
if __name__ == "__main__":
    import sys
    from pathlib import Path

    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from deployment.dev_server import run

    run()
    raise SystemExit(0)

import json
import sys
import gzip
import hashlib
from datetime import date
import base64
import re
from decimal import Decimal
import mimetypes
import os
import sqlite3
import uuid
import win32crypt
import subprocess
import tempfile
from threading import BoundedSemaphore
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import (auth, customers, database, document_settings, engineering, engineering_export,
               engineering_library, excel_export, http_input, lifecycle, maintenance, management, operations, payroll_export,
               reports, transfer, workflow)

ROOT = Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent.parent))
DB = Path(os.environ.get("BOQ_DB", ROOT / "data" / "boq.sqlite3"))
PORT = int(os.environ.get("BOQ_PORT", "8765"))
TEMPLATES = ROOT / "frontend" / "templates"
APP_TEMPLATE = TEMPLATES / "index.html"
LOGO = ROOT / "assets" / "company-logo.png"
ASSETS = {"/": APP_TEMPLATE, "/index.html": APP_TEMPLATE, "/assets/company-logo.png": LOGO}
FLAGS = {f"/assets/flag-{code}.svg": ROOT / "assets" / f"flag-{code}.svg" for code in ("th","gb")}
ASSETS.update({"/frontend/" + name: ROOT / "frontend" / name
               for name in ("editor.js", "style.css", "library.js", "language.js", "companies.js", "customers.js", "forms.js", "appearance.js", "navigation.js", "workspace.js", "profile.js", "people.js", "pagination.js", "area.js", "engineering.js", "workspace.css")})
ASSETS["/frontend/language-switch.css"] = ROOT / "frontend/language-switch.css"
ASSETS["/frontend/theme.css"] = ROOT / "frontend/theme.css"
ASSETS["/frontend/document.css"] = ROOT / "frontend/document.css"
ASSETS["/frontend/theme.js"] = ROOT / "frontend/theme.js"
ASSETS["/frontend/status.js"] = ROOT / "frontend/status.js"
ASSETS["/frontend/business.js"] = ROOT / "frontend/business.js"
ASSETS["/frontend/business.css"] = ROOT / "frontend/business.css"
ASSETS["/frontend/payroll.js"] = ROOT / "frontend/payroll.js"
ASSETS["/frontend/payroll.css"] = ROOT / "frontend/payroll.css"
ASSETS["/favicon.ico"] = ROOT / "assets" / "company.ico"
PUBLIC_ASSETS = {**FLAGS,**{path:file for path,file in ASSETS.items() if path not in ("/","/index.html")}}
LOGIN_TEMPLATE=TEMPLATES/"login.html"
STATIC_FILES=frozenset((*PUBLIC_ASSETS.values(),APP_TEMPLATE,LOGIN_TEMPLATE))
_static_content={}


def preload_assets():
    # Publish one complete snapshot before accepting traffic. Never cache user data.
    snapshot={}
    for file in STATIC_FILES:
        content=file.read_bytes()
        if not content:
            raise ValueError("Empty application asset: "+file.name)
        snapshot[file]=content
    _static_content.update(snapshot)


def asset_bytes(file):
    return _static_content[file] if file in _static_content else file.read_bytes()

EXPORT_SLOTS = BoundedSemaphore(3)
BACKUP_SLOTS = BoundedSemaphore(1)
FIELDS = "project author date vat discount quoteNo recipient customer vendor address contact subject buyer validity delivery payment".split()
DOC_TYPES = {"detail":"ใบเสนอราคาแบบละเอียด","quotation":"ใบเสนอราคา","billing":"ใบวางบิล","tax":"ใบกำกับภาษี","receipt":"ใบเสร็จรับเงิน","inspection":"ใบขอให้ตรวจสอบงาน","workDelivery":"ใบส่งมอบงาน","purchaseOrder":"ใบสั่งซื้อ"}
EXTRA = set("docType taxId branch reference deliveryDept deliveryDetails deliveryReceiver receivedOn deliveredOn dueDate note location inspector inspectionDate outcome copyKind equipmentSpec pipeSpec poNumber clientSigner customerEmail inspectorCompany archiveId editionBase sourceId issuerSnapshot recordedBy companyId".split())
ITEM_FIELDS = set("group name unit qty material labor sale size insulation insulationThickness jacket jacketThickness code po accepted invoice quotationRef taxRef".split())


EXTRA.update({"customerTh","customerEn","paymentMethod"})


def structural_document(doc):
    if not isinstance(doc, dict) or set(doc) - EXTRA - {"signatureMode"} != set(FIELDS + ["items"]):
        return False
    if not all(isinstance(doc[k], str) for k in EXTRA.intersection(doc)) or doc.get("docType","quotation") not in DOC_TYPES:
        return False
    if doc.get("outcome","pending") not in ("pending","pass","revise") or doc.get("copyKind","original") not in ("original","copy"):
        return False
    if doc.get("signatureMode", "manual") not in ("manual", "chatchay"):
        return False
    if doc.get("companyId") and not customers.valid_id(doc["companyId"]):
        return False
    if any(len(doc.get(k,""))>300 for k in ("customerTh","customerEn")):
        return False
    if (doc.get("customerTh") or doc.get("customerEn")) and (
            not doc.get("companyId") or not doc.get("customer")
            or doc["customer"] not in (doc.get("customerTh"),doc.get("customerEn"))):
        return False
    email=doc.get("customerEmail","")
    if email and (len(email)>254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email)):
        return False
    if not all(isinstance(doc[k], str) for k in FIELDS):
        return False
    items = doc["items"]
    return isinstance(items, list) and all(
        isinstance(row, dict) and set(row) <= ITEM_FIELDS
        and {"name", "qty", "unit", "labor", "material"} <= set(row)
        and all(isinstance(v, str) for v in row.values()) for row in items)


def valid_document(doc):
    if not structural_document(doc) or len(doc["items"])>5000 or len(doc.get("paymentMethod",""))>180:
        return False
    if doc.get("docType")=="purchaseOrder":
        # One purchase price per line, and the counterparty is a vendor rather than a saved customer.
        if any(doc.get(k) for k in ("companyId","customerTh","customerEn")):
            return False
        if any(row.get(k) not in ("","0") for row in doc["items"] for k in ("material","labor")):
            return False
    if doc.get("docType")=="workDelivery":
        for name,maximum in (("deliveryDept",180),("deliveryReceiver",180),("deliveryDetails",4000)):
            if len(doc.get(name,""))>maximum:return False
        for name in ("receivedOn","deliveredOn"):
            value=doc.get(name,"")
            if value:
                try:
                    if date.fromisoformat(value).isoformat()!=value:return False
                except ValueError:return False
    if doc.get("issuerSnapshot"):
        try:
            issuer=json.loads(doc["issuerSnapshot"])
            if not isinstance(issuer,dict) or set(issuer)-{"document"}!=set(management.DEFAULTS):return False
            if any(not isinstance(issuer[k],str) for k in issuer if k not in ("prefixes","document")):return False
            if "document" in issuer:document_settings.valid(issuer["document"])
            if issuer["logo"] and not re.fullmatch(r"data:image/(png|jpeg);base64,[a-zA-Z0-9+/=]{1,700000}",issuer["logo"]):return False
        except (ValueError,TypeError):return False
    def amount(value,places):
        return isinstance(value,str) and bool(re.fullmatch(r"[0-9]{0,9}(?:\.[0-9]{1,"+str(places)+r"})?",value))
    for row in doc["items"]:
        if any(len(row.get(name,""))>180 for name in ("quotationRef","taxRef")):
            return False
        if not amount(row["qty"],3) or not all(amount(row.get(k,""),2) for k in ("material","labor","sale")):
            return False
    if not amount(doc["discount"],2) or not amount(doc["vat"],2) or Decimal(doc["vat"] or "0")>100:
        return False
    if doc.get("docType")!="inspection":
        base=sum((excel_export.cents(Decimal(r["qty"] or "0")*(Decimal(r["sale"]) if r.get("sale") else Decimal(r["material"] or "0")+Decimal(r["labor"] or "0"))) for r in doc["items"]),Decimal(0))
        if Decimal(doc["discount"] or "0")>base:return False
    return True


def original_document(cur,mysql,doc):
    archived=doc.get("archiveId","")
    if re.fullmatch(r"[0-9]{1,19}",archived) and int(archived)<2**63:
        original=lifecycle.record(cur,mysql,int(archived))
        if original and original["state"]=="active" and original["document"].get("docType","quotation")==doc.get("docType","quotation"):
            saved=original["document"]
            return {**saved,"archiveId":archived,"signatureMode":"manual",
                    "issuerSnapshot":saved.get("issuerSnapshot") or json.dumps(management.DEFAULTS,ensure_ascii=False)}
    raise ValueError("Original issued document is not available")


def find_browser():
    for folder in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        if folder not in os.environ:
            continue
        for relative in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            candidate = Path(os.environ[folder]) / relative
            if candidate.is_file():
                return candidate
    raise RuntimeError("กรุณาติดตั้ง Microsoft Edge หรือ Google Chrome เพื่อเปิดหน้าต่างใบเสนอราคา")


# The print page is opened from a file, so it carries its own policy: nothing may be loaded.
PRINT_POLICY = ('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; '
                'style-src \'unsafe-inline\'; script-src \'unsafe-inline\'">')


@lru_cache(maxsize=1)
def print_template():
    source = asset_bytes(APP_TEMPLATE).decode("utf-8-sig")
    source = source.replace('<meta charset="utf-8">', '<meta charset="utf-8">' + PRINT_POLICY, 1)
    html = source.replace('src="/assets/company-logo.png"', 'src="data:image/png;base64,' + base64.b64encode(asset_bytes(LOGO)).decode() + '"')
    html = html.split('<script src="frontend/language.js">')[0]
    for resource in ('<script src="/frontend/theme.js"></script>',
                     '<link rel="stylesheet" href="/frontend/theme.css">',
                     '<link rel="stylesheet" href="/frontend/language-switch.css">',
                     '<link rel="stylesheet" href="/frontend/workspace.css">'):
        html=html.replace(resource,"")
    for name in ("style","document"):
        css = asset_bytes(ROOT / "frontend" / (name + ".css")).decode("utf-8-sig")
        html = html.replace(f'<link rel="stylesheet" href="frontend/{name}.css">', "<style>" + css + "</style>")
    for name in ("language", "forms", "editor"):
        script = asset_bytes(ROOT / "frontend" / (name + ".js")).decode("utf-8-sig")
        html += "<script>" + script + "</script>"
    return html


def signature_image():
    path=database.HOME_DIR/"signature.bin"
    try:
        encrypted = path.read_bytes()
    except FileNotFoundError:
        return ""
    if len(encrypted)>2_000_000:
        return ""
    markup = win32crypt.CryptUnprotectData(encrypted,None,None,None,0)[1].decode()
    match = re.search(r'<img\b[^>]*\bsrc=["\'](data:image/(?:png|jpeg);base64,[A-Za-z0-9+/=]+)["\']',markup)
    return match[1] if match else ""


def signature_markup(image):
    return f'<img class="signature-ink" src="{image}" alt="">' if image else ""


def quotation_pdf(request, signature=""):
    # Only trusted application templates are executed. User text is JSON data.
    payload = json.dumps(request, ensure_ascii=True).replace("<", r"\u003c")
    script = '''const job=PAYLOAD;
      data=withPreparer(job.document);language=job.language;updateLanguage();
      for(const id of fields){el(id).value=displayField(id);validate(el(id))}
      render();el('orientation').value=job.orientation;setOrientation();showDocument(job.internal);'''
    template = print_template()
    if signature:
        template=template.replace('<template id="signerImage"></template>',
                                  '<template id="signerImage">'+signature_markup(signature)+'</template>')
    return html_pdf(template + "<script>" + script.replace("PAYLOAD", payload, 1) + "</script></html>")


def html_pdf(html):
    with tempfile.TemporaryDirectory(prefix="quotation-print-") as directory:
        work = Path(directory)
        source = work / "quotation.html"
        pdf = work / "quotation.pdf"
        source.write_text(html, encoding="utf-8")
        subprocess.run([str(find_browser()), "--headless", "--disable-extensions", "--disable-background-networking",
                        "--no-first-run", "--no-default-browser-check", "--no-pdf-header-footer",
                        "--user-data-dir=" + str(work / "profile"), "--print-to-pdf=" + str(pdf),
                        source.as_uri()], check=True, timeout=60, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        result = pdf.read_bytes()
        if not result.startswith(b"%PDF-"):
            raise ValueError("PDF generation failed")
        return result


@lru_cache(maxsize=64)
def compressed(content):
    return gzip.compress(content, 6, mtime=0)


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def static_reply(self, file):
        """Program files hold no business data: the browser keeps them and asks only whether they changed."""
        body = asset_bytes(file)
        tag = 'W/"' + hashlib.sha256(body).hexdigest()[:32] + '"'
        extra = [("ETag", tag), ("Vary", "Accept-Encoding")]
        mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if self.headers.get("If-None-Match") == tag:
            return self.reply(304, b"", mime, "no-cache", extra)
        if file.suffix in (".js", ".css", ".svg") and "gzip" in self.headers.get("Accept-Encoding", ""):
            body = compressed(body)
            extra.append(("Content-Encoding", "gzip"))
        self.reply(200, body, mime, "no-cache", extra)

    def reply(self, status, payload, mime="application/json", cache="no-store", extra=()):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime if mime in ("application/pdf", "image/x-icon", "image/png", excel_export.MIME, engineering_export.DXF_MIME, engineering_export.DWG_MIME, "application/octet-stream") else mime + "; charset=utf-8")
        if status != 304:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for name, value in extra:
            self.send_header(name, value)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-CID-Version",management.VERSION)
        self.send_header("X-Frame-Options", "DENY")
        inline=[]
        if mime=="text/html":
            inline=["'sha256-"+base64.b64encode(hashlib.sha256(code.replace("\r\n","\n").encode()).digest()).decode()+"'"
                    for code in re.findall(r"<script>([\s\S]*?)</script>",body.decode("utf-8-sig"))]
        policy="default-src 'self'; script-src 'self' "+ " ".join(inline)+"; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        self.send_header("Content-Security-Policy",policy)
        self.end_headers()
        self.wfile.write(body)

    def local_request(self):
        hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        host = self.headers.get("Host", "")
        return host in hosts and self.headers.get("Origin", "http://" + host) == "http://" + host

    def guarded(self, action):
        try:
            action()
        except (ConnectionError,TimeoutError):
            return
        except PermissionError:
            self.reply(403,{"error":"Permission denied"})
        except workflow.Conflict as error:
            self.reply(409,{"error":str(error)})
        except http_input.RequestError as error:
            self.reply(error.status,{"error":str(error)})
        except Exception as error:
            trace=error.__traceback__
            while trace.tb_next and trace.tb_next.tb_frame.f_globals.get("__name__","").startswith("backend."):
                trace=trace.tb_next
            filename=getattr(error,"filename",None)
            asset=Path(filename) if isinstance(filename,str) else None
            operations.log.error("Request failed: %s at %s:%d asset=%s",type(error).__name__,
                                 trace.tb_frame.f_code.co_name,trace.tb_lineno,
                                 asset.name if asset in STATIC_FILES else "-")
            self.reply(503,{"error":"Service unavailable. Retry shortly."})

    def do_GET(self):
        self.guarded(self.get_request)

    def do_POST(self):
        self.guarded(self.post_request)

    def audit_output(self,user,document,action,signed):
        with database.cursor(DB) as (cur,mysql):
            workflow.lock(cur,mysql)
            management.require_current(cur,mysql,user)
            if lifecycle.restricted_output(cur,mysql,document):
                raise workflow.Conflict("This document is cancelled or in the recycle bin")
            reference=document.get("archiveId") or document.get("quoteNo") or "unsaved"
            if action!="preview":
                management.mark(cur,mysql,user,"export."+action,reference)
            if signed:
                management.mark(cur,mysql,user,"signature."+action,reference)

    def get_request(self):
        if not self.local_request():
            return self.reply(403, {})
        url = urlsplit(self.path)
        path = url.path
        if path in PUBLIC_ASSETS:
            return self.static_reply(PUBLIC_ASSETS[path])
        user=management.principal(self,DB)
        if not user:
            if path in ("/","/index.html","/login"):
                return self.reply(200,asset_bytes(LOGIN_TEMPLATE),"text/html")
            return self.reply(401,{})
        if path in ("/api/users","/api/audit") and user["role"]!="admin":
            return self.reply(403,{})
        if path=="/api/recycle-bin" and user["role"] not in ("admin","ceo"):
            return self.reply(403,{})
        if path=="/api/payroll":
            try:
                with database.cursor(DB) as (cur,mysql):
                    management.require_current(cur,mysql,user)
                    result=management.payroll.get(cur,mysql,user,url.query)
                return self.reply(200,result)
            except PermissionError:return self.reply(403,{})
            except ValueError as error:return self.reply(400,{"error":str(error)})
        page=None
        if url.query and path in ("/api/business","/api/find","/api/alerts","/api/documents","/api/customers","/api/drafts","/api/users","/api/employees","/api/audit","/api/recycle-bin"):
            from .pagination import Page
            try:page=Page(url.query)
            except ValueError:return self.reply(400,{"error":"Invalid pagination options"})
        if path in ("/api/business","/api/find","/api/alerts","/api/me","/api/profile","/api/dashboard","/api/settings","/api/settings-revision","/api/company-info","/api/users","/api/employees","/api/drafts","/api/audit","/api/recycle-bin"):
            try:
                result=management.get(path,DB,user,page)
                if path=="/api/me":
                    result["clientVersion"]=self.headers.get("X-CID-Version","legacy" if getattr(self.server,"hosted",False) else management.VERSION)
                return self.reply(200,result)
            except PermissionError:return self.reply(403,{})
            except ValueError:return self.reply(400,{"error":"Invalid list filter"})
        if path=="/api/report":
            return self.report_request(user,url.query)
        if path in ("/api/system","/api/diagnostics"):
            if user["role"]!="admin":return self.reply(403,{})
            return self.reply(200,operations.status(find_browser,DB))
        if path == "/api/storage":
            if user["role"]!="admin":return self.reply(403,{})
            if database.CONFIG.is_file():
                cfg=database.settings()
                return self.reply(200,{"engine":"MySQL","location":getattr(self.server,"authority","127.0.0.1:"+str(cfg["port"]))+"/cid_boq",
                                       "canExport":transfer.KEY_FILE.is_file() and not getattr(self.server,"hosted",False)})
            return self.reply(200,{"engine":"SQLite","location":str(DB.resolve()),"canExport":transfer.KEY_FILE.is_file() and not getattr(self.server,"hosted",False)})
        if path in ASSETS:
            file = ASSETS[path]
            return self.reply(200, asset_bytes(file), mimetypes.guess_type(file.name)[0] or "text/plain")
        if path=="/api/engineering/capabilities":
            return self.reply(200,{"dwg":engineering_export.autocad_console() is not None})
        with database.cursor(DB) as (cur, is_mysql):
            if path.startswith("/api/engineering/revisions/"):
                try:
                    from .pagination import Page
                    return self.reply(200,engineering_library.history(cur,is_mysql,user,path.rsplit("/",1)[1],Page(url.query)))
                except ValueError:return self.reply(400,{"error":"Invalid engineering revision search"})
            if path=="/api/engineering/library":
                try:
                    from .pagination import Page
                    return self.reply(200,engineering_library.directory(cur,is_mysql,user,Page(url.query)))
                except ValueError:
                    return self.reply(400,{"error":"Invalid engineering library filter"})
            if path == "/api/companies":
                return self.reply(200, customers.directory(cur,active_only=True))
            if path == "/api/customers":
                try:return self.reply(200, customers.directory(cur,page=page,mysql=is_mysql))
                except ValueError:return self.reply(400,{"error":"Invalid customer filter"})
            if path.startswith("/api/customers/"):
                ident = path.removeprefix("/api/customers/")
                item = customers.details(cur,is_mysql,ident) if customers.valid_id(ident) else None
                if item and item[1]!="deleted":
                    return self.reply(200,{"customer":customers.public(ident,*item[1:]),
                                           "documents":customers.history(cur,is_mysql,ident)})
            if path == "/api/documents":
                try:return self.reply(200, lifecycle.document_list(cur,is_mysql,user,page))
                except ValueError:return self.reply(400,{"error":"Invalid document filter"})
            state_prefix = "/api/document-state/"
            if path.startswith(state_prefix):
                suffix = path.removeprefix(state_prefix)
                if re.fullmatch(r"[0-9]{1,19}",suffix) and int(suffix)<2**63:
                    item = lifecycle.record(cur,is_mysql,int(suffix))
                    if (item and item["state"] in ("active","cancelled")
                            and lifecycle.can_access(user,item["document"].get("docType","quotation"))):
                        return self.reply(200,{key:item[key] for key in ("state","reason","approvedAt")})
            prefix = "/api/documents/"
            suffix = path.removeprefix(prefix)
            if path.startswith(prefix) and re.fullmatch(r"[0-9]{1,19}",suffix) and int(suffix)<2**63:
                item = lifecycle.record(cur,is_mysql,int(suffix))
                if (item and item["state"] in ("active","cancelled")
                        and lifecycle.can_access(user,item["document"].get("docType","quotation"))):
                    doc = item["document"]
                    if not doc.get("companyId"):
                        marker = "%s" if is_mysql else "?"
                        cur.execute(f"SELECT customer_id FROM customer_documents WHERE document_id={marker}",(int(suffix),))
                        customer = cur.fetchone()
                        if customer:doc["companyId"]=customer[0]
                    return self.reply(200,doc)
        self.reply(404, {})

    def report_request(self,user,query):
        if user["role"] not in ("admin","ceo"):
            return self.reply(403,{})
        values=parse_qs(query,max_num_fields=4)
        month,language=values.get("month",[""])[-1],values.get("lang",["th"])[-1]
        if not reports.MONTH.fullmatch(month) or language not in ("th","en"):
            return self.reply(400,{"error":"Invalid month"})
        if not EXPORT_SLOTS.acquire(blocking=False):
            return self.reply(503,{"error":"The server is busy. Try again shortly."})
        try:
            with database.cursor(DB) as (cur,mysql):
                workflow.lock(cur,mysql)
                management.require_current(cur,mysql,user)
                result=reports.workbook(cur,mysql,month,language)
                management.mark(cur,mysql,user,"export.report",month)
        finally:
            EXPORT_SLOTS.release()
        return self.reply(200,result,excel_export.MIME)

    def post_request(self):
        if not self.local_request():
            return self.reply(403, {})
        if self.path == "/api/login":
            return auth.login(self,database.cursor,DB,transfer)
        if self.path == "/api/logout":
            return self.sign_out()
        user=management.principal(self,DB)
        if not user:
            return self.reply(401,{})
        if self.path in ("/api/backup","/api/restore","/api/export-account","/api/recovery") and user["role"]!="admin":
            return self.reply(403,{})
        if self.path=="/api/lifecycle/batch" and user["role"] not in ("admin","ceo"):
            return self.reply(403,{})
        if self.path not in ("/api/payroll","/api/business","/api/documents", "/api/companies", "/api/customers", "/api/pdf", "/api/excel", "/api/backup", "/api/restore", "/api/export-account", "/api/profile", "/api/password", "/api/users", "/api/employees", "/api/settings", "/api/drafts", "/api/recovery", "/api/lifecycle", "/api/lifecycle/batch", "/api/preferences", "/api/signature/preview", "/api/payroll-export", "/api/engineering/calculate", "/api/engineering/library", "/api/engineering/export"):
            return self.reply(404, {})
        slot = (EXPORT_SLOTS if self.path in ("/api/pdf","/api/excel","/api/payroll-export","/api/engineering/export") else
                BACKUP_SLOTS if self.path in ("/api/backup","/api/restore","/api/recovery") else None)
        if slot is not None and not slot.acquire(blocking=False):
            return self.reply(503, {"error":"The server is busy. Try again shortly."})
        try:
            self.post_data(user)
        finally:
            if slot is not None:
                slot.release()

    def sign_out(self):
        if self.headers.get_content_type()!="application/json":
            return self.reply(415,{})
        session=auth.revoke(self)
        if session:
            try:
                with database.cursor(DB) as (cur,mysql):
                    marker="%s" if mysql else "?"
                    cur.execute(f"SELECT username FROM app_identities WHERE id={marker}",(session[1],))
                    actor=cur.fetchone()
                    if actor:management.mark(cur,mysql,{"id":session[1],"username":actor[0]},"logout")
            except (OSError,ValueError,database.pymysql.Error,sqlite3.Error) as error:
                operations.log.warning("Logout recorded locally for user_id=%s; database audit unavailable (%s)",
                                       session[1],type(error).__name__)
        auth.respond(self,204,"; Max-Age=0")

    def payroll_export_request(self,user,doc):
        try:
            with database.cursor(DB) as (cur,mysql):
                workflow.lock(cur,mysql)
                management.require_current(cur,mysql,user)
                job=payroll_export.collect(cur,mysql,user,doc)
            # Render outside the transaction: a PDF takes seconds and must not hold the write lock.
            if job["format"]=="xlsx":
                output,mime=payroll_export.workbook(job),excel_export.MIME
            else:
                output,mime=html_pdf(payroll_export.html(job,asset_bytes(LOGO))),"application/pdf"
            with database.cursor(DB) as (cur,mysql):
                workflow.lock(cur,mysql)
                management.require_current(cur,mysql,user)
                management.mark(cur,mysql,user,"payroll.export",payroll_export.reference(job))
        except PermissionError:
            return self.reply(403,{"error":"Permission denied"})
        except workflow.Conflict as error:
            return self.reply(409,{"error":str(error)})
        except ValueError as error:
            return self.reply(400,{"error":str(error)})
        except (OSError,RuntimeError,subprocess.SubprocessError):
            return self.reply(503,{"error":"PDF generation failed"})
        return self.reply(200,output,mime)

    def post_data(self,user):
        doc = http_input.json_body(self,100_000_000 if self.path=="/api/restore" else 2_000_000)
        if self.path.startswith("/api/engineering/"):
            return self.engineering_request(user,doc)
        if self.path=="/api/payroll-export":
            return self.payroll_export_request(user,doc)
        generation=self.headers.get("X-CID-Document-Generation","")
        draft_issue=None
        if isinstance(doc,dict):
            embedded=doc.pop("_documentGeneration","")
            generation=generation or embedded
            if self.path=="/api/documents":draft_issue=doc.pop("_draftIssue",None)
        try:
            signature = ""
            if self.path in ("/api/documents","/api/drafts","/api/pdf","/api/excel","/api/signature/preview"):
                if not isinstance(doc,dict):return self.reply(400,{})
                subject=doc if self.path=="/api/documents" else doc.get("document")
                if not valid_document(subject):return self.reply(400,{})
                if not lifecycle.can_access(user,subject.get("docType","quotation")):
                    return self.reply(403,{"error":"Your role cannot use this document type"})
                if subject.get("signatureMode")=="chatchay" and not user["canSign"]:
                    return self.reply(403,{"error":"Your role cannot use the company signature"})
                if self.path in ("/api/pdf","/api/excel") and subject.get("docType")=="tax":
                    if any(not isinstance(subject.get(k),str) or not subject[k].strip() for k in ("customer","quoteNo","date","address")):
                        return self.reply(400,{"error":"Tax invoice requires number, date, customer and address"})
                if self.path in ("/api/pdf","/api/excel") and subject.get("docType")=="receipt":
                    if any(not isinstance(subject.get(k),str) or not subject[k].strip() for k in ("customer","quoteNo","date")):
                        return self.reply(400,{"error":"Receipt requires number, date and customer"})
                subject.setdefault("signatureMode","manual")
                if self.path in ("/api/signature/preview","/api/pdf","/api/excel"):
                    with database.cursor(DB) as (cur,mysql):
                        if lifecycle.restricted_output(cur,mysql,subject):
                            return self.reply(409,{"error":"This document is cancelled or in the recycle bin"})
                        if self.path in ("/api/pdf","/api/excel"):
                            if doc.get("edition")=="original":
                                subject=doc["document"]=original_document(cur,mysql,subject)
                            elif doc.get("edition") in (None,"current"):
                                subject["issuerSnapshot"]=json.dumps(management.settings(cur),ensure_ascii=False)
                                key="customerEn" if doc.get("language")=="en" else "customerTh"
                                subject["customer"]=subject.get(key) or subject["customer"]
                            else:
                                raise ValueError("Invalid document edition")
                if subject["signatureMode"]=="chatchay" and self.path!="/api/drafts":
                    signature=signature_image()
                    if not signature:return self.reply(503,{"error":"Approved company signature unavailable"})
            if self.path == "/api/signature/preview":
                if not signature:return self.reply(400,{})
                self.audit_output(user,subject,"preview",True)
                return self.reply(200,{"image":signature})
            if self.path == "/api/recovery":
                if not isinstance(doc,dict):return self.reply(400,{})
                with database.cursor(DB) as (c,m):
                    management.require_current(c,m,user)
                auth.confirm_password(user,doc.get("currentPassword"))
                path=database.HOME_DIR/"recovery-backups"
                result=maintenance.recovery(doc.get("passphrase"),path)
                with database.cursor(DB) as (c,m):
                    management.require_current(c,m,user)
                    management.mark(c,m,user,"recovery.export")
                return self.reply(200,result,"application/octet-stream")
            if self.path in ("/api/payroll","/api/business","/api/profile","/api/password","/api/users","/api/employees","/api/settings","/api/drafts","/api/lifecycle","/api/lifecycle/batch","/api/preferences"):
                try:return self.reply(200,management.post(self.path,doc,DB,user,valid_document,generation))
                except PermissionError:return self.reply(403,{})
                except workflow.Conflict as error:return self.reply(409,{"error":str(error)})
                except ValueError as error:return self.reply(400,{"error":str(error)})
            if self.path == "/api/export-account":
                if not transfer.KEY_FILE.is_file():
                    return self.reply(403, {"error":"Export from the original company computer"})
                with database.cursor(DB) as (cur,mysql):
                    cur.execute("SELECT password_hash FROM app_users WHERE active=1 AND username="+("%s" if mysql else "?"),(user["accountKey"],))
                    account=cur.fetchone()
                if not account:return self.reply(403,{})
                return self.reply(200,transfer.seal(user["username"],account[0]))
            if self.path == "/api/backup":
                with database.cursor(DB) as (cur, mysql):
                    cur.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT" if mysql else "BEGIN")
                    result = workflow.snapshot(cur)
                with database.cursor(DB) as (c,m):management.mark(c,m,user,"backup.export")
                return self.reply(200,result)
            if self.path == "/api/restore":
                try:
                    with database.cursor(DB) as (cur,mysql):
                        workflow.lock(cur,mysql)
                        management.require_current(cur,mysql,user)
                        workflow.check_generation(cur,generation)
                        result = workflow.restore(cur,mysql,doc,valid_document,customers.backup_profile,locked=True)
                        management.mark(cur,mysql,user,"library.restore")
                except workflow.Conflict as error:
                    return self.reply(409,{"error":str(error)})
                return self.reply(200,result)
            if self.path == "/api/excel":
                if (not isinstance(doc, dict) or not valid_document(doc.get("document"))
                        or doc.get("language") not in ("en","th") or not isinstance(doc.get("internal"),bool)
                        or not all(isinstance(doc.get(k),str) for k in ("title","details","footer","issuer"))):
                    return self.reply(400,{})
                result=excel_export.workbook(doc, ROOT, signature,default_logo=asset_bytes(LOGO))
                self.audit_output(user,subject,"excel",bool(signature))
                return self.reply(200,result,excel_export.MIME)
            if self.path == "/api/pdf":
                if (not isinstance(doc, dict) or not valid_document(doc.get("document"))
                        or doc.get("language") not in ("en", "th")
                        or doc.get("orientation") not in ("portrait", "landscape")
                        or not isinstance(doc.get("internal"), bool)):
                    return self.reply(400, {})
                try:
                    pdf = quotation_pdf(doc,signature)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                    return self.reply(503, {"error": "PDF generation failed"})
                suffix="print" if doc.get("intent")=="print" else "pdf"
                self.audit_output(user,subject,suffix,bool(signature))
                return self.reply(200, pdf, "application/pdf")
            if self.path in ("/api/companies","/api/customers"):
                try:
                    with database.cursor(DB) as (cur,mysql):
                        workflow.lock(cur,mysql)
                        management.require_current(cur,mysql,user)
                        body = customers.legacy_request(cur,mysql,doc) if self.path=="/api/companies" else doc
                        profile,event = customers.save(cur,mysql,user,body)
                        management.mark(cur,mysql,user,"customer."+event,customers.audit_reference(profile,event))
                except workflow.Conflict:
                    raise
                except ValueError as error:
                    return self.reply(400,{"error":str(error)})
                return self.reply(200,profile)
            if not valid_document(doc):
                return self.reply(400, {})
        except workflow.Conflict:
            raise
        except http_input.RequestError as error:
            return self.reply(error.status,{"error":str(error)})
        except (ValueError, RecursionError):
            return self.reply(400, {})
        try:
            with database.cursor(DB) as (cur, mysql):
                workflow.lock(cur,mysql)
                management.require_current(cur,mysql,user)
                ledger=workflow.check_generation(cur,generation)
                request_id=self.headers.get("Idempotency-Key")
                marker="%s" if mysql else "?"
                if request_id:
                    if str(uuid.UUID(request_id))!=request_id:raise ValueError()
                    intent={"document":doc,"draft":draft_issue} if draft_issue else doc
                    digest=hashlib.sha256(json.dumps(intent,sort_keys=True).encode()).hexdigest()
                    cur.execute("SELECT actor,digest,document_id FROM save_requests WHERE request_id="+marker,(request_id,))
                    previous=cur.fetchone()
                    if previous:
                        if previous[:2]!=(user["accountKey"],digest):raise workflow.Conflict("Request already used")
                        item=lifecycle.record(cur,mysql,previous[2])
                        if item["state"]!="active":raise workflow.Conflict("Saved document is no longer active")
                        saved=item["document"]
                        return self.reply(201,{"id":previous[2],"quoteNo":saved["quoteNo"],"document":saved})
                if lifecycle.restricted_source(cur,mysql,user,doc):raise PermissionError()
                source_draft=engineering_library.draft_for_issue(cur,mysql,user,draft_issue,doc) if draft_issue else None
                settings=management.settings(cur)
                customer_id=None if doc.get("docType") in lifecycle.RESTRICTED else customers.resolve(cur,mysql,doc)
                if customer_id:doc["companyId"]=customer_id
                doc["recordedBy"]=user["username"]
                result = workflow.add_document(cur,mysql,doc,DOC_TYPES,settings["prefixes"],locked=True,
                                               issuer_snapshot=json.dumps(settings,ensure_ascii=False),ledger=ledger)
                lifecycle.register(cur,mysql,result["id"],user["id"])
                customers.link(cur,mysql,customer_id,result["id"])
                if source_draft:
                    cur.execute("INSERT INTO draft_issues VALUES ("+",".join([marker]*3)+")",
                                (source_draft,result["id"],lifecycle.stamp()))
                    management.mark(cur,mysql,user,"draft.issue",source_draft)
                if request_id:
                    cur.execute("INSERT INTO save_requests VALUES ("+",".join([marker]*4)+")",(request_id,user["accountKey"],digest,result["id"]))
                management.mark(cur,mysql,user,"document.save",result["id"])
                if signature:management.mark(cur,mysql,user,"signature.save",result["id"])
        except workflow.Conflict as error:
            return self.reply(409, {"error":str(error)})
        except PermissionError:
            return self.reply(403, {})
        except ValueError:
            return self.reply(400, {})
        result["document"]=doc
        self.reply(201, result)

    def engineering_request(self,user,body):
        try:
            if not isinstance(body,dict):raise ValueError("Invalid engineering request")
            if self.path=="/api/engineering/library" and "action" in body:
                with database.cursor(DB) as (cur,mysql):
                    workflow.lock(cur,mysql)
                    management.require_current(cur,mysql,user)
                    if engineering_library.transition(cur,mysql,user,body):
                        management.mark(cur,mysql,user,"engineering."+body["action"],body["id"])
                return self.reply(200,{"ok":True})
            if self.path=="/api/engineering/library":
                prepared=engineering_library.prepare(user,body)
                with database.cursor(DB) as (cur,mysql):
                    workflow.lock(cur,mysql)
                    management.require_current(cur,mysql,user)
                    saved=engineering_library.save(cur,mysql,prepared)
                    management.mark(cur,mysql,user,"engineering.save",saved["id"])
                return self.reply(200,saved)
            mode=body.get("mode")
            if mode=="nest" and self.path=="/api/engineering/calculate":
                return self.reply(200,engineering.nest(body.get("parameters")))
            if mode not in ("area","flange"):raise ValueError("Invalid engineering mode")
            value=(engineering.flange if mode=="flange" else engineering.area)(body.get("parameters"))
            if self.path=="/api/engineering/calculate":return self.reply(200,value)
            name=engineering_library.text(body.get("name","CI&D Engineering"),160,True)
            reference=engineering_library.text(body.get("reference",""),240)
            language=body.get("language")
            if language not in ("th","en"):raise ValueError("Invalid language")
            form=body.get("format")
            output=None
            mime=None
            if form=="dxf" and (mode=="flange" or "blankWidth" in value):
                shape=value if mode=="flange" else engineering_export.developed_blank(value)
                output,mime=engineering_export.drawing(shape),engineering_export.DXF_MIME
            if form=="dwg" and mode=="flange":
                output,mime=engineering_export.dwg(value),engineering_export.DWG_MIME
            if form=="xlsx":output,mime=engineering_export.schedule(name,value,language,reference),excel_export.MIME
            if form=="pdf":output,mime=html_pdf(engineering_export.report(name,value,language,reference)),"application/pdf"
            if output is None:raise ValueError("Unsupported engineering export")
            with database.cursor(DB) as (cur,mysql):
                management.require_current(cur,mysql,user)
                management.mark(cur,mysql,user,"engineering.export."+form,name)
            return self.reply(200,output,mime)
        except PermissionError:
            return self.reply(403,{"error":"Permission denied"})
        except workflow.Conflict as error:
            return self.reply(409,{"error":str(error)})
        except (TypeError,OverflowError):
            return self.reply(400,{"error":"Invalid engineering parameters"})
        except ValueError as error:
            return self.reply(400,{"error":str(error)})


def initialize_database():
    if getattr(sys,"frozen",False):
        preload_assets()
    database.initialize(DB)
    management.initialize(DB)
    operations.configure()
