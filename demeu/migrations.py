import hashlib
import os
import re
import sqlite3
import time
from datetime import datetime

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "migrations")
FILE_RE = re.compile(r"^(\d{3})_([a-z0-9_]+)\.sql$")
SECTION_RE = re.compile(r"^--\s*(up|down)\s*$", re.I | re.M)

TABLE = """CREATE TABLE IF NOT EXISTS schema_migrations (
    version      TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    checksum     TEXT NOT NULL,
    applied_at   TEXT NOT NULL,
    duration_ms  INTEGER NOT NULL DEFAULT 0
)"""


class MigrationError(Exception):
    def __init__(self, version, detail):
        super().__init__(f"{version}: {detail}")
        self.version = version
        self.detail = detail


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse(text):
    parts = {"up": "", "down": ""}
    marks = list(SECTION_RE.finditer(text))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        parts[m.group(1).lower()] = text[m.end():end].strip()
    return parts


def statements(sql):
    out, buf = [], ""
    for line in sql.splitlines(keepends=True):
        if not buf and (not line.strip() or line.lstrip().startswith("--")):
            continue
        buf += line
        if sqlite3.complete_statement(buf):
            out.append(buf.strip())
            buf = ""
    if buf.strip():
        out.append(buf.strip())
    return out


def discover(folder=FOLDER):
    items = []
    if not os.path.isdir(folder):
        return items
    for name in sorted(os.listdir(folder)):
        m = FILE_RE.match(name)
        if not m:
            continue
        path = os.path.join(folder, name)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        parts = parse(text)
        items.append(dict(version=m.group(1), name=m.group(2), file=name, path=path, up=parts["up"],
                          down=parts["down"], checksum=hashlib.sha256(text.encode("utf-8")).hexdigest()))
    return items


def ensure_table(conn):
    conn.execute(TABLE)


def applied(conn):
    ensure_table(conn)
    return {r[0]: dict(version=r[0], name=r[1], checksum=r[2], applied_at=r[3], duration_ms=r[4])
            for r in conn.execute("SELECT version, name, checksum, applied_at, duration_ms FROM schema_migrations")}


def status(conn, folder=FOLDER):
    done = applied(conn)
    rows = []
    files = discover(folder)
    for m in files:
        row = done.get(m["version"])
        state = "pending" if not row else ("changed" if row["checksum"] != m["checksum"] else "applied")
        rows.append(dict(m, state=state, applied_at=row["applied_at"] if row else None,
                         duration_ms=row["duration_ms"] if row else None))
    known = {m["version"] for m in files}
    for v, row in sorted(done.items()):
        if v not in known:
            rows.append(dict(row, file=None, up="", down="", state="missing"))
    rows.sort(key=lambda r: r["version"])
    return rows


def current_version(conn):
    ensure_table(conn)
    return conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]


def pending(conn, folder=FOLDER):
    return [r for r in status(conn, folder) if r["state"] == "pending"]


def _run(conn, sql):
    for st in statements(sql):
        conn.execute(st)


def apply_one(conn, m):
    started = time.perf_counter()
    conn.execute("BEGIN")
    try:
        _run(conn, m["up"])
        conn.execute("INSERT INTO schema_migrations (version, name, checksum, applied_at, duration_ms) VALUES (?,?,?,?,?)",
                     (m["version"], m["name"], m["checksum"], _now(), round((time.perf_counter() - started) * 1000)))
        conn.execute("COMMIT")
    except sqlite3.Error as e:
        conn.execute("ROLLBACK")
        raise MigrationError(m["version"], str(e)) from e


def rollback_last(conn, folder=FOLDER):
    version = current_version(conn)
    if not version:
        return None
    m = next((x for x in discover(folder) if x["version"] == version), None)
    if not m:
        raise MigrationError(version, "migration file not found")
    if not m["down"]:
        raise MigrationError(version, "migration has no -- down section")
    conn.execute("BEGIN")
    try:
        _run(conn, m["down"])
        conn.execute("DELETE FROM schema_migrations WHERE version=?", (version,))
        conn.execute("COMMIT")
    except sqlite3.Error as e:
        conn.execute("ROLLBACK")
        raise MigrationError(version, str(e)) from e
    return m


def connect(db_path):
    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def migrate(db_path, folder=FOLDER, backup=True):
    conn = connect(db_path)
    try:
        todo = pending(conn, folder)
        if todo and backup:
            from .backups import create_backup
            create_backup(db_path, "migrate")
        for m in todo:
            apply_one(conn, m)
        return todo
    finally:
        conn.close()


def mark_all_applied(conn, folder=FOLDER):
    ensure_table(conn)
    for m in discover(folder):
        conn.execute("""INSERT OR IGNORE INTO schema_migrations (version, name, checksum, applied_at, duration_ms)
                        VALUES (?,?,?,?,0)""", (m["version"], m["name"], m["checksum"], _now()))


def create(title, folder=FOLDER):
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:50] or "change"
    os.makedirs(folder, exist_ok=True)
    numbers = [int(m["version"]) for m in discover(folder)]
    version = f"{(max(numbers) if numbers else 0) + 1:03d}"
    path = os.path.join(folder, f"{version}_{slug}.sql")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"-- {title}\n\n-- up\n\n\n-- down\n\n")
    return path


def table_sizes(conn):
    names = [r[0] for r in conn.execute("""SELECT name FROM sqlite_master WHERE type='table'
                                           AND name NOT LIKE 'sqlite_%' ORDER BY name""")]
    return [(n, conn.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0]) for n in names]
