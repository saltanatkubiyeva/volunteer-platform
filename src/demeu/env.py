import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
INSTANCE_DIR = os.path.join(ROOT, "instance")
SRC_DIR = os.path.join(ROOT, "src")


def load_env(path=os.path.join(ROOT, ".env")):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()


def db_path():
    return os.environ.get("DEMEU_DB") or os.path.join(INSTANCE_DIR, "demeu.db")
