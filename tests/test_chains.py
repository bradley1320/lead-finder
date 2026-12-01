from lead_finder.chains import build, names


def _item(name: str, include: list[str], exclude: list[str] | None = None, **tags: str) -> dict:
    location = {"include": include} | ({"exclude": exclude} if exclude else {})
    return {"displayName": name, "locationSet": location, "tags": {"name": name, **tags}}


NSI = {
    "_meta": {"version": "9.0.test", "url": "https://example.test/nsi.json"},
    "nsi": {
        "brands/amenity/fast_food": {
            "items": [
                _item("Whataburger", ["us"], brand="Whataburger"),
                _item("Gold Star Chili", ["us-oh.geojson"], alt_name="Gold Star;GS Chili"),
                _item("Jollibee", ["001"], ["us"]),
                _item("Tacos Arabes", ["mx"]),
                _item("WHATABURGER", ["021"]),
            ]
        },
        "operators/amenity/fast_food": {"items": [_item("City Canteen", ["us"])]},
    },
}


def test_build_keeps_us_brand_names_and_drops_the_rest():
    built = build(NSI, "BSD text")
    assert built["license"] == "BSD text"
    assert "9.0.test" in built["source"]
    got = built["brands"]["amenity=fast_food"]
    # Regional chains count; brands kept out of the US, foreign-only brands and
    # operators (councils, agencies) do not. Case variants collapse to one.
    assert got == ["Gold Star", "Gold Star Chili", "GS Chili", "Whataburger"]
    assert list(built["brands"]) == ["amenity=fast_food"]


def test_bundled_list_includes_related_kinds():
    restaurant = names("restaurant")
    assert "Cracker Barrel" in restaurant  # amenity=restaurant
    assert "Whataburger" in restaurant  # amenity=fast_food, a related kind
    assert "Whataburger" not in names("auto-repair")
