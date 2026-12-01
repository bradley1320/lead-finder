"""The output shape shared by the CSV and Google Sheets writers, so the two
can never disagree about columns.

Each column is defined next to the value that fills it. Two parallel lists (one
of names, one of values) drift the first time someone adds a column to one.
"""

from __future__ import annotations

from collections.abc import Callable

from lead_finder.leads import Lead

ATTRIBUTION = "Business data (c) OpenStreetMap contributors, ODbL: openstreetmap.org/copyright"


def _yes(flag: bool) -> str:
    return "yes" if flag else ""


_TABLE: list[tuple[str, Callable[[Lead], object]]] = [
    ("score", lambda lead: lead.score),
    ("new", lambda lead: _yes(lead.is_new)),
    ("name", lambda lead: lead.name),
    # Beside the name, so a caller sees "this is a franchise" before dialling.
    ("chain", lambda lead: _yes(lead.chain)),
    ("owner", lambda lead: lead.owner),
    ("category", lambda lead: lead.category),
    ("phone", lambda lead: lead.phone),
    ("website", lambda lead: lead.website),
    ("web", lambda lead: lead.web),
    ("email", lambda lead: lead.email),
    ("from_site", lambda lead: lead.from_site),
    ("street", lambda lead: lead.street),
    ("city", lambda lead: lead.city),
    ("state", lambda lead: lead.state),
    ("postcode", lambda lead: lead.postcode),
    ("distance_mi", lambda lead: lead.distance_mi),
    ("hours", lambda lead: lead.hours),
    ("license", lambda lead: lead.license),
    ("first_seen", lambda lead: lead.first_seen),
    ("lead_id", lambda lead: lead.lead_id),
    ("osm_url", lambda lead: lead.osm_url),
]

COLUMNS = [name for name, _ in _TABLE]


def as_rows(leads: list[Lead]) -> list[list]:
    return [[value(lead) for _, value in _TABLE] for lead in leads]
