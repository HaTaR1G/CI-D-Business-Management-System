"""Read models shared by the dashboard, alerts and project screens."""
from decimal import Decimal
from . import customers, employees, engineering_library, lifecycle, pagination
from .business import privileged, today, guid, execute

DOCS=("FROM documents d LEFT JOIN document_lifecycle l ON l.document_id=d.id "
      "LEFT JOIN biz_links x ON x.document_id=d.id LEFT JOIN biz_projects p ON p.id=x.project_id "
      "WHERE COALESCE(l.state,'active') IN ('active','cancelled')")
STATUS="CASE WHEN l.state='cancelled' THEN 'cancelled' WHEN l.approved_at IS NOT NULL THEN 'approved' ELSE 'pending' END"
# A payment row keeps the cash received in amount and the tax withheld by the customer in vat.
PAYMENTS=(" LEFT JOIN (SELECT invoice_id,SUM(amount+vat) AS paid FROM biz_entries "
          "WHERE voided=0 AND kind='payment' AND invoice_id IS NOT NULL GROUP BY invoice_id) payments "
          "ON payments.invoice_id=e.id ")
BALANCE="(e.amount+e.vat-COALESCE(payments.paid,0))"
LEDGER=("FROM biz_entries e JOIN app_identities a ON a.id=e.actor LEFT JOIN biz_projects p ON p.id=e.project_id "
        "LEFT JOIN biz_materials m ON m.id=e.material_id LEFT JOIN biz_entries i ON i.id=e.invoice_id ")
VISIBLE_DOCS=("FROM documents d LEFT JOIN document_lifecycle l ON l.document_id=d.id "
              "WHERE COALESCE(l.state,'active') IN ('active','cancelled')")
TOTALS=("SUM(CASE WHEN kind='invoice' THEN amount ELSE 0 END),"
        "SUM(CASE WHEN kind IN ('cost','issue') THEN amount ELSE 0 END),"
        "SUM(CASE WHEN kind='invoice' THEN amount+vat WHEN kind='payment' THEN -(amount+vat) ELSE 0 END),"
        "SUM(CASE WHEN kind='issue' AND amount IS NULL THEN 1 ELSE 0 END)")


def finance(row):
    revenue,cost,outstanding,missing=(int(value or 0) for value in row)
    return dict(revenue=revenue,cost=cost,profit=None if missing else revenue-cost,
                outstanding=outstanding,unpriced=missing)


def overview(c,mysql,user,alerts=False):
    day=today()
    execute(c,mysql,"SELECT COUNT(*),COUNT(CASE WHEN due<>'' AND due<? THEN 1 END),"
            "(SELECT COUNT(*) FROM biz_materials WHERE balance<=minimum) FROM biz_projects WHERE progress<100",(day,))
    active,late,low=c.fetchone()
    c.execute("SELECT COUNT(*),COUNT(CASE WHEN l.state='cancelled' THEN 1 END),"
              "COUNT(CASE WHEN l.state='active' AND l.approved_at IS NOT NULL THEN 1 END) "
              +VISIBLE_DOCS+lifecycle.scope(mysql,user))
    total,cancelled,approved=c.fetchone()
    pending=total-cancelled-approved
    result=dict(active=active,late=late,low=low,pending=pending,today=day)
    if privileged(user):
        execute(c,mysql,"SELECT COUNT(*) FROM biz_entries e"+PAYMENTS+
                "WHERE e.kind='invoice' AND e.voided=0 AND e.due<? AND "+BALANCE+">0",(day,))
        result["overdue"]=c.fetchone()[0]
        if not alerts:
            c.execute("SELECT "+TOTALS+" FROM biz_entries WHERE voided=0")
            result["finance"]=finance(c.fetchone())
    if not alerts:
        result["states"]=dict(pending=pending,approved=approved,cancelled=cancelled)
    return result


