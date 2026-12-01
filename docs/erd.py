import os
import sqlite3
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA = os.path.join(ROOT, "src", "demeu", "schema.sql")
OUT = os.path.dirname(os.path.abspath(__file__))

GROUPS = {
    "Accounts": ["users", "volunteers", "coordinators", "organizations", "password_resets", "blocks"],
    "Reference data": ["cities", "directions", "skills", "offices", "banned_words"],
    "Events and participation": ["events", "event_shifts", "event_requirements", "event_partners", "event_changes",
                                 "registrations", "waitlist", "subscriptions"],
    "Results and trust": ["feedback", "volunteer_feedback", "certificates", "consents", "volunteer_skills",
                          "event_photos", "photo_reports", "review_reports", "complaints"],
    "Community": ["friendships", "kudos", "deed_requests", "volunteer_directions", "organization_directions"],
    "Communication and service": ["notifications", "outbox", "announcements", "announcement_hidden",
                                  "contact_messages", "support_requests", "support_messages", "audit_log",
                                  "schema_migrations"],
}
CORE = ["cities", "directions", "users", "volunteers", "organizations", "coordinators", "events", "event_shifts",
        "registrations", "waitlist", "feedback", "certificates"]
COLORS = {"Accounts": "#18181b", "Reference data": "#52525b", "Events and participation": "#3f6212",
          "Results and trust": "#9a3412", "Community": "#1e3a8a", "Communication and service": "#6b21a8"}


def load():
    con = sqlite3.connect(":memory:")
    with open(SCHEMA, encoding="utf-8") as f:
        con.executescript(f.read())
    tables = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid")]
    info = {}
    for t in tables:
        cols = con.execute(f"PRAGMA table_info({t})").fetchall()
        fks = con.execute(f"PRAGMA foreign_key_list({t})").fetchall()
        info[t] = dict(cols=[(c[1], c[2] or "", c[5] > 0) for c in cols],
                       fks=[(f[3], f[2]) for f in fks])
    return info


def node(t, data, color, full):
    fk_cols = {c for c, _ in data["fks"]}
    rows = []
    for name, typ, pk in data["cols"]:
        if not full and not pk and name not in fk_cols:
            continue
        key = "PK,FK" if pk and name in fk_cols else "PK" if pk else "FK" if name in fk_cols else ""
        key_cell = f"<B>{key}</B>" if key else " "
        rows.append(f'<TR><TD ALIGN="LEFT">{key_cell}</TD><TD ALIGN="LEFT" PORT="{name}">{name}</TD>'
                    f'<TD ALIGN="LEFT"><FONT COLOR="#71717a">{typ}</FONT></TD></TR>')
    if not full:
        rest = len(data["cols"]) - len(rows)
        if rest:
            rows.append(f'<TR><TD></TD><TD ALIGN="LEFT" COLSPAN="2"><FONT COLOR="#71717a">+ {rest} columns</FONT></TD></TR>')
    head = f'<TR><TD COLSPAN="3" BGCOLOR="{color}"><FONT COLOR="white"><B>{t.upper()}</B></FONT></TD></TR>'
    return (f'{t} [label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="3" BGCOLOR="white">'
            f'{head}{"".join(rows)}</TABLE>>];')


def render(name, tables, full, info):
    group_of = {t: g for g, ts in GROUPS.items() for t in ts}
    lines = ['digraph ERD { rankdir=LR; nodesep=0.35; ranksep=1.0; dpi=130; splines=true;',
             'node [shape=plain, fontname="DejaVu Sans", fontsize=10];',
             'edge [color="#a1a1aa", penwidth=1, arrowhead=crow, arrowtail=tee, dir=both];']
    for g, ts in GROUPS.items():
        members = [t for t in ts if t in tables and t in info]
        if not members:
            continue
        lines.append(f'subgraph "cluster_{g}" {{ label="{g}"; fontname="DejaVu Sans"; fontsize=13; '
                     f'color="#d4d4d8"; style=rounded;')
        lines += [node(t, info[t], COLORS[g], full) for t in members]
        lines.append("}")
    for t in tables:
        for col, ref in info[t]["fks"]:
            if ref in tables:
                lines.append(f"{ref} -> {t}:{col}:w;")
    lines.append("}")
    subprocess.run(["dot", "-Tpng", "-o", os.path.join(OUT, f"{name}.png")], input="\n".join(lines),
                   text=True, check=True)
    missing = [t for t in tables if t not in group_of]
    if missing:
        sys.exit("Tables without a group: " + ", ".join(missing))


if __name__ == "__main__":
    info = load()
    render("erd", list(info), False, info)
    render("erd_core", CORE, True, info)
    print(f"{len(info)} tables, {sum(len(d['fks']) for d in info.values())} foreign keys")
