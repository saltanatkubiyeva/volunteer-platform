import os
import sys

from demeu import migrations as M
from demeu.backups import create_backup
from demeu.db import upgrade_db

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance", "demeu.db")
SCHEMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demeu", "schema.sql")
USAGE = """Usage:
  python migrate.py status          show the database version and all migrations
  python migrate.py new "title"     create an empty migration file
  python migrate.py up              apply pending migrations (a backup is made first)
  python migrate.py down            roll back the last migration (a backup is made first)"""


def show_status(conn):
    print("Database version:", M.current_version(conn) or "none")
    for r in M.status(conn):
        when = f"  {r['applied_at']}  {r['duration_ms']} ms" if r.get("applied_at") else ""
        print(f"  {r['version']}  {r['state']:<8} {r['name']}{when}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "new":
        if len(sys.argv) < 3:
            sys.exit(USAGE)
        print("Created", os.path.relpath(M.create(" ".join(sys.argv[2:]))))
        return
    if cmd not in ("status", "up", "down"):
        sys.exit(USAGE)
    if not os.path.exists(DB):
        sys.exit("No database yet. Run: python seed.py")
    upgrade_db(DB, SCHEMA)
    conn = M.connect(DB)
    try:
        if cmd == "up":
            todo = M.pending(conn)
            if not todo:
                print("Nothing to apply.")
            else:
                print("Backup:", create_backup(DB, "migrate"))
                for m in todo:
                    M.apply_one(conn, m)
                    print("Applied", m["file"])
        elif cmd == "down":
            if not M.current_version(conn):
                sys.exit("Nothing to roll back.")
            print("Backup:", create_backup(DB, "migrate"))
            m = M.rollback_last(conn)
            print("Rolled back", m["file"])
        show_status(conn)
    except M.MigrationError as e:
        sys.exit(f"Migration {e.version} failed, nothing was changed: {e.detail}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
