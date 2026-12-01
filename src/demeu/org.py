import csv
import io
from datetime import datetime, timedelta

from flask import (Blueprint, Response, abort, flash, g, redirect,
                   render_template, request, url_for)
from werkzeug.security import generate_password_hash

from . import deeds as DD
from . import orgreport as OR
from . import partners as P
from . import changes as CH
from . import checkin as CI
from . import series as SR
from . import services as S
from . import trash as T
from . import vfeedback as VF
from .core import (IMAGE_EXT, _, audit, duration_hours, fmt_time, form_int, notify,
                   now_str, role_required, save_upload)
from .db import execute, query, scalar, transaction
from .forms import (Errors, clean, normalize_phone, parse_local_dt,
                    password_problem, valid_email)

bp = Blueprint("org", __name__, url_prefix="/org")
coordinator_only = role_required("coordinator")


def owner_only():
    if not g.coordinator["is_owner"]:
        abort(403)


@bp.app_context_processor
def org_counts():
    if not g.get("org"):
        return {}
    return dict(deeds_open=scalar("SELECT COUNT(*) FROM deed_requests WHERE status='open' AND city_id=?",
                                  (g.org["city_id"],)),
                partner_invites=P.invitations_count(g.org["org_id"]))


def own_event(event_id):
    ev = S.get_event(event_id)
    if not ev or ev["org_id"] != g.coordinator["org_id"] or ev["deleted_at"]:
        abort(404)
    return ev


def managed_event(event_id):
    ev = S.get_event(event_id)
    if not ev or ev["deleted_at"] or not P.can_manage(g.coordinator["org_id"], event_id):
        abort(404)
    return ev


@bp.route("/")
@coordinator_only
def dashboard():
    oid = g.coordinator["org_id"]
    now = now_str()
    pending = query(f"""SELECT r.*, v.full_name, v.avatar_path, v.birth_date, v.volunteer_id, e.title, e.event_id, e.starts_at
        FROM registrations r JOIN volunteers v USING (volunteer_id) JOIN events e USING (event_id)
        WHERE {P.INVOLVED} AND r.status='pending' AND e.status='published' AND e.starts_at > ?
        ORDER BY e.starts_at, r.applied_at LIMIT 8""", (oid, now))
    upcoming = query(S.EVENT_SELECT + f" WHERE {P.INVOLVED} AND e.status='published' AND e.ends_at >= ? ORDER BY e.starts_at LIMIT 5",
                     (oid, now))
    to_mark = query(S.EVENT_SELECT + f""" WHERE {P.INVOLVED} AND e.status='published' AND e.starts_at <= ?
        ORDER BY e.starts_at DESC""", (oid, now))
    need_shifts = query(f"""SELECT e.event_id, e.title,
            (SELECT COUNT(*) FROM registrations r WHERE r.event_id=e.event_id AND r.status='approved'
             AND r.shift_id IS NULL AND r.all_shifts=0) AS n
        FROM events e WHERE {P.INVOLVED} AND e.status='published' AND e.registration_deadline <= ? AND e.starts_at > ?
        AND EXISTS (SELECT 1 FROM event_shifts s WHERE s.event_id=e.event_id)""", (oid, now_str(), now_str()))
    return render_template("org/dashboard.html", invites=P.invitations(oid), pending=pending, upcoming=upcoming, to_mark=to_mark, need_shifts=[x for x in need_shifts if x["n"]],
                           rel=S.reliability(r["volunteer_id"] for r in pending),
                           stats=S.org_stats(oid),
                           n_pending=scalar(f"""SELECT COUNT(*) FROM registrations r JOIN events e USING (event_id)
                               WHERE {P.INVOLVED} AND r.status='pending' AND e.status='published' AND e.starts_at > ?""",
                                            (oid, now)))


@bp.route("/events")
@coordinator_only
def events():
    oid = g.coordinator["org_id"]
    tab = request.args.get("tab", "upcoming")
    now = now_str()
    mine = "e.org_id=?"
    conds = {
        "upcoming": (P.INVOLVED, "e.status='published' AND e.ends_at >= ?", [now], "e.starts_at"),
        "drafts": (mine, "e.status='draft'", [], "e.created_at DESC"),
        "past": (P.INVOLVED, "e.status IN ('published','completed') AND e.ends_at < ?", [now], "e.starts_at DESC"),
        "cancelled": (P.INVOLVED, "e.status='cancelled'", [], "e.starts_at DESC"),
    }
    counts = {k: scalar(f"SELECT COUNT(*) FROM events e WHERE {who} AND e.deleted_at IS NULL AND {c}", [oid] + a)
              for k, (who, c, a, _o) in conds.items()}
    trashed = T.items(oid)
    counts["trash"] = len(trashed)
    invites = P.invitations(oid)
    counts["invites"] = len(invites)
    if tab == "trash":
        return render_template("org/events.html", rows=[], trash=trashed, tab=tab, counts=counts,
                               days_left=T.days_left, keep_days=T.KEEP_DAYS)
    if tab == "invites":
        return render_template("org/events.html", rows=[], invites=invites, tab=tab, counts=counts)
    who, cond, args, order = conds.get(tab, conds["upcoming"])
    rows = query(S.EVENT_SELECT + f" WHERE {who} AND e.deleted_at IS NULL AND {cond} ORDER BY {order}", [oid] + args)
    return render_template("org/events.html", rows=rows, tab=tab, counts=counts)


