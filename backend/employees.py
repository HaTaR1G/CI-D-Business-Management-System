"""Company directory, independent of application accounts."""
import re
import uuid

from . import lifecycle, pagination, workflow


STATUSES = ("working", "suspended", "resigned")
TABLES = {
    "employees": (
        "id CHAR(36) PRIMARY KEY,code VARCHAR(32) NOT NULL UNIQUE,name VARCHAR(160) NOT NULL,"
        "department VARCHAR(100) NOT NULL,status VARCHAR(16) NOT NULL,"
        "revision INTEGER NOT NULL,updated VARCHAR(32) NOT NULL"
    ),
}
DETAIL_TABLES = {
    "employee_details": (
        "employee_id CHAR(36) PRIMARY KEY,position_name VARCHAR(100) NOT NULL,"
        "archived BOOLEAN NOT NULL DEFAULT FALSE,FOREIGN KEY(employee_id) REFERENCES employees(id)"
    ),
}
COLUMNS = "id,code,name,department,status,revision,updated"
DETAIL_COLUMNS = "e."+COLUMNS.replace(",", ",e.")+",COALESCE(d.position_name,''),COALESCE(d.archived,0)"
JOIN = "FROM employees e LEFT JOIN employee_details d ON d.employee_id=e.id"


def directory(cur, mysql, page, manages=False):
    if page.state not in ("", "archived"):
        raise ValueError("Invalid employee view")
    if page.state and not manages:
        raise PermissionError()
    m = "%s" if mysql else "?"
    source = JOIN+f" WHERE COALESCE(d.archived,0)={m}"
    archive = (int(page.state=="archived"),)
    sort = page.order({"name": ("e.name", "e.id"), "updated": ("e.updated", "e.id")}, "name")
    rows, meta = page.read(cur, mysql, "SELECT "+DETAIL_COLUMNS, source, archive, sort,
                           ("e.code", "e.name", "d.position_name", "e.department"), "e.status", STATUSES)
    cur.execute("SELECT e.status,COUNT(*) "+source+" GROUP BY e.status",archive)
    # Count the entire selected directory, independently of the filtered page total.
    grouped = dict(cur.fetchall())
    counts = {status:grouped.get(status,0) for status in STATUSES}
    total = sum(grouped.values())
    return pagination.result([public(row,manages) for row in rows], meta) | {
        "counts":counts,"directoryTotal":total,"unknownStatusCount":total-sum(counts.values()),"canManage":manages}


def public(row, manages=True):
    item = dict(zip([*COLUMNS.split(","),"position","archived"], row))
    if manages:
        item["archived"] = bool(item["archived"])
        return item
    return {key:item[key] for key in ("id","revision","code","name","position","department","status")}


