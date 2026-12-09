import os
import secrets
from datetime import timedelta

from flask import Flask, g, render_template, request, session

from .env import INSTANCE_DIR, db_path
from . import core
from .db import close_db, upgrade_db
from .migrations import migrate
from .icons import icon, logo_mark
from . import announcements, demo, mailer, photos

def _secret_key(instance_dir):
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = os.path.join(instance_dir, "secret_key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


def create_app(test_config=None):
    instance_dir = INSTANCE_DIR
    os.makedirs(os.path.join(instance_dir, "uploads"), exist_ok=True)

    app = Flask(__name__, instance_path=instance_dir)
    app.config.update(
        SECRET_KEY=_secret_key(instance_dir),
        DATABASE=db_path(),
        DEMO_PASSWORD=os.environ.get("DEMO_PASSWORD", ""),
        PUBLIC_URL=os.environ.get("PUBLIC_URL") or None,
        SMTP=mailer.settings(),
        UPLOAD_DIR=os.path.join(instance_dir, "uploads"),
        MAX_UPLOAD_MB=5,
        MAX_CONTENT_LENGTH=52 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
    )
    if test_config:
        app.config.update(test_config)

    app.teardown_appcontext(close_db)
    if os.path.exists(app.config["DATABASE"]):
        upgrade_db(app.config["DATABASE"], os.path.join(os.path.dirname(__file__), "schema.sql"))
        migrate(app.config["DATABASE"])

    @app.before_request
    def before():
        g.lang = core.get_lang()
        core.load_user()
        g.theme = core.get_theme()
        core.check_csrf()

    app.after_request(mailer.flush)

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return resp

    app.jinja_env.globals.update(
        _=core._, loc=core.loc, fmt_date=core.fmt_date, fmt_time=core.fmt_time,
        fmt_dt=core.fmt_dt, fmt_hours=core.fmt_hours, initials=core.initials,
        csrf_field=core.csrf_field, csrf_token=core.csrf_token, icon=icon, logo_mark=logo_mark,
        LANGS=core.LANGS, LANG_LABELS=core.LANG_LABELS, THEMES=core.THEMES, event_phase=core.event_phase,
        age_on=core.age_on, duration_hours=core.duration_hours,
        notification_text=core.notification_text,
        notification_style=core.notification_style, notification_day=core.notification_day,
        direction_photo=photos.direction_photo, photo_url=photos.photo_url,
        fallback_url=photos.fallback_url, HERO_PHOTO=photos.HERO, CITY_PHOTO=photos.CITY,
    )

    def static_v(filename):
        from flask import url_for
        try:
            v = int(os.path.getmtime(os.path.join(app.static_folder, filename)))
        except OSError:
            v = 0
        return url_for("static", filename=filename, v=v)

    app.jinja_env.globals["static_v"] = static_v
    app.jinja_env.globals["demo_fill"] = demo.demo_fill

    def mark_words(text, words):
        import re
        from markupsafe import Markup, escape
        text = str(escape(text or ""))
        if not words:
            return Markup(text)
        pattern = re.compile(r"(?<!\w)(" + "|".join(re.escape(str(escape(w))) for w in words) + r")", re.IGNORECASE)
        return Markup(pattern.sub(r"<mark>\1</mark>", text))

    app.jinja_env.filters["mark_words"] = mark_words

    def month_name(n, short=False):
        from .eventcal import MONTH_NAMES
        name = MONTH_NAMES.get(g.get("lang", "en"), MONTH_NAMES["en"])[n - 1]
        return name[:3] if short else name

    app.jinja_env.globals["month_name"] = month_name

    def friends_going():
        from .friends import going_for_cards
        return going_for_cards()

    app.jinja_env.globals["friends_going"] = friends_going

    def event_partners(event_id):
        from .partners import partners_of
        return partners_of(event_id)

    app.jinja_env.globals["event_partners"] = event_partners
    app.jinja_env.filters["first_word"] = lambda v: (v or "").split()[0] if v else ""

    @app.context_processor
    def inject():
        return dict(lang=g.get("lang", "en"), unread=core.unread_count(),
                    announcements=announcements.visible_for_current_user() if request.endpoint != "static" else [])

    app.jinja_env.filters["nl2br"] = core.nl2br
    app.jinja_env.filters["phone"] = core.fmt_phone

    from . import auth, public, volunteer, org, admin, media, support
    app.register_blueprint(public.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(volunteer.bp)
    app.register_blueprint(org.bp)
    app.register_blueprint(admin.bp)
    app.register_blueprint(media.bp)
    app.register_blueprint(support.bp)

    def error_page(code):
        def handler(err):
            return render_template("error.html", code=code,
                                   description=getattr(err, "description", "")), code
        return handler

    for code in (400, 403, 404, 413, 500):
        app.register_error_handler(code, error_page(code))

    return app
