"""Write leads to a Google Sheet tab.

Needs the `sheets` extra (`uv sync --extra sheets`) and one of two ways in:

- **Your own Google account (OAuth), the default.** Set
  GOOGLE_OAUTH_CLIENT_FILE to a "Desktop app" OAuth client JSON from Google
  Cloud. The first run opens a browser to sign in; the resulting token is kept
  in %APPDATA%\\gspread\\authorized_user.json, outside the repo, and later runs
  reuse it. Works where service-account keys are banned: new Google Cloud
  organizations enforce iam.disableServiceAccountKeyCreation by default.
  gspread reuses that token without checking it, so each run checks it first:
  an expired one is replaced by a fresh browser sign-in, before the slow
  search rather than after it.
- **A service account.** Set GOOGLE_SERVICE_ACCOUNT_FILE to its key JSON and
  share the sheet with the account's email as an Editor.

Only the spreadsheets scope is requested, not Drive: the tool needs to edit a
sheet it is given, never to list or read anything else.

Each run replaces the tab's contents, so the tab always mirrors the latest run
and a re-run never appends duplicates.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Callable
from pathlib import Path

from lead_finder.leads import Lead
from lead_finder.table import ATTRIBUTION, COLUMNS, as_rows

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

_BY_HAND = (
    "run lead-finder by hand, not from the schedule, and sign in when the browser "
    "opens (PLAYBOOK.md has the command)"
)
SIGN_IN_EXPIRED = (
    f"Google sign-in expired: {_BY_HAND}. An OAuth app left in Testing has its "
    "sign-ins expire after 7 days; set it to In production in Google Cloud (Google "
    "Auth Platform, Audience) to stop that."
)
NO_SIGN_IN = f"no saved Google sign-in: {_BY_HAND}."


class SheetError(Exception):
    """A Google Sheets problem, put in words the user can act on."""


def explain(exc: BaseException) -> str | None:
    """A Google or gspread error in plain words; None for anything else.
    Matched by name and module: gspread is an optional extra, so its
    exception classes cannot be imported here."""
    name, module = type(exc).__name__, type(exc).__module__
    if name == "RefreshError":
        return SIGN_IN_EXPIRED
    if name == "SpreadsheetNotFound":
        return "no Google Sheet with that ID, or this Google account cannot open it"
    if module.startswith(("gspread", "google")):
        return f"Google Sheets: {exc}"
    return None


def _in_words(fn):
    """Re-raise Google's errors as a SheetError, rather than a traceback."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            if (reason := explain(exc)) is None:
                raise
            raise SheetError(reason) from exc

    return wrapper


def tab_name(what: str, near: str) -> str:
    """Sheets refuses tab titles containing []*?:/\\ and longer than 100."""
    return re.sub(r"[\[\]*?:/\\]", " ", f"{what} - {near}").strip()[:100]


@_in_words
def connect(oauth_client_file: str = "", service_account_file: str = "", interactive=True):
    """With interactive=False (a scheduled run) it never opens a browser: a
    missing or expired sign-in is reported, since nobody is there to sign in."""
    if not (oauth_client_file or service_account_file):
        raise SheetError(
            "set GOOGLE_OAUTH_CLIENT_FILE or GOOGLE_SERVICE_ACCOUNT_FILE to use --sheet"
        )
    try:
        import gspread  # optional extra
    except ImportError:
        raise SheetError("--sheet needs the sheets extra: uv sync --extra sheets") from None

    if oauth_client_file:
        check_saved_sign_in(gspread.auth.DEFAULT_AUTHORIZED_USER_FILENAME, interactive)
        return gspread.oauth(scopes=SCOPES, credentials_filename=oauth_client_file)
    return gspread.service_account(filename=service_account_file, scopes=SCOPES)


def check_saved_sign_in(
    token: Path, interactive: bool, works: Callable[[Path], bool] | None = None
) -> None:
    """gspread reuses a saved sign-in without checking it, so an expired one
    failed every later run, and only once the search was done. A dead one is
    deleted here, which makes gspread open the browser to sign in again."""
    if token.exists():
        if (works or _token_works)(token):
            return
        if not interactive:
            raise SheetError(SIGN_IN_EXPIRED)
        token.unlink()
    elif not interactive:
        # gspread would open a browser and wait for a sign-in nobody can give.
        raise SheetError(NO_SIGN_IN)


def _token_works(token: Path) -> bool:  # pragma: no cover - needs Google
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    try:
        Credentials.from_authorized_user_file(str(token)).refresh(Request())
    except RefreshError as exc:
        return bool(getattr(exc, "retryable", False))  # a server hiccup is not a dead sign-in
    return True


@_in_words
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
