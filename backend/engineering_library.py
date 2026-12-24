"""Versioned engineering projects, company templates and custom materials."""
import hashlib
import json
import uuid

from . import engineering, lifecycle, pagination, workflow

KINDS = ("project","template","material")
TABLES = {
    "engineering_library": (
        "id CHAR(36) PRIMARY KEY, owner_id CHAR(36) NOT NULL, kind VARCHAR(16) NOT NULL,"
        "name VARCHAR(160) NOT NULL, name_hash CHAR(64) NOT NULL, category VARCHAR(100) NOT NULL,"
        "shared INTEGER NOT NULL, revision INTEGER NOT NULL, updated VARCHAR(32) NOT NULL, payload TEXT NOT NULL,"
        "UNIQUE(owner_id,kind,name_hash), FOREIGN KEY(owner_id) REFERENCES app_identities(id)"
    ),
    "draft_issues": (
        "draft_id VARCHAR(36) PRIMARY KEY, document_id BIGINT NOT NULL UNIQUE, issued VARCHAR(32) NOT NULL,"
        "FOREIGN KEY(draft_id) REFERENCES app_drafts(id),FOREIGN KEY(document_id) REFERENCES documents(id)"
    ),
}
REVISION_TABLES = {
    "engineering_revisions": (
        "project_id CHAR(36) NOT NULL, revision INTEGER NOT NULL, name VARCHAR(160) NOT NULL,"
        "category VARCHAR(100) NOT NULL, updated VARCHAR(32) NOT NULL, payload TEXT NOT NULL,"
        "PRIMARY KEY(project_id,revision), FOREIGN KEY(project_id) REFERENCES engineering_library(id)"
    ),
}
REMOVAL_TABLES = {
    "engineering_removed": (
        "item_id CHAR(36) PRIMARY KEY, removed INTEGER NOT NULL, changed VARCHAR(32) NOT NULL,"
        "actor CHAR(36) NOT NULL, FOREIGN KEY(item_id) REFERENCES engineering_library(id)"
    ),
}
# Removed records keep their revisions and can be restored; the app account cannot delete rows.
PRESENT = ("NOT EXISTS (SELECT 1 FROM engineering_removed x "
           "WHERE x.item_id=engineering_library.id AND x.removed=1)")


def name_digest(label):
    return hashlib.sha256(" ".join(label.casefold().split()).encode()).hexdigest()


def removal(cur,mysql,ident):
    cur.execute("SELECT removed FROM engineering_removed WHERE item_id="+("%s" if mysql else "?"),(ident,))
    return cur.fetchone()


def text(value,limit,required=False):
    if not isinstance(value,str) or len(value)>limit or (required and not value.strip()):
        raise ValueError("Invalid library name or category")
    return value.strip()


def public(row):
    ident,owner,kind,name,category,shared,revision,updated,payload=row
    return dict(id=ident,owner=owner,kind=kind,name=name,category=category,shared=bool(shared),
                revision=revision,updated=updated,design=json.loads(payload))


SELECT="SELECT id,owner_id,kind,name,category,shared,revision,updated,payload"


def directory(cur,mysql,user,page):
    m="%s" if mysql else "?"
    if page.filter=="removed":
        page.filter=""
        # Administrators also manage the company templates they removed.
        owned=f"(owner_id={m} OR shared=1)" if user["role"]=="admin" else f"owner_id={m}"
        source=f"FROM engineering_library WHERE NOT ({PRESENT}) AND {owned}"
    else:
        source=f"FROM engineering_library WHERE {PRESENT} AND (owner_id={m} OR shared=1)"
    rows,meta=page.read(cur,mysql,SELECT,source,(user["id"],),("updated","id"),
                        ("name","category"),"kind",KINDS)
    return pagination.result([public(row) for row in rows],meta)


