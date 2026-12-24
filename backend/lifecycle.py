"""Document and draft state transitions. Call writes under the library lock."""
import json
import hashlib
import uuid
from datetime import date, datetime, timezone

from . import identities, pagination, workflow

ACCOUNTING = frozenset({"billing", "tax", "receipt"})
# Purchase orders carry purchase prices: Administrator and CEO only, for reads and writes.
RESTRICTED = frozenset({"purchaseOrder"})
ACCOUNTING_PURGE_BASES = frozenset({"test", "retention_complete"})


class PurgeBlocked(workflow.Conflict):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


TABLES = {
    "document_lifecycle": (
        "document_id BIGINT PRIMARY KEY,creator_id CHAR(36),state VARCHAR(16) NOT NULL,"
        "changed VARCHAR(32) NOT NULL,approved_by CHAR(36),approved_at VARCHAR(32),reason VARCHAR(500),"
        "FOREIGN KEY(document_id) REFERENCES documents(id),"
        "FOREIGN KEY(creator_id) REFERENCES app_identities(id),"
        "FOREIGN KEY(approved_by) REFERENCES app_identities(id)"
    ),
    "draft_lifecycle": (
        "draft_id VARCHAR(36) PRIMARY KEY,state VARCHAR(16) NOT NULL,changed VARCHAR(32) NOT NULL,"
        "FOREIGN KEY(draft_id) REFERENCES app_drafts(id)"
    ),
}


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def can_access(user, kind):
    return kind not in RESTRICTED or user["role"] in (identities.ADMIN, identities.CEO)


def scope(mysql, user, column="d.payload"):
    """SQL condition that hides restricted document types from other roles."""
    if all(can_access(user, kind) for kind in RESTRICTED):
        return ""
    names = ",".join("'"+kind+"'" for kind in sorted(RESTRICTED))
    return f" AND COALESCE({pagination.field(mysql,column,'docType')},'quotation') NOT IN ({names})"


def restricted_source(cur, mysql, user, document):
    """True when a document being written points at a source this user may not read."""
    m = "%s" if mysql else "?"
    for key in ("archiveId", "sourceId"):
        raw = document.get(key, "")
        if raw and raw.isascii() and raw.isdecimal() and len(raw)<=19 and int(raw)<2**63:
            cur.execute(f"SELECT {pagination.field(mysql,'payload','docType')} FROM documents WHERE id={m}", (int(raw),))
            row = cur.fetchone()
            if row and not can_access(user, row[0] or "quotation"):
                return True
    return False


def register(cur, mysql, ident, creator):
    m = "%s" if mysql else "?"
    cur.execute(
        f"INSERT INTO document_lifecycle(document_id,creator_id,state,changed) VALUES ({m},{m},'active',{m})",
        (ident, creator, stamp()),
    )


def migrate(cur, mysql):
    cur.execute("SELECT id,legacy_username FROM app_identities WHERE legacy_username IS NOT NULL")
    users = {name: ident for ident, name in cur.fetchall()}
    cur.execute("SELECT id,actor,action,reference FROM app_audit")
    creators = {}
    m = "%s" if mysql else "?"
    for event, name, action, reference in cur.fetchall():
        if name in users:
            cur.execute(f"INSERT INTO app_audit_actors VALUES ({m},{m})", (event, users[name]))
            if action == "document.save":
                creators[reference] = users[name]
    cur.execute("SELECT id,payload FROM documents")
    for ident, raw in cur.fetchall():
        doc = json.loads(raw)
        register(cur, mysql, ident, creators.get(str(ident)) or users.get(doc.get("recordedBy")))


def record(cur, mysql, ident):
    m = "%s" if mysql else "?"
    cur.execute(
        "SELECT d.title,d.payload,l.state,l.creator_id,l.approved_by,l.approved_at,l.reason,l.changed "
        f"FROM documents d LEFT JOIN document_lifecycle l ON l.document_id=d.id WHERE d.id={m}", (ident,),
    )
    row = cur.fetchone()
    if row is None:
        return None
    title, raw, state, creator, approver, approved, reason, changed = row
    return dict(id=ident, title=title, document=json.loads(raw), state=state or "active", creatorId=creator,
                approvedBy=approver, approvedAt=approved, reason=reason, changed=changed)


