"""Document numbering, immutable editions and portable library backups."""
from datetime import date, datetime, timezone
import hashlib
import json
import re

PREFIX = {"detail":"QD","quotation":"QT", "billing":"BL", "tax":"TX", "receipt":"RC", "inspection":"IR", "workDelivery":"WD", "purchaseOrder":"PO"}
LEDGER_KEY = "document-ledger"


class Conflict(ValueError):
    pass


def ledger_state(cur):
    cur.execute("SELECT payload FROM app_settings WHERE name='document-ledger'")
    value=cur.fetchone()
    return json.loads(value[0]) if value else {}


def check_generation(cur, generation):
    state=ledger_state(cur)
    if state.get("generation","")!=(generation or ""):
        raise Conflict("The document ledger was reset. Reopen the current Windows app before saving.")
    return state


def number_prefix(prefixes,kind,year,ledger):
    series=ledger.get("series",{})
    code=series.get("code") if series.get("year")==year and kind in series.get("kinds",()) else None
    return f"{prefixes[kind]}-{year}-"+(f"{code}-" if code else "")


def lock(cur, mysql):
    if mysql:
        cur.execute("SELECT GET_LOCK('cid_boq_document_library', 10)")
        if cur.fetchone()[0] != 1:
            raise Conflict("Library is busy. Please retry.")
    else:
        cur.execute("BEGIN IMMEDIATE")


def snapshot(cur):
    cur.execute("SELECT id,title,payload FROM documents ORDER BY id")
    docs = [[key, title, json.loads(payload)] for key,title,payload in cur.fetchall()]
    cur.execute("SELECT name,payload FROM companies ORDER BY name")
    companies = [[key.decode() if isinstance(key,bytes) else key,json.loads(payload)] for key,payload in cur.fetchall()]
    cur.execute("SELECT document_id,state,changed,approved_at,reason FROM document_lifecycle "
                "WHERE state<>'active' OR approved_at IS NOT NULL")
    states = {str(i):[state,changed,approved,reason] for i,state,changed,approved,reason in cur.fetchall()}
    cur.execute("SELECT company_key,state,revision FROM customer_accounts")
    customer_states = {key.decode() if isinstance(key,bytes) else key:[state,revision]
                       for key,state,revision in cur.fetchall()}
    cur.execute("SELECT document_id,customer_id FROM customer_documents")
    links = {str(ident):customer for ident,customer in cur.fetchall()}
    return {"format":"cid-boq-library-v1","created":datetime.now(timezone.utc).isoformat(),
            "documents":docs,"companies":companies,"documentStates":states,
            "customerStates":customer_states,"customerLinks":links}


