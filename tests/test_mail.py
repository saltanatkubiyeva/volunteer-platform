import os
import re
import smtplib
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "src"))
for _key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM"):
    os.environ[_key] = ""
from demeu import create_app

PW = "test-only-pass-42"
os.environ["DEMO_PASSWORD"] = PW
SMTP = dict(host="smtp.test", port=587, user="demeu.platform@gmail.com", password="x", sender="demeu.platform@gmail.com")


class FakeSMTP:
    sent = []
    fail = False

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        if FakeSMTP.fail:
            raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


class MailTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.db = os.path.join(cls.tmp, "mail.db")
        subprocess.check_call([sys.executable, os.path.join(BASE, "seed", "seed.py"), "--reset"],
                              env={**os.environ, "DEMEU_DB": cls.db}, stdout=subprocess.DEVNULL)
        cls.app = create_app({"DATABASE": cls.db, "SMTP": SMTP, "MAIL_SYNC": True})
        cls.patch = mock.patch("smtplib.SMTP", FakeSMTP)
        cls.patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()

    def setUp(self):
        FakeSMTP.sent.clear()
        FakeSMTP.fail = False

    def sql(self, q, args=()):
        con = sqlite3.connect(self.db)
        rows = con.execute(q, args).fetchall()
        con.close()
        return rows

    def post(self, c, url, data):
        html = c.get("/contacts").get_data(as_text=True)
        data = dict(data, csrf_token=re.search(r'name="csrf_token" value="([^"]+)"', html).group(1))
        return c.post(url, data=data)

    def register(self, email):
        c = self.app.test_client()
        r = self.post(c, "/register/volunteer", {"full_name": "Real Person", "email": email, "phone": "8 701 555 44 33",
                                                 "birth_date": "2001-05-05", "city_id": 1, "directions": ["1"],
                                                 "password": "Secret123", "password2": "Secret123", "agree": "1"})
        self.assertEqual(r.status_code, 302)

    def last(self, email):
        return self.sql("SELECT status, error, link FROM outbox WHERE to_email=? ORDER BY message_id DESC LIMIT 1", (email,))[0]

    def test_real_account_gets_email(self):
        self.register("real.person@gmail.com")
        self.post(self.app.test_client(), "/forgot", {"email": "real.person@gmail.com"})
        status, error, link = self.last("real.person@gmail.com")
        self.assertEqual((status, error), ("sent", None))
        self.assertEqual(len(FakeSMTP.sent), 1)
        msg = FakeSMTP.sent[0]
        self.assertEqual(msg["To"], "real.person@gmail.com")
        self.assertIn("demeu.platform@gmail.com", msg["From"])
        self.assertIn(link, msg.get_body(("plain",)).get_content())
        self.assertIn(f'href="{link}"', msg.get_body(("html",)).get_content())

    def test_demo_account_is_never_emailed(self):
        self.post(self.app.test_client(), "/forgot", {"email": "volunteer@demeu.kz"})
        self.assertEqual(self.last("volunteer@demeu.kz")[:2], ("skipped", "demo"))
        self.assertEqual(FakeSMTP.sent, [])

    def test_failed_email_can_be_sent_again(self):
        self.register("second.person@gmail.com")
        FakeSMTP.fail = True
        self.post(self.app.test_client(), "/forgot", {"email": "second.person@gmail.com"})
        status, error, _link = self.last("second.person@gmail.com")
        self.assertEqual(status, "failed")
        self.assertIn("not accepted", error)
        mid = self.sql("SELECT MAX(message_id) FROM outbox")[0][0]
        FakeSMTP.fail = False
        admin = self.app.test_client()
        self.post(admin, "/login", {"email": "admin@demeu.kz", "password": PW})
        self.assertIn("Not delivered", admin.get("/admin/outbox").get_data(as_text=True))
        self.post(admin, f"/admin/outbox/{mid}/resend", {})
        self.assertEqual(self.last("second.person@gmail.com")[0], "sent")
        self.assertEqual(len(FakeSMTP.sent), 1)

    def test_without_mail_server_emails_stay_in_outbox(self):
        app = create_app({"DATABASE": self.db, "SMTP": dict(SMTP, host=""), "MAIL_SYNC": True})
        self.register("third.person@gmail.com")
        c = app.test_client()
        self.post(c, "/forgot", {"email": "third.person@gmail.com"})
        self.assertEqual(self.last("third.person@gmail.com")[:2], ("skipped", "no_smtp"))
        self.assertEqual(FakeSMTP.sent, [])


if __name__ == "__main__":
    unittest.main()
