"""Regression cases for short documents and single-line amounts on A4."""
from io import BytesIO

from pypdf import PdfReader


# Every sheet keeps its table to the totals (or the foot of the paper) and stays one page tall.
RULED="""()=>[...document.querySelectorAll('.quotation-sheet')].every(sheet=>{
    const table=sheet.querySelector(':scope>.qtable'),footer=sheet.querySelector(':scope>.document-footer');
    const end=footer?footer.offsetTop:sheet.offsetHeight-parseFloat(getComputedStyle(sheet).paddingBottom);
    const gap=end-table.offsetTop-table.offsetHeight;
    return gap>=-1&&gap<=30&&sheet.offsetHeight<=Math.ceil(parseFloat(getComputedStyle(sheet).minHeight))&&
        [...table.rows].every(row=>row.cells[0].colSpan>1||row.cells.length===table.tHead.rows[0].cells.length)&&
        getComputedStyle(table.tHead.rows[0].cells[0]).borderLeftStyle==='solid';
})"""


def show_preview(user,document,orientation):
    user.evaluate("""([doc,orientation])=>{
        data=withPreparer(doc);el('orientation').value=orientation;setOrientation();
        for(const id of fields){el(id).value=displayField(id);validate(el(id))}
        render();showDocument();
    }""",[document,orientation])


def exercise(user,post,fixture):
    doc={
        **fixture,
        "project":"โครงการติดตั้งระบบปรับอากาศและงานเดินท่อลม อาคารสำนักงานและศูนย์กระจายสินค้า",
        "author":"สมชาย ทดสอบเอกสาร",
        "customer":"บริษัท ตัวอย่างวิศวกรรมและบริการอุตสาหกรรม จำกัด (สำนักงานใหญ่)",
        "address":"999/99 หมู่ 7 ถนนอุตสาหกรรม ตำบลตัวอย่าง อำเภอเมือง จังหวัดสงขลา 90000",
        "recipient":"ฝ่ายจัดซื้อ / Procurement","quoteNo":"QA-2026-0001",
        "subject":"งานติดตั้งท่อส่งลมพร้อมฉนวนและอุปกรณ์ประกอบ","buyer":"ทีมวิศวกรรม / Site team",
        "taxId":"0000000000000","branch":"สำนักงานใหญ่","reference":"QT-2026-0001","poNumber":"PO-2026-0008",
        "equipmentSpec":"AHU and Duct System","pipeSpec":"Galvanized steel",
        "deliveryDetails":"ส่งมอบงานตามใบสั่งซื้อและรายการแนบ\nตรวจรับร่วมกับผู้ควบคุมงาน",
        "note":"รายละเอียดประกอบการตรวจรับและเอกสารแนบ",
        "signatureMode":"manual","archiveId":"","sourceId":"",
        "items":[
            {"name":f"ชุดท่อส่งลมและฉนวน {i}\nGalvanized supply duct with insulation",
             "unit":"ตร.ม.","qty":"12.750","material":"1250","labor":"750","sale":"2080",
             "size":"1,200 × 500 mm","insulation":"Fiberglass","insulationThickness":"50 mm",
             "jacket":"Aluminium","jacketThickness":"0.5 mm","quotationRef":"QT-2026-0001",
             "taxRef":"TX-2026-0001","group":"ระบบส่งลม / Supply air" if i==1 else ""}
            for i in range(1,4)
        ],
    }
    for kind in ("quotation","detail","billing","tax","receipt","inspection","workDelivery"):
        for language,orientation in (("th","portrait"),("en","landscape")):
            case={**doc,"docType":kind}
            response=post(user,"pdf",dict(document=case,language=language,orientation=orientation,internal=False))
            assert response.ok,(kind,orientation,response.text())
            pages=PdfReader(BytesIO(response.body())).pages
            assert len(pages)==1,(kind,orientation,len(pages))
            text=" ".join(pages[0].extract_text().split())
            assert text.count("Galvanized supply duct with insulation")==3,(kind,orientation)
            if kind!="inspection":
                assert text.count("26,520.00")==3,(kind,orientation,text)
            show_preview(user,case,orientation)
            assert user.evaluate("""()=>{
                const footer=document.querySelector('.document-footer');
                const totals=footer?.querySelector(':scope > .closing');
                const signatures=footer?.querySelector(':scope > .signatures');
                if(!totals||!signatures)return false;
                const summary=totals.getBoundingClientRect();
                const gap=signatures.getBoundingClientRect().top-summary.bottom;
                return Math.abs(summary.right-footer.getBoundingClientRect().right)<1&&
                    getComputedStyle(totals).textAlign==='right'&&gap>=0&&gap<28;
            }"""),(kind,orientation)
            assert user.evaluate(RULED),(kind,orientation)
        many={**case,"items":case["items"]*13}
        show_preview(user,many,"landscape")
        assert user.locator(".quotation-sheet").count()>1,kind
        assert user.locator(".closing").count()==user.locator(".signatures").count()==1,kind
        assert user.locator(".quotation-sheet").last.locator(".document-footer > .closing").count()==1,kind
        assert user.evaluate(RULED),kind
    for orientation in ("portrait","landscape"):
        show_preview(user,{**doc,"docType":"quotation"},orientation)
        assert user.evaluate("""()=>{
            const bounds=selector=>document.querySelector(selector).getBoundingClientRect();
            const bank=bounds('.quotation-payment .bank'),terms=bounds('.document-terms');
            const totals=bounds('.closing'),signatures=bounds('.signatures');
            return bank.top>=terms.bottom&&bank.right<=totals.left&&
                Math.abs(bank.bottom-totals.bottom)<1&&totals.bottom<=signatures.top;
        }"""),orientation
    inspection={**doc,"docType":"inspection","author":"","customer":"บริษัท ตัวอย่าง จำกัด",
                "inspectorCompany":"บริษัท ตัวอย่างด้านวิศวกรรมอุตสาหกรรมและระบบปรับอากาศครบวงจร จำกัด"}
    for orientation in ("portrait","landscape"):
        show_preview(user,inspection,orientation)
        assert user.locator(".signatures section").count()==3
        assert user.locator(".signature-person").first.inner_text()==""
        assert user.evaluate("""()=>{
            const aligned=(selector,edge)=>{
                const values=[...document.querySelectorAll(selector)].map(node=>node.getBoundingClientRect()[edge]);
                return Math.max(...values)-Math.min(...values)<1;
            };
            return aligned('.signatures section > b','top')&&aligned('.sign-company','top')&&
                aligned('.signature-space','bottom')&&aligned('.signatures section > :last-child','top');
        }"""),orientation
    wide={**doc,"docType":"detail","items":[{**doc["items"][0],"qty":"999999999","sale":"999999999"}]}
    show_preview(user,wide,"portrait")
    assert user.locator(".document-amount span").count()==2
    assert user.evaluate("""()=>{
        return [...document.querySelectorAll('.document-amount')].every(cell=>{
            const style=getComputedStyle(cell);
            const available=cell.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
            return cell.firstChild.getBoundingClientRect().width<=available;
        });
    }""")
    user.click("#back")
    print("PASS all six layouts, bottom-right totals, last-page totals, payment placement, signatures and currency fit",flush=True)
