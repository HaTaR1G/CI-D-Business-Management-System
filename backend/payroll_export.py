"""Printable attendance and pay sheets for one payroll month, as PDF source HTML or Excel.

Pay appears only when it is asked for, by an account allowed to see it. Each slip holds
one person, so it can be handed out without showing anyone else's pay.
"""
import base64
import binascii
import io
from datetime import datetime
from html import escape

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

from . import management, payroll

STATUS = {
    "worked": (("ทำงาน", "Worked"), ("✓", "✓"), "#e3f3e7"),
    "half": (("ครึ่งวัน", "Half day"), ("½", "½"), "#eef8f0"),
    "absent": (("ไม่ทำงาน", "Not worked"), ("✕", "✕"), "#fbe4e2"),
    "leave": (("ลาไม่รับค่าจ้าง", "Unpaid leave"), ("ล", "UL"), "#fdf1d6"),
    "paid_leave": (("ลามีค่าจ้าง", "Paid leave"), ("ลจ", "PL"), "#ffe9d8"),
}
THAI_MONTHS = ("มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม",
               "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม")
ENGLISH_MONTHS = ("January", "February", "March", "April", "May", "June", "July",
                  "August", "September", "October", "November", "December")
WEEKDAYS = (("จ.", "Mon"), ("อ.", "Tue"), ("พ.", "Wed"), ("พฤ.", "Thu"), ("ศ.", "Fri"),
            ("ส.", "Sat"), ("อา.", "Sun"))


def request(user, doc):
    """Check the request. Asking for pay without the right to see it is refused, not trimmed."""
    keys = {"month", "employee", "layout", "format", "language", "money"}
    if not isinstance(doc, dict) or doc.keys() != keys:
        raise ValueError("Invalid export request.")
    payroll.period_days(doc["month"])
    if (doc["layout"] not in ("slips", "team") or doc["format"] not in ("pdf", "xlsx")
            or doc["language"] not in ("th", "en") or type(doc["money"]) is not bool):
        raise ValueError("Invalid export request.")
    if doc["employee"] != "":
        payroll.employee_id(doc["employee"])
        if doc["layout"] == "team":
            raise ValueError("The team table covers every employee.")
    if doc["money"] and not payroll.can_see_wages(user):
        raise PermissionError()
    return doc


def collect(cur, mysql, user, doc):
    """Read the month once, under the caller's permissions."""
    job = request(user, doc)
    period, money = job["month"], job["money"]
    days = payroll.period_days(period)
    fields, source = payroll.roster_query(mysql, money)
    cur.execute(f"SELECT {fields} {source} ORDER BY e.code,e.id", (period,))
    people = []
    for person, archived, record in payroll.records(cur.fetchall()):
        summary = payroll.summarize(record, days, money)
        if job["employee"]:
            if person["id"] != job["employee"]:
                continue
        elif not summary["attendance"]:
            # A blank slip is waste paper; the team table still lists everyone at work.
            if job["layout"] == "slips" or archived or person["status"] != "working":
                continue
        people.append({**person, **summary})
    if not people:
        raise ValueError("No attendance to export for this month." if not job["employee"]
                         else "Employee is unavailable.")
    company = management.settings(cur)
    return {**job, "days": days, "people": people, "company": company}


def reference(job):
    """Audit text: what left the system, never any amount."""
    who = job["people"][0]["code"] if job["employee"] else "all"
    return f"{job['month']} · {who} · {job['layout']} {job['format']}" + (" · pay" if job["money"] else "")


def filename(job):
    who = job["people"][0]["code"] if job["employee"] else job["layout"]
    return f"payroll-{job['month']}-{who}"


def baht(cents):
    return f"{cents // 100:,}.{cents % 100:02}"


def words(job):
    index = 1 if job["language"] == "en" else 0

    def tr(th, en):
        return (th, en)[index]
    return tr, index