def directory(c,mysql,user,page):
    tab=page.filter
    admin=privileged(user)
    args=()
    marker="%s" if mysql else "?"
    state=page.state
    if tab=="projects":
        name=pagination.field(mysql,"c.payload","customer")
        columns=dict(id="p.id",code="p.code",name="p.name",customerId="p.customer_id",customer=name,
                     lead="p.lead_name",due="p.due",progress="p.progress",note="p.note",revision="p.revision",
                     docs="(SELECT COUNT(*) FROM biz_links x JOIN documents d ON d.id=x.document_id "
                          "LEFT JOIN document_lifecycle l ON l.document_id=x.document_id "
                          "WHERE x.project_id=p.id AND COALESCE(l.state,'active') IN ('active','cancelled')"
                          +lifecycle.scope(mysql,user)+")")
        source=("FROM biz_projects p LEFT JOIN customer_accounts a ON a.id=p.customer_id "
                "LEFT JOIN companies c ON c.name=a.company_key WHERE 1=1")
        if state in ("active","late"):
            source+=" AND p.progress<100"
            if state=="late":
                source+=" AND p.due<>'' AND p.due<"+marker
                args=(today(),)
        if state=="done":
            source+=" AND p.progress=100"
        search=("p.code","p.name","p.lead_name",name)
        order=("p.updated","p.id")
    elif tab=="vendors":
        columns={k:k for k in ("id","code","name","contact","note","revision")}
        source="FROM biz_vendors WHERE 1=1"
        search=("code","name","contact")
        order=("updated","id")
    elif tab=="materials":
        columns=dict(id="m.id",code="m.code",name="m.name",vendorId="m.vendor_id",vendor="v.name",
                     unit="m.unit",sell="m.sell",minimum="m.minimum",balance="m.balance",revision="m.revision")
        if admin:
            columns["buy"]="m.buy"
        source="FROM biz_materials m LEFT JOIN biz_vendors v ON v.id=m.vendor_id WHERE 1=1"
        if page.customer:
            source+=" AND m.id="+marker
            args=(guid(page.customer),)
        if state=="low":
            source+=" AND m.balance<=m.minimum"
        search=("m.code","m.name","v.name")
        order=("m.updated","m.id")
    elif tab=="prices":
        columns=dict(id="r.id",name="m.name",unit="m.unit",sell="r.sell",actor="a.username",at="r.updated")
        if admin:
            columns["buy"]="r.buy"
        source=("FROM biz_prices r JOIN biz_materials m ON m.id=r.material_id JOIN app_identities a ON a.id=r.actor "
                "WHERE r.material_id="+marker)
        args=(guid(page.customer),)
        search=("m.name","a.username")
        order=("r.updated","r.id")
    elif tab=="tracking":
        columns=dict(id="d.id",title="d.title",status=STATUS,projectId="p.id",project="p.name",
                     revision="COALESCE(x.revision,0)",approved="l.approved_at",
                     number=pagination.field(mysql,"d.payload","quoteNo"),issued=pagination.field(mysql,"d.payload","date"))
        source=DOCS+lifecycle.scope(mysql,user)
        if state in ("pending","approved","cancelled"):
            source+=" AND "+STATUS+"="+marker
            args=(state,)
        if page.customer:
            source+=" AND p.id="+marker
            args+= (guid(page.customer),)
        search=("d.title","p.code","p.name",columns["number"],"CAST(d.id AS CHAR)")
        order=("d.id",)
    elif tab in ("movements","finance"):
        columns=dict(id="e.id",kind="e.kind",project="p.name",projectId="e.project_id",material="m.name",
                     unit="m.unit",qty="e.qty",actor="a.username",at="e.updated",note="e.note",voided="e.voided")
        source=LEDGER+"WHERE 1=1"
        if tab=="movements":
            source+=" AND e.kind IN ('receive','issue')"
            search=("m.name","m.code","p.code","p.name","e.note")
        else:
            if not admin:
                raise PermissionError()
            source=LEDGER+PAYMENTS+"WHERE e.kind<>'receive'"
            columns.update(amount="e.amount",vat="CASE WHEN e.kind<>'payment' THEN e.vat END",
                           wht="CASE WHEN e.kind='payment' THEN e.vat END",
                           due="e.due",reference="COALESCE(e.ref_code,i.ref_code)",
                           documentId="e.document_id",outstanding="CASE WHEN e.kind='invoice' AND e.voided=0 THEN "+BALANCE+" END")
            if state in ("open","overdue"):
                source+=" AND e.kind='invoice' AND e.voided=0 AND "+BALANCE+">0"
                if state=="overdue":
                    source+=" AND e.due<"+marker
                    args=(today(),)
            search=("p.code","p.name","e.note","e.ref_code","i.ref_code","m.name")
        if page.customer:
            source+=" AND p.id="+marker
            args+=(guid(page.customer),)
        order=("e.updated","e.id")
    else:
        raise ValueError("Unknown view")
    rows,meta=page.read(c,mysql,"SELECT "+",".join(columns.values()),source,args,order,search)
    if tab=="finance":
        # Scope totals to the chosen project, independently of page, status and text search.
        sql="SELECT "+TOTALS+" FROM biz_entries WHERE voided=0"
        if page.customer:
            execute(c,mysql,sql+" AND project_id=?",(guid(page.customer),))
        else:
            c.execute(sql)
        meta["finance"]=finance(c.fetchone())
    items=[{k:int(v) if isinstance(v,Decimal) else v for k,v in zip(columns,row)} for row in rows]
    if tab=="projects" and admin and rows:
        ids=tuple(item["id"] for item in items)
        execute(c,mysql,"SELECT project_id,"+TOTALS+" FROM biz_entries WHERE voided=0 AND project_id IN ("+
                ",".join(["?"]*len(ids))+") GROUP BY project_id",ids)
        totals={row[0]:finance(row[1:]) for row in c.fetchall()}
        for item in items:
            item["finance"]=totals.get(item["id"],finance([0]*4))
    return pagination.result(items,meta)


