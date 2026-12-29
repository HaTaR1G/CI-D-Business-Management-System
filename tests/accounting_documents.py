"""v6.1 receipt, purchase order, withholding tax and accounting report. Restored QA database only."""
import io
import json
import uuid
from pathlib import Path
from unittest.mock import patch

from backend import database, excel_export

ROOT = Path(__file__).resolve().parents[1]
VENDOR = "QA Steel Vendor"


def exercise(user, ceo, admin, other, get, post):
    assert database.CONFIG == database.HOME_DIR/"test.json"
    from openpyxl import load_workbook

    def document(page, kind, **fields):
        base = page.evaluate("()=>{const d=newDocument();delete d.issuerSnapshot;return d}")
        item = dict(name="QA work", unit="m", qty="2", material="", labor="", sale="50")
        return {**base, "docType": kind, "customer": "QA Accounting Client", "address": "QA Address",
                "date": "2031-03-10", "items": [item], **fields}

    def save(page, doc):
        response = post(page, "documents", doc)
        assert response.status == 201, (doc["docType"], response.status, response.text()[:200])
        return response.json()

    def business(page, action, status=200, **fields):
        response = post(page, "business", dict(action=action, requestId=str(uuid.uuid4()), **fields))
        assert response.status == status, (action, response.status, response.text()[:200])
        return response.json().get("id")

    def items(page, query):
        response = get(page, "business?filter="+query)
        assert response.ok, (query, response.status)
        return response.json()

    # Purchase orders carry purchase prices: the server refuses other roles on every route.
    order = document(ceo, "purchaseOrder", customer=VENDOR, recipient="ฝ่ายขาย")
    for path, body in (("documents", order), ("drafts", {"id": str(uuid.uuid4()), "revision": 0, "document": order}),
                       ("pdf", {"document": order, "language": "th", "orientation": "portrait", "internal": False}),
                       ("excel", {"document": order, "language": "th", "internal": False, "title": "x",
                                  "details": "", "footer": "", "issuer": ""})):
        for page in (user, other):
            assert post(page, path, body).status == 403, path
    before = get(user, "dashboard").json()
    customer = post(admin, "customers", {"action": "save", "profile": {"customer": VENDOR}})
    assert customer.ok, customer.text()
    saved = save(ceo, order)
    assert saved["quoteNo"].startswith("PO-2031-"), saved["quoteNo"]
    ident = saved["id"]
    stored = get(ceo, f"documents/{ident}").json()
    assert not stored.get("companyId") and not stored["reference"]
    assert not get(admin, "customers/"+customer.json()["id"]).json()["documents"]
    assert post(ceo, "documents", {**order, "companyId": customer.json()["id"]}).status == 400
    priced = {**order, "items": [{**order["items"][0], "material": "5"}]}
    assert post(ceo, "documents", priced).status == 400
    for page in (user, other):
        assert get(page, f"documents/{ident}").status == 404
        assert get(page, f"document-state/{ident}").status == 404
        assert ident not in [row["id"] for row in get(page, "documents").json()]
        assert not get(page, "documents?page=1&filter=purchaseOrder").json()["items"]
        assert ident not in [row["id"] for row in items(page, "tracking&q="+saved["quoteNo"])["items"]]
        assert "tracking" not in get(page, "find?q="+saved["quoteNo"]).json()
        assert ident not in [row["id"] for row in get(page, "dashboard").json()["recentDocuments"]]
        assert post(page, "lifecycle", {"entity": "document", "id": ident, "action": "delete"}).status == 403
        assert post(page, "documents", document(page, "quotation", sourceId=str(ident))).status == 403
    assert get(user, "dashboard").json()["documentCount"] == before["documentCount"]
    assert get(ceo, f"documents/{ident}").ok
    assert items(ceo, "tracking&q="+saved["quoteNo"])["items"][0]["id"] == ident
    project = business(user, "project", code="AC600", name="Accounting QA", progress=10)
    business(user, "link", 400, documentId=ident, projectId=project, revision=0)
    print("PASS purchase orders hidden from Standard in save, draft, export, list, search, dashboard, delete and links", flush=True)

    # Receipts are accounting documents: cancelled by managers, never deleted directly.
    receipt = save(user, document(user, "receipt", paymentMethod="โอนเงินเข้าบัญชีธนาคาร"))
    assert receipt["quoteNo"].startswith("RC-2031-")
    change = {"entity": "document", "id": receipt["id"], "action": "delete"}
    assert post(user, "lifecycle", change).status == 409
    assert post(user, "lifecycle", {**change, "action": "cancel", "reason": "no"}).status == 403
    assert post(ceo, "lifecycle", {**change, "action": "cancel", "reason": "QA"}).ok
    missing = document(user, "receipt", customer="")
    assert post(user, "pdf", {"document": missing, "language": "th", "orientation": "portrait", "internal": False}).status == 400

    # Withholding tax settles the receivable together with the cash.
    invoice = business(admin, "invoice", projectId=project, reference="AC600-1", amount="1000", vat="70", due="2030-01-01")
    business(user, "payment", 403, invoiceId=invoice, amount="1", wht="1", note="no")
    business(admin, "payment", 409, invoiceId=invoice, amount="1041", wht="30", note="excess")
    business(admin, "payment", 400, invoiceId=invoice, amount="10", wht="-1", note="bad")
    first = business(admin, "payment", invoiceId=invoice, amount="520", wht="15", note="half")
    row = items(ceo, "finance&state=open&customer="+project)["items"][0]
    assert row["outstanding"] == 53500 and row["vat"] == 7000 and row["wht"] is None, row
    business(ceo, "payment", invoiceId=invoice, amount="520", wht="15", note="rest")
    ledger = items(admin, "finance&customer="+project)
    assert ledger["finance"]["outstanding"] == 0, ledger["finance"]
    assert sorted(r["wht"] for r in ledger["items"] if r["kind"] == "payment") == [1500, 1500]
    assert all(r["vat"] is None for r in ledger["items"] if r["kind"] == "payment")
    business(admin, "void", id=first)
    assert items(admin, "finance&customer="+project)["finance"]["outstanding"] == 53500
    print("PASS receipt numbering and protection; withholding settles, validates, reverses and stays private", flush=True)

    # Monthly report: newest edition counts, cancelled invoices are listed with no amount.
    one = save(user, document(user, "tax", items=[{**order["items"][0], "qty": "2", "sale": "50"}]))
    two = save(user, document(user, "tax", items=[{**order["items"][0], "qty": "4", "sale": "50"}]))
    revision = save(user, document(user, "tax", archiveId=str(two["id"]), quoteNo=two["quoteNo"],
                                   items=[{**order["items"][0], "qty": "6", "sale": "50"}]))
    assert revision["quoteNo"] == two["quoteNo"]+"-R1"
    three = save(user, document(user, "tax", items=[{**order["items"][0], "qty": "10", "sale": "50"}]))
    assert post(ceo, "lifecycle", {"entity": "document", "id": three["id"], "action": "cancel", "reason": "QA"}).ok
    assert get(user, "report?month=2031-03").status == 403
    assert get(ceo, "report?month=2031-13").status == 400
    response = get(ceo, "report?month=2031-03")
    assert response.status == 200, response.text()[:200]
    book = load_workbook(io.BytesIO(response.body()), data_only=True)
    assert len(book.worksheets) == 3
    rows = {r[1]: r for r in book.worksheets[0].iter_rows(min_row=5, values_only=True) if r[1]}
    assert rows[one["quoteNo"]][5:8] == (100, 7, 107)
    assert rows[two["quoteNo"]][5:8] == (0, 0, 0) and two["quoteNo"]+"-R1" in rows[two["quoteNo"]][8]
    assert rows[revision["quoteNo"]][5:8] == (300, 21, 321)
    assert rows[three["quoteNo"]][5:8] == (0, 0, 0) and rows[three["quoteNo"]][8] == "ยกเลิก"
    total = [r for r in book.worksheets[0].iter_rows(values_only=True) if r[0] == "รวม"][0]
    assert total[5:8] == (400, 28, 428), total
    outstanding = {r[0]: r for r in book.worksheets[1].iter_rows(min_row=5, values_only=True) if r[0]}
    assert outstanding["AC600-1"][6:11] == (1000, 70, 520, 15, 535), outstanding["AC600-1"]
    today = ceo.evaluate("today")
    english = load_workbook(io.BytesIO(get(admin, f"report?month={today[:7]}&lang=en").body()), data_only=True)
    paid = [r for r in english.worksheets[2].iter_rows(min_row=5, values_only=True) if r[1] == "AC600-1"]
    assert len(paid) == 1 and paid[0][4:7] == (520, 15, 535), paid
    assert any(entry["action"] == "export.report" for entry in get(admin, "audit").json())
    print("PASS monthly workbook: editions, cancellation, totals, receivables, withholding, roles and audit", flush=True)

    # A configured bank account and terms follow the same rules in Excel as on the printed page.
    snapshot = json.dumps({"nameTh": "QA Co TH", "nameEn": "QA Co", "taxId": "", "address": "", "contact": "",
                           "email": "", "document": {"terms": "QA TERMS", "bank": "QA BANK"}})
    wanted = {"quotation": {"QA TERMS", "QA BANK", "QA VALIDITY"}, "receipt": {"QA TERMS", "QA CHEQUE"},
              "purchaseOrder": {"ผู้ขาย"}}
    for kind, present in wanted.items():
        doc = document(ceo, kind, issuerSnapshot=snapshot, validity="QA VALIDITY", paymentMethod="QA CHEQUE")
        content = excel_export.workbook({"document": doc, "language": "th", "internal": False, "title": kind,
                                         "details": "", "issuer": "", "footer": ""}, ROOT)
        cells = " ".join(str(c.value) for sheet in load_workbook(io.BytesIO(content)).worksheets
                         for row in sheet.iter_rows() for c in row if c.value is not None)
        assert all(text in cells for text in present), (kind, cells)
        absent = {"QA TERMS", "QA BANK", "QA VALIDITY"}-present
        assert not any(text in cells for text in absent), (kind, cells)
    print("PASS Excel footers for quotation, receipt and purchase order with bank and terms configured", flush=True)
    check_pages(user, ceo, admin, get, post, business, document, project)


