"""Monthly time records and gross wage estimates. Rates belong to a specific period."""
import calendar
import json
import re
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from . import employees, identities, pagination, workflow

TABLES = {
    "payroll_months": (
        "period CHAR(7) NOT NULL,employee_id CHAR(36) NOT NULL,attendance TEXT NOT NULL,"
        "revision INTEGER NOT NULL,wage_mode VARCHAR(16),rate_cents BIGINT,base_days INTEGER,"
        "PRIMARY KEY(period,employee_id),FOREIGN KEY(employee_id) REFERENCES employees(id)"
    ),
}

STATUSES = ("worked", "half", "absent", "leave", "paid_leave")
COLUMNS = "attendance,revision,wage_mode,rate_cents,base_days"
EMPTY = ("{}", 0, None, None, None)
BANGKOK = timezone(timedelta(hours=7))
MAX_DAY_ENTRIES = 500


def can_see_wages(user):
    """The one switch for reading and setting pay. The owner opened it to every account."""
    return user["role"] in (identities.ADMIN, identities.CEO, identities.STANDARD)


def period_days(period):
    if not isinstance(period, str) or not re.fullmatch(r"(20[0-9]{2})-(0[1-9]|1[0-2])", period):
        raise ValueError("Choose a valid payroll month from 2000 to 2099.")
    start = date.fromisoformat(period + "-01")
    return calendar.monthrange(start.year, start.month)[1]


def employee_id(value):
    if not isinstance(value, str) or len(value) != 36 or str(UUID(value)) != value:
        raise ValueError("Invalid employee ID.")
    return value


def today_in(period):
    today = datetime.now(BANGKOK).date()
    return today.day if today.strftime("%Y-%m") == period else None


def check_attendance(attendance, days):
    if not isinstance(attendance, dict) or len(attendance) > days:
        raise ValueError("Invalid attendance.")
    for day, status in attendance.items():
        if (not re.fullmatch(r"[1-9]|[12][0-9]|3[01]", day) or int(day) > days
                or status not in STATUSES):
            raise ValueError("Attendance must be within the selected month.")
    return attendance


def check_wage(entry, days):
    if entry is None:
        return EMPTY[2:]
    if not isinstance(entry, dict) or entry.keys() != {"mode", "rate", "baseDays"}:
        raise ValueError("Invalid wage settings.")
    mode, rate, base = entry["mode"], entry["rate"], entry["baseDays"]
    if mode not in ("daily", "monthly") or not isinstance(rate, str):
        raise ValueError("Select daily or monthly pay.")
    if not re.fullmatch(r"[0-9]{1,7}(\.[0-9]{1,2})?", rate):
        raise ValueError("Enter a wage with at most two decimal places.")
    whole, _, fraction = rate.partition(".")
    cents = int(whole) * 100 + int(fraction.ljust(2, "0"))
    if mode == "monthly":
        if type(base) is not int or not 1 <= base <= days:
            raise ValueError("Enter the base days for this payroll month.")
    elif base is not None:
        raise ValueError("Daily pay does not use base days.")
    return mode, cents, base


def summarize(row, days, wages, detailed=False):
    attendance, revision, mode, rate, base = row
    attendance = json.loads(attendance)
    counts = {status: 0 for status in STATUSES}
    for status in attendance.values():
        counts[status] += 1
    worked = counts["worked"] * 2 + counts["half"]
    payable = worked + counts["paid_leave"] * 2
    result = {"counts": counts, "workedDays": worked/2, "payDays": payable/2, "unrecorded": days-len(attendance),
              "attendance": attendance}
    if detailed:
        result["revision"] = revision
    if wages:
        amount = None
        over_base = mode == "monthly" and payable > 2 * base
        if mode and attendance and not over_base:
            divisor = 2 * base if mode == "monthly" else 2
            amount = (2 * rate * payable + divisor) // (2 * divisor)
        result.update(wage=None if not mode else {"mode": mode, "rateCents": rate, "baseDays": base},
                      amountCents=amount, overBase=over_base)
    return result


def records(rows):
    """Split joined rows into the person, the archive flag and the month record."""
    for ident, code, name, status, department, archived, *record in rows:
        person = {"id": ident, "code": code, "name": name, "status": status, "department": department}
        yield person, bool(archived), record if record[1] is not None else EMPTY


