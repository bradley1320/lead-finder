"""Raw OpenStreetMap elements -> clean, de-duplicated, scored leads.

Three things here are judgement calls, so they are written down:

- **Duplicates.** One business is often mapped twice in OSM: a point for the
  sign and an outline for the building. Two leads are the same business if they
  share a phone number, or if their names match once punctuation and suffixes
  like "LLC" are stripped and they sit within 250 m of each other. Within that
  distance a name that is only nearly the same (a typo: "La Heurta" beside
  "La Huerta") also merges, but only when one of the two has neither a phone
  nor a street: a bare shape, like a patio roof traced separately. Two
  reachable businesses with similar names next door stay two. The more
  complete record is kept and the other one's missing fields are copied in.
- **Chains.** A `brand` tag in OSM marks a chain or franchise, and so does a
  name the name-suggestion-index lists as a US brand of the same kind
  (`chains.py`). Chains are kept but flagged, because an owner-operated shop
  and a franchise location are different sales conversations.
- **Score.** 0-100, weighted by how reachable the lead is: a phone number is
  worth most, then a website, then an email, then a street address.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field, fields
from difflib import SequenceMatcher
from functools import cache

from lead_finder import chains

US_STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA",
    "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA",
    "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD",
    "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS",
    "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH",
    "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY", "North Carolina": "NC",
    "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA",
    "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD", "Tennessee": "TN",
    "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
    "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY", "District of Columbia": "DC",
}  # fmt: skip

WEIGHTS = {"phone": 40, "website": 25, "email": 15, "street": 10, "hours": 5}
INDEPENDENT_BONUS = 5
SAME_PLACE_KM = 0.25
# "la heurta" vs "la huerta" is 0.89; "beauty lounge" vs "nikki s beauty lounge" is 0.76.
NEAR_NAME = 0.85
_FILLABLE = (
    "phone", "website", "email", "street", "city", "state", "postcode", "hours", "owner", "license",
)  # fmt: skip
SUFFIXES = {"llc", "inc", "co", "company", "corp", "pllc", "pa", "pc", "ltd", "the", "and"}


@dataclass
class Lead:
    lead_id: str  # "osm:node/123" -- stable across runs, used by the ledger
    name: str
    category: str
    phone: str = ""
    website: str = ""
    email: str = ""
    street: str = ""
    city: str = ""
    state: str = ""
    postcode: str = ""
    hours: str = ""
    lat: float = 0.0
    lon: float = 0.0
    distance_mi: float = 0.0
    chain: bool = False
    score: int = 0
    first_seen: str = ""
    is_new: bool = False
    merged_ids: list[str] = field(default_factory=list)
    web: str = ""  # "listed" (in OSM), "found" (guessed and verified), "none found", "" unchecked
    from_site: str = ""  # which fields were read off the business's own website
    owner: str = ""  # the licence holder's name, from state licence records (licenses.py)
    license: str = ""  # "MP1001, expires 12/31/2026"

    @property
    def osm_url(self) -> str:
        """Blank for a lead that is not on the map (a licence record)."""
        if not self.lead_id.startswith("osm:"):
            return ""
        kind, _, number = self.lead_id.removeprefix("osm:").partition("/")
        return f"https://www.openstreetmap.org/{kind}/{number}"


def from_element(el: dict, category: str, origin_lat: float, origin_lon: float) -> Lead | None:
    """None for anything that cannot be a lead: no name, or no coordinates."""
    tags = el.get("tags", {})
    name = tags.get("name", "").strip()
    if not name:
        return None
    lat = el.get("lat", el.get("center", {}).get("lat"))
    lon = el.get("lon", el.get("center", {}).get("lon"))
    if lat is None or lon is None:
        return None

    def first(*keys: str) -> str:
        return next((tags[k].strip() for k in keys if tags.get(k, "").strip()), "")

    return Lead(
        lead_id=f"osm:{el['type']}/{el['id']}",
        name=name,
        category=category,
        phone=normalize_phone(first("phone", "contact:phone", "contact:mobile")),
        website=normalize_website(first("website", "contact:website", "url")),
        email=first("email", "contact:email").lower(),
        street=" ".join(p for p in (first("addr:housenumber"), first("addr:street")) if p),
        city=first("addr:city"),
        state=state_code(first("addr:state")) or first("addr:state"),
        postcode=first("addr:postcode"),
        hours=first("opening_hours"),
        lat=float(lat),
        lon=float(lon),
        distance_mi=distance_mi(origin_lat, origin_lon, float(lat), float(lon)),
        chain=bool(tags.get("brand") or tags.get("brand:wikidata"))
        or name_key(name) in _chain_keys(category),
    )


def normalize_phone(raw: str) -> str:
    """US numbers to `+1 479-555-0100` (an extension kept as ` ext. 4`).
    Anything else is kept as written: a strange format is still a usable
    number, a dropped one is not."""
    first = re.split(r"[;,]", raw)[0].strip()
    number, ext = split_extension(first)
    digits = us_digits(number)
    if not digits:
        return first
    formatted = f"+1 {digits[:3]}-{digits[3:6]}-{digits[6:]}"
    return f"{formatted} ext. {ext}" if ext else formatted


_EXTENSION = re.compile(r"\s*(?:ext\.?|extension|x)\s*(\d+)\s*$", re.I)


def split_extension(phone: str) -> tuple[str, str]:
    """'479-555-0100 ext 4' -> ('479-555-0100', '4'). The extension's digits
    must not be read as part of the number."""
    m = _EXTENSION.search(phone)
    return (phone[: m.start()], m.group(1)) if m else (phone, "")


def us_digits(phone: str) -> str:
    """The ten digits of a US number, without the country code; '' for
    anything else."""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits if len(digits) == 10 else ""


def state_code(text: str) -> str:
    """'AR', 'Arkansas' and 'arkansas' -> 'AR'; anything else -> ''."""
    text = text.strip()
    if text.upper() in US_STATES.values():
        return text.upper()
    return next((code for name, code in US_STATES.items() if name.lower() == text.lower()), "")


def normalize_website(raw: str) -> str:
    first = raw.split(";")[0].strip()
    if not first:
        return ""
    if not re.match(r"^https?://", first, re.IGNORECASE):
        first = "https://" + first
    return first.rstrip("/")


def score(lead: Lead) -> int:
    points = sum(weight for name, weight in WEIGHTS.items() if getattr(lead, name))
    return points + (0 if lead.chain else INDEPENDENT_BONUS)


def dedupe(leads: list[Lead]) -> list[Lead]:
    kept: list[Lead] = []

    # Most complete first, so the record that survives a merge is the best
    # one; but a mapped business before any licence record, which sits at its
    # town's centre and has no map link, whatever its owner and licence add.
    def rank(lead: Lead) -> tuple[bool, int]:
        return lead.lead_id.startswith("osm:"), _filled(lead)

    for lead in sorted(leads, key=rank, reverse=True):
        twin = next((k for k in kept if _same_business(k, lead)), None)
        if twin is None:
            kept.append(lead)
            continue
        for name in _FILLABLE:
            if not getattr(twin, name) and getattr(lead, name):
                setattr(twin, name, getattr(lead, name))
        # A licence record named after its holder takes the business's name
        # from a twin that has one: OSM's listing, or a co-licensee's record.
        if twin.owner and twin.name == twin.owner and lead.name != lead.owner:
            twin.name = lead.name
        twin.chain = twin.chain or lead.chain
        twin.merged_ids.append(lead.lead_id)
    return kept


def completeness(leads: list[Lead]) -> dict[str, float]:
    """Share of leads that have each contact field, 0.0-1.0."""
    if not leads:
        return {name: 0.0 for name in ("phone", "website", "email", "street")}
    return {
        name: sum(1 for lead in leads if getattr(lead, name)) / len(leads)
        for name in ("phone", "website", "email", "street")
    }


def as_dict(lead: Lead) -> dict:
    return {f.name: getattr(lead, f.name) for f in fields(lead)}


def _filled(lead: Lead) -> int:
    return sum(1 for name in _FILLABLE if getattr(lead, name))


def _same_business(a: Lead, b: Lead) -> bool:
    pa, pb = phone_key(a.phone), phone_key(b.phone)
    if pa and pa == pb:
        return True
    if _km(a.lat, a.lon, b.lat, b.lon) > SAME_PLACE_KM:
        return False
    ka, kb = name_key(a.name), name_key(b.name)
    if ka == kb:
        return True
    bare = not (a.phone or a.street) or not (b.phone or b.street)
    return bare and SequenceMatcher(None, ka, kb).ratio() >= NEAR_NAME


@cache
def _chain_keys(category: str) -> frozenset[str]:
    return frozenset(filter(None, map(name_key, chains.names(category))))


def phone_key(phone: str) -> str:
    digits = re.sub(r"\D", "", split_extension(phone)[0])
    return digits[-10:] if len(digits) >= 10 else ""


def name_key(name: str) -> str:
    words = re.sub(r"[^a-z0-9 ]", " ", fold(name).lower().replace("&", " and ")).split()
    return " ".join(w for w in words if w not in SUFFIXES)


def fold(text: str) -> str:
    """'El Jalapeño Café' -> 'El Jalapeno Cafe'. Without it the accented
    letter became a gap: 'jalape o', a domain guess of eljalapeo.com, and a
    'Café' that never matched the same name typed 'Cafe'."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def distance_mi(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return round(_km(lat1, lon1, lat2, lon2) / 1.609344, 1)


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(h))
