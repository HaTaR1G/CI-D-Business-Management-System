"""Customer directory and document links. Existing company payloads remain snapshots."""
import hashlib
import json
import re
import unicodedata
import uuid
from collections import defaultdict

from . import identities, lifecycle, workflow

TABLES = {
    "customer_accounts": (
        "id CHAR(36) PRIMARY KEY,company_key VARBINARY(3072) NOT NULL UNIQUE,"
        "name_hash BINARY(32) NOT NULL,state VARCHAR(12) NOT NULL,revision INTEGER NOT NULL,"
        "FOREIGN KEY(company_key) REFERENCES companies(name)"
    ),
    "customer_documents": (
        "document_id BIGINT PRIMARY KEY,customer_id CHAR(36) NOT NULL,"
        "FOREIGN KEY(document_id) REFERENCES documents(id),"
        "FOREIGN KEY(customer_id) REFERENCES customer_accounts(id)"
    ),
}
FIELDS = {
    "customer":603, "customerTh":300, "customerEn":300, "address":2200, "taxId":64, "branch":120, "vendor":120,
    "recipient":150, "contact":120, "buyer":150, "clientSigner":150, "email":254, "notes":4000,
}
CONTACT_FIELDS = {"name":150,"position":120,"phone":120,"email":254}
LEGACY_REQUIRED = {"customer","address","contact","recipient","vendor","buyer"}
STATES = ("active","suspended","deleted")
STATUS_CHANGES = {"suspend": ("active", "suspended"), "reactivate": ("suspended", "active")}


def can_change_status(user):
    # Session validity and active account are checked again inside the write transaction.
    return user["role"] in (identities.ADMIN, identities.CEO, identities.STANDARD)


def audit_reference(profile, event):
    if event in STATUS_CHANGES:
        before, after = STATUS_CHANGES[event]
        return f'{profile["id"]} · {before} → {after}'
    return profile["id"]


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC",value).casefold().split())


def name_hash(value):
    name = normalize(value.get("customer",""))
    branch = normalize(value.get("branch",""))
    return hashlib.sha256(json.dumps([name,branch],ensure_ascii=False).encode()).digest()


def id_for_key(key):
    text = key.decode() if isinstance(key,bytes) else key
    return str(uuid.uuid5(uuid.NAMESPACE_URL,"cid-boq:company:"+text))


def valid_id(value):
    return isinstance(value,str) and len(value)==36 and re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",value
    ) is not None


def names(profile):
    th,en = profile.get("customerTh",""),profile.get("customerEn","")
    if th or en:
        return th,en
    # Only split a trailing Latin translation following Thai, never a Thai branch.
    label = profile["customer"].strip()
    match = re.fullmatch(r"(.+)\(([^()ก-๙]+)\)",label)
    if match and re.search("[ก-๙]",match[1]) and re.search("[A-Za-z]",match[2]):
        return match[1].strip(),match[2].strip()
    return (label,"") if re.search("[ก-๙]",label) else ("",label)


def aliases(profile):
    return {normalize(s) for s in (profile["customer"],*names(profile)) if s}


def matches_profile(document,profile):
    return (normalize(document["customer"]) in aliases(profile)
            and normalize(document.get("branch",""))==normalize(profile.get("branch","")))


def profile_fields(value):
    def fields(source,limits):
        result = {}
        for key,limit in limits.items():
            text = source.get(key,"")
            if (not isinstance(text,str) or len(text)>limit
                    or any(ord(ch)<32 and ch not in "\n\r\t" for ch in text)):
                raise ValueError("Invalid customer field: "+key)
            result[key] = text.strip()
        if result.get("email") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",result["email"]):
            raise ValueError("Invalid email address")
        return result

    if not isinstance(value,dict) or set(value)-set(FIELDS)-{"contacts"}:
        raise ValueError("Invalid customer fields")
    result = fields(value,FIELDS)
    if "customerTh" in value or "customerEn" in value:
        th,en=result["customerTh"],result["customerEn"]
        result["customer"]=f"{th} ({en})" if th and en and th!=en else th or en
    elif len(result["customer"])>300:
        raise ValueError("Invalid customer field: customer")
    else:
        del result["customerTh"],result["customerEn"]
    if not normalize(result["customer"]):
        raise ValueError("Customer name is required")
    contacts = value.get("contacts",[])
    if not isinstance(contacts,list) or len(contacts)>40:
        raise ValueError("A customer can have up to 40 contacts")
    clean = []
    for person in contacts:
        if not isinstance(person,dict) or set(person)-set(CONTACT_FIELDS):
            raise ValueError("Invalid customer contact")
        entry = fields(person,CONTACT_FIELDS)
        if not entry["name"]:
            raise ValueError("Enter a name for each contact")
        clean.append(entry)
    result["contacts"] = clean
    return result


