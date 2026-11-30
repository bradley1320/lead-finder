"""Place name -> coordinates (and boundary), via OpenStreetMap's Nominatim.

Nominatim's usage policy allows at most one request per second and asks that
results be cached, so every answer is kept in a small JSON file and a repeated
place never goes back to the network.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

NOMINATIM = "https://nominatim.openstreetmap.org/search"

# "Van Buren, AR" is both a town (in Crawford County) and a county in the middle
# of the state, and Nominatim ranks the county first. Someone typing a town name
# means the town, so a settlement beats a county unless they wrote "county".
SETTLEMENTS = {"city", "town", "village", "hamlet", "suburb", "neighbourhood", "borough"}


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lon: float
    osm_type: str = ""
    osm_id: int = 0

    @property
    def state(self) -> str:
        """'Van Buren, Crawford County, Arkansas, United States' -> 'Arkansas'."""
        parts = [p.strip() for p in self.name.split(",")]
        return parts[-2] if len(parts) >= 2 and parts[-1] == "United States" else ""


def geocode(query: str, client: httpx.Client, cache_path: Path, boundary: bool = False) -> Place:
    """With boundary=True the answer must be an OSM relation (a mapped border),
    because only a relation can be searched *inside* with Overpass."""
    key = ("in:" if boundary else "near:") + " ".join(query.lower().split())
    cache = _load(cache_path)
    if key in cache:
        return Place(**cache[key])

    resp = client.get(
        NOMINATIM, params={"q": query, "format": "jsonv2", "limit": 5, "countrycodes": "us"}
    )
    resp.raise_for_status()
    hits = resp.json()
    if boundary:
        hits = [h for h in hits if h.get("osm_type") == "relation"]
    if not hits:
        kind = "a mapped boundary" if boundary else "a place"
        raise LookupError(f"no {kind} found for {query!r}")
    hit = _pick(hits, wants_county="county" in query.lower())

    place = Place(
        name=hit["display_name"],
        lat=float(hit["lat"]),
        lon=float(hit["lon"]),
        osm_type=hit.get("osm_type", ""),
        osm_id=int(hit.get("osm_id", 0)),
    )
    cache[key] = asdict(place)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    return place


def _pick(hits: list[dict], wants_county: bool) -> dict:
    if wants_county:
        return next((h for h in hits if h.get("addresstype") == "county"), hits[0])
    return next((h for h in hits if h.get("addresstype") in SETTLEMENTS), hits[0])


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))
