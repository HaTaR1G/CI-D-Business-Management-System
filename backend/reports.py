"""Monthly accounting workbook. Read only, for Administrator and CEO."""
import io
import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import xlsxwriter

from . import management, pagination
from .excel_export import cents, number

BANGKOK = timezone(timedelta(hours=7))
MONTH = re.compile(r"(?:19|20|21)[0-9]{2}-(?:0[1-9]|1[0-2])")


def document_totals(doc):
    """Net and VAT of an issued document, rounded the same way as the editor."""
    base = Decimal(0)
    for item in doc.get("items", []):
        rate = number(item["sale"]) if item.get("sale") else number(item.get("material")) + number(item.get("labor"))
        base += cents(number(item.get("qty")) * rate)
    net = base - number(doc.get("discount"))
    return net, cents(net * number(doc.get("vat")) / 100)


def posted_day(stamp):
    return datetime.fromisoformat(stamp).astimezone(BANGKOK).date()


def sales_tax(cur, mysql, month):
    """Tax invoices dated in the month. A newer edition replaces the older ones in the totals."""
    kind = pagination.field(mysql, "d.payload", "docType")
    cur.execute(
        "SELECT d.id,d.payload,COALESCE(l.state,'active') FROM documents d "
        "LEFT JOIN document_lifecycle l ON l.document_id=d.id "
        f"WHERE {kind}='tax' AND COALESCE(l.state,'active') IN ('active','cancelled','cancelled_bin') ORDER BY d.id"
    )
    invoices = [(ident, json.loads(raw), state) for ident, raw, state in cur.fetchall()]

    def edition(doc, ident):
        return (doc.get("editionBase") or doc.get("quoteNo") or str(ident)).strip().casefold()

    latest = {edition(doc, ident): (ident, doc.get("quoteNo", ""))
              for ident, doc, state in invoices if state == "active"}
    rows = []
    for ident, doc, state in invoices:
        if not doc.get("date", "").startswith(month):
            continue
        current = latest.get(edition(doc, ident))
        if state != "active":
            status, counted = "cancelled", False
        elif current[0] != ident:
            status, counted = current[1], False
        else:
            status, counted = "active", True
        net, vat = document_totals(doc) if counted else (Decimal(0), Decimal(0))
        rows.append(dict(date=doc.get("date", ""), number=doc.get("quoteNo", ""), customer=doc.get("customer", ""),
                         taxId=doc.get("taxId", ""), branch=doc.get("branch", ""),
                         net=net, vat=vat, total=net + vat, status=status))
    rows.sort(key=lambda row: (row["date"], row["number"]))
    return rows


def ledger_rows(cur, mysql, month):
    name = pagination.field(mysql, "c.payload", "customer")
    projects = ("LEFT JOIN biz_projects p ON p.id=e.project_id LEFT JOIN customer_accounts a ON a.id=p.customer_id "
                "LEFT JOIN companies c ON c.name=a.company_key ")
    cur.execute(
        f"SELECT e.ref_code,p.name,{name},e.updated,e.due,e.amount,e.vat,COALESCE(paid.cash,0),COALESCE(paid.wht,0) "
        "FROM biz_entries e " + projects +
        "LEFT JOIN (SELECT invoice_id,SUM(amount) AS cash,SUM(vat) AS wht FROM biz_entries "
        "WHERE kind='payment' AND voided=0 GROUP BY invoice_id) paid ON paid.invoice_id=e.id "
        "WHERE e.kind='invoice' AND e.voided=0 ORDER BY e.due,e.ref_code"
    )
    today = datetime.now(BANGKOK).date()
    receivables = []
    for reference, project, customer, stamp, due, amount, vat, cash, wht in cur.fetchall():
        cash, wht = int(cash), int(wht)
        outstanding = amount + vat - cash - wht
        if outstanding <= 0:
            continue
        late = max(0, (today - date.fromisoformat(due)).days) if due else 0
        receivables.append(dict(reference=reference, project=project, customer=customer or "",
                                posted=posted_day(stamp).isoformat(), due=due, amount=amount, vat=vat,
                                cash=cash, wht=wht, outstanding=outstanding, late=late))
    cur.execute(
        f"SELECT e.updated,i.ref_code,p.name,{name},e.amount,e.vat,e.note FROM biz_entries e "
        "JOIN biz_entries i ON i.id=e.invoice_id " + projects +
        "WHERE e.kind='payment' AND e.voided=0 ORDER BY e.updated,e.id"
    )
    payments = [dict(posted=posted_day(stamp).isoformat(), reference=reference, project=project,
                     customer=customer or "", cash=cash, wht=wht, total=cash + wht, note=note)
                for stamp, reference, project, customer, cash, wht, note in cur.fetchall()
                if posted_day(stamp).isoformat().startswith(month)]
    return receivables, payments


