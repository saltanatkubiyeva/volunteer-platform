import json
import secrets
from datetime import date, datetime, timedelta

from flask import current_app
from markupsafe import Markup, escape

from .core import _
from .db import scalar


def _id(table, column, value):
    pk = {"cities": "city_id", "directions": "direction_id"}[table]
    return scalar(f"SELECT {pk} FROM {table} WHERE {column}=?", (value,))


def _tail():
    return secrets.randbelow(900) + 100


def _dt(d):
    return d.strftime("%Y-%m-%dT%H:%M")


def _next_saturday():
    today = date.today()
    return today + timedelta(days=(5 - today.weekday()) % 7 or 7)


def _volunteer():
    n = _tail()
    return dict(full_name="Dana Seitkali", birth_date="2004-05-12", city_id=_id("cities", "name_en", "Astana"),
                email=f"dana.seitkali{n}@example.com", phone="+7 701 555 12 34",
                password=current_app.config["DEMO_PASSWORD"], password2=current_app.config["DEMO_PASSWORD"],
                directions=[_id("directions", "slug", "ecology"), _id("directions", "slug", "animals")], agree="1")


def _org():
    n = _tail()
    return dict(name=f"Green Wave Astana {n}", bin=f"240540{secrets.randbelow(900000) + 100000}", org_type="ngo",
                city_id=_id("cities", "name_en", "Astana"), address="Astana, Kabanbay Batyr Ave 28, office 12",
                org_email=f"hello{n}@greenwave.example.com", org_phone="+7 717 255 40 40",
                website="https://greenwave.example.com",
                description="We are a youth eco group from Astana. Every month we plant trees, clean parks and "
                            "teach schoolchildren how to sort waste.",
                directions=[_id("directions", "slug", "ecology"), _id("directions", "slug", "education")],
                full_name="Arman Nurlanov", position="Project coordinator", email=f"arman.nurlanov{n}@example.com",
                phone="+7 705 300 18 18", password=current_app.config["DEMO_PASSWORD"],
                password2=current_app.config["DEMO_PASSWORD"], agree="1")


def _event():
    start = datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).replace(hour=10)
    return dict(title="Tree Planting in Central Park", summary="Plant 50 young birch trees along the park alley.",
                direction_id=_id("directions", "slug", "ecology"),
                description="The city gave us 50 birch seedlings for the main alley of Central Park. We dig the holes, "
                            "plant the trees, water them and put up name plates. Shovels and gloves are provided. "
                            "Bring your ticket, the coordinator checks everyone in at the main gate.",
                starts_at=_dt(start), ends_at=_dt(start + timedelta(hours=3)),
                registration_deadline=_dt(start - timedelta(hours=2)), city_id=_id("cities", "name_en", "Astana"),
                address="Astana, Central Park, main gate on Kenesary St", lat="51.1489", lng="71.4108", max_volunteers="15", min_age="14",
                requires_approval="1", requirements="Comfortable clothes and closed shoes",
                provided="Shovels, gloves, water and snacks")


def _deed():
    return dict(title="Help us paint the fence of the animal shelter",
                description="The wooden fence of our dog shelter is old and grey. We have the paint and brushes, "
                            "we need a few people for one Saturday to paint about 60 metres of fence.",
                direction_id=_id("directions", "slug", "animals"), people_needed="6",
                city_id=_id("cities", "name_en", "Astana"), area="Astana, Koktal district, Zhangeldin St 14",
                when_kind="on", when_date=_next_saturday().isoformat(), contact_name="Aigerim Bekova",
                contact_email="aigerim.bekova@example.com", contact_phone="+7 707 410 22 33", agree="1")


def _support():
    return dict(topic="event", subject="Can I change my shift after I was approved?",
                body="I was approved for the morning shift of the tree planting, but my classes moved. "
                     "Can I switch to the afternoon shift, or do I need to cancel and apply again?")


def _city():
    return dict(name_en="Taraz", name_ru="Тараз", name_kk="Тараз", region_en="Zhambyl Region",
                lat="42.9000", lng="71.3667")


def _direction():
    n = _tail()
    return dict(slug=f"street-art-{n}", name_en="Street Art", name_ru="Уличное искусство",
                name_kk="Көше өнері", icon="palette", tone="lilac")


def _office():
    return dict(city_id=_id("cities", "name_en", "Shymkent"), address="Shymkent, Tauke Khan Ave 35, office 4",
                phone="+7 725 260 11 22", email="shymkent@demeu.example.com", hours="Mon–Fri 10:00–18:00",
                lat="42.3170", lng="69.5960")


def _admin():
    return dict(email=f"moderator{_tail()}@demeu.kz", password=current_app.config["DEMO_PASSWORD"])


EXAMPLES = dict(volunteer=_volunteer, org=_org, event=_event, deed=_deed, support=_support,
                cities=_city, directions=_direction, offices=_office, admin=_admin)


def demo_fill(key):
    if not current_app.config.get("DEMO_PASSWORD") or key not in EXAMPLES:
        return ""
    data = json.dumps(EXAMPLES[key](), ensure_ascii=False)
    return Markup(f'<div class="demo-accounts demo-fill"><b>{escape(_("demo_fill"))}</b> '
                  f'<button type="button" data-fill="{escape(data)}">{escape(_("demo_fill_form"))}</button></div>')
