# DEMEU — volunteer platform of Kazakhstan

| | |
|---|---|
| Lecture time | Thursday 8:00–11:00 |
| Group / team number | 3 |
| Group / project name | Volunteer Platform |

## Team and contribution

| Student ID | GitHub | Contribution | Main files |
|---|---|---|---|
| 24B031855 | [saltanatkubiyeva](https://github.com/saltanatkubiyeva) | **Application & development.** Application core and design system; registration, login and password reset; real email sending via SMTP; volunteer account (applications, hours, milestones, certificates); friends; urgent call; QR tickets and check-in; notifications about event changes | `src/demeu/__init__.py`, `core.py`, `auth.py`, `volunteer.py`, `friends.py`, `checkin.py`, `qr.py`, `changes.py`, `mailer.py`, `resets.py`, `forms.py`, `icons.py`, `static/css/app.css`, `static/js/app.js`, `templates/base.html`, `templates/auth/`, `templates/volunteer/`, `templates/partials/`, `src/run.py` |
| 24B031612 | [Ilyas-aitkhozha](https://github.com/Ilyas-aitkhozha) | **Data & database.** Database design (42 tables, 3 views, constraints); data access layer; demo data; backups and restore; personal data export and account deletion; trash bin; audit log; versioned database migrations | `src/demeu/schema.sql`, `db.py`, `backups.py`, `privacy.py`, `trash.py`, `migrations.py`, `migrations/`, `src/migrate.py`, `src/backup.py`, `src/restore.py`, `seed/seed.py` |
| 24B031856 | [alukaw](https://github.com/alukaw) | **Architecture & security.** Roles and security (access checks, CSRF, login lock, file checks); admin panel with CRUD for all tables; moderation of reviews, photos, complaints and blocks; announcements; support requests with admin inbox | `src/demeu/admin.py`, `media.py`, `photos.py`, `reviews.py`, `photoreports.py`, `complaints.py`, `blocks.py`, `announcements.py`, `support.py`, `templates/admin/`, `templates/support/` |
| 24B030276 | [Ne1vAlan](https://github.com/Ne1vAlan) | **Systems analysis & requirements.** Business rules of the main process; organization account (events, applications, attendance, team); shifts and repeating events; feedback to volunteers; organization reports and CSV; co-hosted events | `src/demeu/services.py`, `org.py`, `series.py`, `vfeedback.py`, `orgreport.py`, `partners.py`, `templates/org/` |
| 24B031615 | [warweider](https://github.com/warweider) | **Testing, analytics & integration.** Most of the frontend: public pages (home, catalogue, event page, profiles); calendar and map; global search; public statistics; good-deed requests; translations EN / RU / KZ; About page; dark theme; automated tests | `src/demeu/public.py`, `eventcal.py`, `deeds.py`, `translations.py`, `tr_*.py`, `templates/public/`, `tests/` |

## What the system does

DEMEU connects volunteers with **verified** organizations in Kazakhstan.

- **Volunteers** find events by city, direction and date (list, calendar, map), apply, show a QR ticket on site, and collect confirmed hours, milestones and certificates. Anyone can check a certificate by its code.
- **Organizations** register with a BIN and publish events after the administrator verifies them. They review applications, check volunteers in by QR, confirm hours and get reports for sponsors.
- **The administrator** verifies organizations, moderates content, manages every table and keeps the database safe with backups and migrations.

Main process:

```
apply → approve (or instant join) → QR check-in on site → hours confirmed → certificate → review
```

## How to run

You need **Python 3.9+**. On Windows, use `python`; on macOS and Linux, use `python3`.

```bash
git clone https://github.com/saltanatkubiyeva/volunteer-platform.git
cd volunteer-platform
python -m venv .venv
.venv\Scripts\activate             # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env             # macOS / Linux: cp .env.example .env
python seed/seed.py                # creates instance/demeu.db with demo data
python src/run.py                  # open http://127.0.0.1:5000
```

- **Fresh demo data:** `python seed/seed.py --reset`. All dates are relative to today, so do this before a demo.
- **QR check-in from a phone:** run `python src/run.py --lan`. The phone must be on the same Wi-Fi, and the console prints the address to open.
- **Database:** `python src/migrate.py status`, then `up` or `down`. Backups: `python src/backup.py` and `python src/restore.py`.
- **Real emails:** fill `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` and `MAIL_FROM` in `.env` (for Gmail an App Password is needed). Without them emails are only kept in Admin → Outbox. Demo accounts never get real emails.
- **Tests:** `python -m unittest discover tests` (72 tests).

The site works without internet. Fonts and map tiles load when online; otherwise system fonts and the office list are used.

### Demo accounts

Every demo account uses the `DEMO_PASSWORD` from your `.env`. The login page also has one-click demo buttons.

| Email | Role | What to show |
|---|---|---|
| volunteer@demeu.kz | Volunteer Aruzhan | applications, QR ticket for today's event, hours, milestones, certificates, friends, support |
| minor@demeu.kz | Volunteer, 16 years old | cannot apply until parental consent is approved |
| org@demeu.kz | Owner of Green Steppe (verified) | events, applications, QR check-in, attendance, reports, co-hosts |
| neworg@demeu.kz | Organization on review | can only save drafts |
| admin@demeu.kz | Administrator | queues, CRUD, moderation, support, database |

## Demo components

| Component | Status | Where to see it |
|---|---|---|
| **5+ functions** | Done | Registration with roles, event catalogue and applications, approval and waitlist, QR check-in, confirmed hours and certificates, reviews and ratings, friends, co-hosted events, shifts, reports and CSV, support requests, notifications |
| **Multi-language** | Done | EN / RU / KZ switch in the header, saved per user; cities and directions stored in three languages in the database |
| **Search** | Done | Global search `/search` over events, organizations and volunteers; filters in every catalogue; organization picker with live search |
| **Admin panel** | Done | `/admin`: verification queues, CRUD for every table, moderation, blocks, support inbox, announcements, audit log, outbox, trash, backups, database migrations; open only to the `admin` role |

## Structure

```
src/
  run.py, migrate.py, backup.py, restore.py   command-line entry points
  demeu/                                      Flask application
    schema.sql, migrations/                   database
    templates/, static/                       pages, CSS, JS, images
seed/seed.py                                  demo data
tests/                                        automated tests
docs/                                         aim, objectives, competitors, SWOT, diagrams
.env.example                                  settings template
AI_USAGE.md                                   how AI tools were used
```

## Security

- Passwords are hashed with Werkzeug, and every form has a CSRF token.
- Roles and ownership are checked on every route. Login is locked after 5 failed attempts.
- Uploaded files are checked by signature and size and get random names. Consent documents are never public.
- SQL is parameterised, and templates are escaped automatically.
- No secrets are kept in the repository: `.env` (with the mail password) and `instance/` are ignored. If `SECRET_KEY` is empty, a random key is generated at first start.
