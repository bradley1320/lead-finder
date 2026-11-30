import pytest

from lead_finder.categories import resolve


def test_preset_resolves_to_its_filters():
    assert resolve("Dentist") == [("amenity", "dentist"), ("healthcare", "dentist")]


def test_raw_tag_filter_is_accepted():
    assert resolve("shop=bakery") == [("shop", "bakery")]


def test_quote_in_raw_filter_is_refused():
    # A quote would close the string inside the Overpass query.
    with pytest.raises(ValueError):
        resolve('shop=bakery"];out;')


def test_unknown_category_names_the_presets():
    with pytest.raises(ValueError, match="plumber"):
        resolve("astronaut")
