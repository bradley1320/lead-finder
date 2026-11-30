import csv

from lead_finder.csv_out import write_csv
from lead_finder.leads import Lead
from lead_finder.sheets import tab_name, write_sheet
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
    write_sheet([_lead()], "sheet-id", "dentist - Van Buren", "unused.json", client=client)
    ws = write_sheet([_lead()], "sheet-id", "dentist - Van Buren", "unused.json", client=client)
    assert len(client.book.sheets) == 1  # the second run reused the tab
    updates = [c for c in ws.calls if c[0] == "update"]
    assert updates[-1][2][0] == COLUMNS and len(updates[-1][2]) == 2
    assert ws.calls.count(("clear",)) == 2
    assert ("note", "A1", ATTRIBUTION) in ws.calls
