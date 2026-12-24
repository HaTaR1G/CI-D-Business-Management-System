"""Project, inventory and receivables ledger. All writes hold the library transaction lock."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import re
import uuid

from . import identities, lifecycle, workflow

TABLES={
    "biz_projects":(
        "id CHAR(36) PRIMARY KEY,code VARCHAR(40) NOT NULL UNIQUE,name VARCHAR(160) NOT NULL,"
        "customer_id CHAR(36),lead_name VARCHAR(120) NOT NULL,due VARCHAR(10) NOT NULL,"
        "progress INTEGER NOT NULL,note VARCHAR(500) NOT NULL,revision INTEGER NOT NULL,updated VARCHAR(40) NOT NULL,"
        "FOREIGN KEY(customer_id) REFERENCES customer_accounts(id)"),
    "biz_vendors":(
        "id CHAR(36) PRIMARY KEY,code VARCHAR(40) NOT NULL UNIQUE,name VARCHAR(160) NOT NULL,"
        "contact VARCHAR(200) NOT NULL,note VARCHAR(500) NOT NULL,revision INTEGER NOT NULL,updated VARCHAR(40) NOT NULL"),
    "biz_materials":(
        "id CHAR(36) PRIMARY KEY,code VARCHAR(40) NOT NULL UNIQUE,name VARCHAR(160) NOT NULL,"
        "vendor_id CHAR(36),unit VARCHAR(16) NOT NULL,sell BIGINT NOT NULL,buy BIGINT,"
        "minimum BIGINT NOT NULL,balance BIGINT NOT NULL,revision INTEGER NOT NULL,updated VARCHAR(40) NOT NULL,"
        "FOREIGN KEY(vendor_id) REFERENCES biz_vendors(id)"),
    "biz_prices":(
        "id CHAR(36) PRIMARY KEY,material_id CHAR(36) NOT NULL,sell BIGINT NOT NULL,buy BIGINT,"
        "actor CHAR(36) NOT NULL,updated VARCHAR(40) NOT NULL,FOREIGN KEY(material_id) REFERENCES biz_materials(id),"
        "FOREIGN KEY(actor) REFERENCES app_identities(id)"),
    "biz_links":(
        "document_id BIGINT PRIMARY KEY,project_id CHAR(36),revision INTEGER NOT NULL,"
        "FOREIGN KEY(document_id) REFERENCES documents(id),FOREIGN KEY(project_id) REFERENCES biz_projects(id)"),
    "biz_entries":(
        "id CHAR(36) PRIMARY KEY,kind VARCHAR(16) NOT NULL,project_id CHAR(36),material_id CHAR(36),"
        "invoice_id CHAR(36),document_id BIGINT,ref_code VARCHAR(80),qty BIGINT NOT NULL,"
        "amount BIGINT,vat BIGINT NOT NULL,due VARCHAR(10) NOT NULL,note VARCHAR(500) NOT NULL,"
        "actor CHAR(36) NOT NULL,updated VARCHAR(40) NOT NULL,voided INTEGER NOT NULL,"
        "FOREIGN KEY(actor) REFERENCES app_identities(id),FOREIGN KEY(project_id) REFERENCES biz_projects(id),"
        "FOREIGN KEY(material_id) REFERENCES biz_materials(id),FOREIGN KEY(invoice_id) REFERENCES biz_entries(id),"
        "FOREIGN KEY(document_id) REFERENCES documents(id)"),
    "biz_requests":(
        "id CHAR(36) PRIMARY KEY,digest CHAR(64) NOT NULL,actor CHAR(36) NOT NULL,result_id VARCHAR(40) NOT NULL,"
        "FOREIGN KEY(actor) REFERENCES app_identities(id)")
}

def privileged(user):
    return user["role"] in (identities.ADMIN, identities.CEO)


def today():
    return datetime.now(timezone(timedelta(hours=7))).date().isoformat()


def text(body,key,limit,required=False):
    value=body.get(key,"")
    if not isinstance(value,str) or len(value)>limit or (required and not value.strip()) or "\x00" in value:
        raise ValueError("Invalid "+key)
    return value.strip()


def fixed(body,key,places,maximum,positive=False):
    value=str(body.get(key,""))
    pattern=r"[0-9]{1,14}"+(rf"(?:\.[0-9]{{1,{places}}})?" if places else "")
    if not re.fullmatch(pattern,value):
        raise ValueError("Invalid "+key)
    n=int(Decimal(value)*10**places)
    if not int(positive)<=n<=maximum:
        raise ValueError("Out of range: "+key)
    return n


def due_date(body,required=False):
    value=text(body,"due",10,required)
    if value and (len(value)!=10 or date.fromisoformat(value).isoformat()!=value):
        raise ValueError("Invalid date")
    return value


def guid(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f-]{36}",value) or str(uuid.UUID(value))!=value:
        raise ValueError("Invalid identifier")
    return value


def execute(c,mysql,sql,args=()):
    c.execute(sql.replace("?","%s") if mysql else sql,args)


def one(c,mysql,sql,*args):
    execute(c,mysql,sql,args)
    return c.fetchone()


def insert(c,mysql,table,*values):
    execute(c,mysql,"INSERT INTO "+table+" VALUES ("+",".join(["?"]*len(values))+")",values)


def save_record(c,mysql,user,b,op,now):
    table={"project":"biz_projects","vendor":"biz_vendors","material":"biz_materials"}[op]
    ident=guid(b["id"]) if b.get("id") else str(uuid.uuid4())
    revision=b.get("revision",0)
    old=one(c,mysql,"SELECT revision FROM "+table+" WHERE id=?",ident)
    if type(revision) is not int or (old and old[0]!=revision) or (not old and (b.get("id") or revision)):
        raise workflow.Conflict("Record changed. Refresh and try again.")
    code=text(b,"code",40,True).upper()
    name=text(b,"name",160,True)
    if len(code)>40 or one(c,mysql,"SELECT id FROM "+table+" WHERE code=? AND id<>?",code,ident):
        raise workflow.Conflict("Duplicate code")
    values=dict(code=code,name=name)
    log_price=False
    if op=="project":
        customer=b.get("customerId") or None
        if customer:
            status=one(c,mysql,"SELECT state FROM customer_accounts WHERE id=?",guid(customer))
            if not status or (status[0]!="active" and not one(c,mysql,"SELECT 1 FROM biz_projects WHERE id=? AND customer_id=?",ident,customer)):
                raise ValueError("Customer unavailable")
        if old and one(c,mysql,"SELECT 1 FROM biz_projects p WHERE id=? AND COALESCE(customer_id,'')<>? AND "
                       "(EXISTS(SELECT 1 FROM biz_links WHERE project_id=p.id) OR EXISTS(SELECT 1 FROM biz_entries WHERE project_id=p.id AND voided=0))",ident,customer or ""):
            raise workflow.Conflict("Project already has linked records")
        values.update(customer_id=customer,lead_name=text(b,"lead",120),due=due_date(b),
                      progress=fixed(b,"progress",0,100),note=text(b,"note",500))
    elif op=="vendor":
        values.update(contact=text(b,"contact",200),note=text(b,"note",500))
    else:
        if "buy" in b and not privileged(user):
            raise PermissionError()
        vendor=b.get("vendorId") or None
        if vendor and not one(c,mysql,"SELECT 1 FROM biz_vendors WHERE id=?",guid(vendor)):
            raise ValueError("Unknown vendor")
        prior=one(c,mysql,"SELECT unit,sell,buy,balance FROM biz_materials WHERE id=?",ident)
        unit=text(b,"unit",16,True)
        if prior and prior[0]!=unit and one(c,mysql,"SELECT 1 FROM biz_entries WHERE material_id=?",ident):
            raise workflow.Conflict("Cannot change the unit after stock movements")
        buy=prior[2] if prior else None
        if "buy" in b:
            buy=fixed(b,"buy",2,10**11) if b["buy"]!="" else None
        sell=fixed(b,"sell",2,99999999900)
        values.update(vendor_id=vendor,unit=unit,sell=sell,buy=buy,minimum=fixed(b,"minimum",3,10**12),
                      balance=prior[3] if prior else 0)
        log_price=not prior or prior[1:3]!=(sell,buy)
    values.update(revision=revision+1,updated=now)
    if old:
        execute(c,mysql,"UPDATE "+table+" SET "+",".join(k+"=?" for k in values)+" WHERE id=? AND revision=?",
                (*values.values(),ident,revision))
        if c.rowcount!=1:
            raise workflow.Conflict("Record changed")
    else:
        insert(c,mysql,table,ident,*values.values())
    if log_price:
        insert(c,mysql,"biz_prices",b["requestId"],ident,sell,buy,user["id"],now)
    return ident


def link(c,mysql,user,b):
    doc=fixed(b,"documentId",0,2**63-1,True)
    project=b.get("projectId") or None
    row=one(c,mysql,"SELECT d.id,r.customer_id FROM documents d LEFT JOIN document_lifecycle l ON l.document_id=d.id "
            "LEFT JOIN customer_documents r ON r.document_id=d.id WHERE d.id=? AND COALESCE(l.state,'active') IN ('active','cancelled')"
            +lifecycle.scope(mysql,user),doc)
    if not row:
        raise ValueError("Document unavailable")
    if project:
        current=one(c,mysql,"SELECT customer_id FROM biz_projects WHERE id=?",guid(project))
        if not current or (current[0] and row[1] and current[0]!=row[1]):
            raise ValueError("Project and document customers differ")
    if one(c,mysql,"SELECT 1 FROM biz_entries WHERE document_id=? AND voided=0",doc):
        raise workflow.Conflict("Document linked to receivables")
    previous=one(c,mysql,"SELECT revision FROM biz_links WHERE document_id=?",doc)
    if type(b.get("revision")) is not int or b["revision"]!=(previous[0] if previous else 0):
        raise workflow.Conflict("Link changed. Refresh first.")
    if previous:
        execute(c,mysql,"UPDATE biz_links SET project_id=?,revision=revision+1 WHERE document_id=?",(project,doc))
    elif project:
        insert(c,mysql,"biz_links",doc,project,1)
    else:
        raise ValueError("Project required")
    return str(doc)


def stock(c,mysql,material,delta,now,revision=None):
    row=one(c,mysql,"SELECT balance,buy,revision FROM biz_materials WHERE id=?",guid(material))
    if not row or (revision is not None and revision!=row[2]):
        raise workflow.Conflict("Material changed. Refresh first.")
    if not 0<=row[0]+delta<=10**12:
        raise workflow.Conflict("Insufficient stock or capacity exceeded")
    execute(c,mysql,"UPDATE biz_materials SET balance=balance+?,revision=revision+1,updated=? WHERE id=? AND revision=?",
            (delta,now,material,row[2]))
    if c.rowcount!=1:
        raise workflow.Conflict("Stock changed")
    return row[1]


def post_entry(c,mysql,user,b,op,now):
    ident=b["requestId"]
    project=material=invoice=document=ref=None
    qty=vat=0  # vat: invoice VAT, or the tax withheld from a payment
    amount=None
    due=""
    note=text(b,"note",500,op in ("cost","payment","receive"))
    if op in ("cost","invoice","issue"):
        project=guid(b.get("projectId"))
        if not one(c,mysql,"SELECT 1 FROM biz_projects WHERE id=?",project):
            raise ValueError("Unknown project")
    if op in ("receive","issue"):
        material=guid(b.get("materialId"))
        qty=fixed(b,"quantity",3,10**12,True)
        if type(b.get("revision")) is not int:
            raise ValueError("Missing material revision")
        buy=stock(c,mysql,material,qty if op=="receive" else -qty,now,b["revision"])
        if op=="issue" and buy is not None:
            amount=(qty*buy+500)//1000
    else:
        amount=fixed(b,"amount",2,10**13,True)
    if op=="invoice":
        ref=text(b,"reference",80,True).upper()
        due=due_date(b,True)
        vat=fixed(b,"vat",2,10**13)
        if len(ref)>80 or one(c,mysql,"SELECT id FROM biz_entries WHERE ref_code=? AND voided=0",ref):
            raise workflow.Conflict("Duplicate invoice reference")
        if b.get("documentId"):
            document=fixed(b,"documentId",0,2**63-1,True)
            if not one(c,mysql,"SELECT 1 FROM biz_links x LEFT JOIN document_lifecycle l ON l.document_id=x.document_id "
                       "WHERE x.document_id=? AND x.project_id=? AND COALESCE(l.state,'active')='active'",document,project):
                raise ValueError("Link an active document to this project first")
            if one(c,mysql,"SELECT 1 FROM biz_entries WHERE document_id=? AND voided=0",document):
                raise workflow.Conflict("Document already billed")
    elif op=="payment":
        invoice=guid(b.get("invoiceId"))
        if b.get("wht") not in (None,""):
            vat=fixed(b,"wht",2,10**13)
        row=one(c,mysql,"SELECT project_id,amount+vat-COALESCE((SELECT SUM(amount+vat) FROM biz_entries WHERE invoice_id=i.id AND kind='payment' AND voided=0),0) "
                "FROM biz_entries i WHERE id=? AND kind='invoice' AND voided=0",invoice)
        if not row or amount+vat>row[1]:
            raise workflow.Conflict("Invoice unavailable or payment exceeds outstanding amount")
        project=row[0]
    if amount is not None and amount>10**13:
        raise ValueError("Amount too large")
    insert(c,mysql,"biz_entries",ident,op,project,material,invoice,document,ref,qty,amount,vat,due,note,user["id"],now,0)
    return ident


def write(c,mysql,user,b):
    if user.get("role") not in (identities.ADMIN,identities.CEO,identities.STANDARD):
        raise PermissionError()
    op=b.get("action")
    if not isinstance(op,str) or op not in ("project","vendor","material","link","receive","issue","cost","invoice","payment","void"):
        raise ValueError("Unknown operation")
    if not privileged(user) and (op in ("cost","invoice","payment") or {"buy","amount","vat","wht","invoiceId"} & b.keys()):
        raise PermissionError()
    for key in ("id","projectId","customerId","materialId","vendorId","invoiceId"):
        if key in b and b[key]!="":
            guid(b[key])
    request=guid(b.get("requestId"))
    digest=hashlib.sha256(json.dumps(b,sort_keys=True).encode()).hexdigest()
    previous=one(c,mysql,"SELECT digest,actor,result_id FROM biz_requests WHERE id=?",request)
    if previous:
        if previous[:2]!=(digest,user["id"]):
            raise workflow.Conflict("Request already used")
        return previous[2],False
    now=datetime.now(timezone.utc).isoformat(timespec="microseconds")
    if op in ("project","material","vendor"):
        result=save_record(c,mysql,user,b,op,now)
    elif op=="link":
        result=link(c,mysql,user,b)
    elif op=="void":
        result=guid(b.get("id"))
        row=one(c,mysql,"SELECT kind,material_id,qty,voided FROM biz_entries WHERE id=?",result)
        if not row or (not privileged(user) and row[0] not in ("issue","receive")):
            raise PermissionError()
        if row[3] or one(c,mysql,"SELECT 1 FROM biz_entries WHERE invoice_id=? AND voided=0",result):
            raise workflow.Conflict("Already reversed or has active payments")
        if row[1]:
            stock(c,mysql,row[1],row[2] if row[0]=="issue" else -row[2],now)
        execute(c,mysql,"UPDATE biz_entries SET voided=1 WHERE id=?",(result,))
    else:
        result=post_entry(c,mysql,user,b,op,now)
    insert(c,mysql,"biz_requests",request,digest,user["id"],result)
    return result,True