def month_name(job):
    year, month = map(int, job["month"].split("-"))
    if job["language"] == "en":
        return f"{ENGLISH_MONTHS[month-1]} {year}"
    return f"{THAI_MONTHS[month-1]} {year+543}"


def printed(job):
    now = datetime.now(payroll.BANGKOK)
    year = now.year if job["language"] == "en" else now.year + 543
    return f"{now.day:02}/{now.month:02}/{year} {now:%H:%M}"


def company_name(job):
    return job["company"]["nameEn" if job["language"] == "en" else "nameTh"]


def leave_days(person):
    return person["counts"]["paid_leave"], person["counts"]["leave"]


def pay(job, person):
    """(basis, calculation, amount) captions for one person; amount is None until it can be worked out."""
    tr, _ = words(job)
    wage = person["wage"]
    if not wage:
        return tr("ยังไม่ตั้งอัตราค่าจ้าง", "No wage rate set"), "", None
    rate, days = baht(wage["rateCents"]), f"{person['payDays']:g}"
    if wage["mode"] == "daily":
        basis = tr(f"รายวัน วันละ {rate} บาท", f"Daily, {rate} THB a day")
        formula = f"{rate} × {days}"
    else:
        base = wage["baseDays"]
        basis = tr(f"รายเดือน {rate} บาท · วันฐาน {base} วัน", f"Monthly, {rate} THB over {base} base days")
        formula = f"{rate} ÷ {base} × {days}"
    if person["overBase"]:
        return basis, tr("วันคิดค่าจ้างเกินวันฐาน รอตรวจสอบ", "Payable days exceed base days; to be checked"), None
    return basis, formula, person["amountCents"]


def caveat(job):
    tr, _ = words(job)
    return tr("ค่าจ้างเบื้องต้น ยังไม่หักภาษี ประกันสังคม เงินเบิกล่วงหน้า หรือรายการอื่น",
              "Estimated gross pay, before tax, social security, advances or other deductions.")


# ---------------------------------------------------------------- PDF

PAGE = """<!DOCTYPE html><html lang="{language}"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<style>
@page{{size:{size};margin:{margin}}}
*{{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}}
body{{margin:0;font:{font} 'Leelawadee UI',Tahoma,sans-serif;color:#22303c}}
header{{display:flex;justify-content:space-between;align-items:center;gap:12px;border-bottom:3px solid #df702f;padding-bottom:6px;margin-bottom:8px}}
header img{{max-height:42px;max-width:180px}}
header div{{text-align:right}}
h1{{font-size:14pt;margin:0}}
header p{{margin:0;color:#5d6b77}}
h2{{font-size:13pt;margin:4px 0 2px}}
table{{width:100%;border-collapse:collapse}}
th,td{{border:1px solid #c9ced3;padding:3px 5px}}
th{{background:#fbe6d6}}
.muted{{color:#5d6b77}}
.right{{text-align:right}}
.center{{text-align:center}}
{extra}</style><body>{body}</body></html>"""

SLIP_STYLE = """.slip{break-after:page}.slip:last-child{break-after:auto}
.facts{margin:6px 0}.facts td{width:16.66%;text-align:center}.facts b{display:block;font-size:16pt}
.calendar{table-layout:fixed;margin-top:6px}.calendar td{height:40px;vertical-align:top;text-align:center}
.calendar td b{display:block;text-align:left}
.pay{margin-top:8px}.pay th{text-align:left;width:32%}.pay .amount{font-size:18pt;font-weight:700}
.sign{display:flex;justify-content:space-around;margin-top:38px}.sign p{width:40%;text-align:center;border-top:1px solid #22303c;padding-top:4px;margin:0}
"""

TEAM_STYLE = """table{table-layout:fixed}thead{display:table-header-group}tr{break-inside:avoid}
th,td{padding:1px;line-height:1.2;text-align:center;overflow-wrap:anywhere}td.name{text-align:left;padding-inline:4px}
td.money{text-align:right;padding-inline:3px}tfoot td{font-weight:700;background:#f3f4f5}
.legend{margin-top:6px}.legend span{display:inline-block;margin-right:12px}
.legend i{font-style:normal;display:inline-block;min-width:20px;text-align:center;border:1px solid #c9ced3;margin-right:3px}
"""


