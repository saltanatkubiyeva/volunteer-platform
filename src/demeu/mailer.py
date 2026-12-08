import os
import re
import smtplib
import sqlite3
import ssl
import threading
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from flask import current_app, g, has_request_context, request
from markupsafe import escape

from .db import execute, scalar
from .migrations import connect

URL_RE = re.compile(r"https?://[^\s<]+")


def settings():
    port = os.environ.get("SMTP_PORT", "").strip()
    return dict(host=os.environ.get("SMTP_HOST", "").strip(), port=int(port) if port.isdigit() else 587,
                user=os.environ.get("SMTP_USER", "").strip(), password=os.environ.get("SMTP_PASSWORD", "").replace(" ", ""),
                sender=os.environ.get("MAIL_FROM", "").strip() or os.environ.get("SMTP_USER", "").strip())


def enabled():
    smtp = current_app.config.get("SMTP") or {}
    return bool(smtp.get("host") and smtp.get("sender"))


def is_demo(email):
    return bool(scalar("""SELECT 1 FROM users WHERE email=? AND is_demo=1
                          UNION ALL SELECT 1 FROM deed_requests WHERE contact_email=? AND is_demo=1 LIMIT 1""",
                       (email, email)))


def absolute(link):
    if not link or not link.startswith("/"):
        return link
    base = current_app.config.get("PUBLIC_URL") or (request.host_url if has_request_context() else "")
    return base.rstrip("/") + link if base else link


def queue(user_id, to_email, subject, body, link=None):
    link = absolute(link)
    if not enabled():
        status, error = "skipped", "no_smtp"
    elif is_demo(to_email):
        status, error = "skipped", "demo"
    else:
        status, error = "queued", None
    mid = execute("INSERT INTO outbox (user_id, to_email, subject, body, link, status, error) VALUES (?,?,?,?,?,?,?)",
                  (user_id, to_email, subject, body, link, status, error))
    if status == "queued":
        later(mid)
    return mid


def later(message_id):
    if has_request_context():
        g.setdefault("mail_ids", []).append(message_id)
    else:
        start(current_app._get_current_object(), [message_id])


def flush(resp):
    ids = g.pop("mail_ids", None)
    if ids and resp.status_code < 500:
        start(current_app._get_current_object(), ids)
    return resp


def start(app, ids):
    if app.config.get("MAIL_SYNC"):
        send_all(app, ids)
    else:
        threading.Thread(target=send_all, args=(app, ids), daemon=True).start()


def send_all(app, ids):
    conn = connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    try:
        for mid in ids:
            row = conn.execute("SELECT * FROM outbox WHERE message_id=? AND status='queued'", (mid,)).fetchone()
            if not row:
                continue
            try:
                deliver(app.config["SMTP"], row)
                conn.execute("UPDATE outbox SET status='sent', error=NULL, sent_at=datetime('now','localtime') "
                             "WHERE message_id=?", (mid,))
            except (smtplib.SMTPException, OSError) as e:
                conn.execute("UPDATE outbox SET status='failed', error=? WHERE message_id=?", (str(e)[:300], mid))
    finally:
        conn.close()


def _linkify(part):
    out = str(escape(part))
    out = URL_RE.sub(lambda m: f'<a href="{m.group(0)}" style="color:#4d7c0f">{m.group(0)}</a>', out)
    return out.replace("\n", "<br>")


def build(smtp, row):
    msg = EmailMessage()
    msg["Subject"] = row["subject"]
    msg["From"] = formataddr(("DEMEU", smtp["sender"]))
    msg["To"] = row["to_email"]
    msg["Message-ID"] = make_msgid(domain=smtp["sender"].rpartition("@")[2] or None)
    text = row["body"]
    if row["link"] and row["link"] not in text:
        text += "\n\n" + row["link"]
    msg.set_content(text)
    html = "".join(f'<p style="margin:0 0 14px">{_linkify(p)}</p>' for p in text.split("\n\n") if p.strip())
    msg.add_alternative(
        f'<div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.55;color:#09090b;max-width:560px">'
        f'<p style="font-size:22px;font-weight:800;letter-spacing:-0.5px;margin:0 0 22px">DEMEU</p>{html}</div>',
        subtype="html")
    return msg


def deliver(smtp, row):
    msg = build(smtp, row)
    context = ssl.create_default_context()
    if smtp["port"] == 465:
        server = smtplib.SMTP_SSL(smtp["host"], smtp["port"], timeout=20, context=context)
    else:
        server = smtplib.SMTP(smtp["host"], smtp["port"], timeout=20)
    with server:
        if smtp["port"] != 465:
            server.starttls(context=context)
        if smtp["user"]:
            server.login(smtp["user"], smtp["password"])
        server.send_message(msg)


def resend(message_id):
    if not enabled():
        return False
    row = scalar("SELECT to_email FROM outbox WHERE message_id=? AND status IN ('failed','skipped')", (message_id,))
    if not row or is_demo(row):
        return False
    execute("UPDATE outbox SET status='queued', error=NULL WHERE message_id=?", (message_id,))
    later(message_id)
    return True