@bp.route("/events/<int:event_id>/delete", methods=["POST"])
@coordinator_only
def event_delete(event_id):
    ev = own_event(event_id)
    try:
        T.delete_event(g.user, event_id)
        flash(_("flash_trash_moved", n=T.KEEP_DAYS), "success")
        return redirect(url_for("org.events", tab="trash"))
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
        return redirect(url_for("org.event_manage", event_id=ev["event_id"]))


@bp.route("/events/<int:event_id>/restore", methods=["POST"])
@coordinator_only
def event_restore(event_id):
    try:
        row = T.restore(g.user, "event", event_id, org_id=g.coordinator["org_id"])
        flash(_("flash_trash_restored"), "success")
        return redirect(url_for("org.events", tab="drafts" if row["status"] == "draft" else "cancelled"))
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
        return redirect(url_for("org.events", tab="trash"))


EVENT_FIELDS = ("title", "summary", "description", "address", "requirements", "provided")


def _sync_shifts(event_id, rows):
    keep = [r["id"] for r in rows if r["id"]]
    existing = {x["shift_id"] for x in S.event_shifts(event_id)}
    for sid in existing - set(keep):
        execute("DELETE FROM event_shifts WHERE shift_id=?", (sid,))
    execute("UPDATE event_shifts SET title = title || '~' || shift_id WHERE event_id=?", (event_id,))
    for pos, r in enumerate(rows):
        if r["id"] in existing:
            execute("""UPDATE event_shifts SET title=?, starts_at=?, ends_at=?, max_volunteers=?, position=?
                       WHERE shift_id=? AND event_id=?""",
                    (r["title"], r["starts_at"], r["ends_at"], r["need"], pos, r["id"], event_id))
        else:
            execute("""INSERT INTO event_shifts (event_id, title, starts_at, ends_at, max_volunteers, position)
                       VALUES (?,?,?,?,?,?)""", (event_id, r["title"], r["starts_at"], r["ends_at"], r["need"], pos))


def _sync_requirements(event_id, skill_ids):
    execute("DELETE FROM event_requirements WHERE event_id=?", (event_id,))
    for sid in skill_ids:
        execute("INSERT INTO event_requirements (event_id, skill_id) VALUES (?,?)", (event_id, sid))


def _send_urgent(event_id):
    try:
        flash(_("flash_urgent_sent", n=S.urgent_call(g.coordinator, event_id)), "success")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")


def _active_partners(ev):
    if not ev:
        return []
    return [r[0] for r in query("SELECT org_id FROM event_partners WHERE event_id=? AND status IN ('pending','accepted')",
                                (ev["event_id"],))]


def _invite_partners(event_id, org_ids):
    if org_ids:
        n = P.invite_many(g.coordinator, g.user, event_id, org_ids)
        if n:
            flash(_("flash_partner_invited") if n == 1 else _("flash_partners_invited", n=n), "success")