def totals(people, days, wages, today):
    """Summarize the whole period, independently of the search and page of the list."""
    result = {"employees": 0, "recorded": 0, "workedDays": 0, "leaveDays": 0, "absentDays": 0}
    if today:
        result.update(todayExpected=0, todayRecorded=0)
    if wages:
        result.update(amountCents=0, unpriced=0, overBase=0)
    for person, archived, record in people:
        active = not archived and person["status"] == "working"
        summary = summarize(record, days, wages)
        attendance = summary["attendance"]
        if not active and not attendance:
            continue
        result["employees"] += 1
        result["recorded"] += bool(attendance)
        result["workedDays"] += summary["workedDays"]
        result["leaveDays"] += summary["counts"]["leave"] + summary["counts"]["paid_leave"]
        result["absentDays"] += summary["counts"]["absent"]
        if today and active:
            result["todayExpected"] += 1
            result["todayRecorded"] += str(today) in attendance
        if wages:
            if summary["amountCents"] is not None:
                result["amountCents"] += summary["amountCents"]
            elif summary["overBase"]:
                result["overBase"] += 1
            elif attendance:
                result["unpriced"] += 1
    return result


def day_sheet(people, period, day, today):
    """Working employees, and anyone already recorded on that day, for one-screen entry."""
    items = []
    for person, archived, record in people:
        status = json.loads(record[0]).get(str(day), "")
        if status or (not archived and person["status"] == "working"):
            items.append({**person, "revision": record[1], "attendance": status})
    return {"month": period, "day": day, "today": today, "items": items}


def roster_query(mysql, wages):
    """Everyone with their month, leaving pay columns empty for those who may not see them."""
    marker = "%s" if mysql else "?"
    source = (employees.JOIN + f" LEFT JOIN payroll_months p ON p.employee_id=e.id AND p.period={marker} "
              "WHERE (COALESCE(d.archived,0)=0 OR p.employee_id IS NOT NULL)")
    wage_fields = "p.wage_mode,p.rate_cents,p.base_days" if wages else "NULL,NULL,NULL"
    fields = ("e.id,e.code,e.name,e.status,e.department,COALESCE(d.archived,0),"
              "p.attendance,p.revision," + wage_fields)
    return fields, source


def previous_wage(cur, marker, ident, period):
    cur.execute("SELECT period,wage_mode,rate_cents,base_days FROM payroll_months "
                f"WHERE employee_id={marker} AND period<{marker} AND wage_mode IS NOT NULL "
                "ORDER BY period DESC LIMIT 1", (ident, period))
    row = cur.fetchone()
    return None if not row else {"month": row[0], "mode": row[1], "rateCents": row[2], "baseDays": row[3]}


def get(cur, mysql, user, query):
    from urllib.parse import parse_qs

    args = parse_qs(query, max_num_fields=14)
    period = args.get("month", [""])[-1]
    days = period_days(period)
    wages = can_see_wages(user)
    marker = "%s" if mysql else "?"
    fields, source = roster_query(mysql, wages)
    if "employee" in args:
        ident = employee_id(args["employee"][-1])
        cur.execute(f"SELECT {fields} {source} AND e.id={marker}", (period, ident))
        row = cur.fetchone()
        if not row:
            raise ValueError("Employee is unavailable.")
        person, _, record = next(records([row]))
        item = {**person, **summarize(record, days, wages, True)}
        if wages:
            item["previousWage"] = previous_wage(cur, marker, ident, period)
        return item
    today = today_in(period)
    everyone = f"SELECT {fields} {source} ORDER BY e.code,e.id"
    if "day" in args:
        value = args["day"][-1]
        if not re.fullmatch(r"[1-9]|[12][0-9]|3[01]", value) or int(value) > days:
            raise ValueError("Choose a day within the selected month.")
        cur.execute(everyone, (period,))
        return day_sheet(records(cur.fetchall()), period, int(value), today)
    page = pagination.Page(query)
    rows, meta = page.read(cur, mysql, "SELECT " + fields, source, (period,),
                           ("e.code", "e.id"), ("e.code", "e.name"))
    items = [{**person, **summarize(record, days, wages)} for person, _, record in records(rows)]
    cur.execute(everyone, (period,))
    summary = totals(records(cur.fetchall()), days, wages, today)
    return {**meta, "items": items, "month": period, "days": days, "today": today, "totals": summary}


def load(cur, mysql, ident, period):
    """The employee being written and their stored month, if any."""
    marker = "%s" if mysql else "?"
    cur.execute(f"SELECT e.code,COALESCE(d.archived,0) {employees.JOIN} WHERE e.id={marker}", (ident,))
    employee = cur.fetchone()
    if not employee:
        raise ValueError("Employee is unavailable.")
    cur.execute(f"SELECT {COLUMNS} FROM payroll_months WHERE period={marker} AND employee_id={marker}",
                (period, ident))
    previous = cur.fetchone()
    if previous is None and employee[1]:
        raise ValueError("Archived employees can only edit previously recorded periods.")
    return employee[0], previous


