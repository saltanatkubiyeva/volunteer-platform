# DEMEU — project documents

1. [Aim](#aim)
2. [Objectives](#objectives)
3. [Competitor analysis](#competitor-analysis)
4. [SWOT](#swot)
5. [Use-case diagram](#use-case-diagram)
6. [ER diagram](#er-diagram)

## Aim

Build one web system for volunteering in Kazakhstan where people find volunteer events from organizations that have been checked,
organizations get reliable volunteers and confirm the hours they worked, and every confirmed hour can later be proven with a
certificate that anyone can verify by its code.

## Objectives

| # | Objective | How it is measured in the system |
|---|---|---|
| 1 | Give volunteers one catalogue of events instead of scattered Instagram and Telegram posts | Catalogue with filters by city, direction, date and free places; calendar and map views; global search |
| 2 | Let only real organizations publish events | An organization registers with its BIN and can only save drafts until an administrator verifies it |
| 3 | Make the way from application to confirmed hours clear and fair | Application rules (deadline, age, parental consent for under 18, no time clash, free places), approval, QR check-in, attendance and hours confirmed by the coordinator |
| 4 | Make volunteer work provable | Hours in the profile, milestones (10, 20, 50, 100, 200 h), certificates with a public verification page |
| 5 | Keep the community safe | Moderation of reviews, photos and complaints, banned words, account blocks, audit log of every important change |
| 6 | Work for everyone in the country | Interface in English, Russian and Kazakh, mobile layout, light and dark theme |
| 7 | Give organizations data for their sponsors | Organization reports by month and year, PDF-ready summary, CSV export, public statistics page |

## Competitor analysis

| | DEMEU | [qazvolunteer.kz](https://astanatimes.com/2019/05/new-website-makes-volunteering-easier-in-kazakhstan/) | [UNICEF Zhastary](https://www.unicef.org/kazakhstan/en/press-releases/unicef-launches-unicef-zhastary-volunteer-platform) | Instagram / Telegram channels | [VolunteerHub](https://volunteerhub.com/) / [Better Impact](https://www.betterimpact.com/) |
|---|---|---|---|---|---|
| Who runs it | Student project | Ministry of Information and Social Development, National Volunteer Network (2019) | UNICEF Kazakhstan (2026) | Each organization itself | Commercial companies (USA, Canada) |
| Audience | Any volunteer 14+ and any organization in Kazakhstan | Volunteers, initiative groups, organizations | Young people 16–35 | Followers of one channel | Organizations that buy a licence |
| Catalogue of events from many organizations | Yes, with filters, calendar and map | Yes | Only UNICEF challenges | No | Only the buyer's own events |
| Organization check before publishing | Yes, by BIN and admin review | Registration as an organization | Not needed (one owner) | No | Not needed (one owner) |
| Application rules (age, consent, time clash, places) | Checked automatically | Not described | Online application | Manual, in messages | Yes |
| Hours confirmed by the organizer | Yes, plus QR check-in | Ratings from organizers | Automatic tracking of challenges | No | Yes |
| Certificates with public verification | Yes, by code | Letters and certificates in the profile | Achievements in the profile | No | Reports, no public check |
| Price | Free | Free | Free | Free | Paid subscription |

**Conclusion.** Social networks are where most volunteer calls are posted today, but nothing is checked and hours are not
recorded. The state portal and UNICEF Zhastary prove the demand. However, Zhastary works only with UNICEF's own programmes,
and the published descriptions of qazvolunteer.kz say nothing about automatic application rules or public certificate
checks. International systems do all of this for one organization at a time and for money. DEMEU's place is a free
catalogue for the whole country with checked organizations. Every hour in it can be verified.

## SWOT

| **Strengths** | **Weaknesses** |
|---|---|
| Full process in one place: event → application → check-in → hours → certificate → review | No mobile app, only a responsive website |
| Organizations are verified by BIN before they can publish | SQLite and one server: fine for a pilot, not for a national load |
| Rules are enforced by the database and the code (constraints, transactions, audit log) | Emails are sent through Gmail (up to 500 a day): enough for a pilot, a bulk mail service is needed later |
| Three languages and a dark theme; works without internet for fonts and maps | No integration with eGov or with the state volunteer register |
| Public certificate check and reports for sponsors | Small team, the content depends on organizations joining |

| **Opportunities** | **Threats** |
|---|---|
| 2026 is the International Year of Volunteers; about 300,000 volunteers and 1,000+ events in Kazakhstan ([Astana Times, 2026](https://astanatimes.com/2026/08/kazakhstans-volunteer-portal-proposal-could-turn-global-initiative-into-practical-tool/)) | A state "digital volunteer passport" or a single national portal may become mandatory |
| Universities and schools need proof of volunteer hours for scholarships and portfolios | Organizations keep using Instagram and Telegram out of habit |
| Partnerships with city akimats and NGOs for city festivals and clean-ups | Fake organizations or spam if moderation is weak |
| Paid features for big organizations later (advanced reports, API) | Personal data of minors requires careful legal handling |

## Use-case diagram

![Use-case diagram](use_case.png)

Actors: **Guest**, **Volunteer** (can do everything a guest can), **Organization coordinator**, **Administrator**.
The diagram is generated by [`use_case.py`](use_case.py).

## ER diagram

Main process (all columns):

![ER diagram of the main process](erd_core.png)

All 42 tables grouped by module (keys only, the number of other columns is shown):

![Full ER diagram](erd.png)

Both pictures are generated from `src/demeu/schema.sql` by [`erd.py`](erd.py) (`python docs/erd.py`, needs Graphviz).
Schema changes after the first version are kept as numbered migrations in `src/demeu/migrations/`.