def restore(cur, mysql, file, valid_doc, valid_company, locked=False):
    if not isinstance(file,dict) or file.get("format")!="cid-boq-library-v1":
        raise ValueError("Invalid backup format")
    if not locked:lock(cur,mysql)
    from . import customers, lifecycle
    current = snapshot(cur)
    has_document_states="documentStates" in file
    states = file.get("documentStates",{})
    if not isinstance(states,dict) or any(not valid_state(value) for value in states.values()):
        raise ValueError("Invalid document states")
    customer_states = file.get("customerStates",{})
    links = file.get("customerLinks",{})
    if not isinstance(customer_states,dict) or any(
        not isinstance(state,list) or len(state)!=2 or state[0] not in customers.STATES
        or type(state[1]) is not int or not 0<state[1]<2**31 for state in customer_states.values()
    ) or not isinstance(links,dict) or any(not customers.valid_id(ident) for ident in links.values()):
        raise ValueError("Invalid customer backup metadata")
    counts = {}
    for table in ("companies","documents"):
        rows = file.get(table)
        if not isinstance(rows,list):
            raise ValueError("Invalid backup")
        existing = {r[0]:r for r in current[table]}
        seen = set()
        count = 0
        for row in rows:
            if not isinstance(row,list):
                raise ValueError("Invalid row")
            if table=="documents":
                if len(row)!=3 or type(row[0])!=int or not 0<row[0]<2**63 or not isinstance(row[1],str):
                    raise ValueError("Invalid document")
                state = states.get(str(row[0]))
                if state and state[0]=="purged":
                    doc = row[2]
                    if (not isinstance(doc,dict) or set(doc)!={"docType","quoteNo"} or doc["docType"] not in PREFIX
                            or not isinstance(doc["quoteNo"],str) or row[1]!=doc["quoteNo"]):
                        raise ValueError("Invalid purged document")
                    if doc["docType"] in lifecycle.ACCOUNTING:
                        basis,_,reason=(state[3] or "").partition(": ")
                        if basis not in lifecycle.ACCOUNTING_PURGE_BASES or not reason.strip():
                            raise ValueError("Invalid accounting purge reason")
                    elif state[3] is not None:
                        raise ValueError("Invalid purge reason")
                elif not valid_doc(row[2]) or (state and state[0] in ("cancelled","cancelled_bin") and row[2].get("docType") not in lifecycle.ACCOUNTING):
                    raise ValueError("Invalid document")
                elif state and state[0]=="deleted" and row[2].get("docType") in lifecycle.ACCOUNTING:
                    raise ValueError("Invalid accounting document state")
                columns="id,title,payload"
            else:
                if (len(row)!=2 or not isinstance(row[0],str) or not 0<len(row[0].encode())<=3072
                        or not valid_company(row[1])
                        or (row[0] not in customer_states and row[0]!=row[1]["customer"].strip().casefold())):
                    raise ValueError("Invalid company")
                columns="name,payload"
            key=row[0]
            if key in seen or (key in existing and existing[key]!=row):
                raise Conflict("Conflicting entry in "+table+": "+str(key))
            seen.add(key)
            if key in existing:
                if table=="documents" and has_document_states and current["documentStates"].get(str(key))!=state:
                    raise Conflict("Conflicting document state: "+str(key))
                if table=="companies" and key in customer_states and current["customerStates"][key]!=customer_states[key]:
                    raise Conflict("Conflicting customer state")
                if table=="documents" and str(key) in links:
                    prior = current["customerLinks"].get(str(key))
                    if prior and prior!=links[str(key)]:
                        raise Conflict("Conflicting customer link: "+str(key))
                    if not prior:
                        restore_customer_link(cur,mysql,key,links[str(key)],customers)
                continue
            params=",".join(["%s" if mysql else "?"]*len(row))
            cur.execute(f"INSERT INTO {table} ({columns}) VALUES ({params})",(*row[:-1],json.dumps(row[-1],ensure_ascii=False)))
            if table=="documents":
                reserve(cur,mysql,key,row[2])
                lifecycle.register(cur,mysql,key,None)
                if state:
                    m = "%s" if mysql else "?"
                    cur.execute(f"UPDATE document_lifecycle SET state={m},changed={m},approved_at={m},reason={m} "
                                f"WHERE document_id={m}",(*state,key))
                document = row[2]
                customer_id = links.get(str(key)) or document.get("companyId")
                if not customer_id and "customer" in document and document.get("docType") not in lifecycle.RESTRICTED:
                    customer_id = customers.matching_account(cur,mysql,document,active_only=False)
                if customer_id:
                    restore_customer_link(cur,mysql,key,customer_id,customers)
            else:
                customer_state,revision=customer_states.get(key,["active",1])
                if customer_state!="deleted":
                    customers.require_unique(cur,mysql,row[1])
                customers.register(cur,mysql,key,row[1],customer_state,revision)
            count+=1
        counts[table]=count
    return counts


def restore_customer_link(cur,mysql,document_id,customer_id,customers):
    if not customers.details(cur,mysql,customer_id):
        raise Conflict("Missing customer for document: "+str(document_id))
    customers.link(cur,mysql,customer_id,document_id)


def valid_state(state):
    if not isinstance(state,list) or len(state)!=4:
        return False
    status,changed,approved,reason=state
    if (status not in ("active","cancelled","cancelled_bin","deleted","purged")
            or not isinstance(changed,str) or not 0<len(changed)<=32
            or (approved is not None and (not isinstance(approved,str) or not 0<len(approved)<=32))):
        return False
    if status in ("cancelled","cancelled_bin") or (status=="purged" and reason is not None):
        return isinstance(reason,str) and 0<len(reason)<=500
    return reason is None


