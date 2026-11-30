from lead_finder.leads import (
    Lead,
    completeness,
    dedupe,
    from_element,
    normalize_phone,
    normalize_website,
    score,
)

ORIGIN = (35.4368, -94.3483)


def _leads(elements):
    return [lead for el in elements if (lead := from_element(el, "dentist", *ORIGIN))]


def test_us_phone_formats_normalize_to_one_shape():
    assert normalize_phone("(479) 555-0127") == "+1 479-555-0127"
    assert normalize_phone("+1-479-555-0199") == "+1 479-555-0199"
    assert normalize_phone("+1 479 555 0140; +1 479 555 0141") == "+1 479-555-0140"


def test_unrecognised_phone_is_kept_not_dropped():
    assert normalize_phone("479-555-0100 ext 4") == "479-555-0100 ext 4"


def test_website_gets_a_scheme_and_loses_the_trailing_slash():
    assert normalize_website("www.example-dental.com/") == "https://www.example-dental.com"
    assert normalize_website("") == ""


def test_nameless_and_unplaceable_elements_are_skipped(overpass_elements):
    names = [lead.name for lead in _leads(overpass_elements)]
    assert "No Coordinates Dental" not in names
    assert len(names) == 4  # 6 elements, minus one unnamed, minus one without coordinates


def test_way_uses_its_center_and_ids_are_stable(overpass_elements):
    way = next(lead for lead in _leads(overpass_elements) if lead.lead_id == "osm:way/2002")
    assert (way.lat, way.lon) == (35.3903, -94.41)
    assert way.osm_url == "https://www.openstreetmap.org/way/2002"
    assert way.email == "front.desk@example-dental.com"


def test_point_and_building_of_one_business_merge_keeping_both_fields(overpass_elements):
    kept = dedupe(_leads(overpass_elements))
    winborn = [lead for lead in kept if lead.name.startswith("Oakwood")]
    assert len(winborn) == 1
    w = winborn[0]
    assert w.lead_id == "osm:node/1001"  # the more complete record survives
    assert w.merged_ids == ["osm:way/2002"]
    assert w.phone and w.email  # phone from the point, email from the building


def test_same_name_far_apart_is_two_businesses():
    a = Lead("osm:node/1", "Main Street Dental", "dentist", lat=35.0, lon=-94.0)
    b = Lead("osm:node/2", "Main Street Dental", "dentist", lat=35.5, lon=-94.0)
    assert len(dedupe([a, b])) == 2


def test_chain_is_flagged_and_scores_below_an_equal_independent(overpass_elements):
    leads = {lead.name: lead for lead in _leads(overpass_elements)}
    assert leads["Aspen Dental"].chain and not leads["Van Buren Smiles"].chain
    indie = Lead("osm:node/9", "Indie", "dentist", phone="+1 479-555-0100", website="https://x.y")
    chain = Lead(
        "osm:node/8", "Chain", "dentist", phone="+1 479-555-0101", website="https://x.z", chain=True
    )
    assert score(indie) == score(chain) + 5


def test_full_record_scores_100():
    lead = Lead(
        "osm:node/1",
        "Full",
        "dentist",
        phone="p",
        website="w",
        email="e",
        street="s",
        hours="h",
    )
    assert score(lead) == 100


def test_completeness_is_a_share_per_field(overpass_elements):
    have = completeness(dedupe(_leads(overpass_elements)))
    assert have["phone"] == 1.0  # all three surviving leads have a phone
    assert round(have["email"], 2) == 0.33