def logo_source(job, default_logo):
    stored = job["company"].get("logo")
    if stored:
        try:
            kind, data = stored.split(",", 1)
            base64.b64decode(data, validate=True)
            if kind in ("data:image/png;base64", "data:image/jpeg;base64"):
                return stored
        except (ValueError, binascii.Error):
            pass
    return "data:image/png;base64," + base64.b64encode(default_logo).decode()


def heading(job, title, default_logo):
    tr, _ = words(job)
    return (f'<header><img src="{logo_source(job, default_logo)}" alt=""><div><h1>{escape(title)}</h1>'
            f'<p>{escape(company_name(job))}</p>'
            f'<p>{escape(tr("งวด ", "Month "))}{month_name(job)} · {tr("พิมพ์เมื่อ", "Printed")} {printed(job)}</p>'
            "</div></header>")


def calendar_table(job, person):
    tr, index = words(job)
    year, month = map(int, job["month"].split("-"))
    cells = [""] * datetime(year, month, 1).weekday()
    for day in range(1, job["days"]+1):
        status = person["attendance"].get(str(day))
        label, colour = ((STATUS[status][0][index], STATUS[status][2]) if status else ("–", "#fff"))
        cells.append(f'<td style="background:{colour}"><b>{day}</b>{escape(label)}</td>')
    cells += [""] * (-len(cells) % 7)
    rows = "".join("<tr>" + "".join(cell or "<td></td>" for cell in cells[i:i+7]) + "</tr>"
                   for i in range(0, len(cells), 7))
    head = "".join(f"<th>{names[index]}</th>" for names in WEEKDAYS)
    return f'<table class="calendar"><tr>{head}</tr>{rows}</table>'


def slip(job, person, default_logo):
    tr, _ = words(job)
    title = (tr("ใบสรุปเวลาทำงานและค่าจ้าง", "Attendance and pay summary") if job["money"]
             else tr("ใบสรุปเวลาทำงาน", "Attendance summary"))
    paid_leave, unpaid_leave = leave_days(person)
    facts = ((tr("วันทำงาน", "Days worked"), person["workedDays"]),
             (tr("วันคิดค่าจ้าง", "Payable days"), person["payDays"]),
             (tr("ลามีค่าจ้าง", "Paid leave"), paid_leave),
             (tr("ลาไม่รับค่าจ้าง", "Unpaid leave"), unpaid_leave),
             (tr("ไม่ทำงาน", "Not worked"), person["counts"]["absent"]),
             (tr("ยังไม่ลงเวลา", "Unrecorded"), person["unrecorded"]))
    body = heading(job, title, default_logo)
    body += (f'<h2>{escape(person["name"])}</h2><p class="muted" style="margin:0">'
             f'{tr("รหัส", "Code")} {escape(person["code"])}'
             + (f' · {tr("แผนก", "Department")} {escape(person["department"])}' if person["department"] else "")
             + "</p>")
    body += '<table class="facts"><tr>' + "".join(
        f"<td>{escape(label)}<b>{value:g}</b></td>" for label, value in facts) + "</tr></table>"
    if job["money"]:
        basis, formula, amount = pay(job, person)
        shown = "—" if amount is None else baht(amount) + tr(" บาท", " THB")
        body += (f'<table class="pay"><tr><th>{tr("อัตราค่าจ้าง", "Wage rate")}</th><td>{escape(basis)}</td></tr>'
                 + (f'<tr><th>{tr("วิธีคำนวณ", "Calculation")}</th><td>{escape(formula)}</td></tr>' if formula else "")
                 + f'<tr><th>{tr("ค่าจ้างที่ได้รับเบื้องต้น", "Estimated gross pay")}</th>'
                 f'<td class="amount">{escape(shown)}</td></tr></table>'
                 f'<p class="muted" style="margin:3px 0 0">{escape(caveat(job))}</p>')
    body += calendar_table(job, person)
    signers = ((tr("ผู้จ่ายค่าจ้าง / วันที่", "Paid by / date"), tr("พนักงานผู้รับ / วันที่", "Received by / date"))
               if job["money"] else (tr("หัวหน้างาน / วันที่", "Supervisor / date"), tr("พนักงาน / วันที่", "Employee / date")))
    body += '<div class="sign">' + "".join(f"<p>{escape(name)}</p>" for name in signers) + "</div>"
    return f'<section class="slip">{body}</section>'