def document_list(cur, mysql, user, page=None):
    kind = f"COALESCE({pagination.field(mysql,'d.payload','docType')},'quotation')"
    number = pagination.field(mysql,"d.payload","quoteNo")
    customer,project,issued=(pagination.field(mysql,"d.payload",key) for key in ("customer","project","date"))
    select=f"SELECT d.id,d.title,{kind},{number},l.state,l.approved_at,l.reason,{customer},{project},{issued}"
    source=(
        "FROM documents d LEFT JOIN document_lifecycle l ON l.document_id=d.id "
        "WHERE COALESCE(l.state,'active') IN ('active','cancelled')"
    )+scope(mysql,user)
    if page is None:
        cur.execute(select+" "+source+" ORDER BY d.id DESC")
        rows,meta=cur.fetchall(),None
    else:
        marker="%s" if mysql else "?"
        params=[]
        if page.customer:
            source+=f" AND LOWER({customer}) LIKE {marker} ESCAPE '!'"
            params.append(pagination.term(page.customer))
        for value,operator in ((page.start,">="),(page.end,"<=")):
            if value:
                source+=f" AND {issued}{operator}{marker}"
                params.append(value)
        if page.state:
            clauses={"active":"COALESCE(l.state,'active')='active' AND l.approved_at IS NULL",
                     "approved":"l.state='active' AND l.approved_at IS NOT NULL","cancelled":"l.state='cancelled'"}
            if page.state not in clauses:raise ValueError("Invalid document status")
            source+=" AND "+clauses[page.state]
        order=page.order({"date":issued,"customer":customer,"number":number,"id":"d.id"},"id")
        fields=(order,"d.id") if order!="d.id" else ("d.id",)
        rows,meta=page.read(cur,mysql,select,source,params,fields,("d.title",number,"CAST(d.id AS CHAR)"),kind,workflow.PREFIX)
    return pagination.result([dict(id=i,title=t,kind=k,number=n,state=s or "active",approvedAt=a,reason=r,
                                   customer=c,project=p,date=d) for i,t,k,n,s,a,r,c,p,d in rows],meta)


def restricted_output(cur, mysql, doc):
    m = "%s" if mysql else "?"
    archive = doc.get("archiveId","")
    if archive and archive.isascii() and archive.isdecimal() and len(archive)<=19 and int(archive)<2**63:
        cur.execute(f"SELECT state FROM document_lifecycle WHERE document_id={m}",(int(archive),))
        row = cur.fetchone()
        if row and row[0]!="active":
            return True
    number = doc["quoteNo"].strip().casefold()
    if not number:
        return False
    digest = hashlib.sha256(number.encode()).digest()
    cur.execute(f"SELECT l.state FROM document_numbers n JOIN document_lifecycle l ON l.document_id=n.document_id "
                f"WHERE n.kind={m} AND n.number_hash={m}",(doc.get("docType","quotation"),digest))
    row = cur.fetchone()
    return bool(row and row[0]!="active")


def recycle_bin(cur, mysql, page=None):
    number=pagination.field(mysql,"d.payload","quoteNo")
    project=pagination.field(mysql,"d.payload","project")
    customer=pagination.field(mysql,"d.payload","customer")
    source=(
        f"FROM (SELECT 'document' entity,d.id id,d.title title,{number} number,"
        "l.changed changed,l.approved_at approved,NULL owner,l.reason reason,"
        "CASE WHEN l.state='cancelled_bin' THEN 'accounting' ELSE NULL END protection FROM document_lifecycle l "
        "JOIN documents d ON d.id=l.document_id WHERE l.state IN ('deleted','cancelled_bin') "
        f"UNION ALL SELECT 'draft',d.id,COALESCE(NULLIF({project},''),{customer}),{number},l.changed,NULL,i.username,NULL,NULL "
        "FROM draft_lifecycle l JOIN app_drafts d ON d.id=l.draft_id "
        "LEFT JOIN app_identities i ON i.account_key=d.owner WHERE l.state='deleted') bin WHERE 1=1"
    )
    if page is None:
        cur.execute("SELECT * "+source+" ORDER BY changed DESC,entity DESC,id DESC")
        rows,meta=cur.fetchall(),None
    else:
        if page.state:
            clauses={"protected":"protection IS NOT NULL","candidates":"protection IS NULL"}
            if page.state not in clauses:
                raise ValueError("Invalid recycle bin filter")
            source+=" AND "+clauses[page.state]
        rows,meta=page.read(cur,mysql,"SELECT *",source,(),("changed","entity","id"),
                            ("title","number","owner"),"entity",("draft","document"))
    return pagination.result([dict(entity=e,id=int(i) if e=="document" else i,title=t,number=n,
                                   changed=c,approvedAt=a,owner=o,cancellationReason=r,protection=p)
                              for e,i,t,n,c,a,o,r,p in rows],meta)


