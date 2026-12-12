import contextlib
import csv

import pytest

from lead_finder import cli
from lead_finder.cli import build_parser
from lead_finder.weekly import load, run_weekly, to_argv


def _config(tmp_path, text):
    path = tmp_path / "searches.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_toml_keys_become_find_options():
    search = {"what": "dentist", "near": "Van Buren, AR", "check-websites": True, "ghl": False}
    assert to_argv(search) == ["--what", "dentist", "--near", "Van Buren, AR", "--check-websites"]


def test_a_typo_fails_before_any_search_runs(tmp_path):
    path = _config(tmp_path, '[[search]]\nwhat = "dentist"\nnear = "Alma, AR"\nradious = "5mi"\n')
    with pytest.raises(ValueError, match="search 1"):
        load(path, build_parser())


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ('what = "dentists"', "unknown category"),
        ('what = "dentist"\nradius = "25 miles"', "radius"),
        ('what = "dentist"\nlicenses = true', "plumbers only"),
        ('what = "dentist"\nno-website = true', "needs --check-websites"),
    ],
)
def test_a_bad_value_fails_before_any_search_runs(tmp_path, line, why):
    # Each of these used to pass the check and fail only when its turn came.
    good = '[[search]]\nwhat = "dentist"\nnear = "Alma, AR"\n\n'
    path = _config(tmp_path, f'{good}[[search]]\nnear = "Alma, AR"\n{line}\n')
    with pytest.raises(ValueError, match=f"search 2: .*{why}"):
        load(path, build_parser())


SEARCHES = """
[[search]]
what = "dentist"
in = "Crawford County, AR"
data-dir = "{dir}"

[[search]]
what = "dentist"
near = "Nowhere, AR"  # no such place: fails when it runs
data-dir = "{dir}"

[[search]]
what = "dentist"
near = "Van Buren, AR"
ghl = true
data-dir = "{dir}"
"""


def test_every_search_runs_and_one_failure_does_not_stop_the_rest(fake_osm, tmp_path, capsys):
    path = _config(tmp_path, SEARCHES.format(dir=tmp_path.as_posix()))
    searches = load(path, build_parser())
    assert run_weekly(searches, fake_osm, today="2026-12-07") == 1  # one failed

    out, err = capsys.readouterr()
    assert "FAILED: dentist / Nowhere, AR: no place found for 'Nowhere, AR'" in err
    # Both searches that ran found the same three leads: three new, not six.
    assert "2 done, 1 failed, 3 new leads" in out
    assert (tmp_path / "dentist-van-buren-ar-ghl.csv").exists()


def test_the_log_is_utf8_in_the_order_things_happened(fake_osm, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "make_client", lambda: fake_osm)
    path = _config(tmp_path, SEARCHES.format(dir=tmp_path.as_posix()))
    log = tmp_path / "weekly.log"
    assert cli.main(["weekly", str(path), "--log", str(log)]) == 1
    lines = log.read_text(encoding="utf-8").splitlines()  # not UTF-16, no BOM
    assert lines[0].startswith("weekly run ")
    assert any(line.startswith("  FAILED: dentist / Nowhere, AR") for line in lines)
    # The summary is last, after the failure, so "read the last line" works.
    assert "2 done, 1 failed, 3 new leads" in lines[-1]


def test_no_google_sign_in_still_writes_the_csv_and_runs_the_rest(
    fake_osm, tmp_path, capsys, monkeypatch
):
    # Used to stop the whole run before its first search.
    data_dir = f'data-dir = "{tmp_path.as_posix()}"\n'
    path = _config(
        tmp_path,
        f'[[search]]\nwhat = "dentist"\nin = "Crawford County, AR"\nsheet = "abc"\n{data_dir}\n'
        f'[[search]]\nwhat = "dentist"\nnear = "Van Buren, AR"\n{data_dir}',
    )
    for name in ("GOOGLE_OAUTH_CLIENT_FILE", "GOOGLE_SERVICE_ACCOUNT_FILE"):
        monkeypatch.delenv(name, raising=False)
    assert run_weekly(load(path, build_parser()), fake_osm, today="2026-12-07") == 1
    out, err = capsys.readouterr()
    assert "FAILED: dentist / Crawford County, AR: sheet not written, the CSV was" in err
    assert "GOOGLE_OAUTH_CLIENT_FILE" in err
    assert (tmp_path / "dentist-crawford-county-ar.csv").exists()
    assert "1 done, 1 failed" in out


def test_an_expired_google_sign_in_says_how_to_fix_it(fake_osm, tmp_path, capsys):
    class RefreshError(Exception):  # google.auth's, by name: the extra may not be installed
        pass

    class ExpiredClient:
        def open_by_key(self, key):
            raise RefreshError("invalid_grant: Token has been expired or revoked.")

    path = _config(
        tmp_path,
        f'[[search]]\nwhat = "dentist"\nnear = "Van Buren, AR"\nsheet = "abc"\n'
        f'data-dir = "{tmp_path.as_posix()}"\n',
    )
    assert run_weekly(load(path, build_parser()), fake_osm, sheets_client=ExpiredClient()) == 1
    err = capsys.readouterr().err
    assert "Google sign-in expired" in err and "In production" in err
    assert (tmp_path / "dentist-van-buren-ar.csv").exists()  # the CSV was written first


def test_the_example_config_is_valid():
    from pathlib import Path

    example = Path(__file__).parent.parent / "searches.example.toml"
    searches = load(example, build_parser())
    assert [s.what for s in searches] == ["plumber", "dentist"]
    assert searches[0].licenses and searches[0].ghl


def test_only_a_run_by_hand_may_open_the_browser_to_sign_in(fake_osm, tmp_path, monkeypatch):
    # The log told the reader to run it by hand to sign in again; a run by
    # hand must then be able to.
    import lead_finder.weekly as weekly
    from lead_finder.sheets import SheetError

    asked = []

    def connect(**kw):
        asked.append(kw["interactive"])
        raise SheetError("stop here")

    monkeypatch.setattr(weekly, "connect", connect)
    # nullcontext: the canned client outlives each run, which would close it.
    monkeypatch.setattr(cli, "make_client", lambda: contextlib.nullcontext(fake_osm))
    path = _config(
        tmp_path,
        f'[[search]]\nwhat = "dentist"\nnear = "Van Buren, AR"\nsheet = "abc"\n'
        f'data-dir = "{tmp_path.as_posix()}"\n',
    )
    cli.main(["weekly", str(path), "--log", str(tmp_path / "weekly.log")])
    cli.main(["weekly", str(path)])
    assert asked == [False, True]


def test_a_rerun_on_a_later_day_keeps_the_new_marks_with_date(fake_osm, tmp_path, monkeypatch):
    # Monday's run is redone on Wednesday, as the playbook says; without
    # --date every lead Monday found was rewritten with `new` blank.
    path = _config(tmp_path, SEARCHES.format(dir=tmp_path.as_posix()))
    run_weekly(load(path, build_parser()), fake_osm, today="2026-12-07")
    monkeypatch.setattr(cli, "make_client", lambda: contextlib.nullcontext(fake_osm))
    cli.main(["weekly", str(path), "--date", "2026-12-07"])
    with (tmp_path / "dentist-van-buren-ar.csv").open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    assert {r["new"] for r in rows} == {"yes"}
    assert {r["first_seen"] for r in rows} == {"2026-12-07"}


def test_a_date_that_is_not_a_date_is_refused():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["weekly", "searches.toml", "--date", "Monday"])
