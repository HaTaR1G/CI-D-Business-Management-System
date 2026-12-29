"""Exercise a staged Windows build against the restored MySQL instance."""
import json
import os
import secrets
import subprocess
import time

from playwright.sync_api import sync_playwright
from win32api import GetFileVersionInfo

from backend import auth, database, server
from backend.version import APP_NAME, STAGE
from tests.visual import capture, review_pages


def exercise(exe,root,local):
    assert database.CONFIG==root/"test.json"
    packaged=root/"ChatchaiQuotation"
    packaged.mkdir()
    (packaged/"mysql.json").write_text(json.dumps(local),"utf-8")
    env={**os.environ,"LOCALAPPDATA":str(root)}
    expected=server.management.VERSION
    info=GetFileVersionInfo(str(exe),"\\")
    major,minor,patch=map(int,expected.split("."))
    assert info["FileVersionMS"]==major<<16|minor
    assert info["FileVersionLS"]==patch<<16
    assert GetFileVersionInfo(str(exe),r"\StringFileInfo\040904B0\ProductName")==APP_NAME
    assert GetFileVersionInfo(str(exe),r"\StringFileInfo\040904B0\FileDescription")==APP_NAME
    subprocess.run([str(exe),"--check-mysql"],env=env,check=True,timeout=60,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    secret=secrets.token_urlsafe(24)
    with database.cursor(None) as (cur,_):
        cur.execute("SELECT i.username,i.account_key FROM app_identities i JOIN app_users u ON u.username=i.account_key "
                    "WHERE i.role='admin' AND u.active=1 LIMIT 1")
        name,key=cur.fetchone()
        cur.execute("UPDATE app_users SET password_hash=%s WHERE username=%s",(auth.password_hash(secret),key))
    ready=root/"packaged-ui.json"
    process=subprocess.Popen([str(exe),"--verify-ui",str(root)],env=env,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(100):
            if ready.is_file():
                try:
                    launch=json.loads(ready.read_text("utf-8"))
                    break
                except json.JSONDecodeError:
                    pass
            if process.poll() is not None:
                raise RuntimeError("The Windows EXE stopped before serving the UI")
            time.sleep(.2)
        else:
            raise RuntimeError("The Windows EXE failed to start its UI check")
        url=f"http://127.0.0.1:{launch['port']}"
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch(executable_path=str(server.find_browser()))
            page=browser.new_page(viewport={"width":1366,"height":860})
            page.set_default_timeout(9000)
            errors=[]
            page.on("pageerror",lambda error:errors.append(str(error)))
            page.on("dialog",lambda dialog:dialog.accept())
            response=page.goto(url+"/launch/"+launch["token"])
            assert response.headers["x-cid-version"]==expected
            assert page.title().endswith(APP_NAME)
            assert page.locator(".app-name").inner_text().split()==(APP_NAME+" "+STAGE).split()
            capture(page,"packaged-login")
            page.fill("#username",name)
            page.fill("#password",secret)
            page.locator("form button").click()
            page.wait_for_selector("#userIdentity:not(:empty)")
            assert page.title()==APP_NAME
            assert page.locator(".app-topbar .app-name").inner_text().split()==(APP_NAME+" "+STAGE).split()
            assert page.request.get(url+"/api/me").json()["version"]==expected
            from tests.browser import check_backup_dialog
            check_backup_dialog(page)
            assert page.request.get(url+"/assets/flag-gb.svg").ok
            users=page.request.get(url+"/api/users?page=1&q=new_user").json()["items"]
            assert users and users[0]["active"] is False
            employees=page.request.get(url+"/api/employees?q=QA-001").json()["items"]
            assert any(item["status"]=="resigned" and item["position"]=="Designer" for item in employees)
            templates=page.request.get(url+"/api/engineering/library?filter=template&q=QA+Ring+project").json()["items"]
            assert templates[0]["design"]["parameters"]["holeCount"]==8
            history=page.request.get(url+"/api/engineering/revisions/"+templates[0]["id"]).json()["items"]
            assert history[0]["revision"]==1 and history[0]["design"]==templates[0]["design"]
            from tests.engineering import FLANGE, check_engineering_layout, check_spacing_controls
            cad=page.request.post(url+"/api/engineering/export",data={
                "mode":"flange","parameters":FLANGE,"name":"QA package","reference":"","language":"en","format":"dxf",
            })
            assert cad.ok and b"AC1027" in cad.body(),(cad.status,cad.text()[:250])
            review_pages(page,"packaged")
            page.locator("[data-view=area]").click()
            page.locator("[data-engineering-tab=flange]").click()
            page.locator("[name=holeMode]").select_option("pcd")
            page.locator(".engineering-grid canvas[data-validated]").wait_for()
            check_spacing_controls(page)
            check_engineering_layout(page,"packaged")
            page.locator("[data-view=employees]").click()
            from tests.browser import verify_employee_totals
            verify_employee_totals(page)
            page.locator('[data-employee="QA-001"] [data-symbol=status]').click()
            page.locator(".employee-form select").select_option("working")
            page.locator(".employee-form button.primary").click()
            page.locator('[data-employee="QA-001"] .working').wait_for()
            verify_employee_totals(page)
            page.locator("[data-view=payroll]").click()
            page.locator("[data-page=payroll] input[type=month]").fill("2028-02")
            page.locator("[data-page=payroll] input[type=search]").fill("QA-PAYROLL")
            row=page.locator('[data-payroll-employee="QA-PAYROLL"]')
            row.locator("button[data-symbol=edit]").click()
            dialog=page.locator(".payroll-dialog")
            assert dialog.locator('.payroll-day[data-day="6"]').get_attribute("data-attendance")=="half"
            dialog.locator("header button[autofocus]").click()
            print("PASS packaged payroll menu, month filter and saved attendance",flush=True)
            page.locator("[data-view=customers]").click()
            for icon,next_icon in (("pause","play"),("play","pause")):
                row=page.locator("[data-customer-id]").filter(has_text="QA Directory Company Renamed")
                row.locator(f"[data-symbol={icon}]").click()
                page.locator(f".customer-dialog-actions [data-symbol={icon}]").click()
                row.locator(f"[data-symbol={next_icon}]").wait_for()
            assert not errors,errors
            browser.close()
    finally:
        (root/"packaged-ui.stop").touch()
        assert process.wait(timeout=20)==0
    print("PASS packaged Windows version, MySQL, login, employee status UI, persisted employees/templates, DXF and principal UI routes",flush=True)
