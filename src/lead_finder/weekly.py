"""Run a saved list of searches in one go, for a weekly schedule.

The list is a TOML file (see searches.example.toml)::

    [[search]]
    what = "plumber"
    near = "Van Buren, AR"
    radius = "25mi"
    licenses = true
    ghl = true

Each key is a `find` option without its leading dashes, spelled as on the
command line (`check-websites`, `no-chains`); `true` turns a flag on. Every
search is checked before any runs (its options, category and radius), so a
typo fails in a second instead of after an hour of searching. Once running,
a failed search (Overpass busy, a site changed, an expired Google sign-in) is
reported and the others still run, and the exit code says whether any
failed, so the scheduler's history shows it.

A scheduled run (one with `--log`) never opens a browser. If Google cannot
be signed in to, the searches that write a sheet still write their CSV files
and are reported as failed, with what to do: run it by hand, without
`--log`, which opens the browser to sign in again.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
import tomllib
from pathlib import Path

import httpx

from lead_finder.sheets import SheetError, connect


def load(path: Path, parser: argparse.ArgumentParser) -> list[argparse.Namespace]:
    """Every search in the file, parsed and checked exactly as `find` would."""
    from lead_finder.cli import check

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    searches = data.get("search", [])
    if not searches:
        raise ValueError(f"{path} has no [[search]] entries")
    parsed = []
    for n, search in enumerate(searches, 1):
        argv = ["find", *to_argv(search)]
        try:
            args = parser.parse_args(argv)
        except SystemExit:  # argparse has already printed what was wrong
            raise ValueError(f"{path}: search {n} is not a valid search (see above)") from None
        try:
            check(args)
        except ValueError as exc:
            raise ValueError(f"{path}: search {n}: {exc}") from None
        parsed.append(args)
    return parsed


def to_argv(search: dict) -> list[str]:
    """{"what": "dentist", "check-websites": true} -> ["--what", "dentist", "--check-websites"]."""
    argv: list[str] = []
    for key, value in search.items():
        flag = "--" + key.replace("_", "-")
        if value is True:
            argv.append(flag)
        elif value is not False:
            argv += [flag, str(value)]
    return argv


def run_weekly(
    searches: list[argparse.Namespace],
    client: httpx.Client,
    today: str | None = None,
    sheets_client=None,
    interactive: bool = False,
) -> int:
    """`interactive`: someone is at the PC, so an expired Google sign-in may
    open the browser. Never for a scheduled run."""
    from lead_finder.cli import run_find

    today = today or dt.date.today().isoformat()
    print(f"weekly run {today}: {len(searches)} searches")
    no_sheets = ""
    if sheets_client is None and any(s.sheet for s in searches):
        # Once, before any search. A scheduled run never opens a browser:
        # nobody is at the PC at 7:00 on a Monday to sign in.
        try:
            sheets_client = connect(
                oauth_client_file=os.environ.get("GOOGLE_OAUTH_CLIENT_FILE", ""),
                service_account_file=os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE", ""),
                interactive=interactive,
            )
        except (SheetError, OSError) as exc:
            no_sheets = f"sheet not written, the CSV was: {exc}"
    failed, new_ids = 0, set()
    for args in searches:
        where = args.near or args.inside
        stats: dict = {}
        skip_sheet = bool(args.sheet and no_sheets)
        run_args = argparse.Namespace(**{**vars(args), "sheet": None}) if skip_sheet else args
        # A batch runner's one broad catch: whatever stopped this search, the
        # next one is independent and should still run.
        try:
            run_find(run_args, client, today=today, sheets_client=sheets_client, stats=stats)
            reason = no_sheets if skip_sheet else ""
        except Exception as exc:
            reason = str(exc) or type(exc).__name__
        if reason:
            failed += 1
            print(f"  FAILED: {args.what} / {where}: {reason}", file=sys.stderr)
        new_ids |= stats.get("new_ids", set())
    print(
        f"weekly run {today}: {len(searches) - failed} done, {failed} failed, "
        f"{len(new_ids)} new leads"
    )
    return 1 if failed else 0
