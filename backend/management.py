"""Account roles, settings, draft revisions and audit records."""
import json
import re
import uuid
from datetime import datetime, time, timedelta, timezone
from . import database, auth, customers, document_settings, employees, engineering_library, identities, lifecycle, pagination, workflow, profiles
from .version import STAGE, VERSION
from . import business, business_reports, payroll

SCHEMA_VERSION=12
PASSWORD_MIN=9
PASSWORD_MAX=64
AUDIT_VISIBLE_LIMIT=500
AUDIT_GROUPS={
    "access": ("login", "logout", "account.", "password.", "profile."),
    "documents": ("document.", "draft.", "signature.", "recycle.", "export."),
    "directory": ("customer.", "employee.", "payroll."),
    "engineering": ("engineering.",),
    "system": ("settings.", "backup.", "recovery.", "library.","business."),
}
TABLES={
 "app_profiles":"username VARCHAR(128) PRIMARY KEY,payload TEXT NOT NULL,revision INTEGER NOT NULL,FOREIGN KEY(username) REFERENCES app_users(username)",
 "save_requests":"request_id CHAR(36) PRIMARY KEY,actor VARCHAR(128),digest CHAR(64),document_id INTEGER REFERENCES documents(id)",
 "app_settings":"name VARCHAR(64) PRIMARY KEY,payload TEXT NOT NULL",
 "app_drafts":"id VARCHAR(36) PRIMARY KEY,owner VARCHAR(128) NOT NULL,revision INTEGER NOT NULL,payload TEXT NOT NULL,updated VARCHAR(32) NOT NULL",
 "app_audit":"id VARCHAR(36) PRIMARY KEY,occurred VARCHAR(32) NOT NULL,actor VARCHAR(128) NOT NULL,action VARCHAR(48) NOT NULL,reference VARCHAR(128) NOT NULL",
 "schema_versions":"version INTEGER PRIMARY KEY,applied VARCHAR(32) NOT NULL",
 **identities.TABLES,
 **lifecycle.TABLES,
 **customers.TABLES,
 **engineering_library.TABLES,
 **employees.TABLES,
 **employees.DETAIL_TABLES,
 **engineering_library.REVISION_TABLES,
 **business.TABLES,
 **engineering_library.REMOVAL_TABLES,
 **payroll.TABLES,
}
DEFAULTS={"nameTh":"บริษัท ชาติชาย อินซูเลชั่น แอนด์ ดัคท์ จำกัด (สำนักงานใหญ่)","nameEn":"Chatchai Insulation & Duct Co., Ltd. (Head Office)",
 "taxId":"0000000000000","address":"",
 "contact":"","email":"","logo":"","vat":"7",
 "prefixes":workflow.PREFIX.copy()}


def mark(cur,mysql,actor,action,reference=""):
    event_id = str(uuid.uuid4())
    m = "%s" if mysql else "?"
    values=(event_id,datetime.now(timezone.utc).isoformat(timespec="microseconds"),actor["username"],action,str(reference)[:128])
    cur.execute("INSERT INTO app_audit VALUES ("+",".join([m]*5)+")",values)
    cur.execute(f"INSERT INTO app_audit_actors VALUES ({m},{m})",(event_id,actor["id"]))


