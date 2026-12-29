"""Inspect the normal UI entry points on the source and packaged app."""
import os
from pathlib import Path


def capture(page,name):
    folder=os.environ.get("BOQ_QA_VISUAL")
    if folder:
        path=Path(folder)
        path.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(path/(name+".png")),animations="disabled")


def check_editor_colors(page,dark):
    for label,panel in (("#serverStatus","#serverStatus"),("#companyBar label","#companyBar"),
                        (".overview div:last-child b",".overview div:last-child")):
        brightness,contrast=page.locator(label).first.evaluate(r"""(node, panel) => {
            const luminance = color => color.match(/[\d.]+/g).slice(0,3)
                .map(value => Number(value)/255)
                .map(value => value<=.04045 ? value/12.92 : ((value+.055)/1.055)**2.4)
                .reduce((sum,value,index) => sum + value * [.2126,.7152,.0722][index],0);
            const foreground = luminance(getComputedStyle(node).color);
            const background = luminance(getComputedStyle(node.closest(panel)).backgroundColor);
            return [background,(Math.max(foreground,background)+.05)/(Math.min(foreground,background)+.05)];
        }""",panel)
        assert contrast>=4.5 and ((brightness<.18)==dark),(label,brightness,contrast)


def check_command_labels(page,language):
    expected={"newDoc":("เอกสารใหม่","New document"),"add":("เพิ่มรายการ","Add item"),"back":("กลับไปแก้ไข","Back to editor")}
    for key,labels in expected.items():
        button=page.locator("#"+key)
        label=labels[language=="en"]
        assert button.text_content().strip()==button.get_attribute("aria-label")==label
    assert not page.locator("button[data-symbol]").evaluate_all(
        r"nodes=>nodes.some(node=>/^[＋+←→✓]/.test(node.textContent.trim()))")


def check_icons(page):
    """Check actual SVG and CSS masks per command group, not across repeated rows."""
    errors=page.evaluate(r"""()=>{
      const failures=[], nav=new Set();
      for(const button of document.querySelectorAll('#sideNav button[data-view]:not([data-view=profile])')){
        const icons=button.querySelectorAll('.nav-icon');
        const path=icons[0]?.querySelector('path')?.getAttribute('d');
        if(!path||icons.length!==1||nav.has(path)||button.dataset.symbol) failures.push(button.dataset.view);
        nav.add(path);
      }
      for(const button of document.querySelectorAll('button[data-symbol],button[data-button-icon],button[data-row-action]')){
        if(!button.getClientRects().length)continue;
        const label=button.getAttribute('aria-label');
        if(!label||!button.dataset.symbol||button.querySelector('svg,.mode-icon,img')||
           /^[＋+←→✓✕×↻⟳]/.test(button.textContent.trim()))failures.push(label||button.id);
      }
      for(const group of document.querySelectorAll('.compact-actions,.app-topbar>.actions,.document-action-list,.engineering-tabs,.engineering-drawing-tools,.engineering-task-actions,.engineering-file-actions,.list-controls,.row-actions,#workspaceContent[data-page=system]')){
        const seen=new Map();
        for(const button of group.querySelectorAll('button[data-symbol]')){
          if(!button.getClientRects().length)continue;
          const mask=button.style.getPropertyValue('--action-icon');
          if(!mask||seen.has(mask))failures.push([seen.get(mask),button.title]);
          seen.set(mask,button.title);
        }
      }
      return failures;
    }""")
    assert not errors,errors


