import os
import subprocess

OUT = os.path.dirname(os.path.abspath(__file__))
W, ROW, TOP = 1500, 62, 120
LEFT_X, RIGHT_X = 560, 940
RX, RY = 165, 25

LEFT = [
    ("guest", ["Browse events, calendar and map", "Search events, organizations, volunteers", "Switch language EN / RU / KZ",
               "Verify a certificate by code", "Suggest a good deed", "Sign up and log in"]),
    ("volunteer", ["Apply to an event (shift, waitlist)", "Upload parental consent, documents", "Show QR ticket",
                   "Track hours, milestones, certificates", "Rate the event and the organization",
                   "Add friends, see who is going"]),
]
RIGHT = [
    ("coordinator", ["Create events, shifts, co-hosts", "Approve or reject applications", "Check in volunteers by QR",
                     "Mark attendance, confirm hours", "Send an urgent call", "Reports and CSV export",
                     "Take a community request"]),
    ("admin", ["Verify organizations", "Moderate reviews, photos, complaints", "Manage all tables, blocks, trash",
               "Answer support requests", "Backups and migrations", "Audit log and announcements"]),
]
ACTORS = {"guest": "Guest", "volunteer": "Volunteer", "coordinator": "Coordinator",
          "admin": "Administrator"}
FILL = {"guest": "#f4f4f5", "volunteer": "#f2fbd9", "coordinator": "#e6ecf8", "admin": "#fbeae8"}
INCLUDES = [("Apply to an event (shift, waitlist)", "Approve or reject applications"),
            ("Show QR ticket", "Check in volunteers by QR")]


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;")


def actor(x, y, label):
    return (f'<g stroke="#18181b" stroke-width="2.4" fill="none"><circle cx="{x}" cy="{y - 38}" r="13"/>'
            f'<line x1="{x}" y1="{y - 25}" x2="{x}" y2="{y + 12}"/><line x1="{x - 22}" y1="{y - 12}" x2="{x + 22}" y2="{y - 12}"/>'
            f'<line x1="{x}" y1="{y + 12}" x2="{x - 17}" y2="{y + 40}"/><line x1="{x}" y1="{y + 12}" x2="{x + 17}" y2="{y + 40}"/></g>'
            f'<text x="{x}" y="{y + 66}" text-anchor="middle" font-size="16" font-weight="700">{esc(label)}</text>')


def build():
    parts, pos, actor_pos = [], {}, {}
    rows_total = max(sum(len(c) for _, c in LEFT), sum(len(c) for _, c in RIGHT))
    support_y = TOP + rows_total * ROW + 24
    height = support_y + 110
    parts.append(f'<rect x="{LEFT_X - RX - 40}" y="60" width="{RIGHT_X - LEFT_X + 2 * RX + 80}" '
                 f'height="{height - 100}" rx="22" fill="white" stroke="#a1a1aa" stroke-width="1.5"/>')
    parts.append(f'<text x="{W / 2}" y="94" text-anchor="middle" font-size="20" font-weight="700">DEMEU volunteer platform</text>')
    for side, x, ax in ((LEFT, LEFT_X, 130), (RIGHT, RIGHT_X, W - 130)):
        y = TOP
        for key, cases in side:
            start = y
            for c in cases:
                pos[c] = (x, y + RY, key)
                y += ROW
            actor_pos[key] = (ax, (start + y) / 2)
    pos["Write to support"] = ((LEFT_X + RIGHT_X) / 2, support_y, "volunteer")
    lines = []
    for c, (x, y, key) in pos.items():
        users = ["volunteer", "coordinator"] if c == "Write to support" else [key]
        for u in users:
            axx, ayy = actor_pos[u]
            edge = x - RX if axx < x else x + RX
            lines.append(f'<line x1="{axx + (36 if axx < x else -36)}" y1="{ayy}" x2="{edge}" y2="{y}" stroke="#71717a" stroke-width="1.2"/>')
    gx, gy = actor_pos["guest"]
    vx, vy = actor_pos["volunteer"]
    lines.append(f'<line x1="{vx}" y1="{vy - 56}" x2="{gx}" y2="{gy + 80}" stroke="#18181b" stroke-width="1.6" marker-end="url(#gen)"/>')
    for a, b in INCLUDES:
        x1, y1, _ = pos[a]
        x2, y2, _ = pos[b]
        lines.append(f'<path d="M{x1 + RX} {y1} C {x1 + RX + 60} {y1}, {x2 - RX - 60} {y2}, {x2 - RX} {y2}" fill="none" '
                     f'stroke="#3f6212" stroke-width="1.4" stroke-dasharray="6 5" marker-end="url(#arr)"/>')
        lines.append(f'<text x="{x2 - RX - 8}" y="{y2 + 20}" text-anchor="end" font-size="11" fill="#3f6212">«leads to»</text>')
    for c, (x, y, key) in pos.items():
        fill = "#ffffff" if c == "Write to support" else FILL[key]
        parts.append(f'<ellipse cx="{x}" cy="{y}" rx="{RX}" ry="{RY}" fill="{fill}" stroke="#a1a1aa" stroke-width="1.2"/>'
                     f'<text x="{x}" y="{y + 5}" text-anchor="middle" font-size="13.5">{esc(c)}</text>')
    for key, (x, y) in actor_pos.items():
        parts.append(actor(x, y, ACTORS[key]))
    defs = ('<defs><marker id="gen" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="14" markerHeight="14" orient="auto">'
            '<path d="M0 0 L12 6 L0 12 z" fill="white" stroke="#18181b"/></marker>'
            '<marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">'
            '<path d="M0 0 L10 5 L0 10" fill="none" stroke="#3f6212" stroke-width="1.5"/></marker></defs>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}" '
           f'font-family="DejaVu Sans, Arial, sans-serif" fill="#18181b"><rect width="100%" height="100%" fill="white"/>'
           f'{defs}{parts[0]}{parts[1]}{"".join(lines)}{"".join(parts[2:])}</svg>')
    path = os.path.join(OUT, "use_case.svg")
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg)
    return path


if __name__ == "__main__":
    svg = build()
    try:
        subprocess.check_call(["rsvg-convert", "-o", svg.replace(".svg", ".png"), svg])
    except (OSError, subprocess.CalledProcessError):
        print("SVG saved; convert to PNG with any SVG viewer")
