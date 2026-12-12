"""Find tagged businesses around a point with the Overpass API.

Overpass is OpenStreetMap's read-only query service. It is free and shared, so
it answers 429 (too many requests) or 504 (busy) under load, or stops a slow
query part-way; all of these are retried with a growing wait rather than
treated as "no results".
"""

from __future__ import annotations

import time
from collections.abc import Callable

import httpx

from lead_finder.categories import Filter

OVERPASS = "https://overpass-api.de/api/interpreter"
RETRY_STATUS = {429, 502, 503, 504}
# Longer than the longest [timeout:] a query here asks for (120 s, the towns
# query), plus time queued for a slot: the client must not give up on an
# answer the server is still allowed to send.
READ_TIMEOUT = 180.0


# Overpass derives a searchable "area" from every boundary relation; its id is
# the relation id plus this offset.
AREA_OFFSET = 3_600_000_000


def build_query(filters: list[Filter], lat: float, lon: float, radius_m: int) -> str:
    """Businesses within a circle. One union of `nwr` clauses: node, way and
    relation, because a business can be mapped as a point or as its building
    outline. `out center` gives ways and relations a single coordinate."""
    around = f"(around:{radius_m},{lat:.6f},{lon:.6f})"
    clauses = "".join(f'nwr["{k}"="{v}"]{around};' for k, v in filters)
    return f"[out:json][timeout:60];({clauses});out center tags;"


def build_area_query(filters: list[Filter], relation_id: int) -> str:
    """Businesses inside a mapped boundary (a county, a town's city limits)."""
    clauses = "".join(f'nwr["{k}"="{v}"](area.a);' for k, v in filters)
    return (
        f"[out:json][timeout:60];area(id:{AREA_OFFSET + relation_id})->.a;"
        f"({clauses});out center tags;"
    )


# Settlements a licence record's mailing town can name. Suburbs and
# neighbourhoods are left out: a mailing address names the post-office town.
PLACE_KINDS = "city|town|village|hamlet"


# Each state the towns lie in, as an area element (tags only), followed by
# that state's towns in the search as nodes with coordinates, then the names
# of every village or larger in the whole state as nodes with tags only: a
# hamlet in the search called Greenwood is not where a licensee whose mail
# goes to Greenwood, the town of 9,500 a county away, lives. One is_in over
# the whole set, then one area filter per state: is_in town by town took a
# minute for 77 towns.
_TOWNS_BY_STATE = (
    '.t is_in->.wrap;area.wrap["admin_level"="4"]["ISO3166-2"]->.states;'
    "foreach.states->.st(.st out tags;node.t(area.st);out;"
    'node["place"~"^(city|town|village)$"](area.st);out tags;);'
)


def build_places_query(lat: float, lon: float, radius_m: int) -> str:
    """Towns within a circle, grouped by state (see `_TOWNS_BY_STATE`)."""
    around = f"(around:{radius_m},{lat:.6f},{lon:.6f})"
    return (
        f'[out:json][timeout:120];node["place"~"^({PLACE_KINDS})$"]{around}->.t;' + _TOWNS_BY_STATE
    )


def build_places_area_query(relation_id: int) -> str:
    """Towns inside a mapped boundary, grouped by state."""
    return (
        f"[out:json][timeout:120];area(id:{AREA_OFFSET + relation_id})->.a;"
        f'node["place"~"^({PLACE_KINDS})$"](area.a)->.t;' + _TOWNS_BY_STATE
    )


class OverpassError(Exception):
    """Overpass stopped a query part-way, so its answer is incomplete."""


def fetch(
    query: str,
    client: httpx.Client,
    attempts: int = 3,
    sleep: Callable[[float], None] = time.sleep,
) -> list[dict]:
    for attempt in range(1, attempts + 1):
        last = attempt == attempts
        resp = client.post(OVERPASS, data={"data": query}, timeout=READ_TIMEOUT)
        if resp.status_code in RETRY_STATUS and not last:
            sleep(10.0 * attempt)
            continue
        resp.raise_for_status()
        body = resp.json()
        # A query that runs out of time or memory still answers 200, with
        # whatever it had found so far and a remark saying why it stopped.
        remark = body.get("remark", "")
        if "runtime error" in remark:
            if not last:
                sleep(10.0 * attempt)
                continue
            raise OverpassError(f"Overpass stopped before finishing ({remark.strip()})")
        return body.get("elements", [])
    raise AssertionError("unreachable")  # the last attempt always returns or raises
