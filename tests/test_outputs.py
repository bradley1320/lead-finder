import csv
import sys
import types

import pytest

from lead_finder.cli import build_parser, run_find
from lead_finder.csv_out import write_csv
from lead_finder.leads import Lead
from lead_finder.sheets import SheetError, check_saved_sign_in, connect, tab_name, write_sheet
from lead_finder.table import ATTRIBUTION, COLUMNS


def _lead():
    return Lead("osm:node/1", "José's Dental", "dentist", phone="+1 479-555-0100", score=45)


def test_csv_has_a_bom_for_excel_and_round_trips(tmp_path):
    path = write_csv([_lead()], tmp_path / "leads.csv")
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == COLUMNS
    assert rows[1][COLUMNS.index("name")] == "José's Dental"
    assert rows[1][COLUMNS.index("osm_url")] == "https://www.openstreetmap.org/node/1"


def test_chain_flag_sits_beside_the_name():
    # Off to the right it was out of view on a laptop-width sheet.
    assert COLUMNS.index("chain") == COLUMNS.index("name") + 1


def test_tab_name_strips_characters_sheets_refuses():
    assert tab_name("shop=bakery", "Fort Smith, AR / 25mi") == "shop=bakery - Fort Smith, AR   25mi"


class _FakeWorksheet:
    def __init__(self, title):
        self.title, self.calls = title, []

    def clear(self):
        self.calls.append(("clear",))

    def update(self, values, range_name):
        self.calls.append(("update", range_name, values))

    def freeze(self, rows):
        self.calls.append(("freeze", rows))

    def update_note(self, cell, note):
        self.calls.append(("note", cell, note))

    def format(self, ranges, fmt):
        self.calls.append(("format", ranges, fmt))

    def columns_auto_resize(self, start, end):
        self.calls.append(("resize", start, end))


class _FakeBook:
    def __init__(self):
        self.sheets = []

    def worksheets(self):
        return self.sheets

    def add_worksheet(self, title, rows, cols):
        ws = _FakeWorksheet(title)
        self.sheets.append(ws)
        return ws


class _FakeClient:
    def __init__(self):
        self.book = _FakeBook()

    def open_by_key(self, key):
        return self.book


def test_sheet_tab_is_replaced_not_appended_on_rerun():
    client = _FakeClient()
    write_sheet([_lead()], "sheet-id", "dentist - Van Buren", client)
    ws = write_sheet([_lead()], "sheet-id", "dentist - Van Buren", client)
    assert len(client.book.sheets) == 1  # the second run reused the tab
    updates = [c for c in ws.calls if c[0] == "update"]
    assert updates[-1][2][0] == COLUMNS and len(updates[-1][2]) == 2
    assert ws.calls.count(("clear",)) == 2
    assert ("note", "A1", ATTRIBUTION) in ws.calls
    assert ("resize", 0, len(COLUMNS)) in ws.calls  # every column, end index exclusive


def test_connect_without_any_credentials_says_which_variables_to_set():
    with pytest.raises(SheetError, match="GOOGLE_OAUTH_CLIENT_FILE"):
        connect()


def test_missing_sheets_extra_says_how_to_install_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "gspread", None)  # makes `import gspread` fail
    with pytest.raises(SheetError, match="uv sync --extra sheets"):
        connect(oauth_client_file="client.json")


def test_oauth_asks_for_spreadsheets_only(monkeypatch, tmp_path):
    # A stand-in module: CI installs no extras, so the real gspread is absent there.
    seen = {}
    fake = types.SimpleNamespace(
        oauth=lambda **kw: seen.update(kw) or "client",
        auth=types.SimpleNamespace(DEFAULT_AUTHORIZED_USER_FILENAME=tmp_path / "none.json"),
    )
    monkeypatch.setitem(sys.modules, "gspread", fake)
    assert connect(oauth_client_file="client.json") == "client"
    assert seen["scopes"] == ["https://www.googleapis.com/auth/spreadsheets"]
    assert seen["credentials_filename"] == "client.json"


def _token(tmp_path):
    token = tmp_path / "authorized_user.json"
    token.write_text("{}", encoding="utf-8")
    return token


def test_an_expired_sign_in_is_dropped_so_the_browser_asks_again(tmp_path):
    # gspread reuses a saved sign-in without checking it: the dead one failed
    # every run, and "run one search by hand to sign in again" did not help.
    token = _token(tmp_path)
    check_saved_sign_in(token, interactive=True, works=lambda path: False)
    assert not token.exists()


def test_a_working_sign_in_is_kept(tmp_path):
    token = _token(tmp_path)
    check_saved_sign_in(token, interactive=False, works=lambda path: True)
    assert token.exists()


def test_a_scheduled_run_never_waits_on_a_browser(tmp_path):
    token = _token(tmp_path)
    with pytest.raises(SheetError, match="sign-in expired"):
        check_saved_sign_in(token, interactive=False, works=lambda path: False)
    assert token.exists()  # left for the person who signs in by hand
    with pytest.raises(SheetError, match="no saved Google sign-in"):
        check_saved_sign_in(tmp_path / "missing.json", interactive=False)


def test_google_errors_become_plain_words_and_others_pass_through():
    class SpreadsheetNotFound(Exception):  # gspread's, by name: the extra may not be installed
        pass

    class Raising:
        def __init__(self, exc):
            self.exc = exc

        def open_by_key(self, key):
            raise self.exc

    with pytest.raises(SheetError, match="no Google Sheet with that ID"):
        write_sheet([_lead()], "bad-id", "tab", Raising(SpreadsheetNotFound()))
    with pytest.raises(KeyError):
        write_sheet([_lead()], "id", "tab", Raising(KeyError("ours")))


def test_find_writes_the_sheet_through_the_given_client(fake_osm, tmp_path, capsys):
    client = _FakeClient()
    args = build_parser().parse_args(
        ["find", "--what", "dentist", "--near", "Van Buren, AR", "--sheet", "sheet-id"]
        + ["--data-dir", str(tmp_path)]
    )
    assert run_find(args, fake_osm, today="2026-11-30", sheets_client=client) == 0
    assert [ws.title for ws in client.book.sheets] == ["dentist - Van Buren, AR"]
    assert "wrote sheet tab 'dentist - Van Buren, AR'" in capsys.readouterr().out
