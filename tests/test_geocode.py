import httpx
import pytest

from lead_finder.geocode import Place, geocode


def test_second_lookup_of_a_place_comes_from_the_cache(fake_osm, tmp_path):
    cache = tmp_path / "geo.json"
    first = geocode("Van Buren, AR", fake_osm, cache)
    second = geocode("  van buren,   AR ", fake_osm, cache)
    assert first == second
    assert round(first.lat, 2) == 35.44
    assert fake_osm.calls == ["nominatim.openstreetmap.org/search"]


def test_town_beats_a_same_named_county_ranked_above_it(fake_osm, tmp_path):
    place = geocode("Van Buren, AR", fake_osm, tmp_path / "geo.json")
    assert place.name.startswith("Van Buren, Crawford County")
    assert place.state == "Arkansas"


def test_writing_county_gets_the_county(fake_osm, tmp_path):
    place = geocode("Crawford County, AR", fake_osm, tmp_path / "geo.json", boundary=True)
    assert (place.osm_type, place.osm_id) == ("relation", 1818406)


def test_boundary_search_refuses_a_place_with_no_mapped_border(tmp_path):
    hit = [{"display_name": "A Spot", "osm_type": "node", "osm_id": 1, "lat": "1", "lon": "2"}]
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=hit)))
    with pytest.raises(LookupError, match="boundary"):
        geocode("A Spot", client, tmp_path / "geo.json", boundary=True)


def test_circle_and_boundary_lookups_are_cached_separately(fake_osm, tmp_path):
    cache = tmp_path / "geo.json"
    geocode("Van Buren, AR", fake_osm, cache)
    geocode("Van Buren, AR", fake_osm, cache, boundary=True)
    assert len(fake_osm.calls) == 2


def test_unknown_place_raises(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[])))
    with pytest.raises(LookupError):
        geocode("Nowhereville", client, tmp_path / "geo.json")


def test_state_is_empty_outside_the_us_format():
    assert Place("Somewhere", 0.0, 0.0).state == ""
