import os
import socket
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
if not os.path.exists(os.path.join(BASE, "instance", "demeu.db")):
    subprocess.check_call([sys.executable, os.path.join(BASE, "seed.py")])

from demeu import create_app
from demeu.backups import daily_backup

app = create_app()
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.jinja_env.auto_reload = True
daily_backup(app.config["DATABASE"])


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    lan = "--lan" in sys.argv
    host = "0.0.0.0" if lan else "127.0.0.1"
    if lan:
        app.config["PUBLIC_URL"] = f"http://{lan_ip()}:{port}"
    if os.environ.get("WERKZEUG_RUN_MAIN"):
        print(f"\n  DEMEU is running:  http://127.0.0.1:{port}")
        if lan:
            print(f"  On your phone (same Wi-Fi):  {app.config['PUBLIC_URL']}")
        print()
    app.run(host=host, port=port, debug=False, use_reloader=True)
