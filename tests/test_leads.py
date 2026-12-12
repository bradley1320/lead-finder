from lead_finder.leads import (
    Lead,
    completeness,
    dedupe,
    from_element,
    name_key,
    normalize_phone,
    normalize_website,
    phone_key,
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
    assert normalize_phone("555-0100") == "555-0100"
    assert normalize_phone("+44 20 7946 0958") == "+44 20 7946 0958"


def test_an_extension_is_not_read_as_part_of_the_number():
    # Its digits once made the key 7955501004, so the twin listing never merged.
    assert normalize_phone("479-555-0100 ext 4") == "+1 479-555-0100 ext. 4"
    assert phone_key("479-555-0100 ext 4") == phone_key("+1 479-555-0100") == "4795550100"
    a = Lead("osm:node/1", "Desk", "dentist", phone="479-555-0100 x12", lat=35.0, lon=-94.0)
    b = Lead("osm:node/2", "Office", "dentist", phone="(479) 555-0100", lat=35.3, lon=-94.0)
    assert len(dedupe([a, b])) == 1


def test_accents_do_not_split_a_name():
    assert name_key("El Jalapeño Café") == name_key("El Jalapeno Cafe") == "el jalapeno cafe"
    assert name_key("Polk’s Shop") == name_key("Polk's Shop")  # a curly apostrophe is a gap


def test_state_is_written_as_its_code():
    el = {"type": "node", "id": 1, "lat": 35.4, "lon": -94.3, "tags": {"name": "X"}}
    el["tags"]["addr:state"] = "Arkansas"
    assert from_element(el, "dentist", *ORIGIN).state == "AR"


def test_a_lead_not_on_the_map_has_no_map_link():
    assert Lead("ar-license:MP1001", "Moss Plumbing", "plumber").osm_url == ""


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


def test_misspelt_bare_shape_merges_into_the_business_beside_it():
    # Crawford County, AR: the restaurant, and its patio roof traced 40 m away with a typo.
    full = Lead(
        "osm:way/1292475533",
        "La Huerta",
        "restaurant",
        phone="+1 479-555-0131",
        street="1915 Main Street",
        lat=35.4368343,
        lon=-94.3387704,
    )
    roof = Lead("osm:way/1302965974", "La Heurta", "restaurant", lat=35.4368024, lon=-94.3383242)
    kept = dedupe([roof, full])
    assert [lead.name for lead in kept] == ["La Huerta"]
    assert kept[0].merged_ids == ["osm:way/1302965974"]


def test_similar_names_next_door_stay_two_when_both_are_reachable():
    a = Lead("osm:node/1", "Pizza Hut", "restaurant", phone="+1 479-555-0100", lat=35.0, lon=-94.0)
    b = Lead("osm:node/2", "Pizza Hub", "restaurant", phone="+1 479-555-0199", lat=35.0, lon=-94.0)
    assert len(dedupe([a, b])) == 2


def test_misspelt_bare_shape_in_another_town_stays_separate():
    van_buren = Lead(
        "osm:node/1", "La Huerta", "restaurant", phone="+1 479-555-0131", lat=35.4368, lon=-94.3388
    )
    fort_smith = Lead("osm:node/2", "La Heurta", "restaurant", lat=35.3859, lon=-94.3985)
    assert len(dedupe([van_buren, fort_smith])) == 2


def _element(name: str, **tags: str) -> dict:
    return {"type": "node", "id": 1, "lat": 35.44, "lon": -94.34, "tags": {"name": name, **tags}}


def test_chain_is_recognised_by_name_when_the_brand_tag_is_missing():
    # Mapped as a restaurant, filed as fast food in the brand index.
    lead = from_element(_element("Whataburger", amenity="restaurant"), "restaurant", *ORIGIN)
    assert lead.chain
    lube = from_element(_element("Jiffy Lube", shop="car_repair"), "auto-repair", *ORIGIN)
    assert lube.chain


def test_brand_of_an_unrelated_kind_does_not_make_a_chain():
    # Finish Line is a shoe-store chain; this one is a body shop.
    lead = from_element(_element("Finish Line", shop="car_repair"), "auto-repair", *ORIGIN)
    assert not lead.chain
    local = from_element(_element("La Huerta", amenity="restaurant"), "restaurant", *ORIGIN)
    assert not local.chain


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
