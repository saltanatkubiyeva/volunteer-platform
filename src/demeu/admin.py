import os
import sqlite3
from datetime import datetime, timedelta

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, send_file, url_for)
from werkzeug.security import generate_password_hash

from . import announcements as A
from . import backups as B
from . import mailer as M
from . import migrations as MG
from . import complaints as C
from . import photoreports as P
from . import trash as T
from . import deeds as DD
from . import reviews as RV
from . import blocks as BL
from . import resets as R
from . import services as S
from . import support as SP
from .core import (Page, _, audit, form_int, notify, now_str, page_arg, role_required, safe_next)
from .db import close_db, execute, get_db, query, scalar, transaction
from .forms import Errors, clean, parse_local_dt, password_problem, valid_email

bp = Blueprint("admin", __name__, url_prefix="/admin")
admin_only = role_required("admin")


def F(name, kind="text", required=False, **kw):
    return dict(name=name, kind=kind, required=required, **kw)


STATUS_ORG = ("pending", "verified", "rejected", "suspended")
STATUS_EVENT = ("draft", "published", "cancelled", "completed")
STATUS_REG = ("pending", "approved", "rejected", "cancelled", "attended", "no_show")
TONES = ("mint", "sage", "butter", "sky", "rose", "lilac")

ENTITIES = {
    "users": dict(
        table="users", pk="user_id", icon="lock", create=False,
        list_sql="SELECT * FROM users", search=("email",), filters={"role": ("volunteer", "coordinator", "admin")},
        columns=("user_id", "email", "role", "is_active", "preferred_lang", "last_login_at"),
        fields=[F("email", "email", True), F("is_active", "bool"),
                F("preferred_lang", "select", True, choices=("en", "ru", "kk"))]),
    "volunteers": dict(
        table="volunteers", pk="volunteer_id", icon="users", create=False,
        list_sql="""SELECT v.*, c.name_en AS city, u.email FROM volunteers v JOIN cities c USING (city_id)
                    JOIN users u USING (user_id)""",
        search=("v.full_name", "u.email", "v.phone"), columns=("volunteer_id", "full_name", "email", "phone", "city", "birth_date", "is_public"),
        fields=[F("full_name", required=True), F("phone", required=True), F("birth_date", "date", True),
                F("city_id", "fk", True, ref=("cities", "city_id", "name_en")), F("about", "textarea"),
                F("skills", "textarea"), F("is_public", "bool"), F("show_contacts", "bool")]),
    "organizations": dict(
        table="organizations", pk="org_id", icon="building", create=False,
        list_sql="SELECT o.*, c.name_en AS city FROM organizations o JOIN cities c USING (city_id) WHERE o.deleted_at IS NULL",
        search=("o.name", "o.bin", "o.email"), filters={"status": STATUS_ORG},
        columns=("org_id", "name", "bin", "org_type", "city", "status", "created_at"),
        fields=[F("name", required=True), F("bin", required=True),
                F("org_type", "select", True, choices=("ngo", "foundation", "initiative", "university", "government", "business")),
                F("description", "textarea", True), F("city_id", "fk", True, ref=("cities", "city_id", "name_en")),
                F("address", required=True), F("email", "email", True), F("phone", required=True), F("website"),
                F("founded_year", "int"), F("status", "select", True, choices=STATUS_ORG), F("status_comment", "textarea")]),
    "coordinators": dict(
        table="coordinators", pk="coordinator_id", icon="briefcase", create=False,
        list_sql="""SELECT c.*, o.name AS organization, u.email FROM coordinators c
                    JOIN organizations o USING (org_id) JOIN users u USING (user_id)""",
        search=("c.full_name", "u.email", "o.name"),
        columns=("coordinator_id", "full_name", "email", "organization", "position", "is_owner"),
        fields=[F("full_name", required=True), F("phone", required=True), F("position"),
                F("org_id", "fk", True, ref=("organizations", "org_id", "name")), F("is_owner", "bool")]),
    "events": dict(
        table="events", pk="event_id", icon="calendar", create=False,
        list_sql="""SELECT e.*, o.name AS organization, c.name_en AS city FROM events e
                    JOIN organizations o USING (org_id) JOIN cities c USING (city_id) WHERE e.deleted_at IS NULL""",
        search=("e.title", "o.name", "e.address"), filters={"status": STATUS_EVENT},
        columns=("event_id", "title", "organization", "city", "starts_at", "max_volunteers", "status"),
        fields=[F("title", required=True), F("summary", required=True), F("description", "textarea", True),
                F("direction_id", "fk", True, ref=("directions", "direction_id", "name_en")),
                F("city_id", "fk", True, ref=("cities", "city_id", "name_en")), F("address", required=True),
                F("starts_at", "datetime", True), F("ends_at", "datetime", True),
                F("registration_deadline", "datetime", True), F("max_volunteers", "int", True),
                F("min_age", "int", True), F("requires_approval", "bool"), F("requirements", "textarea"),
                F("provided", "textarea"), F("status", "select", True, choices=STATUS_EVENT),
                F("cancel_reason", "textarea")]),
    "registrations": dict(
        table="registrations", pk="registration_id", icon="clipboard-check", create=False,
        list_sql="""SELECT r.*, v.full_name AS volunteer, e.title AS event FROM registrations r
                    JOIN volunteers v USING (volunteer_id) JOIN events e USING (event_id)""",
        search=("v.full_name", "e.title"), filters={"status": STATUS_REG},
        columns=("registration_id", "volunteer", "event", "status", "applied_at", "hours_confirmed"),
        fields=[F("status", "select", True, choices=STATUS_REG), F("hours_confirmed", "real"),
                F("decision_note", "textarea")]),
    "consents": dict(
        table="consents", pk="consent_id", icon="file-text", create=False,
        list_sql="SELECT c.*, v.full_name AS volunteer FROM consents c JOIN volunteers v USING (volunteer_id)",
        search=("v.full_name", "c.parent_name"), filters={"status": ("pending", "approved", "rejected")},
        columns=("consent_id", "volunteer", "parent_name", "parent_phone", "status", "uploaded_at"),
        fields=[F("parent_name", required=True), F("parent_phone", required=True),
                F("status", "select", True, choices=("pending", "approved", "rejected")), F("review_comment", "textarea")]),
    "feedback": dict(
        table="feedback", pk="feedback_id", icon="star", create=False,
        list_sql="""SELECT f.*, v.full_name AS volunteer, e.title AS event FROM feedback f
                    JOIN registrations r USING (registration_id) JOIN volunteers v USING (volunteer_id)
                    JOIN events e USING (event_id)""",
        search=("f.comment", "v.full_name", "e.title"),
        columns=("feedback_id", "volunteer", "event", "rating", "comment", "status"),
        fields=[F("rating", "int", True), F("comment", "textarea")]),
    "certificates": dict(
        table="certificates", pk="certificate_id", icon="award", create=False, edit=False,
        list_sql="""SELECT ce.certificate_id, ce.type, ce.code, ce.issued_at, v.full_name AS volunteer,
                    COALESCE(e.title, ce.milestone_hours || ' h') AS event FROM certificates ce
                    LEFT JOIN registrations r ON r.registration_id = ce.registration_id
                    JOIN volunteers v ON v.volunteer_id = COALESCE(r.volunteer_id, ce.volunteer_id)
                    LEFT JOIN events e ON e.event_id = r.event_id""",
        search=("ce.code", "v.full_name"), filters={"type": ("event", "milestone")},
        columns=("certificate_id", "type", "code", "volunteer", "event", "issued_at"),
        fields=[]),
    "directions": dict(
        table="directions", pk="direction_id", icon="target", create=True,
        list_sql="SELECT * FROM directions", search=("name_en", "name_ru", "name_kk"),
        columns=("direction_id", "slug", "name_en", "name_ru", "name_kk", "tone"),
        fields=[F("slug", required=True), F("name_en", required=True), F("name_ru", required=True),
                F("name_kk", required=True), F("icon", required=True), F("tone", "select", True, choices=TONES)]),
    "cities": dict(
        table="cities", pk="city_id", icon="map-pin", create=True,
        list_sql="SELECT * FROM cities", search=("name_en", "name_ru", "name_kk"),
        columns=("city_id", "name_en", "name_ru", "name_kk", "region_en"),
        fields=[F("name_en", required=True), F("name_ru", required=True), F("name_kk", required=True),
                F("region_en", required=True), F("lat", "real"), F("lng", "real")]),
    "offices": dict(
        table="offices", pk="office_id", icon="home", create=True,
        list_sql="SELECT o.*, c.name_en AS city FROM offices o JOIN cities c USING (city_id)",
        search=("o.address", "c.name_en"), columns=("office_id", "city", "is_head", "address", "phone"),
        fields=[F("city_id", "fk", True, ref=("cities", "city_id", "name_en")), F("is_head", "bool"),
                F("address", required=True), F("phone", required=True), F("email", "email", True),
                F("hours", required=True), F("lat", "real", True), F("lng", "real", True)]),
    "messages": dict(
        table="contact_messages", pk="message_id", icon="inbox", create=False,
        list_sql="SELECT * FROM contact_messages", search=("name", "email", "message"),
        filters={"status": ("new", "in_progress", "closed")},
        columns=("message_id", "name", "email", "topic", "status", "created_at"),
        fields=[F("status", "select", True, choices=("new", "in_progress", "closed"))]),
}
NAV_GROUPS = [
    ("adm_group_people", ["users", "volunteers", "coordinators"]),
    ("adm_group_activity", ["organizations", "events", "registrations", "consents", "feedback", "certificates"]),
    ("adm_group_reference", ["directions", "cities", "offices"]),
]


