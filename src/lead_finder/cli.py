"""Find local business leads from OpenStreetMap.

lead-finder find --what dentist --near "Fort Smith, AR" --radius 25mi
lead-finder find --what auto-repair --in "Crawford County, AR" --check-websites
lead-finder find --what plumber --near "Van Buren, AR" --licenses --ghl
lead-finder weekly searches.toml
lead-finder categories
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
import traceback
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import httpx

from lead_finder.categories import PRESETS, resolve
from lead_finder.csv_out import write_csv
from lead_finder.geocode import geocode
from lead_finder.leads import completeness, dedupe, from_element, score
from lead_finder.ledger import mark_seen
from lead_finder.net import make_client
from lead_finder.overpass import (
    OverpassError,
    build_area_query,
    build_places_area_query,
    build_places_query,
    build_query,
    fetch,
)
from lead_finder.sheets import SheetError, connect, tab_name, write_sheet
from lead_finder.table import ATTRIBUTION

PROG = "lead-finder"
MAX_RADIUS_M = 80_467  # 50 miles: Overpass is a shared free service; be a polite client


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=PROG, description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")

    find = sub.add_parser("find", help="find leads of one category around or inside a place")
    find.add_argument("--what", required=True, help="a category preset, or a tag like shop=bakery")
    where = find.add_mutually_exclusive_group(required=True)
    where.add_argument("--near", help='search a circle around a place, e.g. "Van Buren, AR"')
    where.add_argument(
        "--in", dest="inside", help='search inside a boundary, e.g. "Crawford County, AR"'
    )
    find.add_argument("--radius", default="25mi", help="with --near: 25mi, 40km or 5000m")
    find.add_argument(
        "--check-websites",
        action="store_true",
        help="look for each lead's own site and read it for a missing phone or email (slower)",
    )
    find.add_argument(
        "--no-website", action="store_true", help="keep only leads with no website found"
    )
    find.add_argument("--no-chains", action="store_true", help="drop chains and franchises")
    find.add_argument(
        "--licenses",
        action="store_true",
        help="with --what plumber: add Arkansas master plumbers, with their names, "
        "from the state's licence records",
    )
    find.add_argument("--min-score", type=int, default=0, help="drop leads scoring below this")
    find.add_argument("--csv", type=Path, help="output file (default out/<what>-<place>.csv)")
    find.add_argument("--sheet", help="Google Sheet ID to write to (needs the sheets extra)")
    find.add_argument(
        "--ghl",
        action="store_true",
        help="also write a GoHighLevel contact import file beside the CSV (<name>-ghl.csv)",
    )
    find.add_argument("--data-dir", type=Path, default=Path("out"), help="cache and ledger dir")

    weekly = sub.add_parser("weekly", help="run every search in a TOML file (for a schedule)")
    weekly.add_argument("config", type=Path, help="e.g. searches.toml; see searches.example.toml")
    weekly.add_argument(
        "--log",
        type=Path,
        help="append everything the run prints to this file, in order. For an unattended "
        "run: with --log a Google sign-in is never asked for in a browser",
    )
    weekly.add_argument(
        "--date",
        type=iso_date,
        help="redo the run of this date (YYYY-MM-DD, from the log's last line), so the "
        "leads it found stay marked new when it is rerun on a later day",
    )

    sub.add_parser("categories", help="list the category presets")
    return parser


def parse_radius(text: str) -> int:
    """Metres. A bare number is miles, the unit a US client will type."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(mi|km|m)?\s*", text.lower())
    if not m:
        raise ValueError(f"radius {text!r} is not like 25mi, 40km or 5000m")
    value, unit = float(m.group(1)), m.group(2) or "mi"
    metres = round(value * {"mi": 1609.344, "km": 1000.0, "m": 1.0}[unit])
    if not 0 < metres <= MAX_RADIUS_M:
        raise ValueError(f"radius must be between 0 and 50 miles, got {text!r}")
    return metres


def iso_date(text: str) -> str:
    """'2026-12-07' as given; anything that is not a date is refused."""
    try:
        return dt.date.fromisoformat(text.strip()).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date like 2026-12-07") from None


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def check(args: argparse.Namespace) -> None:
    """Every mistake in a search's options that can be caught before it
    starts. A weekly run checks all its searches with this before any runs."""
    resolve(args.what)
    if args.near:
        parse_radius(args.radius)
    if args.licenses and args.what.strip().lower() != "plumber":
        raise ValueError("--licenses covers plumbers only: use it with --what plumber")
    if args.no_website and not args.check_websites:
        raise ValueError(
            "--no-website needs --check-websites: without the check it would keep every "
            "business OpenStreetMap lists no site for, including ones that have a site"
        )


