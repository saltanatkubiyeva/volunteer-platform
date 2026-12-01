import os
import sys

from demeu.env import db_path
from demeu.backups import create_backup, list_backups

DB = db_path()

if __name__ == "__main__":
    if not os.path.exists(DB):
        sys.exit("Database not found: " + DB)
    if "--list" in sys.argv:
        for b in list_backups(DB):
            print(f"{b['name']}  {b['size'] // 1024} KB")
    else:
        name = create_backup(DB, "manual")
        print("Backup created: instance/backups/" + name)
