"""Editable Excel export for the current document preview."""
import base64
import io
import json
import re
import textwrap
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from PIL import Image

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CENT = Decimal("0.01")


def number(value):
    try:
        n = Decimal(value or "0")
    except InvalidOperation as err:
        raise ValueError("Invalid number") from err
    if not n.is_finite() or n < 0 or n > Decimal("1e24"):
        raise ValueError("Invalid number")
    return n


def cents(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def place_image(sheet, row, col, raw, max_width, max_height):
    stream = io.BytesIO(raw)
    try:
        with Image.open(stream, formats=("PNG","JPEG")) as image:
            width, height = image.size
            image.verify()
    except (OSError, ValueError, Image.DecompressionBombError):
        return False
    stream.seek(0)
    scale = min(max_width/width,max_height/height)
    sheet.insert_image(row,col,"image",{
        "image_data":stream,"x_scale":scale,"y_scale":scale,"x_offset":4,"y_offset":3,
    })
    return True


def count_lines(value, width):
    return sum(max(1,len(textwrap.wrap(line,width))) for line in value.split("\n"))


def description_parts(value,width):
    parts=[]
    start=0
    while start<len(value):
        end=min(len(value),start+width*12)
        limit=start
        for _ in range(11):
            newline=value.find("\n",limit,end)
            if newline<0:
                limit=end
                break
            limit=newline+1
        end=limit
        if end<len(value) and value[end-1]!="\n":
            space=value.rfind(" ",start+width*9,end)
            if space>=0:
                end=space+1
        parts.append(value[start:end])
        start=end
    return parts or [""]


def workbook(job, root, signature_image="", *, default_logo=None):
    doc = job["document"]
    english = job["language"] == "en"
    internal = job["internal"]
    kind = doc.get("docType", "quotation")
    inspection = kind == "inspection" and not internal
    delivery = kind == "workDelivery" and not internal
    receipt = kind == "receipt"
    order = kind == "purchaseOrder"
    party = ("ผู้ขาย", "Vendor") if order else ("ลูกค้า", "Customer")
    company=json.loads(doc["issuerSnapshot"]) if doc.get("issuerSnapshot") else None
    config=company.get("document",{}) if company else {}

    def tr(th, en):
        return en if english else th

    stream = io.BytesIO()
    with xlsxwriter.Workbook(stream, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}) as book:
        name=re.sub(r"[\[\]:*?/\\\\]", " ",job["title"])[:31].strip(" '")
        if name.casefold() in ("history","document data","ข้อมูลเอกสาร"):name="BOQ"
        sheet = book.add_worksheet(name or "BOQ")
        def style(**props):
            return book.add_format({"font_name":config.get("font","Tahoma"),"font_size":float(config.get("fontSize",11)), "valign":"vcenter", **props})
        title = style(bold=True, font_size=17, font_color=config.get("accent","#963D11"))
        rule = {"border":1,"border_color":"#BFAE9F"}
        header = style(bold=True, bg_color="#FFE2C9", font_color=config.get("accent","#74320E"), text_wrap=True, align="center", **rule)
        normal = style(text_wrap=True, valign="top")
        centered = style(align="center",text_wrap=True,valign="top")
        group = style(bold=True, bg_color="#EEEEEE")
        cell_text = style(text_wrap=True, valign="top", **rule)
        cell_center = style(align="center", text_wrap=True, valign="top", **rule)
        cell_money = style(num_format="#,##0.00", **rule)
        cell_qty = style(num_format="#,##0.###", **rule)
        cell_group = style(bold=True, bg_color="#EEEEEE", **rule)
        money = style(num_format="#,##0.00")
        qty_style = style(num_format="#,##0.###")
        total_style = style(num_format="#,##0.00", bold=True, top=1, bg_color="#FFE2C9")
        percent = style(num_format="0.##%")
        detail = kind == "detail" and not internal
        if inspection:
            cols = [("code",tr("รหัสสินค้า","Item code")),("qty",tr("จำนวน","Quantity")),("unit",tr("หน่วย","Unit")),("po",tr("ใบสั่งซื้อ","PO")),("accepted",tr("ผ่านตรวจ","Accepted")),("invoice",tr("ใบแจ้งหนี้","Invoice"))]
        else:
            cols = [("qty",tr("จำนวน","Quantity")),("unit",tr("หน่วย","Unit"))]
            if internal:
                cols += [("material",tr("วัสดุ/หน่วย","Material/unit")),("labor",tr("แรง/หน่วย","Labour/unit"))]
            cols += [("rate",tr("ราคาขาย/หน่วย","Unit price")),("amount",tr("จำนวนเงิน","Amount"))]
        if detail:
            cols = [("size",tr("ขนาด","Size")),("insulation",tr("ชนิดฉนวน","Insulation")),("insulationThickness",tr("ความหนาฉนวน (mm)","Insulation thickness (mm)")),("jacket",tr("วัสดุหุ้ม","Jacket")),("jacketThickness",tr("ความหนาวัสดุหุ้ม","Jacket thickness"))]+cols
        if delivery:
            cols=[("quotationRef",tr("เลขที่ใบเสนอราคา","Quotation no.")),
                  ("taxRef",tr("เลขที่ใบกำกับภาษี","Tax invoice no."))]+cols
        cols = [("no",tr("ลำดับ","No.")),("name",tr("รายละเอียด","Description"))] + cols
        end = len(cols)-1
        index = {key:i for i,(key,_) in enumerate(cols)}
        letter = {key:xl_col_to_name(i) for key,i in index.items()}
        widths = dict(no=7,name=36,qty=12,unit=11,rate=15,amount=16,code=15,po=14,accepted=13,invoice=15,
                      size=13,insulation=16,insulationThickness=15,jacket=16,jacketThickness=15,quotationRef=19,taxRef=19)
        for col,(key,_) in enumerate(cols):
            sheet.set_column(col,col,widths.get(key,15))
        sheet.hide_gridlines(2);sheet.set_paper(9)
        if job.get("orientation")=="landscape": sheet.set_landscape()
        sheet.fit_to_pages(1,0);sheet.set_margins(.32,.32,.45,.45)
        sheet.merge_range(0,0,0,end,job["title"],title);sheet.set_row(0,32)
        issuer=job["issuer"]
        if company:
            names=[company["nameEn"]] if english else [company["nameTh"],company["nameEn"]]
            issuer="\n".join(filter(None,[*names,*(company[key] for key in ("taxId","address","contact","email")),
                                          *(config.get(key) for key in ("website","header","standardInfo"))]))
        logo = company.get("logo") if company else ""
        try:
            logo_bytes = base64.b64decode(logo.split(",",1)[1],validate=True) if logo else b""
        except ValueError:
            logo_bytes = b""
        if not place_image(sheet,1,0,logo_bytes,190,30):
            place_image(sheet,1,0,default_logo or (root/"assets/company-logo.png").read_bytes(),190,30)
        sheet.set_row(1,29)
        sheet.merge_range(2,0,2,end,issuer,normal)
        wide = sum(widths.get(key,15) for key,_ in cols)
        sheet.set_row(2,min(409,15*count_lines(issuer,wide)))
        row=4
        details=job["details"] or "\n".join(
            f"{tr(th,en)} · {doc[key]}" for key,th,en in (
              ("quoteNo","เลขที่","Number"),("date","วันที่","Date"),("customer",*party),
              ("address","ที่อยู่","Address"),("taxId","เลขภาษี","Tax ID"),("branch","สาขา","Branch"),
              ("recipient","ผู้ติดต่อ","Contact"),("project","โครงการ","Project"),("poNumber","ใบสั่งซื้อ","PO"),
              ("reference","อ้างอิง","Reference"),
              *([("paymentMethod","ชำระโดย","Paid by")] if receipt else []),
              *([("dueDate","กำหนดส่งสินค้า","Deliver by")] if order else [])) if doc.get(key))
        for line in details.splitlines():
            if line.strip():
                sheet.merge_range(row,0,row,end,line,normal)
                sheet.set_row(row,min(409,15*count_lines(line,wide)))
                row+=1
        if delivery and doc.get("deliveryDetails"):
            value=tr("รายละเอียดส่งมอบ","Delivery details")+" · "+doc["deliveryDetails"]
            for part in description_parts(value,wide):
                sheet.merge_range(row,0,row,end,part,normal)
                sheet.set_row(row,min(409,max(20,15*count_lines(part,wide)+4)))
                row+=1
        row+=1
        for col,(_,label) in enumerate(cols):sheet.write_string(row,col,label,header)
        head_lines=max(count_lines(label,widths.get(key,15)) for key,label in cols)
        sheet.set_row(row,max(28,14*head_lines+3));sheet.repeat_rows(row);sheet.freeze_panes(row+1,2)
        row+=1;first=row+1;subtotal=Decimal(0);count=0;units={}
        for item in doc["items"]:
            if item.get("group"):
                sheet.merge_range(row,0,row,end,item["group"],cell_group);row+=1
            keys=["name","qty","unit","code","po","accepted","invoice"] if inspection else ["name","qty","unit","sale","material","labor"]
            if detail:
                keys.extend(("size","insulation","insulationThickness","jacket","jacketThickness"))
            if delivery:
                keys.extend(("quotationRef","taxRef"))
            if not any(item.get(key) for key in keys):continue
            count+=1;n=row+1
            q=number(item["qty"]);unit=item["unit"]
            descriptions=description_parts(item["name"],widths["name"])
            for col in range(end+1):sheet.write_blank(row,col,None,cell_text)
            sheet.write_number(row,0,count,cell_center);sheet.write_string(row,1,descriptions[0],cell_text)
            sheet.write_number(row,index["qty"],float(q),cell_qty)
            sheet.write_string(row,index["unit"],unit,cell_center)
            lines=max(count_lines(descriptions[0] if key=="name" else item.get(key,""),widths.get(key,15)) for key,_ in cols)
            sheet.set_row(row,min(409,max(20,15*lines+4)))
            if detail:
                for key in ("size","insulation","insulationThickness","jacket","jacketThickness"):
                    sheet.write_string(row,index[key],item.get(key,""),cell_text)
            if delivery:
                for key in ("quotationRef","taxRef"):
                    sheet.write_string(row,index[key],item.get(key,""),cell_text)
            if inspection:
                for key in ("code","po","accepted","invoice"):
                    sheet.write_string(row,index[key],item.get(key,""),cell_text)
                units[unit]=units.get(unit,Decimal(0))+q
            else:
                rate=number(item["sale"]) if item.get("sale") else number(item["material"])+number(item["labor"])
                if internal:
                    for key in ("material","labor"):sheet.write_number(row,index[key],float(number(item[key])),cell_money)
                if internal and not item.get("sale"):
                    sheet.write_formula(row,index["rate"],f'={letter["material"]}{n}+{letter["labor"]}{n}',cell_money,float(rate))
                else:sheet.write_number(row,index["rate"],float(rate),cell_money)
                amount=cents(q*rate);subtotal+=amount
                sheet.write_formula(row,end,f'=ROUND({letter["qty"]}{n}*{letter["rate"]}{n},2)',cell_money,float(amount))
            row+=1
            for description in descriptions[1:]:
                for col in range(end+1):sheet.write_blank(row,col,None,cell_text)
                sheet.write_string(row,1,description,cell_text)
                sheet.set_row(row,min(409,max(20,15*count_lines(description,widths["name"])+4)))
                row+=1
        last=row;row+=1
        if inspection:
            for unit,q in units.items():
                sheet.write_string(row,1,tr("จำนวนรวม","Total quantity"),group);sheet.write_string(row,index["unit"],unit,normal)
                # SUMPRODUCT compares literal unit names, including wildcard characters.
                formula=f'=SUMPRODUCT(--({letter["unit"]}{first}:{letter["unit"]}{last}={letter["unit"]}{row+1}),{letter["qty"]}{first}:{letter["qty"]}{last})'
                sheet.write_formula(row,index["qty"],formula,qty_style,float(q));row+=1
        else:
            col=letter["amount"];start=row+1
            discount=number(doc["discount"]);net=subtotal-discount
            vat=number(doc["vat"])/100;tax=cents(net*vat)
            totals=[(tr("ยอดก่อนส่วนลด","Subtotal"),f'=SUM({col}{first}:{col}{last})' if last>=first else '=0',subtotal,money),
                    (tr("ส่วนลด","Discount"),None,discount,money),
                    (tr("ยอดหลังส่วนลด","After discount"),f'={col}{start}-{col}{start+1}',net,money),
                    (tr("อัตราภาษี","VAT rate"),None,vat,percent),
                    (tr("ภาษีมูลค่าเพิ่ม","VAT"),f'=ROUND({col}{start+2}*{col}{start+3},2)',tax,money),
                    (tr("ยอดสุทธิ","Grand total"),f'={col}{start+2}+{col}{start+4}',net+tax,total_style)]
            if internal:
                cost=sum((cents(number(item["qty"])*number(item[field])) for item in doc["items"] for field in ("material","labor")),Decimal(0))
                formula="=0"
                if last>=first:
                    q=letter["qty"]
                    formula="="+"+".join(f"SUMPRODUCT(ROUND({q}{first}:{q}{last}*{letter[k]}{first}:{letter[k]}{last},2))" for k in ("material","labor"))
                totals.extend([(tr("ต้นทุนรวม","Total cost"),formula,cost,money),
                               (tr("กำไรก่อน VAT","Profit before VAT"),f"={col}{start+2}-{col}{start+6}",net-cost,total_style)])
            for label,formula,value,fmt in totals:
                sheet.merge_range(row,1,row,end-1,label,normal)
                if formula:sheet.write_formula(row,end,formula,fmt,float(value))
                else:sheet.write_number(row,end,float(value),fmt)
                row+=1
        row+=1
        # Quotation wording (validity, credit terms) never belongs on a receipt or an order.
        keys=("note",) if receipt else ("delivery","payment","note") if order else ("validity","delivery","payment","note")
        lines=[doc[key] for key in keys if doc.get(key)]
        if receipt:lines.insert(0,tr("ได้รับเงินตามรายการข้างต้นแล้ว","Payment for the items above has been received."))
        original_footer=job["footer"] or "\n".join(lines)
        footer="\n".join(filter(None,[original_footer,None if order else config.get("terms"),
                                      None if order or receipt else config.get("bank"),config.get("footer")]))
        for line in footer.splitlines():
            if line.strip():sheet.merge_range(row,0,row,end,line,normal);row+=1
        if detail:
            for key,label in (("equipmentSpec","Material specification for equipment"),("pipeSpec","Material specification for pipe")):
                if doc.get(key):
                    sheet.merge_range(row,0,row,end,label,group)
                    row+=1
                    for line in doc[key].splitlines():
                        sheet.merge_range(row,0,row,end,line,normal)
                        sheet.set_row(row,30)
                        row+=1
        if inspection:
            for label,key in [(tr("สถานที่ตรวจงาน","Inspection location"),"location"),
                              (tr("ผู้ตรวจสอบงาน","Inspector"),"inspector"),
                              (tr("วันที่นัดตรวจ","Inspection date"),"inspectionDate")]:
                if doc.get(key):
                    sheet.merge_range(row,0,row,end,label+" · "+doc[key],normal);row+=1
        if delivery:
            mid=end//2
            settings=json.loads(doc["issuerSnapshot"]) if doc.get("issuerSnapshot") else {}
            legal_name=settings.get("nameEn" if english else "nameTh",job["issuer"].split("\n",1)[0])
            corporate=re.sub(r"\s*(?:[（(]\s*(?:สำนักงานใหญ่|Head\s+Office)\s*[)）]|(?:[–—,-]\s*|\s+)(?:สำนักงานใหญ่|Head\s+Office))\s*$","",legal_name,flags=re.I)
            left=tr("ผู้ตรวจรับงาน","Accepted by")
            right=tr("ผู้ส่งมอบงาน","Delivered by")
            sheet.merge_range(row,0,row,mid,left,centered)
            sheet.merge_range(row,mid+1,row,end,right+" · "+corporate,centered)
            row+=1
            sheet.set_row(row,42)
            sheet.merge_range(row,0,row,mid,"",centered)
            sheet.merge_range(row,mid+1,row,end,"",centered)
            if signature_image and doc.get("signatureMode")=="chatchay":
                if not place_image(sheet,row,mid+1,base64.b64decode(signature_image.split(",",1)[1]),138,37):
                    raise ValueError("Invalid approved signature image")
            row+=1
            date=tr("วันที่","Date")
            sheet.merge_range(row,0,row,mid,(doc.get("deliveryReceiver") or doc.get("clientSigner") or "")+" · "+date+" "+doc.get("receivedOn",""),centered)
            sheet.merge_range(row,mid+1,row,end,doc["author"]+" · "+date+" "+(doc.get("deliveredOn") or doc["date"]),centered)
        elif signature_image and doc.get("signatureMode","manual")=="chatchay":
            if not place_image(sheet,row,1,base64.b64decode(signature_image.split(",",1)[1]),138,37):
                raise ValueError("Invalid approved signature image")
            sheet.set_row(row,34);row+=1
        if not delivery:
            sheet.merge_range(row,0,row,end,tr("ผู้จัดทำ","Prepared by")+" · "+doc["author"]+"   "+doc["date"],normal)
        sheet.print_area(0,0,row,end)
        sheet.set_footer("&R&P / &N")
        # Keep the printable form first. A separate sheet exposes one editable
        # cell per field for filtering, copying and importing into other books.
        metadata = book.add_worksheet(tr("ข้อมูลเอกสาร", "Document data"))
        metadata.hide_gridlines(2)
        metadata.set_column("A:A", 26)
        metadata.set_column("B:B", 32)
        metadata.set_column("C:C", 70)
        metadata.freeze_panes(1, 2)
        metadata.write_row(0, 0, [tr("หมวด", "Section"), tr("ช่องข้อมูล", "Field"), tr("รายละเอียด", "Value")], header)
        invoice = tr("เอกสาร", "Document")
        client = tr(*party)
        timing = tr("เงื่อนไข", "Terms")
        entries = [
            (invoice, tr("ประเภทเอกสาร", "Document type"), job["title"]),
            (invoice, tr("เลขที่เอกสาร", "Document number"), doc.get("quoteNo")),
            (invoice, tr("วันที่เอกสาร", "Document date"), doc.get("date")),
            (invoice, tr("โครงการ", "Project"), doc.get("project")),
            (invoice, tr("อ้างอิง", "Reference"), doc.get("reference")),
            (client, tr("บริษัท", "Company"), doc.get("customer")),
            (client, tr("ที่อยู่", "Address"), doc.get("address")),
            (client, tr("เลขผู้เสียภาษี", "Tax ID"), doc.get("taxId")),
            (client, tr("สาขา", "Branch"), doc.get("branch")),
            (client, tr("เรียน", "Attention"), doc.get("recipient")),
            (client, tr("โทรศัพท์", "Phone"), doc.get("contact")),
            (client, tr("อีเมล", "Email"), doc.get("customerEmail")),
            (client, "Vendor", doc.get("vendor")),
            (client, tr("ผู้ลงนาม", "Signatory"), doc.get("clientSigner")),
            (invoice, tr("ผู้จัดทำ", "Prepared by"), doc.get("author")),
        ]
        if not inspection:
            entries.append((invoice, tr("เลขใบสั่งซื้อ", "PO number"), doc.get("poNumber")))
        if kind == "quotation":
            entries.extend((timing, label, doc.get(key)) for key, label in [
                ("subject", tr("เรื่อง", "Subject")), ("buyer", tr("ผู้ขอราคา", "Requested by")),
                ("validity", tr("ยืนราคา", "Validity")), ("delivery", tr("ส่งสินค้า", "Delivery")),
                ("payment", tr("ชำระเงิน", "Payment"))])
        if receipt:
            entries.append((timing, tr("ชำระโดย", "Paid by"), doc.get("paymentMethod")))
        if order:
            entries.extend((timing, label, doc.get(key)) for key, label in [
                ("dueDate", tr("กำหนดส่งสินค้า", "Deliver by")), ("delivery", tr("ส่งสินค้า", "Delivery")),
                ("payment", tr("ชำระเงิน", "Payment"))])
        if kind == "billing":
            entries.append((timing, tr("วันครบกำหนด", "Due date"), doc.get("dueDate")))
        if kind == "tax":
            entries.append((invoice, tr("ฉบับ", "Copy status"), tr("สำเนา","Copy") if doc.get("copyKind")=="copy" else tr("ต้นฉบับ","Original")))
        if inspection:
            entries.extend((invoice, label, doc.get(key)) for key,label in [
                ("location",tr("สถานที่ตรวจ","Location")), ("inspectionDate",tr("วันที่นัดตรวจ","Inspection date")),
                ("inspector",tr("ผู้ตรวจสอบ","Inspector")), ("inspectorCompany",tr("บริษัทผู้ตรวจ","Inspection company"))])
            outcomes = {"pending":tr("รอตรวจ","Pending"), "pass":tr("ผ่าน","Accepted"), "revise":tr("ให้แก้ไข","Rework required")}
            entries.append((invoice,tr("ผลตรวจ","Inspection result"),outcomes.get(doc.get("outcome","pending"))))
        if delivery:
            entries.extend((invoice,label,doc.get(key)) for key,label in [
                ("deliveryDept",tr("หน่วยงาน","Department")),
                ("deliveryDetails",tr("รายละเอียดส่งมอบ","Delivery details")),
                ("deliveryReceiver",tr("ผู้ตรวจรับงาน","Accepted by")),
                ("receivedOn",tr("วันที่ตรวจรับ","Acceptance date")),
                ("deliveredOn",tr("วันที่ส่งมอบ","Delivery date"))])
        entries.append((invoice,tr("หมายเหตุ","Notes"),doc.get("note")))
        for idx, (section, label, value) in enumerate(entries,1):
            metadata.write_row(idx,0,[section,label,value or ""],normal)
        metadata.autofilter(0,0,len(entries),2)
        metadata.repeat_rows(0)
        metadata.set_paper(9)
        metadata.fit_to_pages(1,0)
    return stream.getvalue()