def team_page(job, default_logo):
    tr, index = words(job)
    days, money = job["days"], job["money"]
    totals = [tr("ทำงาน", "Worked"), tr("คิดค่าจ้าง", "Payable"), tr("ลา", "Leave"), tr("ไม่ทำ", "Off")]
    # Millimetres across a landscape A4 page; the name column takes what is left.
    columns = [None] + [5.3]*days + [11]*len(totals) + ([22] if money else [])
    group = "".join("<col>" if width is None else f'<col style="width:{width}mm">' for width in columns)
    head = (f"<th>{tr('พนักงาน', 'Employee')}</th>" + "".join(f"<th>{day}</th>" for day in range(1, days+1))
            + "".join(f"<th>{escape(label)}</th>" for label in totals)
            + (f"<th>{tr('ค่าจ้าง (บาท)', 'Pay (THB)')}</th>" if money else ""))
    rows = []
    for person in job["people"]:
        cells = [f'<td class="name">{escape(person["name"])}<br><span class="muted">{escape(person["code"])}</span></td>']
        for day in range(1, days+1):
            status = person["attendance"].get(str(day))
            cells.append(f'<td style="background:{STATUS[status][2]}">{STATUS[status][1][index]}</td>'
                         if status else "<td></td>")
        leave = sum(leave_days(person))
        cells += [f"<td>{value:g}</td>" for value in
                  (person["workedDays"], person["payDays"], leave, person["counts"]["absent"])]
        if money:
            amount = person["amountCents"]
            cells.append(f'<td class="money">{"—" if amount is None else baht(amount)}</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    sums = [sum(person["workedDays"] for person in job["people"]),
            sum(person["payDays"] for person in job["people"]),
            sum(sum(leave_days(person)) for person in job["people"]),
            sum(person["counts"]["absent"] for person in job["people"])]
    foot = (f'<tr><td class="name" colspan="{days+1}">{tr("รวม", "Total")} {len(job["people"])} {tr("คน", "employees")}</td>'
            + "".join(f"<td>{value:g}</td>" for value in sums))
    if money:
        foot += f'<td class="money">{baht(sum(p["amountCents"] or 0 for p in job["people"]))}</td>'
    legend = "".join(f'<span><i style="background:{colour}">{symbol[index]}</i>{escape(names[index])}</span>'
                     for names, symbol, colour in STATUS.values())
    title = (tr("ตารางเวลาทำงานและค่าจ้าง", "Attendance and pay table") if money
             else tr("ตารางเวลาทำงาน", "Attendance table"))
    note = f'<p class="muted">{escape(caveat(job))}</p>' if money else ""
    # The total row sits in the body so that it prints once, after the last employee.
    return (heading(job, title, default_logo)
            + f"<table><colgroup>{group}</colgroup><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}"
            + foot.replace("<tr>", '<tr style="font-weight:700;background:#f3f4f5">', 1)
            + f'</tr></tbody></table><div class="legend">{legend}</div>{note}')


def html(job, default_logo):
    if job["layout"] == "team":
        return PAGE.format(language=job["language"], size="A4 landscape", margin="8mm", font="7.5pt",
                           extra=TEAM_STYLE, body=team_page(job, default_logo))
    return PAGE.format(language=job["language"], size="A4 portrait", margin="11mm", font="9.5pt", extra=SLIP_STYLE,
                       body="".join(slip(job, person, default_logo) for person in job["people"]))


