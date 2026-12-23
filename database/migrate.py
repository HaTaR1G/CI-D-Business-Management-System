"""Additive schema through v5.0. Run DDL with the schema owner."""
from backend import management

def statements():
    tables = dict(management.TABLES)
    tables.pop("app_roles", None)
    tables["app_profiles"] = ("username VARCHAR(128) PRIMARY KEY,payload LONGTEXT NOT NULL,"
        "revision INT NOT NULL,FOREIGN KEY(username) REFERENCES app_users(username)")
    tables["app_drafts"] += ",INDEX(owner,updated),FOREIGN KEY(owner) REFERENCES app_users(username)"
    tables["app_audit"] += ",INDEX(occurred),INDEX(actor,occurred)"
    tables["customer_accounts"] += ",INDEX(name_hash,state)"
    tables["engineering_library"] += ",INDEX(kind,shared,updated)"
    tables["employees"] += ",INDEX(status,name)"
    tables["biz_entries"] += ",INDEX(kind,voided,due),INDEX(ref_code,voided),INDEX(project_id,updated),INDEX(updated)"
    tables["biz_projects"] += ",INDEX(due,progress),INDEX(updated)"
    tables["biz_prices"] += ",INDEX(material_id,updated)"
    tables["biz_materials"] += ",INDEX(updated)"
    tables["save_requests"] = ("request_id CHAR(36) PRIMARY KEY,actor VARCHAR(128) NOT NULL,"
        "digest CHAR(64) NOT NULL,document_id BIGINT NOT NULL,"
        "FOREIGN KEY(actor) REFERENCES app_users(username),FOREIGN KEY(document_id) REFERENCES documents(id)")
    for name, columns in tables.items():
        columns = columns.replace("payload TEXT ", "payload LONGTEXT ")
        yield (f"CREATE TABLE IF NOT EXISTS cid_boq.{name} ({columns}) "
               "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin")
    yield ("CREATE TABLE IF NOT EXISTS cid_boq.document_numbers ("
           "kind VARCHAR(24) NOT NULL,number_hash BINARY(32) NOT NULL,document_id BIGINT NOT NULL UNIQUE,"
           "PRIMARY KEY(kind,number_hash),FOREIGN KEY(document_id) REFERENCES documents(id)) "
           "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin")

if __name__ == "__main__":
    print(";\n".join(statements())+";")
