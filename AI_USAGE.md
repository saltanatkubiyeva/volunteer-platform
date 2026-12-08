# How we used AI

## Tools

- **Claude (Anthropic)**, used in chat and as a coding agent. It is the main tool we used for code, design, texts and checks.
- **Playwright and OpenCV**, run by the agent to check pages and QR codes automatically. These are not AI themselves, but we used them to check what the AI wrote.

The project was allowed to be built with full and responsible use of AI. All five of us work as developers, so we used AI to save
time. We decided what to build and who owns which part. We tested every change in the browser and accepted or rejected it.
Each member has read and can explain the code of their part (see the table in `README.md`).

## What AI was used for 

| Area | What AI did | What we checked or changed |
|---|---|---|
| **Frontend and design** (`app.css`, `app.js`, templates) | Wrote most of the CSS and HTML: the redesign in a shadcn-like style with a lime accent, responsive layouts, the About page, the dark theme, and the icons | We reviewed every page on a laptop and a phone and sent back screenshots of problems. Examples: two-line menu items, digits in badges that looked uneven, pages wider than a phone screen, the hero photo shrinking after a longer headline, a rule that broke the mobile login page, and headings in the dark theme that were too white (we picked a softer grey from 4 options). We removed filler subtitles and wrote the main texts ourselves |
| **Translations** (`tr_*.py`) | Wrote first versions of the Russian and Kazakh texts for about 1,800 keys | We corrected the texts, for example the Kazakh About title ("Көмек көрсетуді оңай әрі нәтижелі ету") and the home headline in three languages |
| **QR encoder** (`qr.py`) | Wrote a QR generator in pure Python, so the project needs no extra library | The agent decoded 62 generated codes with OpenCV. The first version failed: the format bits were placed wrongly, and versions 7 and up did not decode. Both bugs were fixed and all 62 codes were decoded again |
| **Demo data** (`seed/seed.py`) | Generated organizations, volunteers, events, reviews and support requests, with dates relative to today | We fixed tests that failed on some dates (random shift preferences, the "3 no-shows" rule) by making the data deterministic. We checked that the demo story works: today's event for QR check-in, an overdue support request |
| **Database migrations** (`migrations.py`, `migrate.py`) | Proposed the design (numbered files with up and down parts, a checksum, one transaction per migration, a backup before applying) and wrote the code | Migrations 002–005 were applied to and rolled back on a copy of an old database. A failed migration changes nothing (there is a test for this) |
| **Tests and checks** (`tests/`) | Wrote the 72 tests in `tests/`. For one-off checks it also ran scripts that are not in the repository: a crawler that opens every route in three languages for every role, a check for pages wider than a phone screen, and a text contrast check for the dark theme | We ran the tests after every change; when we reported a bug, a test for it was added (for example the review form on event and organization pages, and the theme switch) |
| **Documents** (`docs/`, `README.md`) | Drafted the competitor table, SWOT and README, and generated the diagrams from `schema.sql` with scripts | We checked the sources of the competitor facts (links in `docs/README.md`), removed claims we could not confirm, and filled in our own data |

## What we decided ourselves

We used an AI assistant to write code. The decisions below were ours.

- **Product and features.** The idea of the platform, the main process (application → approval → check-in → confirmed hours → certificate → review) and the full set of features:
  - registration with roles and verification of organizations;
  - an event catalogue with filters, a calendar, a map and global search;
  - applications with shifts, a waitlist and parental consent;
  - QR tickets and check-in, attendance and confirmed hours;
  - milestones, certificates and public certificate check;
  - reviews, friends and kudos, urgent calls and notifications about event changes;
  - co-hosted events, organization reports and statistics;
  - community requests, support requests and the admin panel with moderation;
  - backups and migrations, three languages and a dark theme.
- **Rules of the system.** Volunteers must be 14+, under 18 need an approved parental consent, there are no time clashes between events, organizations are checked by BIN before they publish, contacts open only after approval, and check-in opens 3 hours before the start.
- **Design.** The visual direction (a calm zinc palette with a lime accent instead of the first purple version, the Inter font, a realistic look without "AI-looking" filler), every layout change, menu wording, icons and colours. We compared options on screenshots and chose ourselves.
- **UX.** We removed extra subtitles and hints and shortened texts. We made Settings apply instantly and kept login and sign-up pages identical. We put the login icon in the mobile header and made the review form appear where people see reviews.
- **How the code is written.** Flask with one blueprint per area and SQLite with constraints, foreign keys and transactions. Business rules live in one module (`services.py`), not in routes. We use no extra libraries where a small own module is enough (for example the QR generator). There are no comments in the code (names must explain themselves), and every schema change is a numbered migration.
- **File formats.** Certificates and the sponsor report are print-ready pages that are saved as PDF from the browser. Participant lists and organization reports are exported as CSV, which opens in Excel. Personal data is exported as JSON. Documents and consents are uploaded as PDF, JPG or PNG, and support screenshots as PNG, JPG or WebP.
- **Three languages.** Which texts must be translated, and the final wording in Russian and Kazakh.

## Rules we followed

- **Review before commit.** No AI change was committed without running the site and the tests.
- **No secrets.** No secrets or real personal data were given to the AI. Demo people and organizations are invented.
- **Own commits.** Each member commits their part from their own GitHub account.
