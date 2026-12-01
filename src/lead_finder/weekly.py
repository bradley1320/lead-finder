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
search is checked before any runs, so a typo fails in a second instead of
after an hour of searching. Once running, a failed search (Overpass busy, a
site changed, an expired Google sign-in) is reported and the others still
run, and the exit code says whether any failed, so the scheduler's history
shows it.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
import tomllib
from pathlib import Path

import httpx

GOOGLE_SIGN_IN_EXPIRED = (
    "Google sign-in expired. Run one search with --sheet by hand to sign in again. "
    "An OAuth app left in Testing has its sign-ins expire after 7 days; set it to "
    "In production in Google Cloud (Google Auth Platform, Audience) to stop that."
)


def load(path: Path, parser: argparse.ArgumentParser) -> list[argparse.Namespace]:
    """Every search in the file, parsed exactly as `find` would parse it."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    searches = data.get("search", [])
    if not searches:
        raise ValueError(f"{path} has no [[search]] entries")
    parsed = []
    for n, search in enumerate(searches, 1):
        argv = ["find", *to_argv(search)]
        try:
            parsed.append(parser.parse_args(argv))
        except SystemExit:  # argparse has already printed what was wrong
            raise ValueError(f"{path}: search {n} has an option `find` does not take") from None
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
) -> int:
    from lead_finder.cli import run_find

    today = today or dt.date.today().isoformat()
    print(f"weekly run {today}: {len(searches)} searches")
    if sheets_client is None and any(s.sheet for s in searches):
        from lead_finder.sheets import connect

        # Once, before any search: a missing credential fails now, not per search.
        sheets_client = connect(
            oauth_client_file=os.environ.get("GOOGLE_OAUTH_CLIENT_FILE", ""),
            service_account_file=os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE", ""),
        )
    failed, new = 0, 0
    for args in searches:
        where = args.near or args.inside
        stats: dict = {}
        try:
            run_find(args, client, today=today, sheets_client=sheets_client, stats=stats)
        # A batch runner's one broad catch: whatever stopped this search, the
        # next one is independent and should still run.
        except Exception as exc:
            failed += 1
            reason = GOOGLE_SIGN_IN_EXPIRED if type(exc).__name__ == "RefreshError" else exc
            print(f"  FAILED: {args.what} / {where}: {reason}", file=sys.stderr)
        new += stats.get("new", 0)
    print(f"weekly run {today}: {len(searches) - failed} done, {failed} failed, {new} new leads")
    return 1 if failed else 0