def friendly_db_error(err):
    msg = str(err)
    if "FOREIGN KEY" in msg:
        return _("db_err_fk")
    if "UNIQUE" in msg:
        return _("db_err_unique", detail=msg.split(":")[-1].strip())
    if "CHECK" in msg:
        return _("db_err_check", detail=msg.split(":")[-1].strip())
    if "NOT NULL" in msg:
        return _("db_err_notnull", detail=msg.split(":")[-1].strip())
    return msg


@bp.context_processor
def admin_ctx():
    counts = dict(
        organizations=scalar("SELECT COUNT(*) FROM organizations WHERE status='pending' AND deleted_at IS NULL"),
        consents=scalar("SELECT COUNT(*) FROM consents WHERE status='pending'"),
        messages=scalar("SELECT COUNT(*) FROM contact_messages WHERE status='new'"),
        complaints=scalar("SELECT COUNT(*) FROM complaints WHERE status='new'"),
        documents=scalar("SELECT COUNT(*) FROM volunteer_skills WHERE status='pending'"),
        photos=P.queue_count(),
        trash=scalar("SELECT COUNT(*) FROM trash_items"),
        reviews=RV.queue_count(),
        deeds=DD.queue_count(),
        blocks=BL.counts()["active"],
        support=SP.open_count(),
    )
    return dict(ENTITIES=ENTITIES, NAV_GROUPS=NAV_GROUPS, queue_counts=counts)