def initialize(db):
    with database.cursor(db) as (c,mysql):
        if not mysql:
            for name,columns in TABLES.items():c.execute(f"CREATE TABLE IF NOT EXISTS {name}({columns})")
        if not mysql:
            c.execute("CREATE TABLE IF NOT EXISTS document_numbers(kind TEXT,number_hash BLOB,document_id INTEGER UNIQUE REFERENCES documents(id),PRIMARY KEY(kind,number_hash))")
        workflow.lock(c,mysql)
        c.execute("SELECT version FROM schema_versions WHERE version=3")
        if not c.fetchone():
            c.execute("SELECT id,payload FROM documents")
            for ident, raw in c.fetchall():
                workflow.reserve(c,mysql,ident,json.loads(raw))
            params = "%s,%s" if mysql else "?,?"
            c.execute("INSERT INTO schema_versions VALUES ("+params+")",(3,datetime.now(timezone.utc).isoformat(timespec="seconds")))
        identities.migrate(c,mysql)
        m = "%s" if mysql else "?"
        c.execute(f"SELECT version FROM schema_versions WHERE version={m}", (4,))
        if not c.fetchone():
            lifecycle.migrate(c,mysql)
            c.execute(f"INSERT INTO schema_versions VALUES ({m},{m})",(4,lifecycle.stamp()))
        c.execute(f"SELECT version FROM schema_versions WHERE version={m}", (5,))
        if not c.fetchone():
            customers.migration(c,mysql)
            c.execute(f"INSERT INTO schema_versions VALUES ({m},{m})",(5,lifecycle.stamp()))
        for version,tables in ((6,engineering_library.TABLES),(7,employees.TABLES),(8,employees.DETAIL_TABLES),
                               (9,engineering_library.REVISION_TABLES),(10,business.TABLES),
                               (11,engineering_library.REMOVAL_TABLES),(12,payroll.TABLES)):
            for table in tables:
                c.execute(f"SELECT 1 FROM {table} LIMIT 0")
            c.execute(f"SELECT version FROM schema_versions WHERE version={m}",(version,))
            if not c.fetchone():
                c.execute(f"INSERT INTO schema_versions VALUES ({m},{m})",(version,lifecycle.stamp()))


def valid_new_password(password, username):
    return isinstance(password,str) and PASSWORD_MIN<=len(password)<=PASSWORD_MAX and password.casefold()!=username.casefold()


def principal(request,db):
    session=auth.session_for(request)
    if not session:return None
    with database.cursor(db) as (c,mysql):
        c.execute("SELECT u.password_hash,u.active,i.username,i.role,i.account_key,i.legacy_username,"
                  "i.default_name,i.session_version,i.legacy_unscoped FROM app_identities i JOIN app_users u ON u.username=i.account_key "
                  "WHERE i.id="+("%s" if mysql else "?"),(session[1],))
        row=c.fetchone()
    if (not row or not row[1] or session[2]!=row[0] or session[3]!=row[7]
            or row[3] not in (identities.ADMIN,identities.CEO,identities.STANDARD)):
        return None
    return dict(id=session[1],username=row[2],role=row[3],accountKey=row[4],
                legacyUsername=row[5],defaultName=row[6],legacyUnscoped=bool(row[8]),canSign=row[3]!=identities.ADMIN,
                verifier=session[2],sessionVersion=session[3])


def require_current(cur,mysql,user):
    m = "%s" if mysql else "?"
    cur.execute(f"SELECT i.username,i.role,i.session_version,u.active,u.password_hash FROM app_identities i "
                f"JOIN app_users u ON u.username=i.account_key WHERE i.id={m}",(user["id"],))
    row = cur.fetchone()
    if not row or row[1:]!=(user["role"],user["sessionVersion"],1,user["verifier"]):
        raise PermissionError()
    user["username"]=row[0]


def settings(c):
    c.execute("SELECT payload FROM app_settings WHERE name='company'")
    row=c.fetchone()
    stored=json.loads(row[0]) if row else {}
    value={**DEFAULTS,**{key:value for key,value in stored.items() if key in DEFAULTS}}
    if "document" in stored:
        value["document"]={**document_settings.DEFAULTS,**stored["document"]}
    value["prefixes"]={**workflow.PREFIX,**stored.get("prefixes",{})}
    return value


DRAFT_SOURCE="FROM app_drafts d LEFT JOIN draft_lifecycle l ON l.draft_id=d.id "


def draft_scope(user,mysql):
    if user["role"] in (identities.CEO,identities.ADMIN):
        return "WHERE COALESCE(l.state,'active')='active'",()
    marker="%s" if mysql else "?"
    return (f"WHERE d.owner={marker} AND COALESCE(l.state,'active')='active'"+lifecycle.scope(mysql,user),
            (user["accountKey"],))