def prepare(user,doc):
    if not isinstance(doc,dict):
        raise ValueError("Invalid library record")
    kind=doc.get("kind")
    if kind not in KINDS:
        raise ValueError("Invalid library type")
    label=text(doc.get("name"),160,True)
    category=text(doc.get("category",""),100)
    shared=doc.get("shared",False)
    if type(shared) is not bool or shared and (kind!="template" or user["role"]!="admin"):
        raise PermissionError()
    design=doc.get("design")
    if not isinstance(design,dict):
        raise ValueError("Invalid design")
    if kind=="material":
        design={"density":engineering.number(design.get("density"),"material density",1,50000)}
    else:
        mode=design.get("mode")
        params=design.get("parameters")
        if mode not in ("area","flange"):
            raise ValueError("Invalid design type")
        if mode=="flange":
            result=engineering.flange(params)
            if params.get("holeMode")=="pcd" and params.get("pcdMethod")=="spacing":
                params={**params,"pcd":result["pcd"]/engineering.UNITS[params["unit"]]}
        else:
            engineering.area(params)
        design={"mode":mode,"parameters":params,"reference":text(design.get("reference",""),240)}
    payload=json.dumps(design,ensure_ascii=False,allow_nan=False)
    if len(payload.encode("utf-8"))>48000:
        raise ValueError("Design exceeds the storage limit")
    actor=user["id"]
    digest=name_digest(label)
    ident=doc.get("id")
    if ident is not None and (not isinstance(ident,str) or str(uuid.UUID(ident))!=ident):
        raise ValueError("Invalid design identifier")
    if ident is not None and (type(doc.get("revision")) is not int or doc["revision"]<1):
        raise ValueError("Invalid design revision")
    return actor,kind,label,digest,category,shared,payload,ident,doc.get("revision")


def save(cur,mysql,prepared):
    actor,kind,label,digest,category,shared,payload,ident,requested_revision=prepared
    m="%s" if mysql else "?"
    cur.execute(f"SELECT id FROM engineering_library WHERE owner_id={m} AND kind={m} AND name_hash={m}",
                (actor,kind,digest))
    duplicate=cur.fetchone()
    if duplicate and duplicate[0]!=ident:
        raise workflow.Conflict("A record with this name already exists")
    updated=lifecycle.stamp()
    if ident:
        cur.execute(f"SELECT owner_id,kind,revision,name,category,updated,payload FROM engineering_library WHERE id={m}",(ident,))
        previous=cur.fetchone()
        if not previous or previous[0]!=actor:
            raise PermissionError()
        state=removal(cur,mysql,ident)
        if state and state[0]:
            raise workflow.Conflict("This record was deleted. Save it as a copy or restore it first.")
        if (kind,requested_revision)!=previous[1:3]:
            raise workflow.Conflict("Engineering record changed. Reopen the record.")
        revision=previous[2]+1
        if kind!="material":
            cur.execute(f"SELECT 1 FROM engineering_revisions WHERE project_id={m} AND revision={m}",(ident,previous[2]))
            if not cur.fetchone():
                add_revision(cur,mysql,ident,*previous[2:])
        cur.execute(f"UPDATE engineering_library SET name={m},name_hash={m},category={m},shared={m},revision={m},"
                    f"updated={m},payload={m} WHERE id={m}",(label,digest,category,int(shared),revision,updated,payload,ident))
    else:
        ident,revision=str(uuid.uuid4()),1
        cur.execute("INSERT INTO engineering_library VALUES ("+",".join([m]*10)+")",
                    (ident,actor,kind,label,digest,category,int(shared),revision,updated,payload))
    if kind!="material":add_revision(cur,mysql,ident,revision,label,category,updated,payload)
    return public((ident,actor,kind,label,category,shared,revision,updated,payload))


def add_revision(cur,mysql,ident,revision,name,category,updated,payload):
    values=','.join(['%s' if mysql else '?']*6)
    cur.execute(f"INSERT INTO engineering_revisions VALUES ({values})",(ident,revision,name,category,updated,payload))