# ---------------------------------------------------------------- Excel

def workbook(job):
    tr, index = words(job)
    stream = io.BytesIO()
    options = {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    with xlsxwriter.Workbook(stream, options) as book:
        def style(**props):
            return book.add_format({"font_name": "Tahoma", "font_size": 10, "valign": "vcenter", **props})

        styles = dict(
            title=style(bold=True, font_size=14, font_color="#963D11"), text=style(), wrap=style(text_wrap=True),
            head=style(bold=True, bg_color="#FFE2C9", border=1, align="center", text_wrap=True),
            cell=style(border=1), center=style(border=1, align="center"),
            number=style(border=1, align="center"), money=style(border=1, num_format="#,##0.00"),
            total=style(border=1, bold=True, bg_color="#F3F4F5", align="center"),
            total_money=style(border=1, bold=True, bg_color="#F3F4F5", num_format="#,##0.00"),
            amount=style(border=1, bold=True, font_size=14, num_format="#,##0.00"),
        )
        for status, (_, _, colour) in STATUS.items():
            styles[status] = style(border=1, align="center", bg_color=colour)
            styles["day_" + status] = style(border=1, align="center", valign="top", text_wrap=True, bg_color=colour)
        styles["day_"] = style(border=1, align="center", valign="top", text_wrap=True)
        if job["layout"] == "team":
            team_sheet(job, book, styles)
        else:
            used = set()
            for person in job["people"]:
                slip_sheet(job, book, styles, person, sheet_name(person["code"], used))
    return stream.getvalue()


def sheet_name(code, used):
    """Worksheet names are limited to 31 characters, ignore case and reject some punctuation."""
    base = "".join(" " if c in "[]:*?/\\" else c for c in code).strip(" '")[:27] or "employee"
    name, number = base, 1
    while name.casefold() in used or name.casefold() == "history":
        number += 1
        name = f"{base} {number}"
    used.add(name.casefold())
    return name


def page_setup(sheet, landscape, fit_height):
    sheet.set_paper(9)
    if landscape:
        sheet.set_landscape()
    sheet.fit_to_pages(1, fit_height)
    sheet.set_margins(.3, .3, .4, .4)
    sheet.hide_gridlines(2)


def status_counts(cells, index):
    """COUNTIF formulas for worked, payable, paid leave, unpaid leave and absent over a day range."""
    def count(status):
        return f'COUNTIF({cells},"{STATUS[status][1][index]}")'
    return (f"={count('worked')}+{count('half')}/2",
            f"={count('worked')}+{count('half')}/2+{count('paid_leave')}",
            f"={count('paid_leave')}", f"={count('leave')}", f"={count('absent')}")


def team_sheet(job, book, styles):
    tr, index = words(job)
    days, money, people = job["days"], job["money"], job["people"]
    sheet = book.add_worksheet(tr("ตารางเวลา", "Attendance"))
    labels = [tr("วันทำงาน", "Days worked"), tr("วันคิดค่าจ้าง", "Payable days"), tr("ลามีค่าจ้าง", "Paid leave"),
              tr("ลาไม่รับค่าจ้าง", "Unpaid leave"), tr("ไม่ทำงาน", "Not worked"), tr("ยังไม่ลงเวลา", "Unrecorded")]
    head = [tr("รหัส", "Code"), tr("ชื่อ", "Name"), tr("แผนก", "Department"), *map(str, range(1, days+1)), *labels]
    if money:
        head += [tr("อัตราค่าจ้าง", "Wage rate"), tr("ค่าจ้างเบื้องต้น (บาท)", "Estimated gross pay (THB)")]
    last = len(head) - 1
    sheet.merge_range(0, 0, 0, last, tr("ตารางเวลาทำงาน งวด ", "Attendance, ") + month_name(job), styles["title"])
    sheet.merge_range(1, 0, 1, last, f"{company_name(job)} · {tr('พิมพ์เมื่อ', 'Printed')} {printed(job)}", styles["text"])
    legend = " · ".join(f"{symbol[index]} = {names[index]}" for names, symbol, _ in STATUS.values())
    sheet.merge_range(2, 0, 2, last, legend, styles["text"])
    for column, label in enumerate(head):
        sheet.write_string(3, column, label, styles["head"])
    sheet.set_row(3, 28)
    sheet.set_column(0, 0, 11)
    sheet.set_column(1, 1, 34)
    sheet.set_column(2, 2, 13)
    sheet.set_column(3, 2+days, 3.6)
    sheet.set_column(3+days, 8+days, 10)
    if money:
        sheet.set_column(9+days, 9+days, 30)
        sheet.set_column(10+days, 10+days, 17)
    first_day, last_day = xl_col_to_name(3), xl_col_to_name(2+days)
    for row, person in enumerate(people, 4):
        sheet.write_string(row, 0, person["code"], styles["cell"])
        sheet.write_string(row, 1, person["name"], styles["cell"])
        sheet.write_string(row, 2, person["department"], styles["cell"])
        for day in range(1, days+1):
            status = person["attendance"].get(str(day))
            if status:
                sheet.write_string(row, 2+day, STATUS[status][1][index], styles[status])
            else:
                sheet.write_blank(row, 2+day, None, styles["center"])
        cells = f"{first_day}{row+1}:{last_day}{row+1}"
        paid_leave, unpaid_leave = leave_days(person)
        values = (person["workedDays"], person["payDays"], paid_leave, unpaid_leave, person["counts"]["absent"])
        for offset, (formula, value) in enumerate(zip(status_counts(cells, index), values)):
            sheet.write_formula(row, 3+days+offset, formula, styles["number"], value)
        sheet.write_formula(row, 8+days, f"={days}-COUNTA({cells})", styles["number"], person["unrecorded"])
        if money:
            basis, _, amount = pay(job, person)
            sheet.write_string(row, 9+days, basis, styles["cell"])
            if amount is None:
                sheet.write_string(row, 10+days, "—", styles["center"])
            else:
                sheet.write_number(row, 10+days, amount/100, styles["money"])
    total = 4 + len(people)
    sheet.merge_range(total, 0, total, 2+days, f"{tr('รวม', 'Total')} {len(people)} {tr('คน', 'employees')}", styles["total"])
    sums = [sum(p["workedDays"] for p in people), sum(p["payDays"] for p in people),
            *(sum(leave_days(p)[i] for p in people) for i in (0, 1)),
            sum(p["counts"]["absent"] for p in people), sum(p["unrecorded"] for p in people)]
    for offset, value in enumerate(sums):
        letter = xl_col_to_name(3+days+offset)
        sheet.write_formula(total, 3+days+offset, f"=SUM({letter}5:{letter}{total})", styles["total"], value)
    if money:
        letter = xl_col_to_name(10+days)
        sheet.write_blank(total, 9+days, None, styles["total"])
        sheet.write_formula(total, 10+days, f"=SUM({letter}5:{letter}{total})", styles["total_money"],
                            sum(p["amountCents"] or 0 for p in people)/100)
        sheet.merge_range(total+1, 0, total+1, last, caveat(job), styles["text"])
    sheet.freeze_panes(4, 2)
    sheet.repeat_rows(3)
    page_setup(sheet, True, 0)


def slip_sheet(job, book, styles, person, name):
    tr, index = words(job)
    sheet = book.add_worksheet(name)
    sheet.set_column(0, 6, 13)
    title = (tr("ใบสรุปเวลาทำงานและค่าจ้าง", "Attendance and pay summary") if job["money"]
             else tr("ใบสรุปเวลาทำงาน", "Attendance summary"))
    sheet.merge_range(0, 0, 0, 6, title, styles["title"])
    sheet.merge_range(1, 0, 1, 6, f"{company_name(job)} · {tr('งวด', 'Month')} {month_name(job)}", styles["text"])
    identity = f"{person['name']} · {tr('รหัส', 'Code')} {person['code']}"
    if person["department"]:
        identity += f" · {tr('แผนก', 'Department')} {person['department']}"
    sheet.merge_range(2, 0, 2, 6, identity, styles["wrap"])

    # Calendar first: the summary below counts its cells.
    year, month = map(int, job["month"].split("-"))
    for column, names in enumerate(WEEKDAYS):
        sheet.write_string(4, column, names[index], styles["head"])
    offset = datetime(year, month, 1).weekday()
    weeks = (offset + job["days"] + 6) // 7
    for cell in range(weeks*7):
        row, column = 5 + cell//7, cell % 7
        day = cell - offset + 1
        if not 1 <= day <= job["days"]:
            sheet.write_blank(row, column, None, styles["day_"])
            continue
        status = person["attendance"].get(str(day), "")
        symbol = STATUS[status][1][index] if status else "–"
        sheet.write_string(row, column, f"{day}\n{symbol}", styles["day_" + status])
    for week in range(weeks):
        sheet.set_row(5+week, 30)
    row = 5 + weeks
    legend = " · ".join(f"{symbol[index]} = {names[index]}" for names, symbol, _ in STATUS.values())
    sheet.merge_range(row, 0, row, 6, legend, styles["wrap"])

    paid_leave, unpaid_leave = leave_days(person)
    facts = ((tr("วันทำงาน", "Days worked"), person["workedDays"]), (tr("วันคิดค่าจ้าง", "Payable days"), person["payDays"]),
             (tr("ลามีค่าจ้าง", "Paid leave"), paid_leave), (tr("ลาไม่รับค่าจ้าง", "Unpaid leave"), unpaid_leave),
             (tr("ไม่ทำงาน", "Not worked"), person["counts"]["absent"]), (tr("ยังไม่ลงเวลา", "Unrecorded"), person["unrecorded"]))
    row += 2
    for label, value in facts:
        sheet.merge_range(row, 0, row, 2, label, styles["cell"])
        sheet.write_number(row, 3, value, styles["number"])
        row += 1
    if job["money"]:
        basis, formula, amount = pay(job, person)
        row += 1
        for label, value in ((tr("อัตราค่าจ้าง", "Wage rate"), basis), (tr("วิธีคำนวณ", "Calculation"), formula)):
            if value:
                sheet.merge_range(row, 0, row, 2, label, styles["cell"])
                sheet.merge_range(row, 3, row, 6, value, styles["cell"])
                row += 1
        sheet.merge_range(row, 0, row, 2, tr("ค่าจ้างที่ได้รับเบื้องต้น (บาท)", "Estimated gross pay (THB)"), styles["cell"])
        if amount is None:
            sheet.merge_range(row, 3, row, 6, "—", styles["cell"])
        else:
            sheet.merge_range(row, 3, row, 6, "", styles["amount"])
            sheet.write_number(row, 3, amount/100, styles["amount"])
        sheet.set_row(row, 24)
        row += 1
        sheet.merge_range(row, 0, row, 6, caveat(job), styles["wrap"])
        sheet.set_row(row, 28)
        row += 1
    row += 2
    signers = ((tr("ผู้จ่ายค่าจ้าง / วันที่", "Paid by / date"), tr("พนักงานผู้รับ / วันที่", "Received by / date"))
               if job["money"] else (tr("หัวหน้างาน / วันที่", "Supervisor / date"), tr("พนักงาน / วันที่", "Employee / date")))
    for column, signer in zip((0, 4), signers):
        sheet.merge_range(row, column, row, column+2, "____________________", styles["text"])
        sheet.merge_range(row+1, column, row+1, column+2, signer, styles["text"])
    page_setup(sheet, False, 1)