def backup_profile(value):
    # Accept existing v3 company records without rewriting their original fields.
    if (isinstance(value,dict) and LEGACY_REQUIRED<=set(value)<=set(FIELDS)-{"email","notes","customerTh","customerEn"}
            and all(isinstance(text,str) for text in value.values()) and value["customer"].strip()):
        return True
    try:
        checked=profile_fields(value)
        return checked["customer"]==value.get("customer","").strip()
    except ValueError:
        return False


def register(cur,mysql,key,profile,state="active",revision=1):
    m = "%s" if mysql else "?"
    ident = id_for_key(key)
    cur.execute(f"INSERT INTO customer_accounts VALUES ({m},{m},{m},{m},{m})",
                (ident,key,name_hash(profile),state,revision))
    return ident


def require_unique(cur,mysql,profile,exclude=""):
    m = "%s" if mysql else "?"
    cur.execute(f"SELECT 1 FROM customer_accounts WHERE name_hash={m} AND state<>'deleted' AND id<>{m} LIMIT 1",
                (name_hash(profile),exclude))
    if cur.fetchone():
        raise workflow.Conflict("This company and branch already exist")
    # Check aliases under the existing workflow write lock. Read only names and branch.
    from .pagination import field
    columns=",".join(field(mysql,"c.payload",k) for k in ("customer","branch","customerTh","customerEn"))
    cur.execute(f"SELECT {columns} {DIRECTORY_SOURCE} AND a.id<>{m}",(exclude,))
    requested=aliases(profile)
    for label,branch,th,en in cur.fetchall():
        if normalize(branch or "")==normalize(profile.get("branch","")) and requested & aliases(
                dict(customer=label,customerTh=th,customerEn=en)):
            raise workflow.Conflict("This company and branch already exist")


def link(cur,mysql,customer_id,document_id):
    if customer_id:
        m = "%s" if mysql else "?"
        cur.execute(f"INSERT INTO customer_documents VALUES ({m},{m})",(document_id,customer_id))


def migration(cur,mysql):
    cur.execute("SELECT name,payload FROM companies")
    matching = defaultdict(list)
    by_name = defaultdict(list)
    for key,raw in cur.fetchall():
        doc = json.loads(raw)
        ident = register(cur,mysql,key,doc)
        matching[name_hash(doc)].append(ident)
        by_name[normalize(doc["customer"])].append(ident)
    cur.execute("SELECT id,payload FROM documents")
    for ident,raw in cur.fetchall():
        doc = json.loads(raw)
        matches = matching[name_hash(doc)]
        if not matches and not doc.get("branch","").strip():
            matches = by_name[normalize(doc.get("customer",""))]
        if len(matches)==1:
            link(cur,mysql,matches[0],ident)


def details(cur,mysql,ident):
    m = "%s" if mysql else "?"
    cur.execute(
        f"SELECT a.company_key,a.state,a.revision,c.payload FROM customer_accounts a "
        f"JOIN companies c ON c.name=a.company_key WHERE a.id={m}",(ident,),
    )
    return cur.fetchone()


def public(ident,state,revision,raw):
    profile = json.loads(raw)
    profile["customerTh"],profile["customerEn"]=names(profile)
    contacts = profile.get("contacts")
    if contacts is None:
        contacts = []
        if profile.get("recipient"):
            contacts.append({"name":profile["recipient"],"phone":profile.get("contact",""),"position":"","email":""})
    return {**profile,"contacts":contacts,"id":ident,"state":state,"revision":revision}


DIRECTORY_SOURCE=("FROM customer_accounts a JOIN companies c ON c.name=a.company_key "
                  "WHERE a.state<>'deleted'")


