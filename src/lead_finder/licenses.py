"""Master plumbers from Arkansas's public plumbing licence records.

OpenStreetMap barely maps trades (around Van Buren it has no plumbers at all)
and never has an owner's name. The Arkansas Department of Health publishes
every plumbing licence holder: name, licence type and number, expiry, phone
and address of record. A master plumber licence is the closest that list comes
to "owns the business": journeymen and apprentices work under a master, and
inspectors work for cities and utilities.

What is kept, and what is not:

- Masters whose licence has not expired, one lead per licence number: the
  table lists some licences twice, under two type labels.
- The company name, when the licensee wrote one on the first address line
  ("Moss Plumbing"). The street is dropped: it is usually the licensee's
  home, and a caller needs a name, a number and a town, not a house.
- City and ZIP. The records have no map position, so a lead sits at its
  town's centre, and the towns come from OpenStreetMap (one Overpass query for
  the places inside the search, each with its state). A licensee matches a
  town only of their own state: Arkansas licenses plumbers who live in
  Greenwood, Mississippi and Westville, Oklahoma, and both names are also
  places near Fort Smith, Arkansas.

The phones are whatever each licensee gave the state, often a personal cell.
Calling is one thing; automated calls and marketing texts to a cell phone
need the person's consent under the TCPA.

Requests: the statewide master list is about 3,000 rows, three requests of
1,000. The site has no robots.txt and no posted terms; it is the state's own
public lookup.
"""

from __future__ import annotations

import datetime as dt
import html as htmllib
import re
from dataclasses import dataclass

import httpx

from lead_finder.leads import Lead, distance_mi, normalize_phone, state_code


@dataclass(frozen=True)
class Town:
    state: str  # two-letter code, "" when unknown
    lat: float
    lon: float
    hamlet: bool


SEARCH_URL = "https://adhplumbinghvacrlookup.arkansas.gov/ProtectiveHealthCodesLicensee/Search"
SOURCE = "Plumbing licence data: Arkansas Department of Health, public licensee lookup"
PAGE_SIZE = 1000  # the most the site's own page-size menu offers
MAX_PAGES = 10
_BY_LICENSE_TYPE = 1  # the site's "Search Type" menu: 1 is License Type

_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<td NOWRAP[^>]*>(.*?)</td>", re.S | re.I)
# A first address line that is a street, a box or a road, not a company name.
_STREET_START = re.compile(
    r"^(\d|p\.?\s*o\.?\s*box\b|box\b|hwy\b|highway\b|route\b|rt\.?\s|rr\b|county road\b|cr\s)",
    re.I,
)
_STREET_END = re.compile(
    r"\b(st|street|rd|road|dr|drive|ave|avenue|ln|lane|blvd|ct|court|cir|circle|hwy|highway"
    r"|loop|way|pl|place|trl|trail|pkwy|cv|cove)\.?$",
    re.I,
)
_TOWN_WORDS = {"ft": "fort", "mt": "mount", "st": "saint", "n": "north", "s": "south"}


@dataclass(frozen=True)
class Record:
    """One row of the state's table, as shown."""

    name: str
    kind: str
    number: str
    expires: str
    phone: str
    address1: str
    address2: str
    city: str
    state: str
    postcode: str


