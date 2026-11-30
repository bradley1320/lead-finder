"""Write leads to a Google Sheet tab.

Needs the `sheets` extra (`uv sync --extra sheets`) and one of two ways in:

- **Your own Google account (OAuth), the default.** Set
  GOOGLE_OAUTH_CLIENT_FILE to a "Desktop app" OAuth client JSON from Google
  Cloud. The first run opens a browser to sign in; the resulting token is kept
  in %APPDATA%\\gspread\\authorized_user.json, outside the repo, and later runs
  reuse it. Works where service-account keys are banned: new Google Cloud
  organizations enforce iam.disableServiceAccountKeyCreation by default.
- **A service account.** Set GOOGLE_SERVICE_ACCOUNT_FILE to its key JSON and
  share the sheet with the account's email as an Editor.

Only the spreadsheets scope is requested, not Drive: the tool needs to edit a
sheet it is given, never to list or read anything else.

Each run replaces the tab's contents, so the tab always mirrors the latest run
and a re-run never appends duplicates.
"""

from __future__ import annotations

import re

from lead_finder.leads import Lead
from lead_finder.table import ATTRIBUTION, COLUMNS, as_rows

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def tab_name(what: str, near: str) -> str:
    """Sheets refuses tab titles containing []*?:/\\ and longer than 100."""
    return re.sub(r"[\[\]*?:/\\]", " ", f"{what} - {near}").strip()[:100]


def connect(oauth_client_file: str = "", service_account_file: str = ""):
    if not (oauth_client_file or service_account_file):
        raise ValueError(
            "set GOOGLE_OAUTH_CLIENT_FILE or GOOGLE_SERVICE_ACCOUNT_FILE to use --sheet"
        )
    try:
        import gspread  # optional extra
    except ImportError:
        raise ValueError("--sheet needs the sheets extra: uv sync --extra sheets") from None

    if oauth_client_file:
        return gspread.oauth(scopes=SCOPES, credentials_filename=oauth_client_file)
    return gspread.service_account(filename=service_account_file, scopes=SCOPES)


def write_sheet(leads: list[Lead], sheet_id: str, tab: str, client):
    book = client.open_by_key(sheet_id)
    existing = {ws.title: ws for ws in book.worksheets()}
    ws = existing.get(tab) or book.add_worksheet(title=tab, rows=len(leads) + 1, cols=len(COLUMNS))
    ws.clear()
    ws.update(values=[COLUMNS, *as_rows(leads)], range_name="A1")
    ws.freeze(rows=1)
    ws.format("1:1", {"textFormat": {"bold": True}})
    # Sheets' default 100px columns cut off every name and address.
    ws.columns_auto_resize(0, len(COLUMNS))
    # A note on the header cell rather than a footer row: a footer row would be
    # imported as a bogus lead by anything that reads the sheet as a table.
    ws.update_note("A1", ATTRIBUTION)
    return ws
