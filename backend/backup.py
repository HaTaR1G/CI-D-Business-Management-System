"""Create a consistent backup of the local BOQ document library."""
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def backup(source, directory):
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory, suffix=".partial", delete=False) as temp:
        pending = Path(temp.name)
    try:
        if __package__:
            from . import database
        else:
            import database
        if database.CONFIG.exists():
            database.ready(database.settings())
            with closing(database.mysql(database.settings())) as src, closing(sqlite3.connect(pending)) as dst:
                with src.cursor() as cur:
                    cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                    cur.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
                    for table, columns, schema in [
                        ("companies","name,payload","name TEXT PRIMARY KEY,payload TEXT NOT NULL"),
                        ("documents","id,title,payload","id INTEGER PRIMARY KEY,title TEXT NOT NULL,payload TEXT NOT NULL")]:
                        dst.execute(f"CREATE TABLE {table}({schema})")
                        cur.execute(f"SELECT {columns} FROM {table}")
                        for row in cur:
                            values = tuple(v.decode() if isinstance(v,bytes) else v for v in row)
                            dst.execute(f"INSERT INTO {table} VALUES ("+",".join("?" for _ in row)+")",values)
                    dst.commit()
                    if dst.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                        raise RuntimeError("Backup verification failed")
        else:
            with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
                with closing(sqlite3.connect(pending)) as dst:
                    src.backup(dst)
                    dst.execute("DROP TABLE IF EXISTS app_users")
                    dst.commit()
                    dst.execute("VACUUM")
                    if dst.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                        raise RuntimeError("SQLite integrity check failed")
                    dst.execute("SELECT id FROM documents LIMIT 1")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = directory / f"boq-{stamp}-{pending.stem}.sqlite3"
        pending.rename(target)
        return target
    finally:
        pending.unlink(missing_ok=True)


if __name__ == "__main__":
    print(backup(Path(os.environ.get("BOQ_DB", ROOT / "data" / "boq.sqlite3")), ROOT / "backups"))
