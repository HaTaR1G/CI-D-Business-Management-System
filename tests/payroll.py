"""Payroll HTTP and browser checks on the isolated restored database."""
from playwright.sync_api import expect

from backend.payroll import references


def exercise(user, ceo, admin, get, post):
    code = "QA-PAYROLL"
    created = post(admin,"employees",dict(action="create",id=None,revision=0,code=code,
                   name="Payroll QA",department="QA",status="working"))
    assert created.ok
    employee = created.json()["id"]
    month = "2028-02"
    path = f"payroll?month={month}&employee={employee}"
    daily = dict(mode="daily",rate="350.01",baseDays=None)
    monthly = dict(mode="monthly",rate="30000",baseDays=25)
    assert get(user,"payroll?month=2028-13").status == 400
    assert get(user,"payroll?month=2028-02&employee=invalid").status == 400
    assert "wage" not in get(user,path).json()
    assert get(admin,path).json()["unrecorded"] == 29

    entry = dict(employee=employee,month=month,revision=0,
                 attendance={"1":"worked","2":"half","3":"paid_leave","4":"leave","5":"absent","29":"worked"})
    assert post(user,"payroll",{**entry,"wage":daily}).status == 403
    assert post(user,"payroll",{**entry,"attendance":{"30":"worked"}}).status == 400
    assert post(user,"payroll",{**entry,"attendance":{"1":"unknown"}}).status == 400
    assert post(user,"payroll",{**entry,"month":"2027-02"}).status == 400
    saved = post(user,"payroll",entry).json()
    assert saved["workedDays"] == 2.5 and saved["payDays"] == 3.5 and saved["revision"] == 1
    assert saved["unrecorded"] == 23 and saved["counts"]["absent"] == 1
    assert "wage" not in saved and "amountCents" not in saved
    assert post(user,"payroll",entry).json() == saved
    changes = {**entry,"attendance":{"1":"half"}}
    assert post(ceo,"payroll",changes).status == 409

    priced = {**entry,"revision":1,"wage":daily}
    day_result = post(ceo,"payroll",priced)
    assert day_result.ok and day_result.json()["amountCents"] == 122504
    assert post(ceo,"payroll",priced).json() == day_result.json()
    priced.update(revision=2,wage=monthly)
    result = post(admin,"payroll",priced)
    assert result.ok and result.json()["amountCents"] == 420000
    assert post(admin,"payroll",{**priced,"revision":3,"wage":{**monthly,"baseDays":30}}).status == 400

    private = get(user,f"payroll?month={month}&q={code}").json()["items"][0]
    assert private["workedDays"] == 2.5 and "wage" not in private and "amountCents" not in private
    assert get(admin,path.replace(month,"2028-03")).json()["amountCents"] is None
    entries = get(admin,"audit").json()
    assert sum(e["action"]=="payroll.attendance" and e["reference"].startswith(code) for e in entries) == 1
    assert sum(e["action"]=="payroll.wage" and e["reference"].startswith(code) for e in entries) == 2
    assert not any("30000" in e["reference"] for e in entries if e["action"].startswith("payroll."))

    team_month = "2028-03"
    second = post(admin,"employees",dict(action="create",id=None,revision=0,code=code+"-B",
                  name="Payroll QA second",department="QA",status="working"))
    assert second.ok
    other = second.json()["id"]

    def sheet(page, day, period=team_month):
        items = get(page,f"payroll?month={period}&day={day}").json()["items"]
        return {item["id"]:item for item in items}

    def batch(page, day, *entries):
        rows = [dict(employee=a,revision=b,status=c) for a,b,c in entries]
        return post(page,"payroll",dict(month=team_month,day=day,entries=rows))

    assert get(user,f"payroll?month={month}&day=30").status == 400
    assert get(user,f"payroll?month={month}&day=0").status == 400
    assert sheet(user,1,month)[employee]["attendance"] == "worked"
    assert "rateCents" not in get(user,f"payroll?month={month}&day=1").text()
    assert batch(user,5).status == 400
    assert batch(user,5,(employee,0,"unknown")).status == 400
    assert batch(user,5,(employee,0,"worked"),(employee,0,"half")).status == 400
    assert batch(user,32,(employee,0,"worked")).status == 400
    first = batch(user,5,(employee,0,"worked"),(other,0,"leave"))
    assert first.ok and first.json() == {"saved":2}
    assert batch(user,5,(employee,0,"worked"),(other,0,"leave")).json() == {"saved":0}
    # One stale record rejects the whole day, including the entries that were current.
    assert batch(ceo,5,(other,1,"worked"),(employee,0,"half")).status == 409
    assert sheet(user,5)[other]["attendance"] == "leave" and sheet(user,5)[other]["revision"] == 1
    assert batch(user,5,(other,1,"")).json() == {"saved":1}
    assert sheet(user,5)[other]["attendance"] == "" and sheet(user,5)[other]["revision"] == 2
    lines = [e["reference"] for e in get(admin,"audit").json()
             if e["action"]=="payroll.attendance" and e["reference"].startswith("2028-03-05")]
    assert sorted(lines) == sorted([f"2028-03-05 · {code}, {code}-B",f"2028-03-05 · {code}-B"]), lines
    split = references("2028-03-05",[f"EMPLOYEE-{n:03}" for n in range(30)])
    assert len(split) > 1 and all(len(line)<=128 for line in split)
    assert sum(line.count("EMPLOYEE-") for line in split) == 30

    # A team save keeps the wage, which a later month can offer to reuse.
    march = f"payroll?month={team_month}&employee={employee}"
    stored = get(admin,march).json()
    assert post(admin,"payroll",dict(employee=employee,month=team_month,revision=stored["revision"],
                attendance=stored["attendance"],wage=daily)).ok
    revision = stored["revision"]+1
    assert batch(user,6,(employee,revision,"half")).ok
    after = get(admin,march).json()
    assert after["wage"]["rateCents"] == 35001 and after["amountCents"] == 52502
    offered = get(admin,march.replace(team_month,"2028-04")).json()
    assert offered["wage"] is None and offered["previousWage"] == dict(month=team_month,mode="daily",rateCents=35001,baseDays=None)
    assert "previousWage" not in get(user,march.replace(team_month,"2028-04")).json()
    money = get(ceo,f"payroll?month={team_month}&q={code}").json()["totals"]
    assert money["amountCents"] == 52502 and money["workedDays"] == 1.5 and money["recorded"] == 1
    plain = get(user,f"payroll?month={team_month}&q={code}").json()["totals"]
    assert not {"amountCents","unpriced","overBase"} & plain.keys() and plain["workedDays"] == 1.5

    def open_month(page):
        page.locator("[data-view=payroll]").click()
        content = page.locator("[data-page=payroll]")
        content.locator("input[type=month]").fill(month)
        content.locator("input[type=search]").fill(code)
        row = content.locator(f'[data-payroll-employee="{code}"]')
        expect(row).to_be_visible()
        row.locator("button").click()
        dialog = page.locator(".payroll-dialog")
        expect(dialog.locator(".payroll-grid .payroll-day")).to_have_count(29)
        return dialog

    dialog = open_month(user)
    expect(dialog.locator(".payroll-rates")).to_have_count(0)
    dialog.locator('.payroll-palette .payroll-chip[data-attendance="half"]').click()
    dialog.locator('.payroll-day[data-day="6"]').click()
    dialog.locator(".language-switch summary").click()
    dialog.locator('.language-switch [data-language="en"]').click()
    expect(dialog.locator('.payroll-day[data-day="6"]')).to_have_attribute("data-attendance","half")
    assert "Half day" in dialog.locator('.payroll-day[data-day="6"]').get_attribute("aria-label")
    # Keyboard entry, then pressing the same status again clears the day.
    seventh = dialog.locator('.payroll-day[data-day="7"]')
    seventh.press("1")
    expect(seventh).to_have_attribute("data-attendance","worked")
    seventh.press("0")
    expect(seventh).to_have_attribute("data-attendance","")
    # A Thai keyboard layout reports a letter for the digit key.
    seventh.dispatch_event("keydown",{"key":"/","code":"Digit2"})
    expect(seventh).to_have_attribute("data-attendance","half")
    seventh.press("Delete")
    expect(seventh).to_have_attribute("data-attendance","")
    seventh.click()
    seventh.click()
    expect(seventh).to_have_attribute("data-attendance","")
    dialog.get_by_role("button",name="Save month").click()
    expect(dialog).to_have_count(0)
    assert get(ceo,path).json()["amountCents"] == 480000
    user.locator("#languageSwitch summary").click()
    user.locator('#languageSwitch [data-language="th"]').click()

    dialog = open_month(admin)
    expect(dialog.locator(".payroll-rates select")).to_have_value("monthly")
    assert dialog.locator(".payroll-rates input").first.input_value() == "30000.00"
    expect(dialog.locator(".payroll-estimate strong")).to_have_text("4,800.00")
    dialog.locator("header button[autofocus]").click()
    expect(dialog).to_have_count(0)

    content = admin.locator("[data-page=payroll]")
    content.locator("input[type=month]").fill("2028-04")
    expect(content.locator(".payroll-period")).to_contain_text("เมษายน")
    content.locator(f'[data-payroll-employee="{code}"] button').click()
    dialog = admin.locator(".payroll-dialog")
    dialog.locator(".payroll-reuse").click()
    expect(dialog.locator(".payroll-rates select")).to_have_value("daily")
    assert dialog.locator(".payroll-rates input").first.input_value() == "350.01"
    dialog.locator("header button[autofocus]").click()
    expect(dialog).to_have_count(0)

    content.locator("input[type=month]").fill(team_month)
    content.locator(".payroll-toolbar button.primary").click()
    dialog = admin.locator(".payroll-team-dialog")
    dialog.locator("input[type=date]").fill(team_month+"-12")
    member = dialog.locator(f'[data-payroll-member="{code}"]')
    expect(member).to_be_visible()
    save = dialog.get_by_role("button",name="บันทึกวันนี้")
    expect(save).to_be_disabled()
    dialog.locator("input[type=search]").fill(code)
    dialog.get_by_role("button",name="ทำงานทุกคนที่ยังว่าง (ตามที่แสดง)").click()
    dialog.locator(f'[data-payroll-member="{code}-B"] .payroll-chip[data-attendance="paid_leave"]').click()
    save.click()
    expect(dialog).to_have_count(0)
    saved_day = sheet(admin,12)
    assert saved_day[employee]["attendance"] == "worked" and saved_day[other]["attendance"] == "paid_leave"
    admin.set_viewport_size({"width":390,"height":800})
    assert admin.evaluate("document.documentElement.scrollWidth<=innerWidth")
    content.locator(f'[data-payroll-employee="{code}"] button').click()
    expect(admin.locator(".payroll-dialog .payroll-day")).to_have_count(31)
    assert admin.locator(".payroll-dialog").evaluate("node=>node.scrollWidth<=node.clientWidth")
    admin.locator(".payroll-dialog header button[autofocus]").click()
    admin.set_viewport_size({"width":1366,"height":860})
    print("PASS payroll on MySQL: leap-month calendar, wages and rounding, private rates, conflicts, duplicate retries, audit, team day sheet, rate reuse and bilingual calendar UI",flush=True)