def history(cur,mysql,user,ident,page):
    if str(uuid.UUID(ident))!=ident:
        raise ValueError("Invalid design identifier")
    m="%s" if mysql else "?"
    cur.execute(f"{SELECT} FROM engineering_library WHERE id={m} AND owner_id={m} AND kind<>'material' AND {PRESENT}",(ident,user["id"]))
    live=cur.fetchone()
    if live is None:raise PermissionError()
    rows,meta=page.read(cur,mysql,"SELECT revision,name,category,updated,payload",
                        f"FROM engineering_revisions WHERE project_id={m}",(ident,),("revision",),
                        ("name","CAST(revision AS CHAR)"))
    if not rows and (not page.search or page.search in live[3].lower() or page.search in str(live[6])):
        cur.execute(f"SELECT 1 FROM engineering_revisions WHERE project_id={m} LIMIT 1",(ident,))
        if not cur.fetchone():
            rows=[(live[6],live[3],live[4],live[7],live[8])]
            meta["total"]=1
    return pagination.result([dict(revision=r,name=n,category=c,updated=t,design=json.loads(p),kind=live[2])
                              for r,n,c,t,p in rows],meta)


def transition(cur,mysql,user,doc):
    ident,action=doc.get("id"),doc.get("action")
    if action not in ("remove","restore"):
        raise ValueError("Invalid library action")
    if not isinstance(ident,str) or str(uuid.UUID(ident))!=ident or type(doc.get("revision")) is not int:
        raise ValueError("Invalid design identifier")
    m="%s" if mysql else "?"
    cur.execute(f"SELECT owner_id,kind,name,shared,revision FROM engineering_library WHERE id={m}",(ident,))
    row=cur.fetchone()
    if not row or not (row[0]==user["id"] or row[3] and user["role"]=="admin"):
        raise PermissionError()
    owner,kind,name,_,revision=row
    if doc["revision"]!=revision:
        raise workflow.Conflict("Engineering record changed. Refresh the list.")
    removing=action=="remove"
    state=removal(cur,mysql,ident)
    if bool(state and state[0])==removing:
        return False
    if removing:
        # Free the name so that a new record can use it.
        digest=hashlib.sha256(("removed:"+ident).encode()).hexdigest()
    else:
        # The name may have been reused while the record was removed; number the restored one.
        label,number=name,1
        while True:
            digest=name_digest(label)
            cur.execute(f"SELECT 1 FROM engineering_library WHERE owner_id={m} AND kind={m} AND name_hash={m}",
                        (owner,kind,digest))
            if not cur.fetchone():
                break
            number+=1
            label=f"{name[:150]} ({number})"
        name=label
    cur.execute(f"UPDATE engineering_library SET name={m},name_hash={m} WHERE id={m}",(name,digest,ident))
    values=(int(removing),lifecycle.stamp(),user["id"],ident)
    if state:
        cur.execute(f"UPDATE engineering_removed SET removed={m},changed={m},actor={m} WHERE item_id={m}",values)
    else:
        cur.execute(f"INSERT INTO engineering_removed(removed,changed,actor,item_id) VALUES ({m},{m},{m},{m})",values)
    return True


def draft_for_issue(cur,mysql,user,selection,document):
    if not isinstance(selection,dict) or type(selection.get("revision")) is not int:
        raise ValueError("Invalid source draft")
    ident=selection.get("id")
    if not isinstance(ident,str) or str(uuid.UUID(ident))!=ident:
        raise ValueError("Invalid source draft")
    m="%s" if mysql else "?"
    cur.execute(f"SELECT d.owner,d.revision,d.payload,COALESCE(l.state,'active'),i.document_id "
                f"FROM app_drafts d LEFT JOIN draft_lifecycle l ON l.draft_id=d.id "
                f"LEFT JOIN draft_issues i ON i.draft_id=d.id WHERE d.id={m}",(ident,))
    row=cur.fetchone()
    if not row or row[0]!=user["accountKey"]:
        raise PermissionError()
    if row[1]!=selection["revision"] or row[3]!="active" or row[4] is not None or json.loads(row[2])!=document:
        raise workflow.Conflict("The source draft has changed or has already been issued")
    return ident