@bp.route("/")
@admin_only
def dashboard():
    k = dict(
        users=scalar("SELECT COUNT(*) FROM users"),
        volunteers=scalar("SELECT COUNT(*) FROM volunteers"),
        orgs=scalar("SELECT COUNT(*) FROM organizations WHERE status='verified'"),
        events_open=scalar("SELECT COUNT(*) FROM events WHERE status='published' AND ends_at >= ?", (now_str(),)),
        hours=scalar("SELECT COALESCE(SUM(hours_confirmed),0) FROM registrations WHERE status='attended'"),
        apps_30=scalar("SELECT COUNT(*) FROM registrations WHERE applied_at >= datetime('now','localtime','-30 days')"),
        new_users_30=scalar("SELECT COUNT(*) FROM users WHERE created_at >= datetime('now','localtime','-30 days')"),
    )
    pending_orgs = query("""SELECT o.*, c.name_en AS city FROM organizations o JOIN cities c USING (city_id)
                            WHERE o.status='pending' AND o.deleted_at IS NULL ORDER BY o.created_at""")
    pending_consents = query("""SELECT c.*, v.full_name, v.birth_date FROM consents c JOIN volunteers v USING (volunteer_id)
                                WHERE c.status='pending' ORDER BY c.uploaded_at""")
    new_messages = query("SELECT * FROM contact_messages WHERE status='new' ORDER BY created_at DESC LIMIT 5")
    recent_audit = query("""SELECT a.*, u.email FROM audit_log a LEFT JOIN users u USING (user_id)
                            ORDER BY a.created_at DESC, a.log_id DESC LIMIT 8""")
    daily = query("""SELECT date(applied_at) AS d, COUNT(*) AS n FROM registrations
                     WHERE applied_at >= date('now','localtime','-13 days') GROUP BY d ORDER BY d""")
    return render_template("admin/dashboard.html", k=k, pending_orgs=pending_orgs, pending_consents=pending_consents,
                           new_messages=new_messages, recent_audit=recent_audit, daily=daily)


@bp.route("/organizations/<int:org_id>/review", methods=["GET", "POST"])
@admin_only
def org_review(org_id):
    o = query("""SELECT o.*, c.name_en AS city_name_en, c.name_ru AS city_name_ru, c.name_kk AS city_name_kk
                 FROM organizations o JOIN cities c USING (city_id) WHERE org_id=?""", (org_id,), one=True)
    if not o:
        abort(404)
    if request.method == "POST":
        action = request.form.get("action")
        comment = clean(request.form.get("comment"), 500)
        new = {"verify": "verified", "reject": "rejected", "suspend": "suspended", "restore": "verified"}.get(action)
        if not new:
            abort(400)
        if new in ("rejected", "suspended") and len(comment) < 5:
            flash(_("err_comment_required"), "error")
            return redirect(url_for("admin.org_review", org_id=org_id))
        with transaction():
            execute("""UPDATE organizations SET status=?, status_comment=?, verified_at=CASE WHEN ?='verified'
                       THEN ? ELSE verified_at END, verified_by=CASE WHEN ?='verified' THEN ? ELSE verified_by END
                       WHERE org_id=?""", (new, comment or None, new, now_str(), new, g.user["user_id"], org_id))
            audit("org_" + new, "organizations", org_id, o["status"], new)
            if new == "suspended":
                BL.suspend_org(g.user["user_id"], org_id, comment)
            elif o["status"] == "suspended":
                BL.lift_org(g.user["user_id"], org_id)
            for c in query("SELECT user_id FROM coordinators WHERE org_id=?", (org_id,)):
                notify(c["user_id"], "n_org_" + new, url_for("org.dashboard"), reason=comment)
        flash(_("flash_saved"), "success")
        return redirect(url_for("admin.org_review", org_id=org_id))
    staff = query("""SELECT c.*, u.email FROM coordinators c JOIN users u USING (user_id) WHERE org_id=?""", (org_id,))
    dirs = query("""SELECT d.* FROM organization_directions od JOIN directions d USING (direction_id) WHERE od.org_id=?""",
                 (org_id,))
    events = query("SELECT * FROM events WHERE org_id=? ORDER BY starts_at DESC LIMIT 10", (org_id,))
    return render_template("admin/org_review.html", o=o, staff=staff, dirs=dirs, events=events)


@bp.route("/consents/queue", methods=["GET", "POST"])
@admin_only
def consents():
    if request.method == "POST":
        cid = int(request.form.get("consent_id", 0))
        action = request.form.get("action")
        comment = clean(request.form.get("comment"), 300)
        c = query("SELECT c.*, v.user_id FROM consents c JOIN volunteers v USING (volunteer_id) WHERE consent_id=?",
                  (cid,), one=True)
        if not c or c["status"] != "pending" or action not in ("approve", "reject"):
            abort(400)
        if action == "reject" and len(comment) < 5:
            flash(_("err_comment_required"), "error")
            return redirect(url_for("admin.consents"))
        new = "approved" if action == "approve" else "rejected"
        execute("UPDATE consents SET status=?, review_comment=?, reviewed_by=?, reviewed_at=? WHERE consent_id=?",
                (new, comment or None, g.user["user_id"], now_str(), cid))
        audit("consent_" + new, "consents", cid, "pending", new)
        notify(c["user_id"], "n_consent_" + new, url_for("volunteer.consent"), reason=comment)
        flash(_("flash_saved"), "success")
        return redirect(url_for("admin.consents"))
    rows = query("""SELECT c.*, v.full_name, v.birth_date, v.volunteer_id FROM consents c JOIN volunteers v USING (volunteer_id)
                    ORDER BY c.status='pending' DESC, c.uploaded_at DESC LIMIT 50""")
    return render_template("admin/consents.html", rows=rows)


@bp.route("/documents", methods=["GET", "POST"])
@admin_only
def documents():
    if request.method == "POST":
        try:
            S.review_document(g.user, form_int("doc_id"), request.form.get("action") == "approve",
                              clean(request.form.get("comment"), 300))
            flash(_("flash_saved"), "success")
        except S.RuleError as e:
            flash(_(e.key, **e.params), "error")
        return redirect(url_for("admin.documents"))
    rows = query("""SELECT vs.*, s.name_en, s.name_ru, s.name_kk, s.icon, s.has_expiry, v.full_name, v.birth_date,
                    v.volunteer_id, u.email AS reviewer FROM volunteer_skills vs JOIN skills s USING (skill_id)
                    JOIN volunteers v USING (volunteer_id) LEFT JOIN users u ON u.user_id = vs.reviewed_by
                    ORDER BY vs.status='pending' DESC, COALESCE(vs.reviewed_at, vs.uploaded_at) DESC LIMIT 60""")
    return render_template("admin/documents.html", rows=rows, today=now_str()[:10])