def check_motion(page):
    # Inspect computed animations rather than relying on wall-clock screenshot timing.
    previous=page.locator("body").get_attribute("data-button-mode")
    for reduced in (False,True):
        page.emulate_media(reduced_motion="reduce" if reduced else "no-preference")
        for mode in ("icon","text","both"):
            values=page.evaluate("""mode=>{
              document.body.dataset.buttonMode=mode;
              const button=document.querySelector('#refreshData');
              const width=button.offsetWidth;
              button.setAttribute('aria-busy','true');
              try{
                const style=getComputedStyle(button,mode==='text'?'::after':'::before');
                return [style.animationName,button.offsetWidth===width,
                  getComputedStyle(document.querySelector('#newDoc'),'::before').maskImage!=='none'];
              }finally{button.removeAttribute('aria-busy')}
            }""",mode)
            assert values==["none" if reduced else ("cidProgress" if mode=="text" else "cidSpin"),True,mode!="text"],values
    page.emulate_media(reduced_motion="no-preference")
    behind=page.evaluate("""()=>{
      const button=document.querySelector('#newDoc'),dialog=document.createElement('dialog');
      const bar=()=>getComputedStyle(button,'::after').display;
      button.setAttribute('aria-busy','true');
      try{
        const working=bar();
        document.body.append(dialog);dialog.showModal();
        return [working!=='none',bar()];
      }finally{dialog.remove();button.removeAttribute('aria-busy')}
    }""")
    assert behind==[True,"none"],behind
    # Contrast themes repaint backgrounds; the icons must opt out or their buttons turn blank.
    for scheme in ("light","dark"):
        page.emulate_media(forced_colors="active",color_scheme=scheme)
        try:
            wrong=page.evaluate("""()=>{
              const probe=document.body.appendChild(document.createElement('i'));
              const system=name=>{probe.style.color=name;return getComputedStyle(probe).color};
              const ink={false:system('ButtonText'),true:system('GrayText')};
              probe.remove();
              return [...document.querySelectorAll('button[data-symbol],#themeToggle')].filter(button=>{
                const icon=getComputedStyle(button,'::before');
                return icon.content!=='none' && (icon.forcedColorAdjust!=='none' ||
                  icon.color!==ink[button.disabled && button.hasAttribute('data-symbol')]);
              }).map(button=>button.id||button.title);
            }""")
            assert not wrong,(scheme,wrong[:5])
        finally:
            page.emulate_media(forced_colors="none",color_scheme="light")
    page.evaluate("mode=>document.body.dataset.buttonMode=mode",previous)
    print("PASS unique sidebar and action icons, busy feedback, stable width, reduced motion, quiet bar behind dialogs and contrast themes",flush=True)


def check_text_only_row_actions(page):
    from playwright.sync_api import expect
    page.locator('#sideNav [data-view="history"]').click()
    buttons=page.locator('#results .compact-actions').first.locator('button[data-symbol]')
    buttons.first.wait_for()
    previous=page.locator('body').get_attribute('data-button-mode')
    try:
        page.evaluate("document.body.dataset.buttonMode='text'")
        assert buttons.evaluate_all("""buttons=>buttons.every(button=>{
          const text=button.querySelector('span');
          return button.textContent.trim() && getComputedStyle(button,'::before').display==='none' &&
            Number.parseFloat(getComputedStyle(button).fontSize)>=12 &&
            (!text||getComputedStyle(text).clipPath==='none') &&
            button.scrollWidth<=button.clientWidth+1;
        })""")
        page.set_viewport_size({'width':390,'height':800})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        page.set_viewport_size({'width':1366,'height':860})
        page.locator('#results button[data-symbol=more]').first.click()
        dialog=page.locator('.document-actions-dialog[open]')
        dialog.wait_for()
        assert dialog.locator('button[data-symbol]').evaluate_all(
            "buttons=>buttons.every(button=>getComputedStyle(button,'::before').display==='none')")
        page.keyboard.press('Escape')
        expect(dialog).to_have_count(0)
    finally:
        page.evaluate('mode=>document.body.dataset.buttonMode=mode',previous)
        page.set_viewport_size({'width':1366,'height':860})

    page.emulate_media(reduced_motion='reduce')
    try:
        editor=page.locator('#sideNav [data-view="quotation"]')
        editor.focus()
        page.keyboard.press('Enter')
        # Leaving a purchase order syncs that draft before the quotation appears.
        expect(editor).to_have_attribute('aria-current','page')
        expect(editor).to_be_focused()
        assert editor.evaluate("""button=>{
          const marker=getComputedStyle(button,'::after');
          return marker.content==='""' && marker.animationName==='none';
        }""")
    finally:
        page.emulate_media(reduced_motion='no-preference')
    print('PASS text-only table actions, narrow layout, keyboard focus and static reduced-motion sidebar marker',flush=True)


