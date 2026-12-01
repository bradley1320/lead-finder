"""Chain and franchise names, from OpenStreetMap's name-suggestion-index.

A `brand` tag marks a chain, but mappers often leave it off: Whataburger in
Crawford County, AR has none. So a lead's name is also checked against the
brand names the index lists for the US.

Only brands in the lead's own kind of business count, plus a few close kinds
(`RELATED`). Matched across every kind, a local auto shop called "Finish Line"
was taken for the shoe-store chain. The close kinds exist because OSM is loose
about them: that Whataburger is mapped as a restaurant, but the index files it
under fast food.

Regional chains count anywhere in the US, not only in their own states: most
OSM records carry no state to check, and Arkansas's own (Taco Bueno, Chicken
Express) would otherwise be missed.

`chains.json` is generated, not edited. Refresh it with
`uv run python -m lead_finder.chains`. The index is BSD-3-Clause; its notice
travels inside the file.
"""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from pathlib import Path

from lead_finder.categories import Filter, resolve

NSI_URL = "https://cdn.jsdelivr.net/npm/name-suggestion-index@latest/dist/json/nsi.min.json"

RELATED: dict[Filter, list[Filter]] = {
    ("amenity", "restaurant"): [("amenity", "fast_food"), ("amenity", "cafe")],
    ("amenity", "fast_food"): [("amenity", "restaurant"), ("amenity", "cafe")],
    ("amenity", "cafe"): [("amenity", "restaurant"), ("amenity", "fast_food")],
    ("shop", "car_repair"): [("shop", "tyres")],
    ("shop", "tyres"): [("shop", "car_repair")],
}

# UN M49 regions that contain the US: world, Americas, North America, Northern America.
_US_CODES = {"001", "019", "003", "021", "us"}
_NAME_TAGS = ("name", "brand", "official_name", "short_name", "alt_name")


def names(category: str) -> list[str]:
    """Every US brand name for a category and its close kinds, as written in the index."""
    brands = _brands()
    found: list[str] = []
    for pair in resolve(category):
        for key, value in [pair, *RELATED.get(pair, [])]:
            found += brands.get(f"{key}={value}", [])
    return found


@cache
def _brands() -> dict[str, list[str]]:
    data = files("lead_finder").joinpath("chains.json").read_text(encoding="utf-8")
    return json.loads(data)["brands"]


def build(nsi: dict, license_text: str) -> dict:
    """The index (nsi.json) cut down to US brand names per `key=value`."""
    brands: dict[str, list[str]] = {}
    for tree, entry in nsi["nsi"].items():
        kind, _, tag = tree.partition("/")
        if kind != "brands":
            continue
        key, _, value = tag.partition("/")
        seen: dict[str, str] = {}
        for item in entry.get("items", []):
            if not _in_us(item.get("locationSet", {})):
                continue
            tags = item.get("tags", {})
            raw = [tags.get(t, "") for t in _NAME_TAGS] + item.get("matchNames", [])
            for name in (n.strip() for r in raw for n in r.split(";")):
                if name:
                    seen.setdefault(name.casefold(), name)
        if seen:
            brands[f"{key}={value}"] = sorted(seen.values(), key=str.casefold)
    return {
        "source": f"name-suggestion-index {nsi['_meta']['version']}, {nsi['_meta']['url']}",
        "license": license_text,
        "brands": dict(sorted(brands.items())),
    }


def _in_us(location_set: dict) -> bool:
    def codes(side: str) -> list[str]:
        return [str(c).lower() for c in location_set.get(side, [])]

    if any(c in _US_CODES for c in codes("exclude")):
        return False
    return any(c in _US_CODES or c.startswith("us-") for c in codes("include"))


def main() -> None:  # pragma: no cover - network, run by hand
    import httpx

    nsi = httpx.get(NSI_URL, follow_redirects=True, timeout=60).raise_for_status().json()
    version = nsi["_meta"]["version"]
    license_url = f"https://cdn.jsdelivr.net/npm/name-suggestion-index@{version}/LICENSE.md"
    license_text = httpx.get(license_url, timeout=30).raise_for_status().text.strip()
    built = build(nsi, license_text)
    out = Path(__file__).with_name("chains.json")
    out.write_text(json.dumps(built, indent=0, ensure_ascii=False) + "\n", encoding="utf-8")
    count = sum(len(v) for v in built["brands"].values())
    print(f"wrote {out.name}: {count} US brand names from index {version}")


if __name__ == "__main__":
    main()