@bp.route("/photos", methods=["GET", "POST"])
@admin_only
def photos():
    tab = request.args.get("tab", "queue")
    if request.method == "POST":
        try:
            P.review(g.user, form_int("photo_id"), request.form.get("action"), request.form.get("reason"))
            flash(_("flash_saved"), "success")
        except S.RuleError as e:
            flash(_(e.key, **e.params), "error")
        return redirect(url_for("admin.photos", tab=tab))
    cond = {"queue": """(p.reviewed_at IS NULL OR EXISTS (SELECT 1 FROM photo_reports r
                         WHERE r.photo_id=p.photo_id AND r.status='new'))""",
            "hidden": "p.status='hidden'", "all": "1=1"}.get(tab)
    if cond is None:
        tab, cond = "queue", "p.reviewed_at IS NULL"
    rows = query(P.GALLERY_SELECT.replace("FROM event_photos p", """, e.title, e.starts_at AS event_date, e.event_id AS ev_id,
        ru.email AS reviewer FROM event_photos p JOIN events e USING (event_id)
        LEFT JOIN users ru ON ru.user_id = p.reviewed_by""") +
                 f" WHERE {cond} ORDER BY reports DESC, p.created_at DESC LIMIT 120")
    reports = {}
    for r in query("""SELECT pr.*, u.email FROM photo_reports pr JOIN users u ON u.user_id = pr.reporter_id
                      WHERE pr.status='new' ORDER BY pr.created_at"""):
        reports.setdefault(r["photo_id"], []).append(r)
    counts = dict(queue=P.queue_count(), hidden=scalar("SELECT COUNT(*) FROM event_photos WHERE status='hidden'"),
                  all=scalar("SELECT COUNT(*) FROM event_photos"))
    return render_template("admin/photos.html", rows=rows, tab=tab, counts=counts, reports=reports,
                           reasons=P.HIDE_REASONS)