def directory(cur,active_only=False,*,page=None,mysql=False):
    if page:
        from . import pagination
        cur.execute("SELECT state,COUNT(*) FROM customer_accounts WHERE state<>'deleted' GROUP BY state")
        counts=dict(cur.fetchall())
        select="SELECT a.id,a.state,a.revision,c.payload"
        name=pagination.field(mysql,"c.payload","customer")
        branch=pagination.field(mysql,"c.payload","branch")
        tax=pagination.field(mysql,"c.payload","taxId")
        selected=page.order({"name":name,"branch":branch,"tax":tax},"name")
        # Combined label already contains both searchable names.
        search=tuple(pagination.field(mysql,"c.payload",field) for field in (*FIELDS,"contacts")
                     if field not in ("customerTh","customerEn"))
        rows,meta=page.read(cur,mysql,select,DIRECTORY_SOURCE,(),(f"LOWER({selected})","a.id"),
                            search,"a.state",("active","suspended"))
        return pagination.result([public(*row) for row in rows],meta)|{"counts":counts}
    cur.execute(
        "SELECT a.id,a.state,a.revision,c.payload FROM customer_accounts a "
        "JOIN companies c ON a.company_key=c.name "
        + ("WHERE a.state='active'" if active_only else "WHERE a.state<>'deleted'")
    )
    return sorted((public(*row) for row in cur.fetchall()),key=lambda row:(normalize(row["customer"]),normalize(row.get("branch",""))))


def legacy_request(cur,mysql,profile):
    if not isinstance(profile,dict) or not LEGACY_REQUIRED<=set(profile)<=set(FIELDS)-{"email","notes","customerTh","customerEn"}:
        raise ValueError("Invalid company fields")
    clean = profile_fields(profile)
    m = "%s" if mysql else "?"
    cur.execute(f"SELECT id FROM customer_accounts WHERE name_hash={m} AND state='active' LIMIT 2",
                (name_hash(clean),))
    matches = cur.fetchall()
    if len(matches)>1:
        raise workflow.Conflict("Multiple companies match. Select the customer from Customers.")
    if not matches:
        return {"action":"save","profile":profile}
    ident = matches[0][0]
    _,_,revision,raw = details(cur,mysql,ident)
    return {"action":"save","id":ident,"revision":revision,"profile":{**json.loads(raw),**profile}}


def history(cur,mysql,ident):
    m = "%s" if mysql else "?"
    cur.execute(
        f"SELECT d.id,d.payload,COALESCE(l.state,'active') FROM customer_documents r "
        f"JOIN documents d ON d.id=r.document_id LEFT JOIN document_lifecycle l ON l.document_id=d.id "
        f"WHERE r.customer_id={m} AND COALESCE(l.state,'active') IN ('active','cancelled') ORDER BY d.id DESC",
        (ident,),
    )
    rows = []
    for document_id,raw,state in cur.fetchall():
        doc = json.loads(raw)
        rows.append(dict(id=document_id,state=state,number=doc.get("quoteNo",""),
                         kind=doc.get("docType","quotation"),date=doc.get("date",""),project=doc.get("project","")))
    return rows


def unlinked_documents(cur,mysql):
    field = "JSON_UNQUOTE(JSON_EXTRACT(d.payload,'$.{key}'))" if mysql else "json_extract(d.payload,'$.{key}')"
    cur.execute(f"SELECT d.id,{field.format(key='customer')},{field.format(key='branch')},{field.format(key='docType')} "
                "FROM documents d LEFT JOIN customer_documents r ON r.document_id=d.id WHERE r.document_id IS NULL")
    # The counterparty of a purchase order is a vendor, never a customer.
    return [(ident,{"customer":name,"branch":branch or ""}) for ident,name,branch,kind in cur.fetchall()
            if name and kind not in lifecycle.RESTRICTED]


def is_referenced(cur,mysql,ident,profile):
    m = "%s" if mysql else "?"
    cur.execute(f"SELECT 1 FROM biz_projects WHERE customer_id={m} LIMIT 1",(ident,))
    if cur.fetchone():return True
    cur.execute(f"SELECT 1 FROM customer_documents WHERE customer_id={m} LIMIT 1",(ident,))
    if cur.fetchone():
        return True
    labels = aliases(profile)
    def same_customer(document):
        return (normalize(document.get("customer","")) in labels
                and (not document.get("branch","").strip() or matches_profile(document,profile)))

    cur.execute("SELECT d.payload FROM app_drafts d LEFT JOIN draft_lifecycle l ON l.draft_id=d.id "
                "WHERE COALESCE(l.state,'active')<>'purged'")
    for (raw,) in cur.fetchall():
        draft = json.loads(raw)
        if draft.get("docType") in lifecycle.RESTRICTED:
            continue
        if draft.get("companyId")==ident or (not draft.get("companyId") and same_customer(draft)):
            return True
    return any(same_customer(document) for _,document in unlinked_documents(cur,mysql))