def check_sidebar_scroll(page,prefix):
    from playwright.sync_api import expect
    original=page.viewport_size
    nav=page.locator("#sideNav")
    def wheel(delta):
        page.mouse.wheel(0,delta)
        assert nav.evaluate("""(el,down)=>new Promise(resolve=>{
          const deadline=performance.now()+3000;
          function check(){
            if(down?el.scrollTop>0:el.scrollTop===0)resolve(true);
            else if(performance.now()>deadline)resolve(false);
            else requestAnimationFrame(check);
          }
          check();
        })""",delta>0)
    try:
        page.set_viewport_size({"width":1366,"height":680})
        assert nav.evaluate("""nav=>{
          nav.scrollTop=0;
          const hidden=node=>getComputedStyle(node).scrollbarWidth==='none' ||
            getComputedStyle(node,'::-webkit-scrollbar').display==='none';
          return nav.scrollHeight>nav.clientHeight && getComputedStyle(nav).overflowY==='auto' &&
            hidden(nav) && !hidden(document.scrollingElement);
        }""")
        capture(page,prefix+"-sidebar")
        before=page.evaluate("window.scrollY")
        nav.hover()
        wheel(180)
        assert page.evaluate("window.scrollY")==before
        wheel(-180)
        nav.locator("button").nth(-2).evaluate("b=>b.focus({preventScroll:true})")
        page.keyboard.press("Tab")
        expect(nav.locator("button").last).to_be_focused()
        expect(nav.locator("button").last).to_be_in_viewport(ratio=.95)
        assert nav.evaluate("nav=>nav.scrollTop>0")
        capture(page,prefix+"-sidebar-end")
        page.set_viewport_size({"width":390,"height":800})
        assert nav.evaluate("""nav=>{
          nav.scrollLeft=nav.scrollWidth;
          return nav.scrollLeft>0 && getComputedStyle(nav).scrollbarWidth!=='none' &&
            getComputedStyle(nav,'::-webkit-scrollbar').display!=='none';
        }""")
    finally:
        page.set_viewport_size(original)
        nav.evaluate("nav=>{nav.scrollTop=0;nav.scrollLeft=0}")
    print("PASS sidebar wheel, Tab to last menu, main scrollbar and narrow horizontal navigation",flush=True)