def write(cur, mysql, period, ident, exists, values):
    marker = "%s" if mysql else "?"
    if exists:
        assignments = ",".join(f"{col}={marker}" for col in COLUMNS.split(","))
        cur.execute(f"UPDATE payroll_months SET {assignments} WHERE period={marker} AND employee_id={marker}",
                    (*values, period, ident))
    else:
        placeholders = ",".join([marker]*7)
        cur.execute(f"INSERT INTO payroll_months (period,employee_id,{COLUMNS}) VALUES ({placeholders})",
                    (period, ident, *values))


def stale(stored, sent, changed):
    """Accept the current revision, or a repeat of the request that produced it."""
    return stored not in (sent, sent+1) or (stored != sent and changed)


def references(label, codes, limit=128):
    """Name every changed employee within the audit reference column."""
    lines = []
    for code in codes:
        if lines and len(lines[-1]) + len(code) + 2 <= limit:
            lines[-1] += ", " + code
        else:
            lines.append(f"{label} · {code}")
    return lines


def save_day(cur, mysql, doc):
    """Record one day for many employees. Any stale record rejects the whole day."""
    if doc.keys() != {"month", "day", "entries"}:
        raise ValueError("Invalid attendance record.")
    period = doc["month"]
    days = period_days(period)
    day, entries = doc["day"], doc["entries"]
    if type(day) is not int or not 1 <= day <= days:
        raise ValueError("Choose a day within the selected month.")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_DAY_ENTRIES:
        raise ValueError("Invalid attendance record.")
    seen, pending = set(), []
    for entry in entries:
        if not isinstance(entry, dict) or entry.keys() != {"employee", "revision", "status"}:
            raise ValueError("Invalid attendance record.")
        ident = employee_id(entry["employee"])
        revision, status = entry["revision"], entry["status"]
        if ident in seen or type(revision) is not int or revision < 0 or status not in ("", *STATUSES):
            raise ValueError("Invalid attendance record.")
        seen.add(ident)
        code, previous = load(cur, mysql, ident, period)
        old = previous or EMPTY
        attendance = json.loads(old[0])
        changed = attendance.get(str(day), "") != status
        if stale(old[1], revision, changed):
            raise workflow.Conflict("This payroll record changed. Reload the month before saving.")
        if not changed:
            continue
        if status:
            attendance[str(day)] = status
        else:
            del attendance[str(day)]
        values = (json.dumps(attendance, separators=(",",":")), revision+1, *old[2:])
        pending.append((code, ident, previous is not None, values))
    for _, ident, exists, values in pending:
        write(cur, mysql, period, ident, exists, values)
    codes = [code for code, *_ in pending]
    events = tuple(("payroll.attendance", line) for line in references(f"{period}-{day:02}", codes))
    return {"saved": len(pending)}, events


def save(cur, mysql, user, doc):
    """Return the response and the (action, reference) pairs to record in the audit log."""
    if "entries" in doc:
        return save_day(cur, mysql, doc)
    keys = {"employee", "month", "revision", "attendance"}
    if not keys <= doc.keys() or doc.keys() - keys - {"wage"}:
        raise ValueError("Invalid attendance record.")
    wages = can_see_wages(user)
    if "wage" in doc and not wages:
        raise PermissionError()
    ident = employee_id(doc["employee"])
    period = doc["month"]
    days = period_days(period)
    revision = doc["revision"]
    if type(revision) is not int or revision < 0:
        raise ValueError("Invalid attendance revision.")
    attendance = check_attendance(doc["attendance"], days)
    code, previous = load(cur, mysql, ident, period)
    old = previous or EMPTY
    wage = check_wage(doc["wage"], days) if "wage" in doc else old[2:]
    attendance_changed = attendance != json.loads(old[0])
    wage_changed = tuple(wage) != tuple(old[2:])
    if stale(old[1], revision, attendance_changed or wage_changed):
        raise workflow.Conflict("This payroll record changed. Reload the month before saving.")
    if not attendance_changed and not wage_changed:
        return summarize(old, days, wages, True), ()
    updated = (json.dumps(attendance, separators=(",",":")), revision+1, *wage)
    write(cur, mysql, period, ident, previous is not None, updated)
    events = tuple((event, f"{code} · {period}")
                   for changed, event in ((attendance_changed,"payroll.attendance"),(wage_changed,"payroll.wage"))
                   if changed)
    return summarize(updated, days, wages, True), events