def save(cur,mysql,user,body):
    if not isinstance(body,dict) or set(body)-{"id","revision","action","profile"}:
        raise ValueError("Invalid customer request")
    m = "%s" if mysql else "?"
    op = body.get("action")
    if (op=="delete" and user["role"]!=identities.ADMIN) or (
        op in ("suspend","reactivate") and not can_change_status(user)
    ):
        raise PermissionError()
    ident = body.get("id")
    previous = None
    if ident is not None:
        if not valid_id(ident) or type(body.get("revision")) is not int:
            raise ValueError("Invalid customer revision")
        previous = details(cur,mysql,ident)
        if not previous or previous[1]=="deleted":
            raise workflow.Conflict("Customer is no longer available")
        key,state,revision,raw = previous
        if revision!=body["revision"]:
            raise workflow.Conflict("Customer changed. Reopen the customer and try again.")
    if op=="save":
        profile = profile_fields(body.get("profile"))
        digest = name_hash(profile)
        if not previous or digest!=name_hash(json.loads(raw)):
            require_unique(cur,mysql,profile,ident or "")
        payload = json.dumps(profile,ensure_ascii=False)
        if previous:
            cur.execute(f"UPDATE companies SET payload={m} WHERE name={m}",(payload,key))
            cur.execute(f"UPDATE customer_accounts SET name_hash={m},revision=revision+1 WHERE id={m}",(digest,ident))
            return public(ident,state,revision+1,payload),"update"
        key = "c-"+str(uuid.uuid4())
        cur.execute(f"INSERT INTO companies(name,payload) VALUES ({m},{m})",(key,payload))
        ident = register(cur,mysql,key,profile)
        for document_id,document in unlinked_documents(cur,mysql):
            if matches_profile(document,profile):
                link(cur,mysql,ident,document_id)
        return public(ident,"active",1,payload),"create"
    if not previous or op not in ("suspend","reactivate","delete") or "profile" in body:
        raise ValueError("Invalid customer action")
    if op=="delete" and is_referenced(cur,mysql,ident,json.loads(raw)):
        raise workflow.Conflict("This customer has linked documents or drafts. Suspend it instead.")
    expected,changed = STATUS_CHANGES.get(op,(state,"deleted"))
    if state!=expected:
        raise workflow.Conflict("Customer state has changed")
    cur.execute(f"UPDATE customer_accounts SET state={m},revision=revision+1 WHERE id={m} AND state={m} AND revision={m}",
                (changed,ident,state,revision))
    if cur.rowcount!=1:
        raise workflow.Conflict("Customer state has changed")
    return public(ident,changed,revision+1,raw),op


def resolve(cur,mysql,document):
    """Resolve writes from an explicit selection or from an unambiguous legacy name."""
    ident = document.get("companyId","")
    if ident:
        row = details(cur,mysql,ident)
        if not row or row[1]!="active":
            raise workflow.Conflict("Selected customer is unavailable")
        profile=json.loads(row[3])
        def agrees(record):
            return matches_profile(document,record) and all(
                not document.get(k) or document[k]==v for k,v in zip(("customerTh","customerEn"),names(record))
            )
        if not agrees(profile):
            m = "%s" if mysql else "?"
            for field in ("archiveId","sourceId"):
                raw = document.get(field,"")
                if not re.fullmatch(r"[0-9]{1,19}",raw) or int(raw)>=2**63:
                    continue
                cur.execute(f"SELECT d.payload FROM customer_documents r JOIN documents d ON d.id=r.document_id "
                            f"WHERE r.document_id={m} AND r.customer_id={m}",(int(raw),ident))
                original = cur.fetchone()
                if original and agrees(json.loads(original[0])):
                    return ident
            raise workflow.Conflict("Customer name or branch does not match the selected customer")
        return ident
    return matching_account(cur,mysql,document)


def matching_account(cur,mysql,document,active_only=True):
    if document["customer"].strip():
        m = "%s" if mysql else "?"
        allowed = "state='active'" if active_only else "state<>'deleted'"
        cur.execute(f"SELECT id FROM customer_accounts WHERE name_hash={m} AND {allowed} LIMIT 2",
                    (name_hash(document),))
        matches = cur.fetchall()
        if len(matches)==1:
            return matches[0][0]
    return None