def check_pages(user, ceo, admin, get, post, business, document, project):
    import os
    from playwright.sync_api import expect
    from openpyxl import load_workbook
    from pypdf import PdfReader
    from tests.visual import capture, check_icons
    os.environ["BOQ_QA_VISUAL"] = "build/qa610"
    for page in (user, ceo, admin):
        page.set_default_timeout(8000)

    def nav(page, view):
        page.locator(f"#sideNav [data-view={view}]").click()

    def fits(page):
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")

    assert not user.locator("#sideNav [data-view=purchaseOrder]").count()
    assert user.locator("#sideNav [data-view=receipt]").count() == 1
    assert user.evaluate("[...el('docType').options].find(o=>o.value==='purchaseOrder').disabled")

    vendor = business(ceo, "vendor", code="V600", name="QA Vendor Six", contact="074-000000")
    business(ceo, "material", code="M600", name="QA Duct Sheet", sell="80", buy="55.5", unit="sheet",
             minimum="10", vendorId=vendor)

    # Switching a priced quotation to a purchase order opens a new draft without prices or customer.
    nav(ceo, "quotation")
    ceo.evaluate("""()=>{replaceDocument({...newDocument(),customer:'Private Client',project:'QA Switch',
      items:[{...blank(),name:'Switched item',unit:'m',qty:'3',material:'10',labor:'5',sale:'99'}]})}""")
    ceo.evaluate("autosave()")
    nav(ceo, "purchaseOrder")
    expect(ceo.locator("#docType")).to_have_value("purchaseOrder")
    state = ceo.evaluate("data")
    assert state["customer"] == "" and state["recipient"] == "ฝ่ายขาย" and state["project"] == "QA Switch"
    assert [state["items"][0][k] for k in ("name", "qty", "material", "labor", "sale")] == ["Switched item", "3", "", "", ""]
    assert any(d["document"].get("customer") == "Private Client" for d in get(ceo, "drafts").json())
    # Looking at another type and coming back keeps both drafts as they were left.
    nav(ceo, "billing")
    expect(ceo.locator("#docType")).to_have_value("billing")
    assert ceo.evaluate("[data.customer,data.items[0].sale,data.items[0].material]") == ["Private Client", "99", "10"]
    nav(ceo, "purchaseOrder")
    expect(ceo.locator("#docType")).to_have_value("purchaseOrder")
    assert ceo.evaluate("data.customer===''&&!data.items[0].sale&&data.project==='QA Switch'")
    expect(ceo.locator("#vendorBar")).to_be_visible()
    expect(ceo.locator("#companyBar")).to_be_hidden()
    expect(ceo.locator("#rows [data-key=material]").first).to_be_hidden()
    expect(ceo.locator("#rows [data-key=sale]").first).to_be_visible()
    expect(ceo.locator("#subject")).to_be_hidden()
    expect(ceo.locator("#delivery")).to_be_visible()
    ceo.locator(f"#vendorList option[value='{vendor}']").wait_for(state="attached")
    ceo.locator("#vendorList").select_option(vendor)
    assert ceo.input_value("#customer") == "QA Vendor Six" and ceo.input_value("#contact") == "074-000000"
    ceo.locator("#rows [data-key=sale]").first.fill("55.5")
    fits(ceo)
    check_icons(ceo)
    capture(ceo, "purchase-order-editor")
    ceo.click("#preview")
    ceo.locator("#quote .quotation-sheet").first.wait_for()
    sheet = ceo.locator("#quote").inner_text()
    for text in ("ใบสั่งซื้อ", "PURCHASE ORDER", "ผู้สั่งซื้อ", "ผู้ขายรับใบสั่งซื้อ", "QA Vendor Six", "166.50", "178.16"):
        assert text in sheet, (text, sheet)
    for text in ("0000000000", "ยืนราคา", "ใบเสนอราคา"):
        assert text not in sheet, text
    capture(ceo, "purchase-order-preview")
    with ceo.expect_download() as download:
        ceo.click("#downloadExcel")
    cells = [str(c.value) for row in load_workbook(download.value.path().open("rb"), data_only=True).worksheets[0] for c in row]
    assert "178.16" in cells and not any("0000000000" in c for c in cells)
    pdf = post(ceo, "pdf", {"document": ceo.evaluate("data"), "language": "en", "orientation": "portrait", "internal": False})
    content = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.body())).pages)
    assert "purchase order" in content.lower() and "Ordered by" in content, content
    Path("build/qa610/purchase-order-en.pdf").write_bytes(pdf.body())
    ceo.click("#back")
    with ceo.expect_response(lambda r: r.url.endswith("/documents") and r.request.method == "POST") as issued:
        ceo.click("#storeDoc")
    assert issued.value.status == 201, issued.value.text()

    # Ordering from the stock list fills the vendor, shortage and purchase price.
    nav(ceo, "materials")
    row = ceo.locator(".biz-page tr[data-record]").filter(has_text="QA Duct Sheet")
    check_icons(ceo)
    row.locator("button[data-symbol=order]").click()
    expect(ceo.locator("#customer")).to_have_value("QA Vendor Six")
    item = ceo.evaluate("data.items.at(-1)")
    assert [item[k] for k in ("name", "qty", "sale")] == ["QA Duct Sheet", "10", "55.50"], item
    ceo.evaluate("autosave()")
    nav(ceo, "quotation")
    expect(ceo.locator("#docType")).to_have_value("quotation")
    assert ceo.evaluate("data.customer===''&&data.items.every(i=>!i.sale&&!i.material)")

    # Receipt preview and required fields.
    nav(user, "receipt")
    user.evaluate("""()=>{replaceDocument({...newDocument(),docType:'receipt',customer:'QA Payer',quoteNo:'RC-QA-1',
      paymentMethod:'เช็ค',items:[{...blank(),name:'Paid work',unit:'job',qty:'1',sale:'100'}]})}""")
    expect(user.locator("#paymentMethod")).to_be_visible()
    user.click("#preview")
    user.locator("#quote .quotation-sheet").first.wait_for()
    sheet = user.locator("#quote").inner_text()
    for text in ("ใบเสร็จรับเงิน", "RECEIPT", "ผู้รับเงิน", "ผู้จ่ายเงิน", "เช็ค", "107.00"):
        assert text in sheet, (text, sheet)
    assert "0000000000" not in sheet
    capture(user, "receipt-preview")
    user.click("#back")

    # Payment form with withholding tax and the report button.
    nav(admin, "finance")
    admin.locator(".biz-page tr[data-record]").first.wait_for()
    check_icons(admin)
    capture(admin, "finance-withholding")
    target = admin.locator(".biz-page tr[data-record]").filter(has_text="AC600-1").filter(has=admin.locator("[data-symbol=payment]"))
    target.locator("button[data-symbol=payment]").click()
    form = admin.locator(".biz-form[data-operation=payment]")
    form.locator("[name=wht]").fill("15")
    assert form.locator("[name=amount]").get_attribute("max") == "520"
    assert "30.00" in form.inner_text()
    capture(admin, "payment-form")
    form.locator("[name=amount]").fill("520")
    form.locator("[name=note]").fill("QA settled with withholding")
    form.locator("button[type=submit]").click()
    form.wait_for(state="detached")
    with admin.expect_download() as download:
        admin.locator(".biz-tools button").filter(has_text="ดาวน์โหลดรายงานบัญชี").click()
    assert download.value.suggested_filename.endswith(".xlsx")
    assert len(load_workbook(download.value.path().open("rb")).worksheets) == 3

    # English, dark and narrow screen.
    admin.locator("#languageSwitch summary").click()
    admin.locator("#languageSwitch [data-language=en]").click()
    admin.locator("#themeToggle").click()
    admin.set_viewport_size({"width": 390, "height": 844})
    for view in ("finance", "materials"):
        nav(admin, view)
        admin.locator(".biz-page tr[data-record]").first.wait_for()
        fits(admin)
        capture(admin, "narrow-dark-"+view)
    nav(admin, "purchaseOrder")
    expect(admin.locator("#docType")).to_have_value("purchaseOrder")
    assert "Vendor name" in admin.locator("label:has(#customer)").inner_text()
    fits(admin)
    capture(admin, "narrow-dark-order")
    nav(admin, "receipt")
    expect(admin.locator("#docType")).to_have_value("receipt")
    fits(admin)
    print("PASS purchase order, receipt, ordering, withholding form and report screens, TH/EN, dark and 390px", flush=True)


if __name__ == "__main__":
    import sys
    from tests import browser, restore_copy
    run = browser.exercise
    with patch.object(browser, "exercise", lambda: run(exercise)):
        restore_copy.check(Path(sys.argv[1]))
