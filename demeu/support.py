import os
from datetime import datetime, timedelta

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template, request,
                   send_from_directory, url_for)

from . import services as S
from .core import _, audit, notify, now_str, role_required, save_upload
from .db import execute, query, scalar, transaction
from .forms import clean

bp = Blueprint("support", __name__, url_prefix="/support")

TOPICS = ("account", "event", "hours", "verification", "bug", "other")
STATUSES = ("open", "answered", "resolved")
IMAGE_EXT = {"png", "jpg", "jpeg", "webp"}
OVERDUE_H = 24
TEMPLATES = ("hours", "verification", "password", "bug", "more_info")
FMT = "%Y-%m-%d %H:%M"

ROW = """SELECT r.*, u.email, u.role, COALESCE(v.full_name, c.full_name, u.email) AS author_name,
    v.volunteer_id, v.avatar_path, o.name AS org_name, o.org_id, e.title AS event_title,
    a.email AS assignee_email, COALESCE(av.full_name, ac.full_name, a.email) AS assignee_name,
    (SELECT COUNT(*) FROM support_messages m WHERE m.request_id = r.request_id) AS n_messages,
    (SELECT MAX(created_at) FROM support_messages m WHERE m.request_id = r.request_id) AS last_at
    FROM support_requests r JOIN users u ON u.user_id = r.user_id
    LEFT JOIN volunteers v ON v.user_id = u.user_id LEFT JOIN coordinators c ON c.user_id = u.user_id
    LEFT JOIN organizations o ON o.org_id = c.org_id LEFT JOIN events e ON e.event_id = r.event_id
    LEFT JOIN users a ON a.user_id = r.assigned_to LEFT JOIN volunteers av ON av.user_id = a.user_id
    LEFT JOIN coordinators ac ON ac.user_id = a.user_id"""


def _ts():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")


def unread_for(user_id):
    return scalar("""SELECT COUNT(*) FROM support_requests WHERE user_id=? AND last_staff_at IS NOT NULL
                     AND last_staff_at > COALESCE(user_seen_at, '')""", (user_id,))


def open_count():
    return scalar("SELECT COUNT(*) FROM support_requests WHERE status='open'")