def _event_form(ev=None):
    oid = g.coordinator["org_id"]
    errors = Errors()
    team = query("SELECT * FROM coordinators WHERE org_id=? ORDER BY full_name", (oid,))
    ref = dict(cities=query("SELECT * FROM cities ORDER BY name_en"),
               directions=query("SELECT * FROM directions ORDER BY direction_id"), team=team)
    taken = ev["taken"] if ev else 0
    if ev:
        f = dict(ev)
        for k in ("starts_at", "ends_at", "registration_deadline"):
            f[k] = (f[k] or "").replace(" ", "T")
        f["shifts"] = [dict(id=str(x["shift_id"]), title=x["title"], start=x["starts_at"][11:16],
                            end=x["ends_at"][11:16], need=str(x["max_volunteers"])) for x in S.event_shifts(ev["event_id"])]
        f["has_shifts"] = bool(f["shifts"])
        f["doc_skills"] = [r["skill_id"] for r in S.event_requirements(ev["event_id"])]
    else:
        start = (datetime.now() + timedelta(days=10)).replace(hour=10, minute=0)
        f = dict(starts_at=start.strftime("%Y-%m-%dT%H:%M"),
                 ends_at=(start + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M"),
                 registration_deadline=(start - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M"),
                 shifts=[], has_shifts=False, doc_skills=[], is_urgent=0,
                 max_volunteers=20, min_age=14, requires_approval=1, city_id=g.org["city_id"],
                 coordinator_id=g.coordinator["coordinator_id"])
    if request.method == "POST":
        for k in EVENT_FIELDS:
            f[k] = clean(request.form.get(k), 4000 if k == "description" else 600)
        for k in ("starts_at", "ends_at", "registration_deadline"):
            f[k] = clean(request.form.get(k), 20)
        f["direction_id"], f["city_id"] = form_int("direction_id"), form_int("city_id")
        f["coordinator_id"] = form_int("coordinator_id")
        f["max_volunteers"], f["min_age"] = form_int("max_volunteers"), form_int("min_age")
        f["requires_approval"] = 1 if request.form.get("requires_approval") else 0
        publish = request.form.get("action") == "publish"
        f["has_shifts"] = bool(request.form.get("has_shifts"))
        valid_skills = {r["skill_id"] for r in query("SELECT skill_id FROM skills")}
        f["doc_skills"] = sorted({int(x) for x in request.form.getlist("doc_skills") if x.isdigit()} & valid_skills)
        f["is_urgent"] = 1 if request.form.get("is_urgent") else 0
        allowed = {c["org_id"] for c in P.choices(oid, g.org["city_id"])}
        f["partner_ids"] = sorted({int(x) for x in request.form.getlist("partner_orgs") if x.isdigit()} & allowed)
        f["lat"], f["lng"] = clean(request.form.get("lat"), 20), clean(request.form.get("lng"), 20)
        f["shifts"] = [dict(id=i, title=clean(t, 80), start=a, end=b, need=n) for i, t, a, b, n in zip(
            request.form.getlist("shift_id"), request.form.getlist("shift_title"), request.form.getlist("shift_start"),
            request.form.getlist("shift_end"), request.form.getlist("shift_need")) if (t or "").strip() or a or b or n]

        if len(f["title"]) < 5:
            errors.add("title", "err_title")
        if len(f["summary"]) < 10:
            errors.add("summary", "err_summary")
        if len(f["description"]) < 40:
            errors.add("description", "err_description_short")
        if len(f["address"]) < 5:
            errors.add("address", "err_required")
        if not f["direction_id"] or not scalar("SELECT 1 FROM directions WHERE direction_id=?", (f["direction_id"],)):
            errors.add("direction_id", "err_required")
        if not f["city_id"] or not scalar("SELECT 1 FROM cities WHERE city_id=?", (f["city_id"],)):
            errors.add("city_id", "err_city")
        if not any(t["coordinator_id"] == f["coordinator_id"] for t in team):
            errors.add("coordinator_id", "err_required")
        st, en, dl = (parse_local_dt(f[k]) for k in ("starts_at", "ends_at", "registration_deadline"))
        if not st:
            errors.add("starts_at", "err_date")
        elif st <= datetime.now():
            errors.add("starts_at", "err_start_future")
        if not en:
            errors.add("ends_at", "err_date")
        elif st and en <= st:
            errors.add("ends_at", "err_end_after_start")
        elif st and (en - st) > timedelta(hours=12):
            errors.add("ends_at", "err_duration")
        if not dl:
            errors.add("registration_deadline", "err_date")
        elif st and dl > st:
            errors.add("registration_deadline", "err_deadline")
        point = (None, None)
        if f["lat"] or f["lng"]:
            try:
                point = (round(float(f["lat"]), 6), round(float(f["lng"]), 6))
                if not (40.0 <= point[0] <= 56.0 and 46.0 <= point[1] <= 88.0):
                    raise ValueError
            except ValueError:
                errors.add("point", "err_point")
        if not f["max_volunteers"] or not 1 <= f["max_volunteers"] <= 1000:
            errors.add("max_volunteers", "err_capacity")
        elif f["max_volunteers"] < taken:
            errors.add("max_volunteers", "err_capacity_taken")
        if f["min_age"] is None or not 14 <= f["min_age"] <= 99:
            errors.add("min_age", "err_min_age")
        shift_rows = []
        if f["has_shifts"] and st and en:
            problem = None
            if len(f["shifts"]) < 2:
                problem = "err_shifts_min"
            for row in f["shifts"]:
                try:
                    a = datetime.combine(st.date(), datetime.strptime(row["start"], "%H:%M").time())
                    b = datetime.combine(st.date(), datetime.strptime(row["end"], "%H:%M").time())
                    need = int(row["need"])
                except (ValueError, TypeError):
                    problem = problem or "err_shift_row"
                    continue
                if len(row["title"]) < 2 or b <= a or not 1 <= need <= 1000:
                    problem = problem or "err_shift_row"
                elif a < st or b > en:
                    problem = problem or "err_shift_outside"
                shift_rows.append(dict(id=int(row["id"]) if (row["id"] or "").isdigit() else None, title=row["title"],
                                       starts_at=a.strftime("%Y-%m-%d %H:%M"), ends_at=b.strftime("%Y-%m-%d %H:%M"),
                                       need=need))
            if len({r["title"].lower() for r in shift_rows}) != len(shift_rows):
                problem = problem or "err_shift_names"
            if problem:
                errors.add("shifts", problem)
        busy = scalar("""SELECT COUNT(*) FROM event_partners WHERE event_id=? AND status IN ('pending','accepted')""",
                      (ev["event_id"] if ev else 0,))
        if len(set(f["partner_ids"]) - set(_active_partners(ev))) + busy > P.MAX_PARTNERS:
            errors.add("partners", "err_partner_limit")
        if publish and g.org["status"] != "verified":
            errors.add("form", "err_org_not_verified")
        cover = ev["cover_path"] if ev else None
        try:
            new_cover = save_upload(request.files.get("cover"), IMAGE_EXT, "covers")
            if new_cover:
                cover = new_cover
        except ValueError as e:
            errors.add("cover", str(e))
        if request.form.get("remove_cover"):
            cover = None

        if not errors:
            values = (f["title"], f["summary"], f["description"], f["address"], f["requirements"] or None,
                      f["provided"] or None, f["direction_id"], f["city_id"], f["coordinator_id"],
                      st.strftime("%Y-%m-%d %H:%M"), en.strftime("%Y-%m-%d %H:%M"), dl.strftime("%Y-%m-%d %H:%M"),
                      f["max_volunteers"], f["min_age"], f["requires_approval"], cover) + point
            if ev is None:
                status = "published" if publish else "draft"
                with transaction():
                    new_id = execute("""INSERT INTO events (title, summary, description, address, requirements, provided,
                        direction_id, city_id, coordinator_id, starts_at, ends_at, registration_deadline, max_volunteers,
                        min_age, requires_approval, cover_path, lat, lng, org_id, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                                     values + (g.coordinator["org_id"], status))
                    _sync_shifts(new_id, shift_rows if f["has_shifts"] else [])
                    _sync_requirements(new_id, f["doc_skills"])
                    audit("event_created", "events", new_id, None, status)
                    if status == "published":
                        S.notify_subscribers(new_id)
                flash(_("flash_event_published" if publish else "flash_event_draft"), "success")
                _invite_partners(new_id, f["partner_ids"])
                if status == "published" and f["is_urgent"]:
                    _send_urgent(new_id)
                return None, new_id
            status = "published" if (publish or ev["status"] == "published") else "draft"
            with transaction():
                execute("""UPDATE events SET title=?, summary=?, description=?, address=?, requirements=?, provided=?,
                    direction_id=?, city_id=?, coordinator_id=?, starts_at=?, ends_at=?, registration_deadline=?,
                    max_volunteers=?, min_age=?, requires_approval=?, cover_path=?, lat=?, lng=?, status=?, updated_at=?
                    WHERE event_id=?""", values + (status, now_str(), ev["event_id"]))
                _sync_shifts(ev["event_id"], shift_rows if f["has_shifts"] else [])
                _sync_requirements(ev["event_id"], f["doc_skills"])
                changes = CH.diff(ev, values[9], values[10], values[3], values[7])
                if status == "published":
                    S.promote_waitlist(ev["event_id"])
                if status == "published" and ev["status"] == "draft":
                    S.notify_subscribers(ev["event_id"])
                if changes and ev["status"] == "published":
                    CH.record(dict(ev, title=f["title"]), g.user["user_id"], changes)
                audit("event_updated", "events", ev["event_id"], ev["status"], status)
            flash(_("flash_event_saved"), "success")
            _invite_partners(ev["event_id"], [x for x in f["partner_ids"] if x not in _active_partners(ev)])
            if status == "published" and ev["status"] == "draft" and f["is_urgent"]:
                _send_urgent(ev["event_id"])
            return None, ev["event_id"]
    return render_template("org/event_form.html", f=f, ev=ev, errors=errors,
                           partner_choices=P.choices(oid, g.org["city_id"], ev["event_id"] if ev else None),
                           max_partners=P.MAX_PARTNERS,
                           all_skills=query("SELECT * FROM skills ORDER BY skill_id"), **ref), None


@bp.route("/events/new", methods=["GET", "POST"])
@coordinator_only
def event_new():
    page, new_id = _event_form()
    return page if page is not None else redirect(url_for("org.event_manage", event_id=new_id))


@bp.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
@coordinator_only
def event_edit(event_id):
    ev = own_event(event_id)
    if ev["status"] not in ("draft", "published") or ev["starts_at"] <= now_str():
        flash(_("rule_cannot_edit"), "error")
        return redirect(url_for("org.event_manage", event_id=event_id))
    page, _id = _event_form(ev)
    return page if page is not None else redirect(url_for("org.event_manage", event_id=event_id))


@bp.route("/events/<int:event_id>")
@coordinator_only
def event_manage(event_id):
    ev = managed_event(event_id)
    my_role = P.role(g.coordinator["org_id"], ev)
    regs = query("""SELECT r.*, v.full_name, v.phone, v.birth_date, v.avatar_path, v.volunteer_id, u.email,
        sh.title AS shift_title, sh.starts_at AS shift_start, sh.ends_at AS shift_end, sh.position AS shift_pos,
        ps.title AS pref_title, ps.starts_at AS pref_start, ps.ends_at AS pref_end
        FROM registrations r JOIN volunteers v USING (volunteer_id) JOIN users u ON u.user_id=v.user_id
        LEFT JOIN event_shifts sh ON sh.shift_id = r.shift_id
        LEFT JOIN event_shifts ps ON ps.shift_id = r.preferred_shift_id
        WHERE r.event_id=? ORDER BY r.applied_at""", (event_id,))
    groups = {k: [r for r in regs if r["status"] in v] for k, v in {
        "pending": ("pending",), "participants": ("approved", "attended", "no_show"),
        "closed": ("rejected", "cancelled")}.items()}
    waiting = query("""SELECT w.*, v.full_name, v.avatar_path, v.birth_date FROM waitlist w
        JOIN volunteers v USING (volunteer_id) WHERE w.event_id=? ORDER BY w.joined_at, w.waitlist_id""", (event_id,))
    reqs = S.event_requirements(event_id)
    vol_docs = {}
    if reqs:
        for d in query(f"""SELECT * FROM volunteer_skills WHERE skill_id IN ({",".join("?" * len(reqs))})
                           AND volunteer_id IN (SELECT volunteer_id FROM registrations WHERE event_id=?)""",
                       [r["skill_id"] for r in reqs] + [event_id]):
            vol_docs.setdefault(d["volunteer_id"], {})[d["skill_id"]] = d
    shifts, load, unassigned = S.shift_load(event_id)
    if shifts:
        groups["participants"].sort(key=lambda r: (-1 if r["all_shifts"] else (r["shift_pos"] if r["shift_id"] else 99),
                                                   r["shift_start"] or "", r["full_name"]))
    proposal = S.propose_shifts(event_id) if shifts and request.args.get("propose") else {}
    started = ev["starts_at"] <= now_str()
    partners = P.for_event(event_id)
    opens = (datetime.strptime(ev["starts_at"], "%Y-%m-%d %H:%M") - timedelta(hours=CI.OPEN_BEFORE_H)).strftime("%Y-%m-%d %H:%M")
    checkin_open = ev["status"] == "published" and opens <= now_str() <= ev["ends_at"]
    tab = request.args.get("tab") or ("attendance" if started and ev["status"] == "published"
                                      else "participants" if checkin_open and not groups["pending"] else "pending")
    checked_in = scalar("SELECT COUNT(*) FROM registrations WHERE event_id=? AND checked_in_at IS NOT NULL", (event_id,))
    return render_template("org/event_manage.html", ev=ev, groups=groups, tab=tab, started=started,
                           checkin_open=checkin_open, checked_in=checked_in,
                           my_role=my_role, partners=partners,
                           partner_choices=P.choices(ev["org_id"], g.org["city_id"], event_id) if my_role == "host" else [],
                           partner_open=ev["status"] in ("draft", "published") and not started,
                           max_partners=P.MAX_PARTNERS,
                           rel=S.reliability([r["volunteer_id"] for r in groups["pending"]]
                                             + [w["volunteer_id"] for w in waiting]),
                           fb_sum=VF.summary([r["volunteer_id"] for r in groups["pending"]]
                                             + [w["volunteer_id"] for w in waiting]),
                           fb=VF.for_event(event_id), series=SR.series_events(ev["series_id"]),
                           dup_start=_next_week(ev["starts_at"]), now_value=now_str(),
                           urgent_next=S.urgent_next_time(ev), deadline_passed=ev["registration_deadline"] < now_str(), waiting=waiting, reqs=reqs, vol_docs=vol_docs, shifts=shifts, load=load, unassigned=unassigned, proposal=proposal,
                           candidates=S.lead_candidates(r["volunteer_id"] for r in groups["participants"]),
                           finished=ev["ends_at"] <= now_str(),
                           hours=duration_hours(ev["starts_at"], ev["ends_at"]),
                           unmarked=sum(1 for r in regs if r["status"] == "approved"))


def _next_week(starts_at):
    start = datetime.strptime(starts_at, "%Y-%m-%d %H:%M") + timedelta(weeks=1)
    while start <= datetime.now():
        start += timedelta(weeks=1)
    return start.strftime("%Y-%m-%dT%H:%M")


@bp.route("/events/<int:event_id>/repeat", methods=["POST"])
@coordinator_only
def repeat(event_id):
    ev = own_event(event_id)
    start = parse_local_dt(clean(request.form.get("starts_at"), 20))
    try:
        if request.form.get("mode") == "weekly":
            ids = SR.repeat_weekly(g.coordinator, g.org, ev, start, form_int("count") or 0)
            flash(_("flash_series_created", n=len(ids)), "success")
            return redirect(url_for("org.event_manage", event_id=ids[0]))
        new_id = SR.duplicate(g.coordinator, ev, start)
        flash(_("flash_event_duplicated"), "success")
        return redirect(url_for("org.event_edit", event_id=new_id))
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(url_for("org.event_manage", event_id=event_id))


@bp.route("/events/<int:event_id>/cancel-series", methods=["POST"])
@coordinator_only
def cancel_series(event_id):
    ev = own_event(event_id)
    reason = clean(request.form.get("reason"), 300)
    if len(reason) < 5:
        flash(_("err_cancel_reason"), "error")
        return redirect(url_for("org.event_manage", event_id=event_id))
    try:
        n = SR.cancel_series(g.user["user_id"], ev["org_id"], ev["series_id"], reason)
        flash(_("flash_series_cancelled", n=n), "info")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(url_for("org.event_manage", event_id=event_id))


@bp.route("/registrations/<int:registration_id>/feedback", methods=["POST"])
@coordinator_only
def volunteer_feedback(registration_id):
    try:
        VF.save(g.coordinator, registration_id, request.form.getlist("tags"), clean(request.form.get("comment"), 300))
        flash(_("flash_feedback_saved"), "success")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    event_id = scalar("SELECT event_id FROM registrations WHERE registration_id=?", (registration_id,))
    return redirect(url_for("org.event_manage", event_id=event_id, tab="participants") if event_id
                    else url_for("org.events"))


@bp.route("/events/<int:event_id>/urgent", methods=["POST"])
@coordinator_only
def urgent(event_id):
    own_event(event_id)
    try:
        n = S.urgent_call(g.coordinator, event_id)
        flash(_("flash_urgent_sent", n=n), "success")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(url_for("org.event_manage", event_id=event_id))


@bp.route("/events/<int:event_id>/shifts", methods=["POST"])
@coordinator_only
def shifts_save(event_id):
    managed_event(event_id)
    choices = {}
    for key, value in request.form.items():
        if key.startswith("shift_") and key[6:].isdigit():
            choices[int(key[6:])] = value
    try:
        n = S.save_shifts(g.coordinator, event_id, choices)
        flash(_("flash_shifts_saved", n=n), "success")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(url_for("org.event_manage", event_id=event_id, tab="participants"))


@bp.route("/registrations/<int:registration_id>/team-lead", methods=["POST"])
@coordinator_only
def team_lead(registration_id):
    on = request.form.get("on") == "1"
    try:
        S.set_team_lead(g.coordinator, registration_id, on)
        flash(_("flash_team_lead_on" if on else "flash_team_lead_off"), "success")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    event_id = scalar("SELECT event_id FROM registrations WHERE registration_id=?", (registration_id,))
    return redirect(url_for("org.event_manage", event_id=event_id, tab="participants") if event_id
                    else url_for("org.events"))


@bp.route("/registrations/<int:registration_id>/decide", methods=["POST"])
@coordinator_only
def decide(registration_id):
    approve = request.form.get("decision") == "approve"
    try:
        S.decide(g.coordinator, registration_id, approve, clean(request.form.get("note"), 300))
        flash(_("flash_approved" if approve else "flash_rejected"), "success")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(request.referrer or url_for("org.dashboard"))


@bp.route("/events/<int:event_id>/attendance", methods=["POST"])
@coordinator_only
def attendance(event_id):
    managed_event(event_id)
    ids = [int(x) for x in request.form.getlist("registration_id") if x.isdigit()]
    done, problems = 0, []
    for rid in ids:
        mark = request.form.get(f"mark_{rid}")
        if mark not in ("attended", "no_show"):
            continue
        hours = None
        try:
            hours = float(request.form.get(f"hours_{rid}", "").replace(",", "."))
        except ValueError:
            pass
        try:
            S.mark_attendance(g.coordinator, rid, mark == "attended", hours)
            done += 1
        except S.RuleError as e:
            problems.append(_(e.key, **e.params))
    if done:
        flash(_("flash_attendance_saved", n=done), "success")
    for p in sorted(set(problems)):
        flash(p, "error")
    return redirect(url_for("org.event_manage", event_id=event_id, tab="attendance"))


@bp.route("/events/<int:event_id>/complete", methods=["POST"])
@coordinator_only
def complete(event_id):
    try:
        S.complete_event(g.coordinator, event_id)
        flash(_("flash_event_completed"), "success")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(url_for("org.event_manage", event_id=event_id))


@bp.route("/events/<int:event_id>/cancel", methods=["POST"])
@coordinator_only
def cancel(event_id):
    own_event(event_id)
    reason = clean(request.form.get("reason"), 300)
    if len(reason) < 5:
        flash(_("err_cancel_reason"), "error")
        return redirect(url_for("org.event_manage", event_id=event_id))
    try:
        S.cancel_event(g.user["user_id"], event_id, reason)
        flash(_("flash_event_cancelled"), "info")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(url_for("org.event_manage", event_id=event_id))


@bp.route("/events/<int:event_id>/export.csv")
@coordinator_only
def export(event_id):
    ev = managed_event(event_id)
    rows = query("""SELECT v.full_name, v.phone, u.email, v.birth_date, r.status, r.applied_at, r.hours_confirmed,
        r.is_team_lead, r.all_shifts, r.prefers_all_shifts, sh.title AS shift_title, ps.title AS pref_title
        FROM registrations r JOIN volunteers v USING (volunteer_id) JOIN users u ON u.user_id=v.user_id
        LEFT JOIN event_shifts sh ON sh.shift_id = r.shift_id LEFT JOIN event_shifts ps ON ps.shift_id = r.preferred_shift_id
        WHERE r.event_id=? AND r.status IN ('pending','approved','attended','no_show') ORDER BY v.full_name""", (event_id,))
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf)
    has_shifts = bool(S.event_shifts(event_id))
    head = ["Full name", "Phone", "Email", "Birth date", "Status", "Applied at", "Confirmed hours", "Team leader"]
    w.writerow(head + (["Preferred shift", "Shift"] if has_shifts else []))
    for r in rows:
        line = [r["full_name"], r["phone"], r["email"], r["birth_date"], r["status"], r["applied_at"],
                r["hours_confirmed"] or "", "yes" if r["is_team_lead"] else ""]
        if has_shifts:
            line += ["All shifts" if r["prefers_all_shifts"] else (r["pref_title"] or "No preference"),
                     "All shifts" if r["all_shifts"] else (r["shift_title"] or "Not assigned")]
        w.writerow(line)
    audit("participants_exported", "events", event_id)
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=event_{ev['event_id']}_participants.csv"})


@bp.route("/profile", methods=["GET", "POST"])
@coordinator_only
def profile():
    owner_only()
    o = g.org
    errors = Errors()
    f = dict(o)
    selected = [r["direction_id"] for r in query("SELECT direction_id FROM organization_directions WHERE org_id=?",
                                                  (o["org_id"],))]
    if request.method == "POST":
        f.update({k: clean(request.form.get(k), 3000 if k == "description" else 200)
                  for k in ("description", "address", "email", "phone", "website")})
        f["city_id"] = form_int("city_id")
        f["founded_year"] = form_int("founded_year")
        selected = [int(x) for x in request.form.getlist("directions") if x.isdigit()]
        editable_name = o["status"] != "verified"
        if editable_name:
            f["name"] = clean(request.form.get("name"), 200)
            if len(f["name"]) < 3:
                errors.add("name", "err_required")
            elif scalar("SELECT 1 FROM organizations WHERE name=? AND org_id<>?", (f["name"], o["org_id"])):
                errors.add("name", "err_org_name_taken")
        if len(f["description"]) < 40:
            errors.add("description", "err_description_short")
        if len(f["address"]) < 5:
            errors.add("address", "err_required")
        if not valid_email(f["email"]):
            errors.add("email", "err_email")
        phone = normalize_phone(f["phone"])
        if not phone:
            errors.add("phone", "err_phone")
        if f["website"] and not f["website"].startswith(("http://", "https://")):
            f["website"] = "https://" + f["website"]
        if not f["city_id"] or not scalar("SELECT 1 FROM cities WHERE city_id=?", (f["city_id"],)):
            errors.add("city_id", "err_city")
        if f["founded_year"] and not 1950 <= f["founded_year"] <= datetime.now().year:
            errors.add("founded_year", "err_year")
        if not selected:
            errors.add("directions", "err_directions")
        logo = o["logo_path"]
        try:
            new_logo = save_upload(request.files.get("logo"), IMAGE_EXT, "logos")
            if new_logo:
                logo = new_logo
        except ValueError as e:
            errors.add("logo", str(e))
        if not errors:
            with transaction():
                execute("""UPDATE organizations SET name=?, description=?, address=?, email=?, phone=?, website=?,
                           city_id=?, founded_year=?, logo_path=? WHERE org_id=?""",
                        (f["name"], f["description"], f["address"], f["email"], phone, f["website"] or None,
                         f["city_id"], f["founded_year"], logo, o["org_id"]))
                execute("DELETE FROM organization_directions WHERE org_id=?", (o["org_id"],))
                for d in set(selected):
                    if scalar("SELECT 1 FROM directions WHERE direction_id=?", (d,)):
                        execute("INSERT INTO organization_directions VALUES (?,?)", (o["org_id"], d))
                if o["status"] == "rejected":
                    execute("UPDATE organizations SET status='pending', status_comment=NULL WHERE org_id=?", (o["org_id"],))
                    for admin in query("SELECT user_id FROM users WHERE role='admin' AND is_active=1"):
                        notify(admin["user_id"], "n_admin_new_org", url_for("admin.org_review", org_id=o["org_id"]),
                               org=f["name"])
            flash(_("flash_profile_saved"), "success")
            return redirect(url_for("public.organization_profile", org_id=o["org_id"]))
    return render_template("org/profile.html", f=f, errors=errors, selected=selected,
                           cities=query("SELECT * FROM cities ORDER BY name_en"),
                           directions=query("SELECT * FROM directions ORDER BY direction_id"))


@bp.route("/team", methods=["GET", "POST"])
@coordinator_only
def team():
    owner_only()
    oid = g.coordinator["org_id"]
    errors, f = Errors(), {}
    if request.method == "POST":
        f = {k: clean(request.form.get(k), 120) for k in ("full_name", "email", "phone", "position")}
        f["email"] = f["email"].lower()
        pw = request.form.get("password", "")
        if len(f["full_name"]) < 3:
            errors.add("full_name", "err_name")
        if not valid_email(f["email"]):
            errors.add("email", "err_email")
        elif scalar("SELECT 1 FROM users WHERE email=?", (f["email"],)):
            errors.add("email", "err_email_taken")
        phone = normalize_phone(f["phone"])
        if not phone:
            errors.add("phone", "err_phone")
        problem = password_problem(pw)
        if problem:
            errors.add("password", problem)
        if not errors:
            with transaction():
                uid = execute("INSERT INTO users (email, password_hash, role, preferred_lang) VALUES (?,?,?,?)",
                              (f["email"], generate_password_hash(pw), "coordinator", g.lang))
                cid = execute("INSERT INTO coordinators (user_id, org_id, full_name, phone, position) VALUES (?,?,?,?,?)",
                              (uid, oid, f["full_name"], phone, f["position"] or None))
                notify(uid, "n_team_added", url_for("org.dashboard"), org=g.org["name"])
                audit("coordinator_added", "coordinators", cid)
            flash(_("flash_team_added"), "success")
            return redirect(url_for("org.team"))
    members = query("""SELECT c.*, u.email, u.is_active, u.last_login_at,
        (SELECT COUNT(*) FROM events e WHERE e.coordinator_id=c.coordinator_id AND e.status IN ('draft','published') AND e.deleted_at IS NULL) AS active_events
        FROM coordinators c JOIN users u USING (user_id) WHERE c.org_id=? ORDER BY c.is_owner DESC, c.full_name""", (oid,))
    return render_template("org/team.html", members=members, f=f, errors=errors)


@bp.route("/team/<int:coordinator_id>/toggle", methods=["POST"])
@coordinator_only
def team_toggle(coordinator_id):
    owner_only()
    c = query("SELECT * FROM coordinators WHERE coordinator_id=? AND org_id=?",
              (coordinator_id, g.coordinator["org_id"]), one=True)
    if not c or c["is_owner"]:
        abort(400)
    active = scalar("SELECT is_active FROM users WHERE user_id=?", (c["user_id"],))
    if active and scalar("SELECT COUNT(*) FROM events WHERE coordinator_id=? AND status IN ('draft','published') AND deleted_at IS NULL"
                         " AND ends_at >= ?", (coordinator_id, now_str())):
        flash(_("rule_coordinator_has_events"), "error")
        return redirect(url_for("org.team"))
    execute("UPDATE users SET is_active=? WHERE user_id=?", (0 if active else 1, c["user_id"]))
    audit("coordinator_" + ("deactivated" if active else "activated"), "coordinators", coordinator_id)
    flash(_("flash_saved"), "success")
    return redirect(url_for("org.team"))


@bp.route("/reports")
@coordinator_only
def reports():
    oid = g.coordinator["org_id"]
    rows = query(f"""SELECT e.event_id, e.title, e.starts_at, e.status, e.max_volunteers, e.org_id,
        SUM(r.status IS NOT NULL) AS applied, SUM(r.status IN ('approved','attended','no_show')) AS accepted,
        SUM(r.status='attended') AS attended, SUM(r.status='no_show') AS no_show,
        COALESCE(SUM(CASE WHEN r.status='attended' THEN r.hours_confirmed END),0) AS hours,
        (SELECT ROUND(AVG(f.rating),1) FROM feedback f JOIN registrations r2 USING (registration_id)
          WHERE r2.event_id=e.event_id AND f.is_hidden=0) AS rating
        FROM events e LEFT JOIN registrations r ON r.event_id=e.event_id
        WHERE {P.INVOLVED} AND e.status IN ('published','completed') AND e.starts_at <= ?
        GROUP BY e.event_id ORDER BY e.starts_at DESC""", (oid, now_str()))
    if request.args.get("format") == "csv":
        buf = io.StringIO()
        buf.write("﻿")
        w = csv.writer(buf)
        w.writerow(["Event", "Date", "Places", "Applied", "Accepted", "Attended", "No-show", "Hours", "Rating"])
        for r in rows:
            w.writerow([r["title"], r["starts_at"], r["max_volunteers"], r["applied"] or 0, r["accepted"] or 0,
                        r["attended"] or 0, r["no_show"] or 0, r["hours"], r["rating"] or ""])
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=demeu_org_report.csv"})
    return render_template("org/reports.html", rows=rows, stats=S.org_stats(oid), years=OR.years(oid),
                           months=OR.months(oid))


@bp.route("/requests")
@coordinator_only
def deeds():
    DD.refresh()
    tab = "ours" if request.args.get("tab") == "ours" else "open"
    city_only = request.args.get("city") == "1" or "f" not in request.args
    city = query("SELECT * FROM cities WHERE city_id=?", (g.org["city_id"],), one=True)
    return render_template("org/deeds.html", tab=tab, city_only=city_only, city=city,
                           rows=DD.org_list(g.org, tab, city_only=city_only), counts=DD.org_counts(g.org))


@bp.route("/requests/<int:request_id>/take", methods=["POST"])
@coordinator_only
def deed_take(request_id):
    try:
        eid = DD.take(g.user, g.coordinator, g.org, request_id)
        flash(_("flash_deed_taken"), "success")
        return redirect(url_for("org.event_edit", event_id=eid))
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
        return redirect(url_for("org.deeds"))


@bp.route("/requests/<int:request_id>/release", methods=["POST"])
@coordinator_only
def deed_release(request_id):
    try:
        DD.release(g.user, g.org["org_id"], request_id)
        flash(_("flash_deed_released"), "info")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(url_for("org.deeds", tab="ours"))


@bp.route("/reports/summary")
@coordinator_only
def report_summary():
    kind = "month" if request.args.get("period") == "month" else "year"
    data = OR.build(g.coordinator["org_id"], kind, request.args.get("value"))
    return render_template("org/report_summary.html", r=data, org=g.org)


@bp.route("/events/<int:event_id>/partners", methods=["POST"])
@coordinator_only
def partner_invite(event_id):
    own_event(event_id)
    ids = [int(x) for x in request.form.getlist("partner_orgs") if x.isdigit()]
    busy = scalar("SELECT COUNT(*) FROM event_partners WHERE event_id=? AND status IN ('pending','accepted')", (event_id,))
    if not ids:
        flash(_("partner_choose"), "error")
    elif busy + len(ids) > P.MAX_PARTNERS:
        flash(_("err_partner_limit"), "error")
    else:
        _invite_partners(event_id, ids)
    return redirect(url_for("org.event_manage", event_id=event_id, tab="partners"))


@bp.route("/partners/<int:partner_id>/respond", methods=["POST"])
@coordinator_only
def partner_respond(partner_id):
    accept = request.form.get("decision") == "accept"
    try:
        ev = P.respond(g.coordinator, g.user, partner_id, accept)
        if accept:
            flash(_("flash_partner_accepted"), "success")
            return redirect(url_for("org.event_manage", event_id=ev["event_id"]))
        flash(_("flash_partner_declined"), "info")
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(url_for("org.events", tab="invites"))


@bp.route("/partners/<int:partner_id>/remove", methods=["POST"])
@coordinator_only
def partner_remove(partner_id):
    try:
        ev, left = P.remove(g.coordinator, g.user, partner_id)
        if left:
            flash(_("flash_partner_left"), "info")
            return redirect(url_for("org.events"))
        flash(_("flash_partner_removed"), "info")
        return redirect(url_for("org.event_manage", event_id=ev["event_id"], tab="partners"))
    except S.RuleError as e:
        flash(_(e.key, **e.params), "error")
    return redirect(request.referrer or url_for("org.events"))


@bp.route("/checkin/<code>", methods=["GET", "POST"])
@coordinator_only
def checkin(code):
    if request.method == "POST":
        reg, st = CI.check_in(g.coordinator, g.user, code)
    else:
        reg = CI.find(code)
        st = CI.state(g.coordinator, reg)
    if st == "not_found":
        reg = None
    return render_template("org/checkin.html", reg=reg, st=st, code=CI.normalize(code))


@bp.route("/events/<int:event_id>/checkin", methods=["POST"])
@coordinator_only
def checkin_code(event_id):
    managed_event(event_id)
    code = request.form.get("code", "")
    reg = CI.find(code)
    if reg and reg["event_id"] != event_id:
        reg, st = None, "not_found"
    else:
        reg, st = CI.check_in(g.coordinator, g.user, code)
    if st == "done":
        flash(_("flash_checked_in", name=reg["full_name"]), "success")
    else:
        flash(_("checkin_st_" + st, name=reg["full_name"] if reg else "",
                t=fmt_time(reg["checked_in_at"] or reg["confirmed_at"]) if reg else ""), "error")
    return redirect(url_for("org.event_manage", event_id=event_id))
