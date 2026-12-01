import pytest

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


def test_every_search_runs_and_one_failure_does_not_stop_the_rest(fake_osm, tmp_path, capsys):
    path = _config(
        tmp_path,
        f"""
[[search]]
what = "dentist"
in = "Crawford County, AR"
data-dir = "{tmp_path.as_posix()}"

[[search]]
what = "dentist"
near = "Van Buren, AR"
licenses = true  # refused: licences cover plumbers only
data-dir = "{tmp_path.as_posix()}"

[[search]]
what = "dentist"
near = "Van Buren, AR"
ghl = true
data-dir = "{tmp_path.as_posix()}"
""",
    )
    searches = load(path, build_parser())
    assert run_weekly(searches, fake_osm, today="2026-12-07") == 1  # one failed

    out, err = capsys.readouterr()
    assert "FAILED: dentist / Van Buren, AR: --licenses covers plumbers only" in err
    # The same three leads, new today, counted once per search that found them.
    assert "2 done, 1 failed, 6 new leads" in out
    assert (tmp_path / "dentist-van-buren-ar-ghl.csv").exists()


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
