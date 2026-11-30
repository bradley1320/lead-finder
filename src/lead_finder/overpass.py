"""Find tagged businesses around a point with the Overpass API.

Overpass is OpenStreetMap's read-only query service. It is free and shared, so
it answers 429 (too many requests) or 504 (busy) under load; both are retried
with a growing wait rather than treated as "no results".
"""

from __future__ import annotations

import time
from collections.abc import Callable

import httpx

from lead_finder.categories import Filter

OVERPASS = "https://overpass-api.de/api/interpreter"
RETRY_STATUS = {429, 502, 503, 504}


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


def fetch(
    query: str,
    client: httpx.Client,
    attempts: int = 3,
    sleep: Callable[[float], None] = time.sleep,
) -> list[dict]:
    for attempt in range(1, attempts + 1):
        resp = client.post(OVERPASS, data={"data": query})
        if resp.status_code in RETRY_STATUS and attempt < attempts:
            sleep(10.0 * attempt)
            continue
        resp.raise_for_status()
        return resp.json().get("elements", [])
    raise AssertionError("unreachable")  # the last attempt always returns or raises
