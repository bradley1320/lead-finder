import httpx
import pytest

from lead_finder.leads import Lead, dedupe, state_code
from lead_finder.licenses import (
    company,
    fetch_masters,
    parse_rows,
    to_leads,
    town_key,
)
from tests.conftest import TOWNS, licensee_table

# Shapes seen in the live table on 2026-12-01; the people are made up.
ROWS = [
    ("Jim Moss", "Master Plumber License", "MP1001", "12/31/2026", "4795550101",
     "Moss Plumbing", "P O Box 7", "Van Buren", "AR", "72956"),
    # The same licence again under a second type label, as the table does.
    ("Jim Moss", "Master Plumber", "MP1001", "12/31/2026", "4795550101",
     "Moss Plumbing", "P O Box 7", "Van Buren", "AR", "72956"),
    ("Ann Roe", "Life Time Master Plumber", "MP1002", "01/01/9999", "4795550102",
     "1511 Saratoga Dr", "", "Ft. Smith", "AR", "72903-1234"),
    ("Bo Roe", "Apprentice Plumber License", "AP2001", "12/31/2026", "4795550103",
     "1511 Saratoga Dr", "", "Van Buren", "AR", "72956"),
    ("Cy Lapse", "Master Plumber License", "MP1003", "12/31/2025", "4795550104",
     "9 Elm St", "", "Van Buren", "AR", "72956"),
    ("Di Far", "Master Plumber License", "MP1004", "12/31/2026", "4795550105",
     "Far Pipe Co", "", "Little Rock", "AR", "72201"),
    ("Ed O&#x27;Neil", "Master Plumber License", "MP1005", "12/31/2026", "",
     "Highway 64 West", "", "Alma", "AR", "72921"),
]  # fmt: skip
ORIGIN = (35.4368, -94.3483)  # Van Buren


def _leads(today="2026-12-01"):
    return to_leads(parse_rows(licensee_table(ROWS)), TOWNS, "plumber", *ORIGIN, today)


def test_rows_are_read_with_entities_decoded_and_the_header_skipped():
    records = parse_rows(licensee_table(ROWS))
    assert len(records) == len(ROWS)
    assert records[-1].name == "Ed O'Neil"


def test_current_masters_in_the_search_become_leads_without_their_street():
    leads = _leads()
    # Apprentice, expired and out-of-area licensees are gone; MP1001 once.
    assert [(lead.name, lead.owner) for lead in leads] == [
        ("Moss Plumbing", "Jim Moss"),
        ("Ann Roe", "Ann Roe"),
        ("Ed O'Neil", "Ed O'Neil"),
    ]
    moss, roe, _ = leads
    assert (moss.lead_id, moss.phone) == ("ar-license:MP1001", "+1 479-555-0101")
    assert moss.license == "MP1001, expires 12/31/2026"
    assert all(lead.street == "" for lead in leads)  # usually the licensee's home
    assert (roe.city, roe.postcode, roe.license) == ("Ft. Smith", "72903", "MP1002, lifetime")
    assert roe.distance_mi > 0  # placed at Fort Smith, not at the search centre


def test_a_licence_lapses_the_day_after_it_expires():
    assert "Cy Lapse" in [lead.owner for lead in _leads(today="2025-12-31")]
    assert "Cy Lapse" not in [lead.owner for lead in _leads(today="2026-01-01")]


def test_company_is_read_only_off_a_line_that_is_not_a_street():
    assert company("Moss Plumbing") == "Moss Plumbing"
    assert company("River Valley Plbg., Inc") == "River Valley Plbg., Inc"
    for street in ("1511 Saratoga Dr", "P O Box 51", "Po Box 322", "P.O. Box 604",
                   "Highway 64 West", "Old Wire Road", ""):  # fmt: skip
        assert company(street) == "", street


def test_town_spellings_meet():
    assert town_key("Ft. Smith") == town_key("Fort Smith") == "fort smith"
    assert town_key("N Little Rock") == "north little rock"


def test_licensee_merges_into_the_mapped_business_and_lends_it_a_name():
    roe = next(lead for lead in _leads() if lead.owner == "Ann Roe")
    mapped = Lead("osm:node/9", "Roe Plumbing", "plumber", phone="(479) 555-0102",
                  website="https://roeplumbing.com")  # fmt: skip
    [merged] = dedupe([roe, mapped])
    assert (merged.name, merged.owner) == ("Roe Plumbing", "Ann Roe")
    assert merged.website == "https://roeplumbing.com"


def test_masters_are_paged_until_a_short_page():
    seen = []

    def handler(request):
        form = httpx.QueryParams(request.content.decode())
        seen.append((form["Paging.Page"], form["SearchTxt"], form["SelectedSearchType"]))
        assert request.headers["X-Requested-With"] == "XMLHttpRequest"
        page = int(form["Paging.Page"])
        rows = ROWS[(page - 1) * 4 : page * 4]
        return httpx.Response(200, json={"Success": True, "Html": licensee_table(rows)})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        records = fetch_masters(client, page_size=4)
    assert len(records) == len(ROWS)
    assert seen == [("1", "Master Plumber", "1"), ("2", "Master Plumber", "1")]