def review_pages(page,prefix):
    check_command_labels(page,"th")
    check_icons(page)
    check_motion(page)
    check_text_only_row_actions(page)
    pages=("dashboard","projects","materials","tracking","finance","payroll","customers","drafts","profile","area","employees","users","recycle","settings","audit","system")
    for key in pages:
        page.locator(f"#sideNav [data-view={key}]").click()
        page.locator("#workspace:not([aria-busy=true])").wait_for()
        assert page.locator("#workspaceTitle").is_visible(),key
        assert page.locator("#workspaceMessage").inner_text()=="",key
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),key
        if key=="dashboard":
            check_sidebar_scroll(page,prefix)
        if key=="system":
            assert page.locator(".health-card").count()==4
            page.locator("#notifications").click()
            page.locator(".alert-feed li").first.wait_for()
            page.keyboard.press("Escape")
            page.locator(".alert-dialog").wait_for(state="hidden")
        if key=="area":
            page.locator(".engineering-grid canvas[data-validated]").wait_for()
            page.locator("[data-engineering-tab=flange]").click()
            page.locator(".engineering-grid canvas[data-validated]").wait_for()
            check_icons(page)
            capture(page,f"{prefix}-flange-icons")
            page.locator("[data-engineering-tab=area]").click()
            page.locator(".engineering-grid canvas[data-validated]").wait_for()
        if key in ("customers","employees"):
            icon="customerAdd" if key=="customers" else "userAdd"
            page.locator(f"#workspaceContent button[data-symbol={icon}]").click()
            dialog=page.locator(".customer-dialog[open]")
            dialog.wait_for()
            assert dialog.locator("header [data-symbol=close]").count()==1
            assert dialog.locator(".customer-dialog-actions [data-symbol=back]").count()==1
            check_icons(page)
            dialog.locator(".customer-dialog-actions [data-symbol=back]").click()
            dialog.wait_for(state="detached")
        if key=="audit":
            assert page.locator("#workspaceContent .list-controls").evaluate("""node=>{
              const boxes=[...node.querySelectorAll('input,select')].map(field=>field.getBoundingClientRect());
              return boxes.every((a,i)=>boxes.slice(i+1).every(b=>a.right<=b.left+1||b.right<=a.left+1||
                a.bottom<=b.top+1||b.bottom<=a.top+1));
            }""")
        check_icons(page)
        capture(page,f"{prefix}-{key}")
    page.locator("#sideNav [data-view=history]").click()
    page.wait_for_selector("#results table")
    controls=page.locator("#archiveFilters label :is(input,select)")
    assert controls.count()==9
    assert max(controls.nth(i).bounding_box()["y"] for i in range(4))-min(
        controls.nth(i).bounding_box()["y"] for i in range(4))<2
    toolbar=page.locator("#results .compact-actions").first
    icons=toolbar.locator("button[data-symbol]")
    icons.first.wait_for()
    assert 2<=icons.count()<=4
    assert all(icons.nth(i).get_attribute("aria-label") for i in range(icons.count()))
    positions=[icons.nth(i).bounding_box() for i in range(icons.count())]
    assert max(box["y"] for box in positions)-min(box["y"] for box in positions)<1
    cell=toolbar.locator("xpath=..").bounding_box()
    assert positions[-1]["x"]+positions[-1]["width"]<=cell["x"]+cell["width"]-4
    more=toolbar.locator('[data-symbol="more"]')
    more.focus()
    page.keyboard.press("Enter")
    page.locator(".document-actions-dialog").wait_for()
    assert page.locator("#appClock").evaluate("n=>n.innerText.trim() && Number(getComputedStyle(n).fontWeight)>=700")
    previous=page.locator("body").get_attribute("data-button-mode")
    for mode in ("icon","both","text"):
        page.evaluate("mode=>document.body.dataset.buttonMode=mode",mode)
        check_icons(page)
        assert page.locator(".document-action-list button[data-symbol]").evaluate_all("""(buttons,mode)=>
          buttons.length>0 && buttons.every(b=>{
            const s=b.querySelector('span'),size=parseFloat(getComputedStyle(s).fontSize);
            return b.getAttribute('aria-label') && b.scrollWidth<=b.clientWidth+1 &&
              (mode==='icon'?size===0:size>=14 && s.offsetWidth>0) &&
              (getComputedStyle(b,'::before').display!=='none')===(mode!=='text');
          })""",mode)
        if mode=="icon":capture(page,prefix+"-more-actions")
    page.evaluate("mode=>document.body.dataset.buttonMode=mode",previous)
    page.keyboard.press("Escape")
    page.locator(".document-actions-dialog").wait_for(state="detached")
    assert more.evaluate("node=>document.activeElement===node")
    # Dialogs opened from the list must actually show; one inside the hidden editor would freeze the screen.
    for symbol,shown in (("history","#historyEntries li button"),("follow","#relatedDialog #makeRelated")):
        more.click()
        option=page.locator(f".document-action-list [data-symbol={symbol}]")
        page.locator(".document-actions-dialog").wait_for()
        if option.count():
            option.first.click()
            page.locator(shown).first.wait_for()
        page.keyboard.press("Escape")
        page.wait_for_function("()=>!document.querySelector('dialog[open]')")
    more.focus()
    page.emulate_media(reduced_motion="reduce")
    assert page.locator("#newDoc").evaluate("b=>parseFloat(getComputedStyle(b,'::before').transitionDuration)<=.001")
    assert more.evaluate("node=>parseFloat(getComputedStyle(node,'::before').transitionDuration)<=.001")
    page.emulate_media(reduced_motion="no-preference")
    page.set_viewport_size({"width":390,"height":800})
    capture(page,f"{prefix}-history-mobile")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),page.evaluate(
        "()=>[document.documentElement.scrollWidth,...Array.from(document.querySelectorAll("
        "'#archive, #archiveFilters, #results, #results .table-scroll'),e=>[e.id,e.clientWidth,e.scrollWidth])]"
    )
    page.set_viewport_size({"width":1366,"height":860})
    capture(page,f"{prefix}-history")
    for view in ("quotation","detail","billing","tax","receipt","inspection","workDelivery"):
        page.locator(f"#sideNav [data-view={view}]").click()
        assert page.input_value("#docType")==view
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.locator("#sideNav [data-view=quotation]").click()
    banner=page.locator("#serverStatus")
    banner.evaluate("(node)=>node.textContent='QA · Document opened'")
    page.locator("#companyBar label").first.wait_for()
    check_editor_colors(page,dark=False)
    capture(page,f"{prefix}-editor")
    page.locator("#themeToggle").click()
    assert page.evaluate("document.documentElement.dataset.theme")=="dark"
    page.locator("#sideNav [data-view=detail]").click()
    banner.evaluate("(node)=>node.textContent='QA · Document opened'")
    check_editor_colors(page,dark=True)
    capture(page,f"{prefix}-detail-dark")
    page.locator("#rows input[data-key=qty]").first.focus()
    assert page.locator("#rows tr").first.evaluate(
        "row=>getComputedStyle(row).backgroundColor===getComputedStyle(document.querySelector('.overview div:last-child')).backgroundColor"
    )
    page.locator("#sideNav [data-view=quotation]").click()
    page.locator(".entry-more summary").click()
    page.fill("#customerEmail","invalid-email")
    assert page.locator("#status[data-invalid]").is_visible()
    assert "อีเมล" in page.locator("#status").inner_text()
    page.locator(".entry-more summary").click()
    page.locator("#preview").click()
    page.locator(".entry-more[open]").wait_for()
    assert page.locator("#customerEmail").evaluate("node=>document.activeElement===node")
    assert page.locator("body.preview").count()==0
    page.fill("#customerEmail","")
    page.locator(".entry-more summary").click()
    page.locator("#archiveFilters input[type=date]").first.evaluate("(node)=>node.setCustomValidity('QA: unrelated filter')")
    page.locator("#preview").click()
    assert page.locator(".quotation-sheet .qhead b").first.evaluate("(node)=>getComputedStyle(node).color")=="rgb(41, 42, 36)"
    page.locator("#archiveFilters input[type=date]").first.evaluate("(node)=>node.setCustomValidity('')")
    capture(page,f"{prefix}-preview")
    page.locator("#back").click()
    page.locator("#sideNav [data-view=customers]").click()
    page.locator(".customer-workspace tbody tr").first.wait_for()
    capture(page,f"{prefix}-dark")
    page.locator("#languageSwitch summary").click()
    page.locator("#languageSwitch [data-language=en]").click()
    assert page.locator("#workspaceTitle").inner_text()=="Customers"
    check_command_labels(page,"en")
    check_icons(page)
    page.set_viewport_size({"width":390,"height":800})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    capture(page,f"{prefix}-mobile")
    page.set_viewport_size({"width":1366,"height":860})
    page.locator("#themeToggle").click()
    page.locator("#languageSwitch summary").click()
    page.locator("#languageSwitch [data-language=th]").click()
    page.locator("#sideNav [data-view=quotation]").click()
