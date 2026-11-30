"""Business categories, expressed as OpenStreetMap tag filters.

A category is a list of (key, value) tag pairs; a business matching any one of
them is in the category. OSM is inconsistent about where a trade lives (a
dentist can be tagged amenity=dentist or healthcare=dentist), which is why a
preset can carry more than one pair.
"""

from __future__ import annotations

import re

Filter = tuple[str, str]

PRESETS: dict[str, list[Filter]] = {
    "accountant": [("office", "accountant")],
    "auto-repair": [("shop", "car_repair")],
    "dentist": [("amenity", "dentist"), ("healthcare", "dentist")],
    "electrician": [("craft", "electrician")],
    "gym": [("leisure", "fitness_centre")],
    "hair-salon": [("shop", "hairdresser"), ("shop", "beauty")],
    "hvac": [("craft", "hvac")],
    "insurance": [("office", "insurance")],
    "lawyer": [("office", "lawyer")],
    "plumber": [("craft", "plumber")],
    "real-estate": [("office", "estate_agent")],
    "restaurant": [("amenity", "restaurant")],
    "roofer": [("craft", "roofer")],
    "veterinarian": [("amenity", "veterinary")],
}

# Keys and values are interpolated into an Overpass query, so anything outside
# this alphabet is refused rather than escaped: a quote in a value would end the
# string and let the rest of the argument rewrite the query.
_SAFE = re.compile(r"^[A-Za-z0-9_:\-]+$")


def resolve(what: str) -> list[Filter]:
    """A preset name (``plumber``) or a raw tag filter (``shop=bakery``)."""
    name = what.strip().lower()
    if name in PRESETS:
        return PRESETS[name]
    if "=" in name:
        key, _, value = name.partition("=")
        if _SAFE.match(key) and _SAFE.match(value):
            return [(key, value)]
        raise ValueError(f"tag filter {what!r} may only use letters, digits, _ : -")
    known = ", ".join(sorted(PRESETS))
    raise ValueError(f"unknown category {what!r}; use one of {known}, or key=value")