def test_a_changed_site_is_reported_not_read_as_no_licensees():
    def handler(request):
        return httpx.Response(200, text="<html>Down for maintenance</html>")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(LookupError, match="may have changed"):
            fetch_masters(client)


def test_a_licensee_matches_a_town_of_their_own_state_only():
    # Seen live: licensees in Greenwood, Mississippi and Westville, Oklahoma
    # matched the Greenwood and the Westville hamlet near Fort Smith, Arkansas.
    rows = [
        ("Gus Away", "Master Plumber License", "MP2001", "12/31/2026", "6625550100",
         "", "", "Greenwood", "MS", "38930"),
        ("Wes Okie", "Master Plumber License", "MP2002", "12/31/2026", "9185550100",
         "", "", "Westville", "Oklahoma", "74965"),
        ("Mo Border", "Master Plumber License", "MP2003", "12/31/2026", "9185550101",
         "", "", "Muldrow", "OK", "74948"),
        ("Al Home", "Master Plumber License", "MP2004", "12/31/2026", "4795550100",
         "", "", "Greenwood", "Arkansas", "72936"),
    ]  # fmt: skip
    places = [
        {"type": "area", "tags": {"ISO3166-2": "US-AR"}},
        {"type": "node", "lat": 35.215, "lon": -94.255, "tags": {"name": "Greenwood"}},
        {"type": "node", "lat": 35.421, "lon": -94.259, "tags": {"name": "Westville"}},
        {"type": "area", "tags": {"ISO3166-2": "US-OK"}},
        {"type": "node", "lat": 35.406, "lon": -94.599, "tags": {"name": "Muldrow"}},
    ]
    leads = to_leads(parse_rows(licensee_table(rows)), places, "plumber", *ORIGIN, "2026-12-01")
    assert [lead.owner for lead in leads] == ["Mo Border", "Al Home"]
    # The table mixes codes and names; the list writes codes.
    assert [lead.state for lead in leads] == ["OK", "AR"]


def test_state_names_and_codes_meet():
    assert state_code("Arkansas") == state_code("ar") == "AR"
    assert state_code("Nowhere") == ""


def test_a_hamlet_does_not_take_the_mail_of_a_larger_namesake():
    # Seen live: Crawford County has a hamlet called Greenwood; the 14
    # licensees writing "Greenwood" live in the town of 9,500 in Sebastian
    # County, outside the search. Rudy is a hamlet with its own post office
    # and no larger namesake, so its licensees stay.
    rows = [
        ("Gale Wood", "Master Plumber License", "MP3001", "12/31/2026", "4795550110",
         "", "", "Greenwood", "AR", "72936"),
        ("Ru Dee", "Master Plumber License", "MP3002", "12/31/2026", "4795550111",
         "", "", "Rudy", "AR", "72952"),
    ]  # fmt: skip
    places = [
        {"type": "area", "tags": {"ISO3166-2": "US-AR"}},
        {"type": "node", "lat": 35.45, "lon": -94.441,
         "tags": {"name": "Greenwood", "place": "hamlet"}},
        {"type": "node", "lat": 35.528, "lon": -94.271,
         "tags": {"name": "Rudy", "place": "hamlet"}},
        # The state's larger places, names only.
        {"type": "node", "tags": {"name": "Greenwood", "place": "town"}},
        {"type": "node", "tags": {"name": "Van Buren", "place": "city"}},
    ]  # fmt: skip
    leads = to_leads(parse_rows(licensee_table(rows)), places, "plumber", *ORIGIN, "2026-12-01")
    assert [lead.owner for lead in leads] == ["Ru Dee"]


def test_a_mapped_business_keeps_its_map_record_when_a_licence_merges_in():
    # The licence record has more fields (owner, licence, city, ZIP) but sits
    # at its town's centre with no map link.
    moss = next(lead for lead in _leads() if lead.owner == "Jim Moss")
    mapped = Lead("osm:node/555", "Moss Plumbing", "plumber", phone="479-555-0101",
                  street="9 Oak St", lat=35.45, lon=-94.33, distance_mi=1.4)  # fmt: skip
    [merged] = dedupe([moss, mapped])
    assert merged.osm_url == "https://www.openstreetmap.org/node/555"
    assert (merged.lat, merged.lon, merged.distance_mi) == (35.45, -94.33, 1.4)
    assert (merged.owner, merged.license) == ("Jim Moss", "MP1001, expires 12/31/2026")
    assert merged.merged_ids == ["ar-license:MP1001"]


def test_a_table_that_changed_shape_is_reported_not_read_as_no_licensees():
    # A column added: every row has 11 cells and none parse.
    rows = [(*ROWS[0], "new column")]

    def handler(request):
        return httpx.Response(200, json={"Success": True, "Html": licensee_table(rows)})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(LookupError, match="may have changed"):
            fetch_masters(client)