def draft_state(cur, mysql, ident):
    m = "%s" if mysql else "?"
    cur.execute(f"SELECT state FROM draft_lifecycle WHERE draft_id={m}", (ident,))
    row = cur.fetchone()
    return row[0] if row else "active"


def draft_action(cur, mysql, user, ident, action):
    if not isinstance(ident, str) or str(uuid.UUID(ident)) != ident:
        raise ValueError("Invalid draft ID")
    m = "%s" if mysql else "?"
    cur.execute(f"SELECT owner FROM app_drafts WHERE id={m}", (ident,))
    row = cur.fetchone()
    if row is None:
        raise ValueError("Draft not found")
    if action == "delete" and row[0] != user["accountKey"] and user["role"] != identities.ADMIN:
        raise PermissionError()
    state = draft_state(cur, mysql, ident)
    if action == "delete" and state == "active":
        next_state = "deleted"
    elif action in {"restore", "purge"} and state == "deleted":
        next_state = "active" if action == "restore" else "purged"
    else:
        raise workflow.Conflict("Draft state has changed")
    changed = stamp()
    cur.execute(f"SELECT 1 FROM draft_lifecycle WHERE draft_id={m}", (ident,))
    if cur.fetchone():
        cur.execute(f"UPDATE draft_lifecycle SET state={m},changed={m} WHERE draft_id={m}", (next_state,changed,ident))
    else:
        cur.execute(f"INSERT INTO draft_lifecycle VALUES ({m},{m},{m})", (ident,next_state,changed))
    cur.execute(f"UPDATE app_drafts SET revision=revision+1,updated={m} WHERE id={m}", (changed,ident))
    if next_state == "purged":
        cur.execute(f"UPDATE app_drafts SET payload='{{}}' WHERE id={m}", (ident,))


def has_references(cur, mysql, ident, document):
    marker = "%s" if mysql else "?"
    cur.execute(f"SELECT 1 FROM biz_links WHERE document_id={marker} AND project_id IS NOT NULL",(ident,))
    if cur.fetchone():return True
    m = "%s" if mysql else "?"
    for table in ("documents", "app_drafts"):
        values = tuple(str(ident) for _ in range(2))
        field = "JSON_UNQUOTE(JSON_EXTRACT(payload,'$.{key}'))" if mysql else "json_extract(payload,'$.{key}')"
        cur.execute(f"SELECT 1 FROM {table} WHERE {field.format(key='archiveId')}={m} "
                    f"OR {field.format(key='sourceId')}={m} LIMIT 1", values)
        if cur.fetchone():
            return True
    kind=document.get("docType","quotation")
    number=document.get("quoteNo","").strip().lower()
    field={"quotation":"quotationRef","detail":"quotationRef","tax":"taxRef"}.get(kind)
    if number and field:
        for table in ("documents","app_drafts"):
            if mysql:
                cur.execute(f"SELECT 1 FROM {table} CROSS JOIN JSON_TABLE({table}.payload, '$.items[*]' "
                            f"COLUMNS (ref VARCHAR(180) PATH '$.{field}')) refs WHERE LOWER(TRIM(refs.ref))={m} LIMIT 1",
                            (number,))
            else:
                cur.execute(f"SELECT 1 FROM {table}, json_each({table}.payload,'$.items') item "
                            f"WHERE LOWER(TRIM(json_extract(item.value,'$.{field}')))={m} LIMIT 1",(number,))
            if cur.fetchone():
                return True
    return False


def accounting_purge_reason(attestation):
    if not isinstance(attestation,dict):
        raise PurgeBlocked("accounting","Confirm accounting eligibility for this document individually")
    basis,reason=attestation.get("basis"),attestation.get("reason")
    if not isinstance(basis,str) or basis not in ACCOUNTING_PURGE_BASES or not isinstance(reason,str) or not 1<=len(reason.strip())<=480:
        raise ValueError("Choose an accounting deletion basis and enter a reason (1–480 characters)")
    if basis=="retention_complete":
        verified=attestation.get("verifiedOn")
        reference=attestation.get("reference")
        if not isinstance(verified,str) or not isinstance(reference,str) or not 1<=len(reference.strip())<=96:
            raise ValueError("Enter the verification date and the accounting evidence reference")
        checked=date.fromisoformat(verified)
        if checked.isoformat()!=verified or checked>date.today() or len(reason.strip())>320:
            raise ValueError("Enter a valid verification date and a reason of up to 320 characters")
        return f"{basis}: {verified} | {reference.strip()} | {reason.strip()}"
    return f"{basis}: {reason.strip()}"