def waiting_hours(row):
    if row["status"] != "open" or not row["waiting_since"]:
        return None
    delta = datetime.now() - datetime.strptime(row["waiting_since"][:16], FMT)
    return max(0, int(delta.total_seconds() // 3600))


def get(request_id):
    return query(ROW + " WHERE r.request_id=?", (request_id,), one=True)


def messages(request_id):
    return query("""SELECT m.*, COALESCE(v.full_name, c.full_name, u.email) AS author_name, v.avatar_path
        FROM support_messages m LEFT JOIN users u ON u.user_id = m.user_id
        LEFT JOIN volunteers v ON v.user_id = u.user_id LEFT JOIN coordinators c ON c.user_id = u.user_id
        WHERE m.request_id=? ORDER BY m.created_at, m.message_id""", (request_id,))


def related_events(user):
    if user["role"] == "volunteer":
        return query("""SELECT DISTINCT e.event_id, e.title, e.starts_at FROM registrations r JOIN events e USING (event_id)
            JOIN volunteers v USING (volunteer_id) WHERE v.user_id=? AND e.deleted_at IS NULL
            ORDER BY e.starts_at DESC LIMIT 30""", (user["user_id"],))
    return query("""SELECT e.event_id, e.title, e.starts_at FROM events e JOIN coordinators c ON c.user_id=?
        WHERE e.event_id IN (SELECT event_id FROM org_events WHERE org_id=c.org_id) AND e.deleted_at IS NULL
        ORDER BY e.starts_at DESC LIMIT 30""", (user["user_id"],))


def _message(request_id, author_id, body, file_path, staff):
    return execute("""INSERT INTO support_messages (request_id, user_id, is_staff, body, file_path, created_at)
                      VALUES (?,?,?,?,?,?)""", (request_id, author_id, 1 if staff else 0, body, file_path, now_str()))


def _check(body, subject=None):
    if subject is not None and not 5 <= len(subject) <= 120:
        raise S.RuleError("err_support_subject")
    if len(body) < 10:
        raise S.RuleError("err_support_body")


def create(user, topic, subject, body, event_id=None, file_path=None):
    if topic not in TOPICS:
        raise S.RuleError("err_required")
    _check(body, subject)
    if event_id and event_id not in {e["event_id"] for e in related_events(user)}:
        event_id = None
    now = now_str()
    with transaction():
        rid = execute("""INSERT INTO support_requests (user_id, topic, subject, event_id, created_at, waiting_since,
                         user_seen_at) VALUES (?,?,?,?,?,?,?)""",
                      (user["user_id"], topic, subject, event_id, now, now, _ts()))
        _message(rid, user["user_id"], body, file_path, False)
        audit("support_created", "support_requests", rid, None, topic)
    return rid


def user_reply(user, req, body, file_path=None):
    _check(body)
    now = now_str()
    with transaction():
        _message(req["request_id"], user["user_id"], body, file_path, False)
        execute("""UPDATE support_requests SET status='open', resolved_at=NULL, helpful=NULL, user_seen_at=?,
                   waiting_since=CASE WHEN status='open' THEN COALESCE(waiting_since, ?) ELSE ? END WHERE request_id=?""",
                (_ts(), now, now, req["request_id"]))
        if req["status"] == "resolved":
            audit("support_reopened", "support_requests", req["request_id"], "resolved", "open")


def staff_reply(admin, req, body, file_path=None, close=False):
    _check(body)
    now = now_str()
    status = "resolved" if close else "answered"
    with transaction():
        _message(req["request_id"], admin["user_id"], body, file_path, True)
        execute("""UPDATE support_requests SET status=?, waiting_since=NULL, last_staff_at=?,
                   first_reply_at=COALESCE(first_reply_at, ?), assigned_to=COALESCE(assigned_to, ?),
                   resolved_at=CASE WHEN ?='resolved' THEN ? ELSE NULL END WHERE request_id=?""",
                (status, _ts(), now, admin["user_id"], status, now, req["request_id"]))
        link = url_for("support.thread", request_id=req["request_id"])
        notify(req["user_id"], "n_support_reply", link, subject=req["subject"])
        execute("INSERT INTO outbox (user_id, to_email, subject, body, link) VALUES (?,?,?,?,?)",
                (req["user_id"], req["email"], _("mail_support_subject", subject=req["subject"]),
                 _("mail_support_body", subject=req["subject"], text=body), link))
        audit("support_replied", "support_requests", req["request_id"], req["status"], status)


def resolve(req, helpful=None, staff=False):
    if req["status"] == "resolved":
        raise S.RuleError("rule_support_closed")
    now = now_str()
    execute("""UPDATE support_requests SET status='resolved', resolved_at=?, waiting_since=NULL, helpful=?,
               user_seen_at=CASE WHEN ? THEN user_seen_at ELSE ? END WHERE request_id=?""",
            (now, helpful, 1 if staff else 0, _ts(), req["request_id"]))
    audit("support_resolved", "support_requests", req["request_id"], req["status"],
          "staff" if staff else f"helpful={helpful}")


def take(admin, req):
    execute("UPDATE support_requests SET assigned_to=? WHERE request_id=?", (admin["user_id"], req["request_id"]))
    audit("support_assigned", "support_requests", req["request_id"], req["assigned_to"], admin["user_id"])


def mark_seen(req):
    execute("UPDATE support_requests SET user_seen_at=? WHERE request_id=?", (_ts(), req["request_id"]))


def stats():
    since = (datetime.now() - timedelta(days=30)).strftime(FMT)
    overdue_at = (datetime.now() - timedelta(hours=OVERDUE_H)).strftime(FMT)
    reply = query("""SELECT AVG((julianday(first_reply_at) - julianday(created_at)) * 24) AS h FROM support_requests
                     WHERE first_reply_at IS NOT NULL AND created_at >= ?""", (since,), one=True)["h"]
    rated = query("SELECT COUNT(*) AS n, SUM(helpful) AS yes FROM support_requests WHERE helpful IS NOT NULL", one=True)
    return dict(
        open=open_count(),
        overdue=scalar("SELECT COUNT(*) FROM support_requests WHERE status='open' AND waiting_since <= ?", (overdue_at,)),
        reply_h=None if reply is None else round(reply, 1),
        helpful=None if not rated["n"] else round(100 * (rated["yes"] or 0) / rated["n"]),
    )


def admin_list(tab, topic=None):
    order = {"open": "r.waiting_since", "answered": "r.last_staff_at DESC", "resolved": "r.resolved_at DESC"}[tab]
    sql = ROW + " WHERE r.status=?" + (" AND r.topic=?" if topic else "") + f" ORDER BY {order} LIMIT 100"
    return query(sql, (tab, topic) if topic else (tab,))


def save_file(field="file"):
    return save_upload(request.files.get(field), IMAGE_EXT, "support")


def _layout():
    return "volunteer/_layout.html" if g.user["role"] == "volunteer" else "org/_layout.html"


def _own(request_id):
    req = get(request_id)
    if not req or req["user_id"] != g.user["user_id"]:
        abort(404)
    return req


@bp.app_context_processor
def support_badge():
    if not g.get("user") or g.user["role"] not in ("volunteer", "coordinator"):
        return {}
    return dict(support_unread=unread_for(g.user["user_id"]))


@bp.route("/")
@role_required("volunteer", "coordinator")
def index():
    rows = query(ROW + """ WHERE r.user_id=? ORDER BY r.status='resolved',
        COALESCE(r.last_staff_at, '') > COALESCE(r.user_seen_at, '') DESC, r.created_at DESC""", (g.user["user_id"],))
    return render_template("support/index.html", rows=rows, layout=_layout())


@bp.route("/new", methods=["GET", "POST"])
@role_required("volunteer", "coordinator")
def new():
    events = related_events(g.user)
    f = dict(topic=request.args.get("topic") if request.args.get("topic") in TOPICS else "",
             event_id=request.args.get("event", type=int), subject="", body="")
    if f["event_id"] and not f["topic"]:
        f["topic"] = "event"
    if f["topic"] == "hours" and f["event_id"]:
        title = next((e["title"] for e in events if e["event_id"] == f["event_id"]), None)
        if title:
            f["subject"] = _("support_hours_subject", event=title)[:120]
    error = None
    if request.method == "POST":
        f = dict(topic=request.form.get("topic"), subject=clean(request.form.get("subject"), 120),
                 body=clean(request.form.get("body"), 4000), event_id=request.form.get("event_id", type=int))
        try:
            file_path = save_file()
            rid = create(g.user, f["topic"], f["subject"], f["body"], f["event_id"], file_path)
            flash(_("flash_support_sent"), "success")
            return redirect(url_for("support.thread", request_id=rid))
        except S.RuleError as e:
            error = e.key
        except ValueError as e:
            error = str(e)
    return render_template("support/new.html", f=f, events=events, error=error, topics=TOPICS, layout=_layout())


@bp.route("/<int:request_id>")
@role_required("volunteer", "coordinator")
def thread(request_id):
    req = _own(request_id)
    mark_seen(req)
    return render_template("support/thread.html", req=req, msgs=messages(request_id), layout=_layout())


@bp.route("/<int:request_id>/reply", methods=["POST"])
@role_required("volunteer", "coordinator")
def reply(request_id):
    req = _own(request_id)
    try:
        user_reply(g.user, req, clean(request.form.get("body"), 4000), save_file())
        flash(_("flash_support_reply"), "success")
    except S.RuleError as e:
        flash(_(e.key), "error")
    except ValueError as e:
        flash(_(str(e)), "error")
    return redirect(url_for("support.thread", request_id=request_id) + "#reply")


@bp.route("/<int:request_id>/resolve", methods=["POST"])
@role_required("volunteer", "coordinator")
def resolve_own(request_id):
    req = _own(request_id)
    try:
        resolve(req, 1 if request.form.get("helpful") == "1" else 0)
        flash(_("flash_support_resolved"), "success")
    except S.RuleError as e:
        flash(_(e.key), "error")
    return redirect(url_for("support.thread", request_id=request_id))


@bp.route("/files/<int:message_id>")
@role_required("volunteer", "coordinator", "admin")
def file(message_id):
    m = query("""SELECT m.file_path, r.user_id FROM support_messages m JOIN support_requests r USING (request_id)
                 WHERE m.message_id=?""", (message_id,), one=True)
    if not m or not m["file_path"] or (g.user["role"] != "admin" and m["user_id"] != g.user["user_id"]):
        abort(404)
    folder, name = m["file_path"].split("/", 1)
    return send_from_directory(os.path.join(current_app.config["UPLOAD_DIR"], folder), name)