def find(c,mysql,user,page,drafts):
    if not 2<=len(page.search)<=120:
        raise ValueError("Enter 2–120 characters")
    needle=pagination.term(page.search)
    results={}
    def match(kind,fields,source,args=(),search=None):
        cols=search or fields
        sql="SELECT "+",".join(fields)+" "+source+" AND ("+" OR ".join(
            "LOWER("+field+") LIKE ? ESCAPE '!'" for field in cols)+") ORDER BY 1 DESC LIMIT 5"
        execute(c,mysql,sql,(*args,*([needle]*len(cols))))
        rows=c.fetchall()
        if rows:
            results[kind]=rows
    match("tracking",("d.id","d.title"),DOCS+lifecycle.scope(mysql,user),search=("d.title","CAST(d.id AS CHAR)",pagination.field(mysql,"d.payload","quoteNo")))
    customer=pagination.field(mysql,"c.payload","customer")
    match("customers",("a.id",customer),customers.DIRECTORY_SOURCE,search=(customer,*[pagination.field(mysql,"c.payload",k) for k in ("branch","taxId","vendor","contact")]))
    match("employees",("e.code","e.name"),employees.JOIN+" WHERE COALESCE(d.archived,0)=0",search=("e.code","e.name","e.department","d.position_name"))
    match("area",("name","category"),f"FROM engineering_library WHERE (owner_id=? OR shared=1) AND {engineering_library.PRESENT}",(user["id"],))
    source,params=drafts
    match("drafts",("d.id",*[pagination.field(mysql,"d.payload",k) for k in ("project","customer","quoteNo")]),source,params)
    for key in ("projects","materials","vendors"):
        match(key,("code","name"),"FROM biz_"+key+" WHERE 1=1")
    return results