def dashboard(cur,mysql,user):
    overview=business_reports.overview(cur,mysql,user)
    kind=pagination.field(mysql,"d.payload","docType")
    cur.execute(f"SELECT d.id,d.title,COALESCE({kind},'quotation'),COALESCE(l.state,'active'),l.reason "
                +business_reports.VISIBLE_DOCS+lifecycle.scope(mysql,user)+" ORDER BY d.id DESC LIMIT 8")
    recent=[dict(id=i,title=t,kind=k,state=s,reason=r) for i,t,k,s,r in cur.fetchall()]
    condition,params=draft_scope(user,mysql)
    cur.execute(f"SELECT (SELECT COUNT(*) {DRAFT_SOURCE}{condition}),"
                f"(SELECT COUNT(*) {customers.DIRECTORY_SOURCE})",params)
    drafts,clients=cur.fetchone()
    return {"documentCount":sum(overview["states"].values()),"draftCount":drafts,"customerCount":clients,
            "overview":overview,"recentDocuments":recent}


def get(path,db,user,page=None):
    with database.cursor(db) as (c,mysql):
        if path=="/api/dashboard":return dashboard(c,mysql,user)
        if path=="/api/business":return business_reports.directory(c,mysql,user,page or pagination.Page(""))
        if path=="/api/alerts":return business_reports.overview(c,mysql,user,alerts=True)
        if path=="/api/find":
            scope,params=draft_scope(user,mysql)
            return business_reports.find(c,mysql,user,page or pagination.Page(""),(DRAFT_SOURCE+scope,params))
        if path=="/api/employees":
            return employees.directory(c,mysql,page or pagination.Page("sort=asc"),user["role"]==identities.ADMIN)
        if path=="/api/profile":return profiles.read(c,mysql,user)
        if path=="/api/me":
            m="%s" if mysql else "?"
            mode_key="button-mode:"+user["id"]
            c.execute(f"SELECT name,payload FROM app_settings WHERE name IN ({m},{m})",(mode_key,workflow.LEDGER_KEY))
            values={name:json.loads(payload) for name,payload in c.fetchall()}
            return {k:user[k] for k in ("id","username","role","legacyUsername","legacyUnscoped","canSign")} | {
                "version":VERSION,"stage":STAGE,"buttonMode":values.get(mode_key),
                "canChangeCustomerStatus":customers.can_change_status(user),
                "documentGeneration":values.get(workflow.LEDGER_KEY,{}).get("generation","")}
        if path=="/api/company-info":return settings(c)
        if path=="/api/drafts":
            condition,params=draft_scope(user,mysql)
            select="SELECT d.id,d.revision,d.payload,d.updated,i.username,d.owner,s.document_id,issued_lifecycle.state"
            source=(DRAFT_SOURCE+"LEFT JOIN app_identities i ON i.account_key=d.owner "
                    "LEFT JOIN draft_issues s ON s.draft_id=d.id "
                    "LEFT JOIN document_lifecycle issued_lifecycle ON issued_lifecycle.document_id=s.document_id "+condition)
            if page:
                expressions={k:pagination.field(mysql,"d.payload",k) for k in ("project","customer","quoteNo","docType")}
                if page.state:
                    if page.state not in ("active","issued"):raise ValueError("Invalid draft status")
                    source+=" AND s.document_id IS "+("NULL" if page.state=="active" else "NOT NULL")
                order=page.order({"updated":"d.updated","customer":expressions["customer"],"project":expressions["project"]},"updated")
                rows,meta=page.read(c,mysql,select,source,params,(order,"d.id"),
                                    (*expressions.values(),"i.username","d.id"),expressions["docType"],workflow.PREFIX)
            else:
                c.execute(select+" "+source+" ORDER BY d.updated DESC,d.id DESC",params)
                rows,meta=c.fetchall(),None
            return pagination.result([dict(id=i,revision=r,document=json.loads(p),updated=t,owner=n,owned=o==user["accountKey"],
                                           state="issued" if issued else "active",issuedDocument=issued,
                                           issuedDocumentState=(state or "active") if issued else None)
                                      for i,r,p,t,n,o,issued,state in rows],meta)
        if path=="/api/recycle-bin":
            if user["role"] not in (identities.ADMIN,identities.CEO):raise PermissionError()
            return lifecycle.recycle_bin(c,mysql,page)
        if user["role"]!=identities.ADMIN:raise PermissionError()
        if path=="/api/settings-revision":
            value=settings(c)
            return {"settings":value,"revision":document_settings.revision(value)}
        if path=="/api/settings":return settings(c)
        if path=="/api/users":
            select="SELECT i.id,i.username,u.active,i.role"
            source="FROM app_identities i JOIN app_users u ON i.account_key=u.username WHERE 1=1"
            if page:
                rows,meta=page.read(c,mysql,select,source,(),("i.login_key",),("i.username",),"i.role",
                                    (identities.ADMIN,identities.CEO,identities.STANDARD))
            else:
                c.execute(select+" "+source+" ORDER BY i.login_key")
                rows,meta=c.fetchall(),None
            return pagination.result([dict(id=i,username=n,active=bool(a),role=r) for i,n,a,r in rows],meta)
        if path=="/api/audit":
            select="SELECT a.occurred,a.actor,a.action,a.reference,i.user_id"
            source=(f"FROM (SELECT * FROM app_audit ORDER BY occurred DESC,id DESC LIMIT {AUDIT_VISIBLE_LIMIT}) a "
                    "LEFT JOIN app_audit_actors i ON i.audit_id=a.id WHERE 1=1")
            if page:
                params=[]
                m="%s" if mysql else "?"
                if page.filter:
                    if page.filter not in AUDIT_GROUPS:raise ValueError("Invalid activity category")
                    terms=AUDIT_GROUPS[page.filter]
                    source+=" AND ("+" OR ".join(f"a.action LIKE {m}" for _ in terms)+")"
                    params.extend(term+"%" if term.endswith(".") else term for term in terms)
                bangkok=timezone(timedelta(hours=7))
                for value,limit,comparison,precision in ((page.start,time.min,">=","seconds"),(page.end,time.max,"<=","microseconds")):
                    if value:
                        boundary=datetime.combine(datetime.fromisoformat(value).date(),limit,bangkok)
                        try:boundary=boundary.astimezone(timezone.utc)
                        except OverflowError as error:raise ValueError("Invalid audit date") from error
                        source+=f" AND a.occurred {comparison} {m}"
                        params.append(boundary.isoformat(timespec=precision))
                rows,meta=page.read(c,mysql,select,source,tuple(params),("a.occurred","a.id"),("a.actor","a.action","a.reference"))
            else:
                c.execute(select+" "+source+" ORDER BY a.occurred DESC,a.id DESC")
                rows,meta=c.fetchall(),None
            return pagination.result([dict(time=t,actor=u,action=a,reference=r,actorId=i) for t,u,a,r,i in rows],meta)
    raise ValueError("Unknown action")