def document_action(cur, mysql, user, ident, action, reason, changed=None, retention=None):
    if type(ident) is not int or not 0 < ident < 2**63:
        raise ValueError("Invalid document ID")
    item = record(cur, mysql, ident)
    if item is None:
        raise ValueError("Document not found")
    m = "%s" if mysql else "?"
    doc = item["document"]
    accounting = doc.get("docType") in ACCOUNTING
    state = item["state"]
    if action == "delete" and state == "cancelled" and user["role"] not in (identities.ADMIN,identities.CEO):
        raise PermissionError()
    purge_reason=None
    if action == "purge" and accounting:
        if state!="cancelled_bin":
            raise workflow.Conflict("Cancel the accounting document and move it to the recycle bin first")
        purge_reason=accounting_purge_reason(retention)
        if changed!=item["changed"]:
            raise workflow.Conflict("Item changed. Refresh the recycle bin.")
    if action in ("cancel","delete","purge"):
        cur.execute(f"SELECT 1 FROM biz_entries WHERE document_id={m} AND voided=0 LIMIT 1",(ident,))
        if cur.fetchone():
            if action == "purge":
                raise PurgeBlocked("receivable","Document has a linked receivable")
            raise workflow.Conflict("Reverse the linked receivable first")
    if item["changed"] is None:
        register(cur, mysql, ident, None)
    if action == "approve" and state == "active" and not item["approvedAt"]:
        cur.execute(f"UPDATE document_lifecycle SET approved_by={m},approved_at={m} WHERE document_id={m}",
                    (user["id"], stamp(), ident))
        return
    if action == "cancel" and state == "active" and accounting:
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 500:
            raise ValueError("Enter a cancellation reason (1–500 characters)")
        next_state, next_reason = "cancelled", reason.strip()
    elif action == "delete" and state == "cancelled" and accounting:
        next_state, next_reason = "cancelled_bin", item["reason"]
    elif action == "delete" and state == "active" and not accounting:
        next_state, next_reason = "deleted", None
    elif action == "restore" and state == "cancelled_bin" and accounting:
        next_state, next_reason = "cancelled", item["reason"]
    elif action == "restore" and state == "deleted":
        next_state, next_reason = "active", None
    elif action == "purge" and state in ("deleted","cancelled_bin"):
        if has_references(cur, mysql, ident, doc):
            raise PurgeBlocked("references","Document is referenced by another document, draft or project")
        next_state, next_reason = "purged", purge_reason
        # Retain only the reserved number and type, so historical numbers cannot be reused.
        minimal = json.dumps(dict(docType=doc.get("docType","quotation"), quoteNo=doc.get("quoteNo","")))
        cur.execute(f"UPDATE documents SET title={m},payload={m} WHERE id={m}", (doc.get("quoteNo",""),minimal,ident))
    else:
        raise workflow.Conflict("This document state does not allow the requested action")
    cur.execute(f"UPDATE document_lifecycle SET state={m},changed={m},reason={m} WHERE document_id={m}",
                (next_state,datetime.now(timezone.utc).isoformat(timespec="microseconds"),next_reason,ident))


def transition(cur, mysql, user, body):
    entity, action, ident = body.get("entity"), body.get("action"), body.get("id")
    if entity not in ("document","draft") or action not in ("delete","restore","purge","cancel","approve"):
        raise ValueError("Invalid lifecycle request")
    if action in ("restore","purge") and user["role"] not in (identities.ADMIN,identities.CEO):
        raise PermissionError()
    if action in ("approve","cancel") and user["role"] not in (identities.CEO,identities.ADMIN):
        raise PermissionError()
    if entity == "draft":
        if action in ("cancel","approve"):
            raise ValueError("Invalid draft action")
        draft_action(cur,mysql,user,ident,action)
    else:
        if type(ident) is int and 0<ident<2**63:
            item = record(cur,mysql,ident)
            if item and not can_access(user, item["document"].get("docType","quotation")):
                raise PermissionError()
        document_action(cur,mysql,user,ident,action,body.get("reason"),body.get("changed"),body.get("retention"))
    return ident, f"{entity}.{action}"