def fetch_masters(client: httpx.Client, page_size: int = PAGE_SIZE) -> list[Record]:
    """Every row whose licence type mentions "Master Plumber", statewide."""
    records: list[Record] = []
    for page in range(1, MAX_PAGES + 1):
        resp = client.post(
            SEARCH_URL,
            data=_form(page, page_size),
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        resp.raise_for_status()
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if not body.get("Success") or "Html" not in body:
            raise LookupError(
                "the Arkansas licence search did not answer with results; the site may have changed"
            )
        batch = parse_rows(body["Html"])
        records += batch
        if len(batch) < page_size:
            break
    if not records:
        # Statewide there are about 3,100 masters, so none means the table
        # changed shape (a column added or removed), not that there are none.
        raise LookupError(
            "the Arkansas licence search answered, but no row could be read; "
            "the site may have changed"
        )
    return records


def parse_rows(source: str) -> list[Record]:
    rows = []
    for row in _ROW.findall(source):
        cells = [_clean(c) for c in _CELL.findall(row)]
        if len(cells) == 10:
            rows.append(Record(*cells))
    return rows


def to_leads(
    records: list[Record],
    places: list[dict],
    category: str,
    origin_lat: float,
    origin_lon: float,
    today: str,
) -> list[Lead]:
    """Masters with a current licence whose town is one of `places` (Overpass
    state areas, each followed by its place nodes), as leads at their town."""
    towns, larger = _towns(places)
    seen: set[str] = set()
    leads = []
    for r in records:
        if "master plumber" not in r.kind.lower() or r.number in seen:
            continue
        if _expired(r.expires, today):
            continue
        key = town_key(r.city)
        home = state_code(r.state)
        town = _match(towns.get(key, []), larger.get(key, set()), home, origin_lat, origin_lon)
        if town is None:
            continue
        seen.add(r.number)
        lat, lon = town.lat, town.lon
        leads.append(
            Lead(
                lead_id=f"ar-license:{r.number}",
                name=company(r.address1) or r.name,
                category=category,
                phone=normalize_phone(r.phone),
                city=r.city,
                # The table mixes "AR" (2,502 masters) and "Arkansas" (239).
                state=home or r.state,
                postcode=r.postcode[:5],
                lat=lat,
                lon=lon,
                distance_mi=distance_mi(origin_lat, origin_lon, lat, lon),
                owner=r.name,
                license=_license_text(r),
            )
        )
    return leads


def company(address1: str) -> str:
    """The first address line when it names a business rather than a street:
    'Moss Plumbing' yes, '1511 Saratoga Dr' and 'P O Box 51' no."""
    line = address1.strip()
    if not line or _STREET_START.search(line) or _STREET_END.search(line):
        return ""
    return line


def town_key(name: str) -> str:
    """'Ft. Smith' and 'Fort Smith' alike, 'N Little Rock' as 'North Little Rock'."""
    words = re.sub(r"[^a-z0-9 ]", " ", name.lower()).split()
    return " ".join(_TOWN_WORDS.get(w, w) for w in words)


def _towns(places: list[dict]) -> tuple[dict[str, list[Town]], dict[str, set[str]]]:
    """(town key -> the towns of that name in the search, town key -> the
    states with a village or larger of that name anywhere). Overpass gives
    each state as an area element (ISO3166-2=US-AR), then its towns in the
    search with coordinates, then the state's larger places by name only."""
    towns: dict[str, list[Town]] = {}
    larger: dict[str, set[str]] = {}
    state = ""
    for el in places:
        tags = el.get("tags", {})
        if el.get("type") == "area":
            state = tags.get("ISO3166-2", "").removeprefix("US-")
        elif not tags.get("name"):
            continue
        elif "lat" in el:
            town = Town(state, float(el["lat"]), float(el["lon"]), tags.get("place") == "hamlet")
            towns.setdefault(town_key(tags["name"]), []).append(town)
        else:
            larger.setdefault(town_key(tags["name"]), set()).add(state)
    return towns, larger


def _match(
    towns: list[Town], larger: set[str], home: str, origin_lat: float, origin_lon: float
) -> Town | None:
    """The town a licensee's mailing town most likely is: of their own state
    (a town or a licensee with no known state matches on the name alone),
    preferring a village or larger, nearest first. A match that is only a
    hamlet is refused when a larger place of that name exists elsewhere in
    the state, because mail is addressed to the larger one."""
    fits = [t for t in towns if not home or not t.state or t.state == home]
    if fits and all(t.hamlet for t in fits) and (home or fits[0].state) in larger:
        return None
    best = [t for t in fits if not t.hamlet] or fits
    return min(best, key=lambda t: distance_mi(origin_lat, origin_lon, t.lat, t.lon), default=None)


def _expired(expires: str, today: str) -> bool:
    try:
        return dt.datetime.strptime(expires, "%m/%d/%Y").date() < dt.date.fromisoformat(today)
    except ValueError:
        return False  # an unreadable date is not proof of a lapsed licence


def _license_text(r: Record) -> str:
    if r.expires.endswith("/9999"):
        return f"{r.number}, lifetime"
    return f"{r.number}, expires {r.expires}" if r.expires else r.number


def _form(page: int, page_size: int) -> dict[str, str]:
    """The fields the site's own search page posts (its gridBinder.js)."""
    return {
        "ControllerName": "ProtectiveHealthCodesLicensee",
        "SearchTxt": "Master Plumber",
        "SelectedSearchType": str(_BY_LICENSE_TYPE),
        "GridType": "0",
        "PageType": "0",
        "Paging.Page": str(page),
        "Paging.ItemsPerPage": str(page_size),
        "Paging.SortType": "LicenseeName",
        "Paging.SortOrderDesc": "false",
    }


def _clean(cell: str) -> str:
    return " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", cell)).split())