def post(path,doc,db,user,valid,generation=""):
    account_key=user["accountKey"]
    if not isinstance(doc,dict):raise ValueError("Invalid request")
    with database.cursor(db) as (c,mysql):
        workflow.lock(c,mysql)
        require_current(c,mysql,user)
        if path in ("/api/drafts","/api/lifecycle","/api/lifecycle/batch"):
            if path=="/api/lifecycle/batch" and user["role"] not in (identities.ADMIN,identities.CEO):
                raise PermissionError()
            workflow.check_generation(c,generation)
        name=user["username"]
        m="%s" if mysql else "?"
        if path=="/api/payroll":
            result,events=payroll.save(c,mysql,user,doc)
            for event,reference in events:
                mark(c,mysql,user,event,reference)
            return result
        if path=="/api/business":
            workflow.check_generation(c,generation)
            ident,created=business.write(c,mysql,user,doc)
            if created:mark(c,mysql,user,"business."+doc["action"],ident)
            return {"id":ident,"created":created}
        if path=="/api/lifecycle":
            ident,event=lifecycle.transition(c,mysql,user,doc)
            mark(c,mysql,user,event,ident)
            return {"ok":True}
        if path=="/api/lifecycle/batch":
            return batch_transition(c,mysql,user,doc)
        if path=="/api/preferences":
            mode=doc.get("buttonMode")
            if mode not in ("icon","text","both"):
                raise ValueError("Invalid button mode")
            key="button-mode:"+user["id"]
            c.execute(f"SELECT name FROM app_settings WHERE name={m}",(key,))
            if c.fetchone():
                c.execute(f"UPDATE app_settings SET payload={m} WHERE name={m}",(json.dumps(mode),key))
            else:
                c.execute(f"INSERT INTO app_settings VALUES ({m},{m})",(key,json.dumps(mode)))
            return {"buttonMode":mode}
        if path=="/api/profile":
            result=profiles.update(c,mysql,user,doc)
            mark(c,mysql,user,"profile.update")
            return result
        if path=="/api/password":
            old,new=doc.get("current"),doc.get("password")
            if not isinstance(old,str) or not 1<=len(old)<=256:raise ValueError("Current password is incorrect")
            if not valid_new_password(new,name):raise ValueError("Use a password of 9–64 characters that differs from the username")
            if new==old:raise ValueError("Choose a different password")
            c.execute("SELECT password_hash FROM app_users WHERE username="+m,(account_key,))
            stored=c.fetchone()[0]
            if not auth.matches(old,stored):raise ValueError("Current password is incorrect")
            c.execute("UPDATE app_users SET password_hash="+m+" WHERE username="+m,(auth.password_hash(new),account_key))
            mark(c,mysql,user,"password.change")
            return {"ok":True}
        if path=="/api/drafts":
            ident=doc.get("id");revision=doc.get("revision")
            if not isinstance(ident,str) or str(uuid.UUID(ident))!=ident or type(revision)!=int or not valid(doc.get("document")):raise ValueError("Invalid draft")
            if not lifecycle.can_access(user,doc["document"].get("docType","quotation")):raise PermissionError()
            customer_id = doc["document"].get("companyId")
            if customer_id:
                customer = customers.details(c,mysql,customer_id)
                if not customer or customer[1]=="deleted":
                    raise ValueError("Selected customer is unavailable")
            c.execute("SELECT d.owner,d.revision,d.payload,d.updated,COALESCE(l.state,'active') "
                      ",s.document_id FROM app_drafts d LEFT JOIN draft_lifecycle l ON l.draft_id=d.id "
                      "LEFT JOIN draft_issues s ON s.draft_id=d.id WHERE d.id="+m,(ident,))
            previous=c.fetchone()
            if previous and previous[0]!=account_key:raise PermissionError()
            if previous and (previous[4]!="active" or previous[5] is not None):
                raise workflow.Conflict("Draft is no longer active")
            if previous and previous[1]==revision+1 and json.loads(previous[2])==doc["document"]:
                return {"id":ident,"revision":previous[1],"updated":previous[3]}
            if (previous and previous[1]!=revision) or (not previous and revision!=0):raise workflow.Conflict("Draft changed on another device. Reload or save as another draft.")
            stamp=datetime.now(timezone.utc).isoformat(timespec="seconds")
            payload=json.dumps(doc["document"],ensure_ascii=False)
            if previous:c.execute("UPDATE app_drafts SET revision="+m+",payload="+m+",updated="+m+" WHERE id="+m,(revision+1,payload,stamp,ident))
            else:c.execute("INSERT INTO app_drafts VALUES ("+",".join([m]*5)+")",(ident,account_key,1,payload,stamp))
            return {"id":ident,"revision":revision+1,"updated":stamp}
        if path=="/api/employees":
            if doc.get("action")=="status":
                result,event,ref=employees.set_status(c,mysql,doc)
            elif doc.get("action")=="create":
                if doc.get("id",False) is not None or type(doc.get("revision")) is not int or doc["revision"]!=0:
                    raise ValueError("Invalid new employee")
                result,event,ref=employees.save(c,mysql,{key:value for key,value in doc.items() if key!="action"})
                result={key:result[key] for key in ("id","code")}
            elif user["role"]==identities.ADMIN:
                result,event,ref=employees.save(c,mysql,doc)
            else:
                raise PermissionError()
            if event:mark(c,mysql,user,event,ref)
            return result
        if user["role"]!=identities.ADMIN:raise PermissionError()
        if path=="/api/settings":
            if set(doc)-{"document","_revision"}!=set(DEFAULTS):raise ValueError("Invalid company settings")
            revision=doc.pop("_revision",None)
            if revision is not None and revision!=document_settings.revision(settings(c)):
                raise workflow.Conflict("Company settings changed. Reopen them and try again.")
            if "document" in doc:
                doc["document"]=document_settings.valid(doc["document"])
            elif "document" in (previous:=settings(c)):
                doc["document"]=previous["document"]
            if not all(isinstance(doc[k],str) and len(doc[k])<=1000 for k in DEFAULTS if k not in ("logo","prefixes")):raise ValueError("Invalid company text")
            if not re.fullmatch(r"\d{1,2}(\.\d{1,2})?",doc["vat"]) or float(doc["vat"])>100:raise ValueError("Invalid VAT")
            if not isinstance(doc["logo"],str) or (doc["logo"] and not re.fullmatch(r"data:image/(png|jpeg);base64,[A-Za-z0-9+/=]{1,700000}",doc["logo"])):raise ValueError("PNG/JPEG logo required")
            if not isinstance(doc["prefixes"],dict) or set(doc["prefixes"])!=set(DEFAULTS["prefixes"]) or not all(isinstance(v,str) and re.fullmatch(r"[A-Z][A-Z0-9]{0,9}",v) for v in doc["prefixes"].values()):raise ValueError("Invalid document prefixes")
            c.execute("SELECT name FROM app_settings WHERE name='company'")
            payload=json.dumps(doc,ensure_ascii=False)
            if c.fetchone():c.execute("UPDATE app_settings SET payload="+m+" WHERE name='company'",(payload,))
            else:c.execute("INSERT INTO app_settings VALUES ('company',"+m+")",(payload,))
            mark(c,mysql,user,"settings.update");return {"ok":True,"revision":document_settings.revision(doc)}
        if path=="/api/users":
            target = doc.get("username")
            active = doc.get("active")
            password = doc.get("password","")
            if set(doc)-{"id","username","active","password","create","role"} or not isinstance(target,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}",target) or type(active)!=bool:
                raise ValueError("Invalid account")
            if not isinstance(password,str) or (password and not valid_new_password(password,target)):
                raise ValueError("Use a password of 9–64 characters that differs from the username")
            return save_account(c,mysql,user,doc,target,active,password)
    raise ValueError("Unknown action")