def add_document(cur,mysql,doc,titles,prefixes=None,locked=False,issuer_snapshot=None,ledger=None):
    if not locked:lock(cur,mysql)
    m="%s" if mysql else "?"
    kind=doc.get("docType","quotation")
    def related(field):
        raw=doc.get(field,"")
        if not raw:return None
        if not raw.isascii() or not raw.isdecimal() or len(raw)>19 or int(raw)>=2**63:
            raise Conflict("Source document missing")
        cur.execute("SELECT d.payload FROM documents d LEFT JOIN document_lifecycle l ON l.document_id=d.id "
                    "WHERE d.id="+m+" AND COALESCE(l.state,'active')='active'",(int(raw),))
        row=cur.fetchone()
        if not row:raise Conflict("Source document missing")
        return json.loads(row[0])
    parent=related("archiveId")
    source=related("sourceId")
    if issuer_snapshot is not None:
        same_kind=parent and parent.get("docType","quotation")==kind
        doc["issuerSnapshot"]=(parent.get("issuerSnapshot") if same_kind else None) or issuer_snapshot
    # A purchase order goes to a vendor, so never copy a customer document number onto it.
    if source and not doc["reference"] and kind!="purchaseOrder":
        doc["reference"]=source["quoteNo"] or "#"+doc["sourceId"]
    number=doc["quoteNo"].strip()
    if parent and parent.get("docType","quotation")==kind and number==parent["quoteNo"].strip():
        base=parent.get("editionBase") or number or ("DOC-"+doc["archiveId"])
        doc["editionBase"]=base
        n=1
        while number_exists(cur,mysql,kind,f"{base}-R{n}"):n+=1
        number=f"{base}-R{n}"
    else:
        doc.pop("editionBase",None)
    if not number:
        year=date.fromisoformat(doc["date"]).year if doc["date"] else date.today().year
        state=ledger_state(cur) if ledger is None else ledger
        prefix=number_prefix(prefixes or PREFIX,kind,year,state)
        expression="JSON_UNQUOTE(JSON_EXTRACT(d.payload,'$.quoteNo'))" if mysql else "json_extract(d.payload,'$.quoteNo')"
        cur.execute(f"SELECT {expression} FROM document_numbers n JOIN documents d ON n.document_id=d.id "
                    f"WHERE n.kind={m} AND LOWER(TRIM({expression})) LIKE {m}",(kind,prefix.casefold()+"%"))
        pattern=re.compile(re.escape(prefix.casefold())+r"([0-9]{1,12})")
        seq=max((int(match[1]) for (raw,) in cur.fetchall()
                 if raw and (match:=pattern.fullmatch(raw.strip().casefold()))),default=0)+1
        while number_exists(cur,mysql,kind,f"{prefix}{seq:04d}"):seq+=1
        number=f"{prefix}{seq:04d}"
    elif number_exists(cur,mysql,kind,number):
        raise Conflict("Document number already exists")
    doc["quoteNo"]=number
    title=" · ".join(filter(None,[titles[kind],number,doc["project"],doc["customer"],doc["date"]]))
    marks="%s,%s" if mysql else "?,?"
    cur.execute("INSERT INTO documents(title,payload) VALUES ("+marks+")",(title,json.dumps(doc,ensure_ascii=False)))
    ident=cur.lastrowid
    reserve(cur,mysql,ident,doc)
    return {"id":ident,"quoteNo":number}


def number_exists(cur,mysql,kind,number):
    digest=hashlib.sha256(number.strip().casefold().encode()).digest()
    marker="%s" if mysql else "?"
    cur.execute(f"SELECT 1 FROM document_numbers WHERE kind={marker} AND number_hash={marker}",(kind,digest))
    return cur.fetchone() is not None


def reserve(cur,mysql,ident,doc):
    number=doc.get("quoteNo","").strip().casefold()
    if not number:return
    kind=doc.get("docType","quotation")
    digest=hashlib.sha256(number.encode()).digest()
    m="%s" if mysql else "?"
    cur.execute(f"SELECT document_id FROM document_numbers WHERE kind={m} AND number_hash={m}",(kind,digest))
    if cur.fetchone():raise Conflict("Duplicate document number: "+number)
    cur.execute(f"INSERT INTO document_numbers VALUES ({m},{m},{m})",(kind,digest,ident))

