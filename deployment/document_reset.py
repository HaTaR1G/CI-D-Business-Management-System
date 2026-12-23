"""Plan or apply a confirmed test-document reset against the private BOQ MySQL ledger."""
import argparse
from contextlib import closing
from getpass import getpass
import hashlib
import json
from pathlib import Path
import re
import sys
import uuid

import pymysql

from backend import database, lifecycle, management, mysql_backup, workflow


DOCUMENT_TABLES=(
    ("save_requests","document_id"),
    ("customer_documents","document_id"),
    ("document_numbers","document_id"),
    ("document_lifecycle","document_id"),
    ("documents","id"),
)
DRAFT_TABLES=(("draft_lifecycle","draft_id"),("app_drafts","id"))


def scoped_rows(cur, tables, ids, verb):
    counts={}
    for table,column in tables:
        counts[table]=0
        if not ids:
            continue
        sql=f"WHERE {column} IN ("+",".join(["%s"]*len(ids))+")"
        if verb=="SELECT":
            cur.execute(f"SELECT COUNT(*) FROM {table} {sql}",tuple(ids))
            counts[table]=cur.fetchone()[0]
        elif verb=="DELETE":
            cur.execute(f"DELETE FROM {table} {sql}",tuple(ids))
            counts[table]=cur.rowcount
        else:
            raise ValueError("Invalid reset operation")
    return counts


def preview(cur,document_ids,draft_ids,year,series):
    if not 1900<=year<=9999 or not re.fullmatch("[A-Z]{1,3}",series):
        raise ValueError("Enter a valid year and series")
    cur.execute("SELECT MAX(version) FROM schema_versions")
    if cur.fetchone()[0]!=management.SCHEMA_VERSION:
        raise ValueError("This reset requires the current BOQ database schema")
    cur.execute(
        "SELECT d.id,d.title,d.payload,COALESCE(l.state,'active'),l.approved_at,l.changed "
        "FROM documents d LEFT JOIN document_lifecycle l ON l.document_id=d.id ORDER BY d.id"
    )
    rows=cur.fetchall()
    documents={ident:(json.loads(payload),state,approved) for ident,_,payload,state,approved,_ in rows}
    cur.execute(
        "SELECT d.id,d.owner,d.revision,d.payload,d.updated,COALESCE(l.state,'active'),l.changed "
        "FROM app_drafts d LEFT JOIN draft_lifecycle l ON l.draft_id=d.id ORDER BY d.id"
    )
    drafts=cur.fetchall()
    doc_ids=sorted(set(document_ids))
    chosen_drafts=sorted({row[0] for row in drafts} if draft_ids is None else set(draft_ids))
    if not set(doc_ids)<=documents.keys() or not set(chosen_drafts)<={row[0] for row in drafts}:
        raise ValueError("The selection contains an unknown document or draft")
    if not doc_ids and not chosen_drafts:
        raise ValueError("Select at least one document or draft")
    targets=[]
    names=set()
    for ident in doc_ids:
        doc,state,approved=documents[ident]
        kind=doc.get("docType","quotation")
        number=doc.get("quoteNo","")
        if kind in lifecycle.ACCOUNTING or state=="cancelled" or approved:
            raise ValueError(f"Document {ident} is protected")
        if state not in ("active","deleted","purged"):
            raise ValueError(f"Document {ident} has an unsupported state")
        targets.append({"id":ident,"kind":kind,"number":number,"state":state})
        if kind in ("quotation","detail") and number:
            names.add(number.strip().casefold())
    remaining=[
        doc for ident,(doc,_,_) in documents.items() if ident not in doc_ids
    ]+[
        json.loads(row[3]) for row in drafts if row[0] not in chosen_drafts
    ]
    identifiers={str(ident) for ident in doc_ids}
    for doc in remaining:
        if (any(str(doc.get(key,"")).strip() in identifiers for key in ("archiveId","sourceId"))
                or any(item.get("quotationRef","").strip().casefold() in names for item in doc.get("items",()))):
            raise ValueError("A document or draft that will be kept refers to a selected document")

    cur.execute("SELECT kind,number_hash,document_id FROM document_numbers ORDER BY kind,number_hash")
    numbers=[(kind,digest.hex(),ident) for kind,digest,ident in cur.fetchall()]
    prefixes=management.settings(cur)["prefixes"]
    prior=workflow.ledger_state(cur)
    active_numbers=[(kind,documents[ident][0].get("quoteNo","").strip().casefold())
                    for kind,_,ident in numbers if ident not in doc_ids]
    rotate_kinds=sorted({kind for kind,_ in active_numbers})
    ledger={"series":{"year":year,"code":series,"kinds":rotate_kinds}}
    beginnings={}
    for kind in sorted(prefixes):
        prefix=workflow.number_prefix(prefixes,kind,year,ledger)
        if any(k==kind and raw.startswith(prefix.casefold()) for k,raw in active_numbers):
            raise ValueError(f"Number series {prefix} has already been used")
        beginnings[kind]=prefix+"0001"
    counts=scoped_rows(cur,DOCUMENT_TABLES,doc_ids,"SELECT")|scoped_rows(cur,DRAFT_TABLES,chosen_drafts,"SELECT")
    fingerprint=hashlib.sha256(json.dumps(
        [rows,drafts,numbers,prior,prefixes,counts],ensure_ascii=False,sort_keys=True
    ).encode()).hexdigest()
    return {"format":"cid-boq-test-reset-v1","fingerprint":fingerprint,"year":year,"series":series,
            "rotateKinds":rotate_kinds,"documents":targets,"draftIds":chosen_drafts,
            "remainingDocuments":len(rows)-len(doc_ids),"remainingDrafts":len(drafts)-len(chosen_drafts),
            "counts":counts,"starts":beginnings}