def batch_transition(cur,mysql,user,doc):
    if user["role"] not in (identities.ADMIN,identities.CEO):
        raise PermissionError()
    command,items=doc.get("action"),doc.get("items")
    if command not in ("restore","purge","empty") or not isinstance(items,list) or not 1<=len(items)<=10000:
        raise ValueError("Invalid recycle bin selection")
    marker="%s" if mysql else "?"
    references=set()
    skipped=[]
    for item in items:
        if not isinstance(item,dict) or not isinstance(item.get("changed"),str):
            raise ValueError("Invalid recycle bin item")
        entity,ident=item.get("entity"),item.get("id")
        if entity=="document" and type(ident) is int and 0<ident<2**63:
            table,key="document_lifecycle","document_id"
        elif entity=="draft" and isinstance(ident,str) and str(uuid.UUID(ident))==ident:
            table,key="draft_lifecycle","draft_id"
        else:
            raise ValueError("Invalid recycle bin item")
        if (entity,ident) in references:
            raise ValueError("Duplicate recycle bin item")
        references.add((entity,ident))
        states = "('deleted','cancelled_bin')" if entity=="document" else "('deleted')"
        cur.execute(f"SELECT changed FROM {table} WHERE {key}={marker} AND state IN {states}",(ident,))
        if cur.fetchone()!=(item["changed"],):
            skipped.append({"entity":entity,"id":ident,"reason":"Item changed. Refresh the recycle bin.","code":"stale"})
            continue
        try:
            ref,event=lifecycle.transition(cur,mysql,user,{"entity":entity,"id":ident,
                "action":"purge" if command=="empty" else command})
        except workflow.Conflict as error:
            skipped_item={"entity":entity,"id":ident,"reason":str(error)}
            if isinstance(error,lifecycle.PurgeBlocked):
                skipped_item["code"]=error.code
            skipped.append(skipped_item)
        else:
            mark(cur,mysql,user,event,ref)
    changed=len(items)-len(skipped)
    if command=="empty":
        mark(cur,mysql,user,"recycle.empty",changed)
    return {"changed":changed,"skipped":skipped}