@bp.route("/announcements", methods=["GET", "POST"])
@admin_only
def announcements():
    errors = Errors()
    now = datetime.now()
    f = dict(text_en="", text_ru="", text_kk="", tone="info", audience="all", city_id=None, link="",
             starts_at=now.strftime("%Y-%m-%dT%H:%M"), ends_at=(now + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M"),
             notify=False)
    if request.method == "POST" and request.form.get("end_id"):
        try:
            A.end_now(g.user, form_int("end_id"))
            flash(_("flash_saved"), "success")
        except S.RuleError as e:
            flash(_(e.key, **e.params), "error")
        return redirect(url_for("admin.announcements"))
    if request.method == "POST":
        for k in ("text_en", "text_ru", "text_kk"):
            f[k] = clean(request.form.get(k), 300)
            if len(f[k]) < 5:
                errors.add(k, "err_ann_text")
        f["tone"] = request.form.get("tone") if request.form.get("tone") in A.TONES else "info"
        f["audience"] = request.form.get("audience") if request.form.get("audience") in A.AUDIENCES else "all"
        f["city_id"] = form_int("city_id")
        f["link"] = clean(request.form.get("link"), 200)
        f["notify"] = bool(request.form.get("notify"))
        if f["audience"] == "city" and not scalar("SELECT 1 FROM cities WHERE city_id=?", (f["city_id"] or 0,)):
            errors.add("city_id", "err_city")
        if f["link"] and not safe_next(f["link"]) and not f["link"].startswith("https://"):
            errors.add("link", "err_ann_link")
        st, en = (parse_local_dt(clean(request.form.get(k), 20)) for k in ("starts_at", "ends_at"))
        f["starts_at"], f["ends_at"] = clean(request.form.get("starts_at"), 20), clean(request.form.get("ends_at"), 20)
        if not st:
            errors.add("starts_at", "err_date")
        if not en:
            errors.add("ends_at", "err_date")
        elif st and en <= st:
            errors.add("ends_at", "err_end_after_start")
        elif en <= now:
            errors.add("ends_at", "err_ann_past")
        if not errors:
            data = dict(f, starts_at=st.strftime("%Y-%m-%d %H:%M"), ends_at=en.strftime("%Y-%m-%d %H:%M"))
            sent = A.create(g.user, data, f["notify"])
            flash(_("flash_ann_created_sent", n=sent) if f["notify"] else _("flash_ann_created"), "success")
            return redirect(url_for("admin.announcements"))
    rows = query("""SELECT a.*, c.name_en AS city_name_en, c.name_ru AS city_name_ru, c.name_kk AS city_name_kk
                    FROM announcements a LEFT JOIN cities c USING (city_id)
                    ORDER BY a.ends_at > ? DESC, a.starts_at DESC LIMIT 60""", (now_str(),))
    return render_template("admin/announcements.html", rows=rows, f=f, errors=errors, now=now_str(),
                           phase=A.phase, cities=query("SELECT * FROM cities ORDER BY name_en"))


@bp.route("/messages")
@admin_only
def messages():
    rows = query("SELECT * FROM contact_messages ORDER BY status='new' DESC, created_at DESC LIMIT 100")
    return render_template("admin/messages.html", rows=rows)


@bp.route("/messages/<int:message_id>/status", methods=["POST"])
@admin_only
def message_status(message_id):
    st = request.form.get("status")
    if st in ("new", "in_progress", "closed"):
        execute("UPDATE contact_messages SET status=? WHERE message_id=?", (st, message_id))
    return redirect(url_for("admin.messages"))


@bp.route("/support")
@admin_only
def support():
    tab = request.args.get("tab") if request.args.get("tab") in SP.STATUSES else "open"
    topic = request.args.get("topic") if request.args.get("topic") in SP.TOPICS else None
    counts = {st: scalar("SELECT COUNT(*) FROM support_requests WHERE status=?", (st,)) for st in SP.STATUSES}
    return render_template("admin/support.html", rows=SP.admin_list(tab, topic), tab=tab, topic=topic,
                           counts=counts, stats=SP.stats(), topics=SP.TOPICS, waiting=SP.waiting_hours,
                           overdue_h=SP.OVERDUE_H)


def _support_req(request_id):
    req = SP.get(request_id)
    if not req:
        abort(404)
    return req


@bp.route("/support/<int:request_id>")
@admin_only
def support_thread(request_id):
    req = _support_req(request_id)
    history = scalar("SELECT COUNT(*) FROM support_requests WHERE user_id=? AND request_id<>?", (req["user_id"], request_id))
    return render_template("admin/support_thread.html", req=req, msgs=SP.messages(request_id), history=history,
                           templates=SP.TEMPLATES, waiting=SP.waiting_hours(req), overdue_h=SP.OVERDUE_H)


@bp.route("/support/<int:request_id>/reply", methods=["POST"])
@admin_only
def support_reply(request_id):
    req = _support_req(request_id)
    try:
        SP.staff_reply(g.user, req, clean(request.form.get("body"), 4000), SP.save_file(),
                       close=bool(request.form.get("close")))
        flash(_("flash_support_answered"), "success")
        return redirect(url_for("admin.support"))
    except S.RuleError as e:
        flash(_(e.key), "error")
    except ValueError as e:
        flash(_(str(e)), "error")
    return redirect(url_for("admin.support_thread", request_id=request_id))


@bp.route("/support/<int:request_id>/take", methods=["POST"])
@admin_only
def support_take(request_id):
    SP.take(g.user, _support_req(request_id))
    return redirect(url_for("admin.support_thread", request_id=request_id))


@bp.route("/support/<int:request_id>/close", methods=["POST"])
@admin_only
def support_close(request_id):
    try:
        SP.resolve(_support_req(request_id), staff=True)
        flash(_("flash_support_closed"), "success")
    except S.RuleError as e:
        flash(_(e.key), "error")
    return redirect(url_for("admin.support_thread", request_id=request_id))


@bp.route("/audit")
@admin_only
def audit_log():
    entity = request.args.get("entity", "")
    where, args = [], []
    if entity:
        where.append("a.entity=?"); args.append(entity)
    base = "SELECT a.*, u.email FROM audit_log a LEFT JOIN users u USING (user_id)" + (
        " WHERE " + " AND ".join(where) if where else "")
    page = Page(scalar(f"SELECT COUNT(*) FROM ({base})", args), page_arg(), 40)
    rows = query(f"{base} ORDER BY a.created_at DESC, a.log_id DESC LIMIT ? OFFSET ?", args + [page.per_page, page.offset])
    entities = [r["entity"] for r in query("SELECT DISTINCT entity FROM audit_log ORDER BY entity")]
    return render_template("admin/audit.html", rows=rows, page=page, entity=entity, entities=entities)


@bp.route("/users/<int:user_id>/send-reset", methods=["POST"])
@admin_only
def send_reset_link(user_id):
    user = query("SELECT * FROM users WHERE user_id=?", (user_id,), one=True)
    if not user:
        abort(404)
    if R.request_reset(user["email"], requested_by=g.user["user_id"]) == "sent":
        audit("password_reset_link_sent", "users", user_id)
        flash(_("flash_reset_link_sent", email=R.mask_email(user["email"])), "success")
    else:
        flash(_("flash_reset_link_failed"), "error")
    return redirect(url_for("admin.entity_edit", entity="users", pk=user_id))


@bp.route("/outbox")
@admin_only
def outbox():
    rows = query("SELECT * FROM outbox ORDER BY created_at DESC, message_id DESC LIMIT 100")
    return render_template("admin/outbox.html", rows=rows, smtp=M.enabled(),
                           sender=current_app.config["SMTP"]["sender"])


@bp.route("/outbox/<int:message_id>/resend", methods=["POST"])
@admin_only
def outbox_resend(message_id):
    if M.resend(message_id):
        audit("mail_resent", "outbox", message_id)
        flash(_("flash_mail_resent"), "success")
    else:
        flash(_("flash_mail_resend_failed"), "error")
    return redirect(url_for("admin.outbox"))


@bp.route("/complaints")
@admin_only
def complaints():
    tab = "handled" if request.args.get("tab") == "handled" else "new"
    rows = query(f"""SELECT c.*, u.email AS reporter_email, COALESCE(v.full_name, co.full_name, u.email) AS reporter_name,
            e.title AS event_title, e.status AS event_status, e.starts_at, o.name AS org_name, o.status AS org_status,
            COALESCE(c.org_id, e.org_id) AS target_org, h.email AS handled_email,
            (SELECT COUNT(*) FROM complaints c2 WHERE c2.status='new' AND
               ((c.event_id IS NOT NULL AND c2.event_id = c.event_id) OR (c.org_id IS NOT NULL AND c2.org_id = c.org_id))) AS same_open
        FROM complaints c JOIN users u ON u.user_id = c.reporter_id
        LEFT JOIN volunteers v ON v.user_id = u.user_id LEFT JOIN coordinators co ON co.user_id = u.user_id
        LEFT JOIN events e ON e.event_id = c.event_id
        LEFT JOIN organizations o ON o.org_id = COALESCE(c.org_id, e.org_id)
        LEFT JOIN users h ON h.user_id = c.handled_by
        WHERE c.status {"= 'new'" if tab == "new" else "<> 'new'"}
        ORDER BY {"c.created_at" if tab == "new" else "c.handled_at DESC"} LIMIT 100""")
    blockable = {}
    for r in rows:
        if r["status"] == "new":
            t = C.target(r["event_id"], r["org_id"])
            users = C.blockable_users(t) if t else []
            blockable[r["complaint_id"]] = users[0] if users else None
    groups = []
    if tab == "new":
        index = {}
        for r in rows:
            key = ("e", r["event_id"]) if r["event_id"] else ("o", r["org_id"])
            if key not in index:
                index[key] = dict(main=r, items=[])
                groups.append(index[key])
            index[key]["items"].append(r)
    else:
        groups = [dict(main=r, items=[r]) for r in rows]
    counts = dict(new=scalar("SELECT COUNT(*) FROM complaints WHERE status='new'"),
                  handled=scalar("SELECT COUNT(*) FROM complaints WHERE status<>'new'"))
    return render_template("admin/complaints.html", groups=groups, tab=tab, counts=counts, blockable=blockable)


@bp.route("/complaints/<int:complaint_id>", methods=["POST"])
@admin_only
def complaint_decide(complaint_id):
    try:
        n = C.decide(g.user, complaint_id, request.form.get("decision"), request.form.get("action"),
                     clean(request.form.get("note"), 500))
        flash(_("flash_complaints_closed", n=n), "success")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(url_for("admin.complaints"))


@bp.route("/backups")
@admin_only
def backups():
    db_path = current_app.config["DATABASE"]
    rows = B.list_backups(db_path)
    return render_template("admin/backups.html", rows=rows, keep=B.KEEP,
                           db_size=os.path.getsize(db_path))


@bp.route("/backups/create", methods=["POST"])
@admin_only
def backup_create():
    try:
        name = B.create_backup(current_app.config["DATABASE"], "manual")
        audit("backup_created", "backups", None, new=name)
        flash(_("flash_backup_created", name=name), "success")
    except (OSError, RuntimeError, sqlite3.Error):
        flash(_("flash_backup_failed"), "error")
    return redirect(url_for("admin.backups"))


@bp.route("/backups/restore", methods=["POST"])
@admin_only
def backup_restore():
    name = request.form.get("name", "")
    db_path = current_app.config["DATABASE"]
    if not B.find_backup(db_path, name):
        abort(404)
    close_db()
    try:
        safety = B.restore_backup(db_path, name)
    except (OSError, RuntimeError, sqlite3.Error):
        flash(_("flash_restore_failed"), "error")
        return redirect(url_for("admin.backups"))
    if scalar("SELECT 1 FROM users WHERE user_id=?", (g.user["user_id"],)):
        audit("backup_restored", "backups", None, old=safety, new=name)
    flash(_("flash_backup_restored", name=name, safety=safety), "success")
    return redirect(url_for("admin.backups"))


@bp.route("/database")
@admin_only
def database():
    conn = MG.connect(current_app.config["DATABASE"])
    try:
        rows = MG.status(conn)
        version = MG.current_version(conn)
        sizes = MG.table_sizes(conn)
    finally:
        conn.close()
    last = next((r for r in reversed(rows) if r["state"] in ("applied", "changed")), None)
    return render_template("admin/database.html", rows=list(reversed(rows)), version=version, sizes=sizes,
                           pending=[r for r in rows if r["state"] == "pending"],
                           changed=[r for r in rows if r["state"] in ("changed", "missing")],
                           can_rollback=bool(last and last["down"] and last["version"] != "001"),
                           db_size=os.path.getsize(current_app.config["DATABASE"]))


def _migration_action(action):
    db_path = current_app.config["DATABASE"]
    close_db()
    try:
        name = B.create_backup(db_path, "migrate")
        conn = MG.connect(db_path)
        try:
            if action == "apply":
                done = MG.pending(conn)
                for m in done:
                    MG.apply_one(conn, m)
                result = ", ".join(m["version"] for m in done)
            else:
                m = MG.rollback_last(conn)
                result = m["version"] if m else ""
        finally:
            conn.close()
    except MG.MigrationError as e:
        flash(_("flash_migration_failed", v=e.version, error=e.detail), "error")
        return redirect(url_for("admin.database"))
    except (OSError, RuntimeError, sqlite3.Error):
        flash(_("flash_backup_failed"), "error")
        return redirect(url_for("admin.database"))
    if result:
        audit("migration_" + ("applied" if action == "apply" else "rolled_back"), "schema_migrations", None,
              None, f"{result} (backup {name})")
        flash(_("flash_migration_applied" if action == "apply" else "flash_migration_rolled_back", v=result), "success")
    return redirect(url_for("admin.database"))


@bp.route("/database/apply", methods=["POST"])
@admin_only
def database_apply():
    return _migration_action("apply")


@bp.route("/database/rollback", methods=["POST"])
@admin_only
def database_rollback():
    return _migration_action("rollback")


@bp.route("/backups/<name>/download")
@admin_only
def backup_download(name):
    b = B.find_backup(current_app.config["DATABASE"], name)
    if not b:
        abort(404)
    return send_file(b["path"], as_attachment=True, download_name=b["name"])


@bp.route("/users/new-admin", methods=["GET", "POST"])
@admin_only
def new_admin():
    errors, f = Errors(), {}
    if request.method == "POST":
        f["email"] = clean(request.form.get("email"), 120).lower()
        pw = request.form.get("password", "")
        if not valid_email(f["email"]):
            errors.add("email", "err_email")
        elif scalar("SELECT 1 FROM users WHERE email=?", (f["email"],)):
            errors.add("email", "err_email_taken")
        problem = password_problem(pw)
        if problem:
            errors.add("password", problem)
        if not errors:
            uid = execute("INSERT INTO users (email, password_hash, role) VALUES (?,?, 'admin')",
                          (f["email"], generate_password_hash(pw)))
            audit("admin_created", "users", uid)
            flash(_("flash_saved"), "success")
            return redirect(url_for("admin.entity_list", entity="users"))
    return render_template("admin/new_admin.html", f=f, errors=errors)


@bp.route("/users/<int:user_id>/password", methods=["POST"])
@admin_only
def reset_password(user_id):
    pw = request.form.get("password", "")
    problem = password_problem(pw)
    if problem:
        flash(_(problem), "error")
    else:
        execute("UPDATE users SET password_hash=? WHERE user_id=?", (generate_password_hash(pw), user_id))
        audit("password_reset", "users", user_id)
        flash(_("flash_password_changed"), "success")
    return redirect(url_for("admin.entity_edit", entity="users", pk=user_id))


def entity_or_404(entity):
    cfg = ENTITIES.get(entity)
    if not cfg:
        abort(404)
    return cfg


@bp.route("/<entity>")
@admin_only
def entity_list(entity):
    cfg = entity_or_404(entity)
    q = clean(request.args.get("q"), 100)
    where, args = [], []
    if q:
        where.append("(" + " OR ".join(f"{c} LIKE ?" for c in cfg["search"]) + ")")
        args += [f"%{q}%"] * len(cfg["search"])
    active_filters, outer, oargs = {}, [], []
    for col, choices in cfg.get("filters", {}).items():
        val = request.args.get(col, "")
        if val in choices:
            outer.append(f"{col} = ?"); oargs.append(val)
            active_filters[col] = val
    joiner = " AND " if " WHERE " in cfg["list_sql"] else " WHERE "
    base = cfg["list_sql"] + (joiner + " AND ".join(where) if where else "")
    base = f"SELECT * FROM ({base})" + (" WHERE " + " AND ".join(outer) if outer else "")
    args += oargs
    page = Page(scalar(f"SELECT COUNT(*) FROM ({base})", args), page_arg(), 25)
    rows = query(f"{base} ORDER BY {cfg['pk']} DESC LIMIT ? OFFSET ?", args + [page.per_page, page.offset])
    return render_template("admin/list.html", entity=entity, cfg=cfg, rows=rows, page=page, q=q,
                           active_filters=active_filters)


def fk_options(field):
    table, pk, label = field["ref"]
    return query(f"SELECT {pk} AS id, {label} AS label FROM {table} ORDER BY {label}")


def read_form(cfg):
    values, errors = {}, Errors()
    for fld in cfg["fields"]:
        name, kind = fld["name"], fld["kind"]
        raw = request.form.get(name, "")
        if kind == "bool":
            values[name] = 1 if raw else 0
            continue
        raw = raw.strip()
        if raw == "":
            if fld["required"]:
                errors.add(name, "err_required")
            values[name] = None
            continue
        if kind == "int":
            try:
                values[name] = int(raw)
            except ValueError:
                errors.add(name, "err_number")
        elif kind == "real":
            try:
                values[name] = float(raw.replace(",", "."))
            except ValueError:
                errors.add(name, "err_number")
        elif kind == "fk":
            try:
                values[name] = int(raw)
            except ValueError:
                errors.add(name, "err_required")
        elif kind == "select":
            if raw not in fld["choices"]:
                errors.add(name, "err_required")
            values[name] = raw
        elif kind == "datetime":
            values[name] = raw.replace("T", " ")[:16]
        elif kind == "email":
            if not valid_email(raw):
                errors.add(name, "err_email")
            values[name] = raw.lower()
        else:
            values[name] = raw
    return values, errors


@bp.route("/<entity>/new", methods=["GET", "POST"])
@admin_only
def entity_new(entity):
    cfg = entity_or_404(entity)
    if not cfg.get("create"):
        abort(404)
    values, errors = {}, Errors()
    if request.method == "POST":
        values, errors = read_form(cfg)
        if not errors:
            cols = list(values)
            try:
                new_id = execute(f"INSERT INTO {cfg['table']} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                                 [values[c] for c in cols])
                audit("admin_create", cfg["table"], new_id)
                flash(_("flash_saved"), "success")
                return redirect(url_for("admin.entity_list", entity=entity))
            except sqlite3.IntegrityError as e:
                flash(friendly_db_error(e), "error")
    return render_template("admin/form.html", entity=entity, cfg=cfg, row=values, errors=errors, fk_options=fk_options,
                           is_new=True)


@bp.route("/<entity>/<int:pk>", methods=["GET", "POST"])
@admin_only
def entity_edit(entity, pk):
    cfg = entity_or_404(entity)
    row = query(f"SELECT * FROM {cfg['table']} WHERE {cfg['pk']}=?", (pk,), one=True)
    if not row:
        abort(404)
    errors = Errors()
    values = dict(row)
    if request.method == "POST":
        if cfg.get("edit") is False:
            abort(405)
        new_values, errors = read_form(cfg)
        values.update(new_values)
        if entity == "users" and pk == g.user["user_id"] and not new_values.get("is_active"):
            errors.add("is_active", "err_self_block")
        if not errors:
            changes = {k: v for k, v in new_values.items() if row[k] != v}
            if changes:
                try:
                    sets = ", ".join(f"{k}=?" for k in changes)
                    execute(f"UPDATE {cfg['table']} SET {sets} WHERE {cfg['pk']}=?", list(changes.values()) + [pk])
                    for k, v in changes.items():
                        audit("admin_update." + k, cfg["table"], pk, row[k], v)
                    flash(_("flash_saved"), "success")
                    return redirect(url_for("admin.entity_edit", entity=entity, pk=pk))
                except sqlite3.IntegrityError as e:
                    flash(friendly_db_error(e), "error")
            else:
                flash(_("flash_no_changes"), "info")
    related = _related(entity, pk)
    block_email = None
    if entity in ("users", "volunteers", "coordinators"):
        uid = pk if entity == "users" else row["user_id"]
        u = query("SELECT email, role FROM users WHERE user_id=?", (uid,), one=True)
        block_email = u["email"] if u and u["role"] != "admin" else None
    return render_template("admin/form.html", entity=entity, cfg=cfg, row=values, errors=errors,
                           fk_options=fk_options, is_new=False, pk=pk, related=related, block_email=block_email)


def _related(entity, pk):
    if entity == "events":
        return dict(kind="registrations", rows=query(
            """SELECT r.registration_id, v.full_name, r.status, r.hours_confirmed FROM registrations r
               JOIN volunteers v USING (volunteer_id) WHERE r.event_id=? ORDER BY r.applied_at""", (pk,)))
    if entity == "volunteers":
        return dict(kind="registrations", rows=query(
            """SELECT r.registration_id, e.title AS full_name, r.status, r.hours_confirmed FROM registrations r
               JOIN events e USING (event_id) WHERE r.volunteer_id=? ORDER BY e.starts_at DESC""", (pk,)))
    if entity == "registrations":
        return dict(kind="audit", rows=query(
            """SELECT a.*, u.email FROM audit_log a LEFT JOIN users u USING (user_id)
               WHERE a.entity='registrations' AND a.entity_id=? ORDER BY a.log_id DESC""", (pk,)))
    return None


@bp.route("/reviews", methods=["GET", "POST"])
@admin_only
def reviews():
    tab = request.args.get("tab", "queue")
    if request.method == "POST":
        try:
            if request.form.get("word_add") is not None:
                RV.add_word(g.user, request.form.get("word_add"))
            elif request.form.get("word_remove"):
                RV.remove_word(g.user, form_int("word_remove"))
            else:
                RV.review(g.user, form_int("feedback_id"), request.form.get("action"), request.form.get("reason"))
            flash(_("flash_saved"), "success")
        except S.RuleError as e:
            flash(_(e.key, **e.params), "error")
        return redirect(url_for("admin.reviews", tab=tab))
    rows, reports = RV.admin_rows(tab) if tab != "words" else ([], {})
    words = query("""SELECT w.*, u.email FROM banned_words w LEFT JOIN users u ON u.user_id = w.created_by
                     ORDER BY w.word""") if tab == "words" else []
    counts = dict(queue=RV.queue_count(), hidden=scalar("SELECT COUNT(*) FROM feedback WHERE status='hidden'"),
                  words=scalar("SELECT COUNT(*) FROM banned_words"))
    return render_template("admin/reviews.html", tab=tab, rows=rows, reports=reports, words=words, counts=counts,
                           reasons=RV.HIDE_REASONS, find_banned=RV.find_banned, banned=RV.banned_words())


@bp.route("/blocks", methods=["GET", "POST"])
@admin_only
def blocks():
    tab = request.args.get("tab", "active")
    form = dict(email=clean(request.args.get("email"), 120), duration="7", reason="")
    if request.method == "POST":
        try:
            if request.form.get("unblock"):
                BL.unblock(g.user, form_int("unblock"))
                flash(_("flash_unblocked"), "success")
                return redirect(url_for("admin.blocks", tab=tab))
            form = dict(email=clean(request.form.get("email"), 120).lower(), duration=request.form.get("duration"),
                        reason=clean(request.form.get("reason"), 500))
            user = query("SELECT * FROM users WHERE email=?", (form["email"],), one=True)
            if not user:
                raise S.RuleError("err_block_user")
            BL.block_user(g.user, user["user_id"], form["duration"], form["reason"])
            flash(_("flash_blocked"), "success")
            return redirect(url_for("admin.blocks", tab="active"))
        except S.RuleError as e:
            flash(_(e.key, **e.params), "error")
    return render_template("admin/blocks.html", tab=tab, rows=BL.rows(tab), counts=BL.counts(), form=form,
                           state=BL.state)


@bp.route("/good-deeds", methods=["GET", "POST"])
@admin_only
def deeds():
    tab = request.args.get("tab", "pending")
    if request.method == "POST":
        try:
            DD.moderate(g.user, form_int("request_id"), request.form.get("action"), clean(request.form.get("reason"), 300))
            flash(_("flash_saved"), "success")
        except S.RuleError as e:
            flash(_(e.key, **e.params), "error")
        return redirect(url_for("admin.deeds", tab=tab))
    DD.refresh()
    counts = dict(pending=DD.queue_count(),
                  open=scalar("SELECT COUNT(*) FROM deed_requests WHERE status IN ('open','taken')"),
                  closed=scalar("SELECT COUNT(*) FROM deed_requests WHERE status IN ('done','rejected','expired','withdrawn','unconfirmed')"))
    return render_template("admin/deeds.html", tab=tab, rows=DD.admin_list(tab), counts=counts)


@bp.route("/trash", methods=["GET", "POST"])
@admin_only
def trash():
    if request.method == "POST":
        kind, item_id = request.form.get("kind"), form_int("item_id")
        try:
            if kind not in ("event", "organization"):
                raise S.RuleError("rule_not_found")
            if request.form.get("action") == "forever":
                T.delete_forever(g.user, kind, item_id)
                flash(_("flash_trash_purged"), "success")
            else:
                T.restore(g.user, kind, item_id)
                flash(_("flash_trash_restored"), "success")
        except S.RuleError as e:
            flash(_(e.key, **e.params), "error")
        return redirect(url_for("admin.trash"))
    purged = T.purge_expired()
    if purged:
        flash(_("flash_trash_auto", n=purged), "info")
    return render_template("admin/trash.html", rows=T.items(), days_left=T.days_left, expires_on=T.expires_on,
                           keep_days=T.KEEP_DAYS)


@bp.route("/<entity>/<int:pk>/delete", methods=["POST"])
@admin_only
def entity_delete(entity, pk):
    cfg = entity_or_404(entity)
    if entity == "users" and pk == g.user["user_id"]:
        flash(_("err_self_delete"), "error")
        return redirect(url_for("admin.entity_list", entity=entity))
    if entity in ("events", "organizations"):
        try:
            (T.delete_event if entity == "events" else T.delete_org)(g.user, pk)
            flash(_("flash_trash_moved", n=T.KEEP_DAYS), "success")
            return redirect(url_for("admin.trash"))
        except S.RuleError as e:
            flash(_(e.key, **e.params), "error")
            return redirect(url_for("admin.entity_edit", entity=entity, pk=pk))
    try:
        with transaction():
            execute(f"DELETE FROM {cfg['table']} WHERE {cfg['pk']}=?", (pk,))
            audit("admin_delete", cfg["table"], pk)
        flash(_("flash_deleted"), "success")
    except sqlite3.IntegrityError as e:
        flash(friendly_db_error(e), "error")
        return redirect(url_for("admin.entity_edit", entity=entity, pk=pk))
    return redirect(url_for("admin.entity_list", entity=entity))
