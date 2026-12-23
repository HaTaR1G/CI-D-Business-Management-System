"""Run CI&D BOQ on loopback with a separate development database."""
from getpass import getpass
from pathlib import Path

from backend import auth, database, identities, operations, server

DEV_DATA = Path(__file__).resolve().parents[1] / "data" / "dev"


def run():
    database.CONFIG = DEV_DATA / "disabled-mysql.json"
    if database.CONFIG.exists():
        raise RuntimeError("Remove the unexpected MySQL config from data/dev before starting.")
    server.DB = DEV_DATA / "boq.sqlite3"
    database.HOME_DIR = DEV_DATA
    operations.LOG_DIR = DEV_DATA / "logs"
    server.initialize_database()

    with database.cursor(server.DB) as (cursor, _):
        cursor.execute("SELECT 1 FROM app_identities WHERE role=?", (identities.ADMIN,))
        if not cursor.fetchone():
            password = getpass("New password for local development Admin01: ")
            if len(password) < 12 or password != getpass("Confirm development password: "):
                raise SystemExit("Use at least 12 characters and enter the same password twice.")
            cursor.execute(
                "INSERT INTO app_users(username,password_hash,active) VALUES (?,?,1)",
                ("Admin01", auth.password_hash(password)),
            )
            identities.add(cursor,False,"Admin01","Admin01",identities.ADMIN,"Admin01")

    address = ("127.0.0.1", server.PORT)
    with server.ThreadingHTTPServer(address, server.Handler) as http:
        print(f"CI&D BOQ dev at http://127.0.0.1:{http.server_port} (local SQLite)", flush=True)
        http.serve_forever()


if __name__ == "__main__":
    run()
