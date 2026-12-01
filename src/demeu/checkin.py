import secrets
from datetime import datetime, timedelta

from flask import current_app, request, url_for

from . import services as S
from .core import audit, duration_hours, now_str
from .db import execute, query, scalar

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LEN = 6
OPEN_BEFORE_H = 3
FMT = "%Y-%m-%d %H:%M"

ROW = """SELECT r.*, e.title, e.starts_at, e.ends_at, e.status AS ev_status, e.address, e.org_id,
    e.city_id, c.name_en AS city_name_en, c.name_ru AS city_name_ru, c.name_kk AS city_name_kk,
    v.full_name, v.avatar_path, v.phone, v.user_id AS vol_user, sh.title AS shift_title,
    sh.starts_at AS shift_start, sh.ends_at AS shift_end, o.name AS org_name
    FROM registrations r JOIN events e USING (event_id) JOIN volunteers v USING (volunteer_id)
    JOIN cities c ON c.city_id = e.city_id JOIN organizations o ON o.org_id = e.org_id
    LEFT JOIN event_shifts sh ON sh.shift_id = r.shift_id AND r.all_shifts = 0"""


def normalize(code):
    return "".join(ch for ch in (code or "").upper() if ch in ALPHABET)[:CODE_LEN]


def ensure_code(registration_id):
    code = scalar("SELECT checkin_code FROM registrations WHERE registration_id=?", (registration_id,))
    while not code:
        candidate = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))
        if not scalar("SELECT 1 FROM registrations WHERE checkin_code=?", (candidate,)):
            execute("UPDATE registrations SET checkin_code=? WHERE registration_id=? AND checkin_code IS NULL",
                    (candidate, registration_id))
            code = scalar("SELECT checkin_code FROM registrations WHERE registration_id=?", (registration_id,))
    return code


def ticket_url(code):
    base = current_app.config.get("PUBLIC_URL") or request.url_root
    return base.rstrip("/") + url_for("org.checkin", code=code)


def window(reg):
    start = reg["shift_start"] or reg["starts_at"]
    end = reg["shift_end"] or reg["ends_at"]
    opens = (datetime.strptime(start, FMT) - timedelta(hours=OPEN_BEFORE_H)).strftime(FMT)
    return opens, end


def find(code):
    code = normalize(code)
    if len(code) != CODE_LEN:
        return None
    return query(ROW + " WHERE r.checkin_code=?", (code,), one=True)


def state(coordinator, reg):
    if not reg or not S.manages(coordinator, reg["event_id"]):
        return "not_found"
    if reg["ev_status"] == "cancelled":
        return "cancelled"
    if reg["status"] == "attended":
        return "already"
    if reg["status"] not in ("approved", "no_show"):
        return "not_approved"
    opens, closes = window(reg)
    now = now_str()
    if now < opens:
        return "too_early"
    if now > closes:
        return "closed"
    return "ok"


def ticket_state(reg):
    if reg["status"] == "attended":
        return "used"
    opens, closes = window(reg)
    now = now_str()
    if now > closes:
        return "expired"
    return "open" if now >= opens else "soon"


def check_in(coordinator, user, code):
    reg = find(code)
    st = state(coordinator, reg)
    if st != "ok":
        return reg, st
    hours = duration_hours(reg["shift_start"] or reg["starts_at"], reg["shift_end"] or reg["ends_at"])
    S.mark_attendance(coordinator, reg["registration_id"], True, min(24, hours), early=True)
    execute("UPDATE registrations SET checked_in_at=?, checked_in_by=? WHERE registration_id=?",
            (now_str(), coordinator["coordinator_id"], reg["registration_id"]))
    audit("checked_in_qr", "registrations", reg["registration_id"], reg["status"], "attended")
    return find(code), "done"