def verify_delete_access(cur,tables):
    for table,_ in tables:
        try:
            cur.execute(f"EXPLAIN DELETE FROM {table} WHERE 1=0")
            cur.fetchall()
        except pymysql.OperationalError as error:
            if error.args[0] not in (1142,1143):
                raise
            raise PermissionError(
                f"The MySQL account cannot delete from {table}. Use an authorized BOQ maintenance account."
            ) from error


def apply(cur,approved,backup_directory,actor):
    """Run in one transaction. The caller commits only after every check succeeds."""
    workflow.lock(cur,True)
    doc_ids=[item["id"] for item in approved["documents"]]
    draft_ids=approved["draftIds"]
    current=preview(cur,doc_ids,draft_ids,approved["year"],approved["series"])
    if current!=approved:
        raise ValueError("The ledger changed. Generate and review a new plan before applying")
    cur.execute("SELECT i.id,i.username FROM app_identities i JOIN app_users u ON i.account_key=u.username "
                "WHERE i.login_key=%s AND i.role='admin' AND u.active=1",(actor.casefold(),))
    administrator=cur.fetchone()
    if administrator is None:
        raise PermissionError("An active BOQ Administrator must own the reset audit entry")
    tables=(DOCUMENT_TABLES if doc_ids else ())+(DRAFT_TABLES if draft_ids else ())
    verify_delete_access(cur,tables)
    backup=mysql_backup.backup(backup_directory)
    counts=scoped_rows(cur,DOCUMENT_TABLES,doc_ids,"DELETE")|scoped_rows(cur,DRAFT_TABLES,draft_ids,"DELETE")
    if counts!=approved["counts"]:
        raise RuntimeError("The affected rows differ from the approved plan")
    generation=str(uuid.uuid4())
    ledger={"generation":generation,
            "series":{"year":approved["year"],"code":approved["series"],"kinds":approved["rotateKinds"]}}
    value=json.dumps(ledger,separators=(",",":"))
    if workflow.ledger_state(cur):
        cur.execute("UPDATE app_settings SET payload=%s WHERE name='document-ledger'",(value,))
    else:
        cur.execute("INSERT INTO app_settings(name,payload) VALUES ('document-ledger',%s)",(value,))
    management.mark(cur,True,{"id":administrator[0],"username":administrator[1]},"ledger.test_reset",
                    f'{approved["fingerprint"][:24]}:{len(doc_ids)} documents:{len(draft_ids)} drafts')
    return {"backup":str(backup),"counts":counts,"starts":approved["starts"],"generation":generation}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="operation",required=True)
    plan=commands.add_parser("plan")
    plan.add_argument("destination",type=Path)
    plan.add_argument("--documents",type=int,nargs="+",default=[])
    plan.add_argument("--all-drafts",action="store_true")
    plan.add_argument("--year",type=int,required=True)
    plan.add_argument("--series",required=True)
    reset=commands.add_parser("apply")
    reset.add_argument("plan",type=Path)
    reset.add_argument("backup_directory",type=Path)
    reset.add_argument("--confirm",required=True,help="Full SHA-256 fingerprint from the approved plan")
    reset.add_argument("--mysql-user",required=True)
    reset.add_argument("--actor",required=True,help="Responsible BOQ Administrator username")
    reset.add_argument("--result-file",type=Path,help="Write the reset result as UTF-8 JSON")
    args=parser.parse_args()
    if args.operation=="plan":
        with database.cursor(None) as (cur,mysql):
            if not mysql:raise RuntimeError("Private BOQ MySQL is required")
            result=preview(cur,args.documents,None if args.all_drafts else (),args.year,args.series)
        with args.destination.open("x",encoding="utf-8") as stream:
            json.dump(result,stream,ensure_ascii=False,indent=2)
    else:
        approved=json.loads(args.plan.read_text("utf-8"))
        if approved.get("format")!="cid-boq-test-reset-v1" or approved.get("fingerprint")!=args.confirm:
            parser.error("An explicit approval fingerprint matching the plan is required")
        cfg=database.settings()
        try:
            if not sys.stdin.isatty():
                raise RuntimeError("Use a local interactive console for password entry")
            password=getpass("MySQL maintenance account password: ")
            with closing(pymysql.connect(host="127.0.0.1",port=cfg["port"],user=args.mysql_user,
                                       password=password,database="cid_boq",charset="utf8mb4",
                                       connect_timeout=4,read_timeout=90,write_timeout=30)) as conn:
                with conn.cursor() as cur:
                    result=apply(cur,approved,args.backup_directory,args.actor)
                conn.commit()
        except (OSError,ValueError,RuntimeError,pymysql.MySQLError) as error:
            if args.result_file:
                args.result_file.write_text(json.dumps({"error":str(error)}),"utf-8")
            parser.exit(1,f"{error}\n")
        if args.result_file:
            args.result_file.write_text(json.dumps(result,indent=2),"utf-8")
    print(json.dumps(result,ensure_ascii=True,indent=2))


if __name__=="__main__":
    main()