def save(cur, mysql, data):
    if data.get("action") in ("archive","restore"):
        return set_archived(cur,mysql,data)
    keys = {"id", "code", "name", "department", "status", "revision"}
    if not keys<=set(data) or set(data)-keys-{"position"}:
        raise ValueError("Invalid employee details")
    ident, code, name, department, status, revision = (data[key] for key in
        ("id", "code", "name", "department", "status", "revision"))
    position = data.get("position")
    if not all(isinstance(value, str) for value in (code, name, department, status)):
        raise ValueError("Invalid employee details")
    if "position" in data and (not isinstance(position,str) or len(position.strip())>100):
        raise ValueError("Invalid employee details")
    code, name, department = code.strip().upper(), name.strip(), department.strip()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{0,31}", code):
        raise ValueError("Invalid employee code")
    if not 1 <= len(name) <= 160 or len(department) > 100 or status not in STATUSES:
        raise ValueError("Invalid employee details")
    if type(revision) is not int or revision < 0:
        raise ValueError("Invalid employee revision")
    m = "%s" if mysql else "?"
    previous = None
    if ident is not None:
        if not isinstance(ident, str) or str(uuid.UUID(ident)) != ident:
            raise ValueError("Invalid employee ID")
        previous = current(cur,mysql,ident,revision)
        if previous["archived"]:
            raise workflow.Conflict("Restore this employee record before editing.")
    elif revision:
        raise ValueError("Invalid employee revision")

    cur.execute(f"SELECT id FROM employees WHERE code={m}", (code,))
    match = cur.fetchone()
    if match and match[0] != ident:
        raise workflow.Conflict("Employee code already exists")
    position = position.strip() if position is not None else (previous["position"] if previous else "")
    if previous and (code, name, department, status, position) == (
            previous["code"], previous["name"], previous["department"], previous["status"], previous["position"]):
        return previous, None, ""
    stamp = lifecycle.stamp()
    values = (code, name, department, status, revision+1, stamp)
    if previous:
        cur.execute(f"UPDATE employees SET code={m},name={m},department={m},status={m},revision={m},updated={m} WHERE id={m}",
                    (*values, ident))
        write_details(cur,mysql,ident,position,False)
        changed = status != previous["status"]
        return public((ident, *values, position,False)), (
            "employee.status_change" if changed else "employee.update"
        ), f'{code} · {previous["status"]} → {status}' if changed else code
    ident = str(uuid.uuid4())
    cur.execute(f"INSERT INTO employees ({COLUMNS}) VALUES ({','.join([m]*7)})", (ident, *values))
    write_details(cur,mysql,ident,position,False)
    return public((ident, *values,position,False)), "employee.create", code


def current(cur,mysql,ident,revision):
    if not isinstance(ident,str) or str(uuid.UUID(ident))!=ident or type(revision) is not int or revision<1:
        raise ValueError("Invalid employee revision")
    m="%s" if mysql else "?"
    cur.execute(f"SELECT {DETAIL_COLUMNS} {JOIN} WHERE e.id={m}",(ident,))
    row=cur.fetchone()
    if row is None or row[5]!=revision:
        raise workflow.Conflict("Employee record changed. Reload before saving.")
    return public(row)


def write_details(cur,mysql,ident,position,archived):
    m="%s" if mysql else "?"
    conflict=("ON DUPLICATE KEY UPDATE position_name=%s,archived=%s" if mysql
              else "ON CONFLICT(employee_id) DO UPDATE SET position_name=?,archived=?")
    cur.execute(f"INSERT INTO employee_details VALUES ({m},{m},{m}) "+conflict,
                (ident,position,int(archived),position,int(archived)))


def set_status(cur,mysql,data):
    if set(data)!={"id","revision","action","status"} or data["status"] not in STATUSES:
        raise ValueError("Invalid employee status")
    item=current(cur,mysql,data["id"],data["revision"])
    if item["archived"]:
        raise workflow.Conflict("Restore this employee record before editing.")
    status,previous=data["status"],item["status"]
    if status==previous:
        return {"ok":True},None,""
    m="%s" if mysql else "?"
    cur.execute(f"UPDATE employees SET status={m},revision={m},updated={m} WHERE id={m}",
                (status,item["revision"]+1,lifecycle.stamp(),item["id"]))
    return {"ok":True},"employee.status_change",f'{item["code"]} · {previous} → {status}'


def set_archived(cur,mysql,data):
    if set(data)!={"id","revision","action"}:
        raise ValueError("Invalid employee operation")
    item=current(cur,mysql,data["id"],data["revision"])
    archived=data["action"]=="archive"
    if item["archived"]==archived:
        return item,None,""
    stamp,revision=lifecycle.stamp(),item["revision"]+1
    m="%s" if mysql else "?"
    cur.execute(f"UPDATE employees SET revision={m},updated={m} WHERE id={m}",(revision,stamp,item["id"]))
    write_details(cur,mysql,item["id"],item["position"],archived)
    return {**item,"archived":archived,"revision":revision,"updated":stamp}, "employee."+data["action"],item["code"]