def run_find(
    args: argparse.Namespace,
    client: httpx.Client,
    today: str | None = None,
    sheets_client=None,
    stats: dict | None = None,
) -> int:
    """`stats`, when given, is filled with the run's counts for a caller
    running several searches (weekly.py)."""
    check(args)
    filters = resolve(args.what)
    today = today or dt.date.today().isoformat()
    if args.sheet and sheets_client is None:
        # Sign in before the slow part, so a bad credential fails in seconds, not minutes.
        sheets_client = connect(
            oauth_client_file=os.environ.get("GOOGLE_OAUTH_CLIENT_FILE", ""),
            service_account_file=os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE", ""),
        )
    cache = args.data_dir / "geocode-cache.json"
    if args.inside:
        where = args.inside
        place = geocode(where, client, cache, boundary=True)
        query, scope = build_area_query(filters, place.osm_id), "inside the boundary"
        places_query = build_places_area_query(place.osm_id)
    else:
        where = args.near
        place = geocode(where, client, cache)
        radius_m = parse_radius(args.radius)
        query = build_query(filters, place.lat, place.lon, radius_m)
        places_query = build_places_query(place.lat, place.lon, radius_m)
        scope = f"within {args.radius}"

    elements = fetch(query, client)
    leads = [
        lead
        for el in elements
        if (lead := from_element(el, args.what, place.lat, place.lon)) is not None
    ]
    skipped = len(elements) - len(leads)
    licensed = 0
    if args.licenses:
        from lead_finder.licenses import fetch_masters, to_leads

        towns = fetch(places_query, client)
        extra = to_leads(fetch_masters(client), towns, args.what, place.lat, place.lon, today)
        licensed = len(extra)
        leads += extra
    found = len(leads)
    leads = dedupe(leads)
    merged = found - len(leads)
    if args.no_chains:
        leads = [lead for lead in leads if not lead.chain]

    checked = None
    if args.check_websites:
        from lead_finder.websites import enrich

        # A licence holder with no company name has nothing to guess a domain
        # from: johnsmith.com is some other John Smith's.
        to_check = [lead for lead in leads if not (lead.owner and lead.name == lead.owner)]
        print(f"  checking websites for {len(to_check)} leads...", file=sys.stderr)
        checked = enrich(to_check, client, state_hint=place.state)

    for lead in leads:
        lead.score = score(lead)
    if args.no_website:
        # Checked and not found: a licence holder listed under their own
        # name was never checked, so is not known to lack a site.
        leads = [lead for lead in leads if lead.web == "none found"]
    leads = [lead for lead in leads if lead.score >= args.min_score]
    leads.sort(key=lambda lead: (-lead.score, lead.distance_mi, lead.name))

    csv_path = args.csv or args.data_dir / f"{slug(args.what)}-{slug(where)}.csv"
    ghl: tuple[Path, int] | None = None

    def write_files() -> None:
        nonlocal ghl
        write_csv(leads, csv_path)
        if args.ghl:
            from lead_finder.ghl import write_ghl

            ghl = write_ghl(leads, csv_path.with_name(f"{csv_path.stem}-ghl.csv"))

    # The files are written before the ledger is saved: if one is open in
    # Excel the run fails, and the rerun still marks these leads new.
    new = mark_seen(leads, args.data_dir / "ledger.sqlite3", today, then=write_files)
    if stats is not None:
        # The ids too: two weekly searches that overlap find some of the same leads.
        stats.update(leads=len(leads), new_ids={lead.lead_id for lead in leads if lead.is_new})

    print(f"{place.name}: {args.what} {scope}")
    from_licenses = f"{licensed} master plumbers from Arkansas licences, " if args.licenses else ""
    print(
        f"  {len(elements)} on OpenStreetMap, {skipped} skipped (no name or location), "
        f"{from_licenses}{merged} duplicates merged, {len(leads)} leads, "
        f"{new} new today"
    )
    if checked:
        print(
            f"  websites: {checked.listed} listed in OSM, {checked.found} more found and "
            f"verified, {checked.none_found} none found; read off the sites: "
            f"{checked.phones_added} phones, {checked.emails_added} emails"
        )
    print(
        "  with phone {phone:.0%}, website {website:.0%}, email {email:.0%}, "
        "street address {street:.0%}".format(**completeness(leads))
    )
    print(f"  wrote {csv_path}")
    if ghl is not None:
        ghl_path, left_out = ghl
        note = f"; {left_out} left out with no name, phone or email" if left_out else ""
        print(f"  wrote {ghl_path} ({len(leads) - left_out} contacts for GoHighLevel{note})")

    if args.sheet:
        tab = tab_name(args.what, where)
        write_sheet(leads, args.sheet, tab, sheets_client)
        print(f"  wrote sheet tab {tab!r}")

    print(f"  {ATTRIBUTION}")
    if args.licenses:
        from lead_finder.licenses import SOURCE

        print(f"  {SOURCE}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "categories":
        for name, filters in sorted(PRESETS.items()):
            print(f"{name:14} {', '.join(f'{k}={v}' for k, v in filters)}")
        return 0
    if args.command == "weekly" and args.log:
        # Written by the run itself, not by a shell redirect: PowerShell 5.1
        # wrote the log as UTF-16, wrapped the first stderr line in an error
        # record, and put the FAILED lines after the summary meant to be last.
        args.log.parent.mkdir(parents=True, exist_ok=True)
        with (
            args.log.open("a", encoding="utf-8", buffering=1) as log,
            redirect_stdout(log),
            redirect_stderr(log),
        ):
            try:
                return _run(args, parser)
            except Exception:
                traceback.print_exc()
                return 1
    if args.command in ("find", "weekly"):
        return _run(args, parser)
    parser.print_help()
    return 0


def _run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    try:
        with make_client() as client:
            if args.command == "weekly":
                from lead_finder.weekly import load, run_weekly

                searches = load(args.config, parser)
                return run_weekly(searches, client, today=args.date, interactive=args.log is None)
            return run_find(args, client)
    except (ValueError, LookupError, OSError, SheetError) as exc:
        print(f"{PROG}: {exc}", file=sys.stderr)
        return 2
    except (httpx.HTTPError, OverpassError) as exc:
        print(f"{PROG}: network error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
