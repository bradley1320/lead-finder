import csv

import pytest

from lead_finder.cli import build_parser, parse_radius, run_find
from tests.conftest import html_page


def _run(fake_osm, tmp_path, *extra):
    argv = ["find", "--what", "dentist", *extra, "--data-dir", str(tmp_path)]
    if "--in" not in extra:
        argv[3:3] = ["--near", "Van Buren, AR"]
    assert run_find(build_parser().parse_args(argv), fake_osm, today="2026-11-30") == 0


def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def test_in_searches_inside_the_county_boundary(fake_osm, tmp_path, capsys):
    _run(fake_osm, tmp_path, "--in", "Crawford County, AR")
    assert "area(id:3601818406)" in fake_osm.queries[0]
    assert "Crawford County, Arkansas, United States: dentist inside the boundary" in (
        capsys.readouterr().out
    )
    assert (tmp_path / "dentist-crawford-county-ar.csv").exists()


def test_check_websites_finds_verifies_and_fills(fake_osm, tmp_path, capsys):
    fake_osm.sites["vanburensmiles.com"] = {
        "/": html_page(
            "Van Buren Smiles, Van Buren, AR. <a href='mailto:hi@vanburensmiles.com'>x</a>"
        )
    }
    _run(fake_osm, tmp_path, "--check-websites")
    out = capsys.readouterr().out
    assert "2 listed in OSM, 1 more found and verified, 0 none found" in out
    smiles = next(
        r for r in _rows(tmp_path / "dentist-van-buren-ar.csv") if r["name"] == "Van Buren Smiles"
    )
    assert (smiles["web"], smiles["website"]) == ("found", "https://vanburensmiles.com")
    assert (smiles["email"], smiles["from_site"]) == ("hi@vanburensmiles.com", "email")
    assert smiles["score"] == "85"  # was 45 with a phone alone


def test_no_website_keeps_only_leads_whose_site_was_not_found(fake_osm, tmp_path):
    _run(fake_osm, tmp_path, "--check-websites", "--no-website")
    rows = _rows(tmp_path / "dentist-van-buren-ar.csv")
    assert [(r["name"], r["web"]) for r in rows] == [("Van Buren Smiles", "none found")]


def test_radius_units():
    assert parse_radius("25mi") == 40234
    assert parse_radius("25") == 40234  # bare number is miles
    assert parse_radius("40 km") == 40000
    assert parse_radius("5000m") == 5000


@pytest.mark.parametrize("bad", ["0mi", "51mi", "ten miles", "-5km"])
def test_radius_out_of_range_or_malformed_is_refused(bad):
    with pytest.raises(ValueError):
        parse_radius(bad)


def test_find_end_to_end_against_canned_osm(fake_osm, tmp_path, capsys):
    args = build_parser().parse_args(
        ["find", "--what", "dentist", "--near", "Van Buren, AR", "--data-dir", str(tmp_path)]
    )
    assert run_find(args, fake_osm, today="2026-11-30") == 0

    out = capsys.readouterr().out
    assert "6 on OpenStreetMap, 2 skipped (no name or location), 1 duplicates merged" in out
    assert "3 leads, 3 new since the last run" in out
    assert "OpenStreetMap contributors" in out

    with (tmp_path / "dentist-van-buren-ar.csv").open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["name"] for r in rows] == [
        "Oakwood Family Dentistry",  # 100: every field once the duplicate merged in
        "Aspen Dental",  # 65: phone and website, but a chain
        "Van Buren Smiles",  # 45: phone only
    ]
    assert rows[0]["score"] == "100" and rows[1]["chain"] == "yes"

    # Same run next week: nothing new, and first_seen keeps the original date.
    assert run_find(args, fake_osm, today="2026-12-07") == 0
    assert "0 new since the last run" in capsys.readouterr().out


def test_no_chains_drops_the_franchise(fake_osm, tmp_path, capsys):
    args = build_parser().parse_args(
        ["find", "--what", "dentist", "--near", "Van Buren, AR", "--no-chains"]
        + ["--data-dir", str(tmp_path)]
    )
    run_find(args, fake_osm, today="2026-11-30")
    with (tmp_path / "dentist-van-buren-ar.csv").open(encoding="utf-8-sig", newline="") as fh:
        names = [r["name"] for r in csv.DictReader(fh)]
    assert "Aspen Dental" not in names


def test_ghl_writes_an_import_file_beside_the_csv(fake_osm, tmp_path, capsys):
    _run(fake_osm, tmp_path, "--ghl")
    assert "3 contacts for GoHighLevel" in capsys.readouterr().out
    rows = _rows(tmp_path / "dentist-van-buren-ar-ghl.csv")
    assert [r["Company Name"] for r in rows] == [
        "Oakwood Family Dentistry",
        "Aspen Dental",
        "Van Buren Smiles",
    ]
    assert [r["Phone"] for r in rows] == ["+14795550127", "+14795550199", "+14795550140"]
    assert rows[1]["Tags"] == "lead-finder,dentist,chain"


def test_licenses_add_named_master_plumbers(fake_osm, tmp_path, capsys):
    fake_osm.licensees = [
        ("Jim Moss", "Master Plumber License", "MP1001", "12/31/2026", "4795550101",
         "Moss Plumbing", "", "Van Buren", "AR", "72956"),
        ("Ann Roe", "Master Plumber License", "MP1002", "12/31/2026", "4795550102",
         "1511 Saratoga Dr", "", "Alma", "AR", "72921"),
    ]  # fmt: skip
    argv = ["find", "--what", "plumber", "--near", "Van Buren, AR", "--licenses", "--ghl"]
    argv += ["--check-websites", "--data-dir", str(tmp_path)]
    assert run_find(build_parser().parse_args(argv), fake_osm, today="2026-12-01") == 0

    out = capsys.readouterr().out
    assert "2 master plumbers from Arkansas licences" in out
    assert "Arkansas Department of Health" in out
    rows = {r["owner"]: r for r in _rows(tmp_path / "plumber-van-buren-ar.csv") if r["owner"]}
    assert rows["Jim Moss"]["name"] == "Moss Plumbing"
    assert rows["Ann Roe"]["license"] == "MP1002, expires 12/31/2026"
    # A company name is worth guessing a domain from; a person's name is not.
    assert "mossplumbing.com/robots.txt" in fake_osm.calls
    assert not any("annroe" in call for call in fake_osm.calls)

    ghl = {r["Last Name"]: r for r in _rows(tmp_path / "plumber-van-buren-ar-ghl.csv")}
    assert (ghl["Moss"]["First Name"], ghl["Moss"]["Company Name"]) == ("Jim", "Moss Plumbing")
    assert ghl["Roe"]["Company Name"] == ""  # a person, not a company
    assert "licensed master plumber" in ghl["Moss"]["Tags"]


def test_licenses_refuse_a_trade_the_records_do_not_cover(fake_osm, tmp_path):
    argv = ["find", "--what", "dentist", "--near", "Van Buren, AR", "--licenses"]
    with pytest.raises(ValueError, match="plumbers only"):
        run_find(build_parser().parse_args(argv + ["--data-dir", str(tmp_path)]), fake_osm)
