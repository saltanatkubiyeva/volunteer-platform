from flask import url_for

from .core import _, audit, fmt_time, loc, notify, parse_dt
from .db import execute, query

FIELDS = ("date", "time", "address", "city")


def _date(value):
    return value[:10] if value else ""


def _time(starts_at, ends_at):
    return f"{fmt_time(starts_at)}–{fmt_time(ends_at)}"


def diff(old, starts_at, ends_at, address, city_id):
    out = []
    if _date(old["starts_at"]) != _date(starts_at):
        out.append(("date", _date(old["starts_at"]), _date(starts_at)))
    if _time(old["starts_at"], old["ends_at"]) != _time(starts_at, ends_at):
        out.append(("time", _time(old["starts_at"], old["ends_at"]), _time(starts_at, ends_at)))
    if (old["address"] or "").strip() != (address or "").strip():
        out.append(("address", old["address"], address))
    if old["city_id"] != city_id:
        out.append(("city", str(old["city_id"]), str(city_id)))
    return out


def _cities():
    return {str(r["city_id"]): r for r in query("SELECT * FROM cities")}


def show(field, value, cities=None):
    if not value:
        return "—"
    if field == "date":
        d = parse_dt(value + " 00:00")
        return d.strftime("%d.%m.%Y") if d else value
    if field == "city":
        city = (cities or _cities()).get(value)
        return loc(city, "name") if city else value
    return value


def summary(changes, cities=None):
    return "; ".join(f"{show(f, o, cities)} → {show(f, n, cities)}" for f, o, n in changes)


def record(ev, user_id, changes):
    if not changes:
        return
    for field, old, new in changes:
        execute("INSERT INTO event_changes (event_id, field, old_value, new_value, changed_by) VALUES (?,?,?,?,?)",
                (ev["event_id"], field, old, new, user_id))
    text = summary(changes)
    link = url_for("public.event_detail", event_id=ev["event_id"])
    people = query("""SELECT DISTINCT v.user_id, u.email FROM volunteers v JOIN users u USING (user_id)
        WHERE u.is_active=1 AND u.deleted_at IS NULL AND v.volunteer_id IN (
            SELECT volunteer_id FROM registrations WHERE event_id=? AND status IN ('pending','approved')
            UNION SELECT volunteer_id FROM waitlist WHERE event_id=?)""", (ev["event_id"], ev["event_id"]))
    for p in people:
        notify(p["user_id"], "n_event_updated", link, event=ev["title"], changes=text)
        execute("INSERT INTO outbox (user_id, to_email, subject, body) VALUES (?,?,?,?)",
                (p["user_id"], p["email"], _("mail_event_changed_subject", event=ev["title"]),
                 _("mail_event_changed_body", event=ev["title"], changes=text)))
    audit("event_changed", "events", ev["event_id"], None, text)


def history(event_id, since=None):
    rows = query("""SELECT * FROM event_changes WHERE event_id=? AND (? IS NULL OR changed_at > ?)
                    ORDER BY changed_at DESC, change_id DESC""", (event_id, since, since))
    cities = _cities()
    return [dict(r, old_text=show(r["field"], r["old_value"], cities), new_text=show(r["field"], r["new_value"], cities))
            for r in rows]
