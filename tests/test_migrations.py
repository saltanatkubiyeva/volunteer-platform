import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from demeu import migrations as M


def write(folder, name, up, down=""):
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        f.write(f"-- {name}\n\n-- up\n{up}\n\n-- down\n{down}\n")


class MigrationTests(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.folder = os.path.join(self.dir, "migrations")
        os.makedirs(self.folder)
        self.db = os.path.join(self.dir, "test.db")
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE organizations (org_id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        conn.execute("INSERT INTO organizations (name) VALUES ('Green Steppe')")
        conn.commit()
        conn.close()
        write(self.folder, "001_baseline.sql", "")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def columns(self):
        conn = sqlite3.connect(self.db)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(organizations)")]
        conn.close()
        return cols

    def test_apply_and_roll_back(self):
        write(self.folder, "002_add_instagram.sql", "ALTER TABLE organizations ADD COLUMN instagram TEXT;",
              "ALTER TABLE organizations DROP COLUMN instagram;")
        done = M.migrate(self.db, self.folder, backup=False)
        self.assertEqual([m["version"] for m in done], ["001", "002"])
        self.assertIn("instagram", self.columns())
        self.assertEqual(M.migrate(self.db, self.folder, backup=False), [])
        conn = M.connect(self.db)
        self.assertEqual(M.current_version(conn), "002")
        M.rollback_last(conn, self.folder)
        self.assertEqual(M.current_version(conn), "001")
        self.assertEqual(M.pending(conn, self.folder)[0]["version"], "002")
        conn.close()
        self.assertNotIn("instagram", self.columns())

    def test_failed_migration_changes_nothing(self):
        write(self.folder, "002_broken.sql", "ALTER TABLE organizations ADD COLUMN phone TEXT;\nINSERT INTO nowhere VALUES (1);")
        with self.assertRaises(M.MigrationError) as err:
            M.migrate(self.db, self.folder, backup=False)
        self.assertEqual(err.exception.version, "002")
        self.assertNotIn("phone", self.columns())
        conn = M.connect(self.db)
        self.assertEqual(M.current_version(conn), "001")
        conn.close()

    def test_edited_file_is_reported(self):
        M.migrate(self.db, self.folder, backup=False)
        write(self.folder, "001_baseline.sql", "SELECT 1;")
        conn = M.connect(self.db)
        self.assertEqual(M.status(conn, self.folder)[0]["state"], "changed")
        conn.close()

    def test_new_database_starts_at_latest_version(self):
        write(self.folder, "002_add_instagram.sql", "ALTER TABLE organizations ADD COLUMN instagram TEXT;")
        conn = M.connect(self.db)
        M.mark_all_applied(conn, self.folder)
        self.assertEqual(M.current_version(conn), "002")
        self.assertEqual(M.pending(conn, self.folder), [])
        conn.close()

    def test_create_numbers_files(self):
        path = M.create("Add Instagram to organizations!", self.folder)
        self.assertEqual(os.path.basename(path), "002_add_instagram_to_organizations.sql")
        self.assertEqual(M.parse(open(path, encoding="utf-8").read()), {"up": "", "down": ""})

    def test_statements_split(self):
        sql = """-- comment
CREATE TABLE a (x TEXT DEFAULT 'a;b');
CREATE TRIGGER t AFTER INSERT ON a BEGIN UPDATE a SET x = 'y'; END;
"""
        self.assertEqual(len(M.statements(sql)), 2)


if __name__ == "__main__":
    unittest.main()
