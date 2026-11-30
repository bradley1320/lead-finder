"""Write leads to a Google Sheet tab.

Needs the `sheets` extra (`uv sync --extra sheets`) and a Google Cloud service
account key file. Share the sheet with the service account's email address as
an Editor, the same as sharing it with a person; the account can open nothing
else.

Each run replaces the tab's contents, so the tab always mirrors the latest run
and a re-run never appends duplicates.
"""

from __future__ import annotations

import re

from lead_finder.leads import Lead
from lead_finder.table import ATTRIBUTION, COLUMNS, as_rows


def tab_name(what: str, near: str) -> str:
    """Sheets refuses tab titles containing []*?:/\\ and longer than 100."""
    return re.sub(r"[\[\]*?:/\\]", " ", f"{what} - {near}").strip()[:100]


def write_sheet(leads: list[Lead], sheet_id: str, tab: str, credentials_file: str, client=None):
    if client is None:
        import gspread  # optional extra

        client = gspread.service_account(filename=credentials_file)
    book = client.open_by_key(sheet_id)
    existing = {ws.title: ws for ws in book.worksheets()}
    ws = existing.get(tab) or book.add_worksheet(title=tab, rows=len(leads) + 1, cols=len(COLUMNS))
    ws.clear()
    ws.update(values=[COLUMNS, *as_rows(leads)], range_name="A1")
    ws.freeze(rows=1)
    # A note on the header cell rather than a footer row: a footer row would be
    # imported as a bogus lead by anything that reads the sheet as a table.
    ws.update_note("A1", ATTRIBUTION)
    return ws