def save_account(c,mysql,user,doc,target,active,password):
    m = "%s" if mysql else "?"
    ident = doc.get("id")
    role = doc.get("role")
    if role is not None and role not in (identities.ADMIN,identities.CEO,identities.STANDARD):
        raise ValueError("Invalid role")
    c.execute(f"SELECT id FROM app_identities WHERE login_key={m}",(target.casefold(),))
    duplicate = c.fetchone()
    if doc.get("create") is True:
        if ident is not None or not password:
            raise ValueError("New account requires a password")
        if duplicate:
            raise workflow.Conflict("Username already exists")
        account_key = str(uuid.uuid4())
        c.execute(f"INSERT INTO app_users(username,password_hash,active) VALUES ({m},{m},{m})",
                  (account_key,auth.password_hash(password),int(active)))
        ident = identities.add(c,mysql,account_key,target,role or identities.STANDARD)
        mark(c,mysql,user,"account.create",ident)
        return {"id":ident,"username":target}
    if doc.get("create") is not False:
        raise ValueError("Invalid account operation")
    ident = ident if ident is not None else duplicate[0] if duplicate else None
    if not isinstance(ident,str) or str(uuid.UUID(ident))!=ident:
        raise ValueError("Invalid account ID")
    if duplicate and duplicate[0]!=ident:
        raise workflow.Conflict("Username already exists")
    c.execute(f"SELECT i.account_key,i.username,i.role,u.active FROM app_identities i "
              f"JOIN app_users u ON i.account_key=u.username WHERE i.id={m}",(ident,))
    row = c.fetchone()
    if not row:
        raise ValueError("Account not found")
    account_key, previous, old_role, was_active = row
    role = role or old_role
    if ident==user["id"] and (not active or role!=old_role or password):
        raise ValueError("Keep your own administrator account active. Change your password from Profile.")
    c.execute(f"UPDATE app_identities SET username={m},login_key={m},role={m},"
              f"session_version=session_version+{m} WHERE id={m}",
              (target,target.casefold(),role,int(active!=bool(was_active) or role!=old_role),ident))
    c.execute(f"UPDATE app_users SET active={m} WHERE username={m}",(int(active),account_key))
    if password:
        c.execute(f"UPDATE app_users SET password_hash={m} WHERE username={m}",(auth.password_hash(password),account_key))
        mark(c,mysql,user,"account.password_reset",ident)
    if previous!=target:
        mark(c,mysql,user,"account.rename",ident)
    if role!=old_role:
        mark(c,mysql,user,"account.role_change",ident)
    if active!=bool(was_active):
        mark(c,mysql,user,"account.enable" if active else "account.suspend",ident)
    return {"id":ident,"username":target}
