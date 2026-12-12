import csv
import io

from lead_finder.ghl import COLUMNS, e164, write_ghl
from lead_finder.leads import Lead


def _lead(name, **kw):
    return Lead(f"osm:node/{abs(hash(name)) % 10_000}", name, "plumber", **kw)


def test_ghl_file_uses_highlevel_headers_e164_phones_and_comma_tags(tmp_path):
    leads = [
        _lead("Roto-Rooter", phone="+1 479-555-0199", chain=True, score=60),
        _lead("Ozark Plumbing", email="office@ozarkplumbing.com", web="none found", score=20),
        _lead("Bare Plumbing", street="1 Main St"),  # nothing to call or write to
    ]
    path, left_out = write_ghl(leads, tmp_path / "plumber-ghl.csv")
    assert left_out == 1  # HighLevel refuses a contact with no name, email or phone
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")  # the first header must be "Company Name"
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
    assert list(rows[0]) == COLUMNS
    assert [r["Company Name"] for r in rows] == ["Roto-Rooter", "Ozark Plumbing"]
    assert rows[0]["Phone"] == "+14795550199"
    assert rows[0]["Tags"] == "lead-finder,plumber,chain"
    assert rows[1]["Tags"] == "lead-finder,plumber,no website found"
    assert (rows[0]["Lead Score"], rows[0]["Source"]) == ("60", "lead-finder (OpenStreetMap)")


def test_e164_converts_us_numbers_only():
    assert e164("+1 479-555-0100") == "+14795550100"
    assert e164("(479) 555-0100") == "+14795550100"
    assert e164("+1 479-555-0100 ext. 4") == "+14795550100"  # the field is a number to dial
    assert e164("+44 20 7946 0958") == "+44 20 7946 0958"  # not +1 and its last ten digits
    assert e164("") == ""


def test_owner_names_split_for_a_greeting():
    from lead_finder.ghl import split_name

    assert split_name("Tom Lee Hart") == ("Tom", "Hart")
    assert split_name("John Smith Jr") == ("John", "Smith Jr")
    assert split_name("Cher") == ("Cher", "")
    # As the state's table writes a suffix (7 of its 3,106 masters).
    assert split_name("James Martin, Iii") == ("James", "Martin III")
    assert split_name("David W. Hall, Jr.") == ("David", "Hall Jr.")


def test_source_names_where_the_lead_came_from():
    from lead_finder.ghl import source

    licence = Lead("ar-license:MP1001", "Moss Plumbing", "plumber", owner="Jim Moss")
    assert source(licence) == "lead-finder (Arkansas licence records)"
    mapped = _lead("Moss Plumbing", merged_ids=["ar-license:MP1001"])
    assert source(mapped) == "lead-finder (OpenStreetMap + Arkansas licence records)"