def workbook(cur, mysql, month, language="th"):
    if not isinstance(month, str) or not MONTH.fullmatch(month):
        raise ValueError("Invalid month")
    english = language == "en"

    def tr(th, en):
        return en if english else th

    company = management.settings(cur)
    stream = io.BytesIO()
    with xlsxwriter.Workbook(stream, {"in_memory": True, "strings_to_formulas": False,
                                      "strings_to_urls": False}) as book:
        def style(**props):
            return book.add_format({"font_name": "Tahoma", "font_size": 10, "valign": "top", **props})

        title = style(bold=True, font_size=14)
        head = style(bold=True, bg_color="#FFE2C9", bottom=1, text_wrap=True, align="center")
        text = style(text_wrap=True)
        money = style(num_format="#,##0.00")
        total = style(num_format="#,##0.00", bold=True, top=1, bg_color="#FFE2C9")
        issuer = " · ".join(filter(None, [company["nameEn" if english else "nameTh"], company["taxId"]]))

        def sheet(name, heading, columns, rows, note=""):
            """columns: (key, label, width, kind) where kind is text, money or number."""
            page = book.add_worksheet(name)
            end = len(columns) - 1
            page.set_paper(9)
            page.set_landscape()
            page.fit_to_pages(1, 0)
            page.set_margins(.3, .3, .5, .5)
            page.merge_range(0, 0, 0, end, heading, title)
            page.merge_range(1, 0, 1, end, issuer, text)
            if note:
                page.merge_range(2, 0, 2, end, note, text)
                page.set_row(2, 28)
            for col, (_, label, width, _) in enumerate(columns):
                page.set_column(col, col, width)
                page.write_string(3, col, label, head)
            page.repeat_rows(3)
            page.freeze_panes(4, 0)
            for index, row in enumerate(rows, 4):
                for col, (key, _, _, kind) in enumerate(columns):
                    value = row[key]
                    if kind == "money":
                        page.write_number(index, col, float(value), money)
                    elif kind == "number":
                        page.write_number(index, col, value, text)
                    else:
                        page.write_string(index, col, str(value or ""), text)
            last = 4 + len(rows)
            page.write_string(last, 0, tr("รวม", "Total"), total)
            for col, (key, _, _, kind) in enumerate(columns):
                if kind == "money":
                    letter = chr(ord("A") + col)
                    result = float(sum(row[key] for row in rows))
                    formula = f"=SUM({letter}5:{letter}{last})" if rows else "=0"
                    page.write_formula(last, col, formula, total, result)
            page.set_footer("&R&P / &N")

        states = {"active": tr("ใช้งาน", "Active"), "cancelled": tr("ยกเลิก", "Cancelled")}
        invoices = sales_tax(cur, mysql, month)
        for row in invoices:
            row["status"] = states.get(row["status"]) or tr("แทนที่ด้วย ", "Replaced by ") + row["status"]
        sheet(tr("ภาษีขาย", "Sales tax"), tr("รายงานภาษีขาย เดือน ", "Sales tax report ") + month, [
            ("date", tr("วันที่", "Date"), 12, "text"), ("number", tr("เลขที่ใบกำกับภาษี", "Tax invoice no."), 20, "text"),
            ("customer", tr("ชื่อผู้ซื้อ", "Customer"), 34, "text"), ("taxId", tr("เลขผู้เสียภาษี", "Tax ID"), 18, "text"),
            ("branch", tr("สาขา", "Branch"), 16, "text"), ("net", tr("มูลค่าก่อนภาษี", "Value excl. VAT"), 15, "money"),
            ("vat", tr("ภาษีมูลค่าเพิ่ม", "VAT"), 13, "money"), ("total", tr("รวม", "Total"), 15, "money"),
            ("status", tr("สถานะ", "Status"), 22, "text")], invoices,
            tr("จากใบกำกับภาษีในคลังตามวันที่เอกสาร ฉบับยกเลิกและฉบับที่ถูกแทนที่ไม่นับยอด ตรวจกับฝ่ายบัญชีก่อนยื่นแบบ",
               "Issued tax invoices by document date. Cancelled and replaced editions are not counted. "
               "Confirm with your accountant before filing."))

        receivables, payments = ledger_rows(cur, mysql, month)
        for row in receivables:
            for key in ("amount", "vat", "cash", "wht", "outstanding"):
                row[key] = Decimal(row[key]) / 100
        for row in payments:
            for key in ("cash", "wht", "total"):
                row[key] = Decimal(row[key]) / 100
        sheet(tr("ลูกหนี้คงค้าง", "Outstanding"), tr("ลูกหนี้คงค้าง ณ วันที่ ", "Outstanding receivables as of ")
              + datetime.now(BANGKOK).date().isoformat(), [
            ("reference", tr("เลขอ้างอิง", "Reference"), 20, "text"), ("project", tr("โครงการ", "Project"), 28, "text"),
            ("customer", tr("ลูกค้า", "Customer"), 28, "text"), ("posted", tr("วันที่บันทึก", "Posted"), 12, "text"),
            ("due", tr("ครบกำหนด", "Due"), 12, "text"), ("late", tr("เกินกำหนด (วัน)", "Days overdue"), 10, "number"),
            ("amount", tr("ก่อน VAT", "Excl. VAT"), 14, "money"), ("vat", "VAT", 12, "money"),
            ("cash", tr("รับเงินแล้ว", "Received"), 14, "money"), ("wht", tr("ถูกหัก ณ ที่จ่าย", "Withholding"), 14, "money"),
            ("outstanding", tr("คงค้าง", "Outstanding"), 15, "money")], receivables)
        sheet(tr("รับชำระในเดือน", "Payments"), tr("รับชำระเดือน ", "Payments received ") + month, [
            ("posted", tr("วันที่บันทึก", "Posted"), 12, "text"), ("reference", tr("เลขอ้างอิง", "Reference"), 20, "text"),
            ("project", tr("โครงการ", "Project"), 28, "text"), ("customer", tr("ลูกค้า", "Customer"), 28, "text"),
            ("cash", tr("รับเงินจริง", "Cash received"), 15, "money"),
            ("wht", tr("ภาษีหัก ณ ที่จ่าย", "Withholding tax"), 15, "money"),
            ("total", tr("ตัดยอดลูกหนี้", "Settled"), 15, "money"), ("note", tr("หมายเหตุ", "Note"), 36, "text")], payments)
    return stream.getvalue()
