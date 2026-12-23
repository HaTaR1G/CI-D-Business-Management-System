"""Stable account identities and permissions, independent of login names."""
import uuid

ADMIN = "admin"
CEO = "ceo"
STANDARD = "standard"

TABLES = {
    "app_identities": (
        "id CHAR(36) PRIMARY KEY,account_key VARCHAR(128) NOT NULL UNIQUE,"
        "username VARCHAR(128) NOT NULL,login_key VARCHAR(128) NOT NULL UNIQUE,"
        "legacy_username VARCHAR(128),default_name VARCHAR(150) NOT NULL,role VARCHAR(16) NOT NULL,"
        "session_version INTEGER NOT NULL DEFAULT 0,legacy_unscoped INTEGER NOT NULL DEFAULT 0,"
        "FOREIGN KEY(account_key) REFERENCES app_users(username)"
    ),
    "app_audit_actors": (
        "audit_id VARCHAR(36) PRIMARY KEY,user_id CHAR(36) NOT NULL,"
        "FOREIGN KEY(audit_id) REFERENCES app_audit(id),"
        "FOREIGN KEY(user_id) REFERENCES app_identities(id)"
    ),
}


def add(cur, mysql, account_key, username, role, legacy=None, default_name=None):
    marker = "%s" if mysql else "?"
    ident = str(uuid.uuid4())
    cur.execute(
        "INSERT INTO app_identities(id,account_key,username,login_key,legacy_username,default_name,role) VALUES ("
        + ",".join([marker] * 7) + ")",
        (ident, account_key, username, username.casefold(), legacy, default_name or username, role),
    )
    return ident


def migrate(cur, mysql):
    # The v3 username is retained as an immutable key for existing foreign keys.
    cur.execute(
        "SELECT u.username FROM app_users u LEFT JOIN app_identities i ON i.account_key=u.username "
        "WHERE i.id IS NULL ORDER BY u.username"
    )
    roles = {"Admin01": ADMIN, "Chatchay": CEO}
    for (name,) in cur.fetchall():
        add(cur, mysql, name, name, roles.get(name, STANDARD), name,
            "Mr.Chatchay Saetan" if name == "Chatchay" else name)
        if name == "Chatchay":
            marker = "%s" if mysql else "?"
            cur.execute(f"UPDATE app_identities SET legacy_unscoped=1 WHERE account_key={marker}",(name,))
