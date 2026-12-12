"""Write leads as a HighLevel (GoHighLevel) contact import file.

HighLevel imports contacts from a CSV with one header row; its import screen
maps each column to a contact field and skips any column left unmapped. Its
own help pages (help.gohighlevel.com, read 2026-12-01) set the rules followed
here:

- A contact needs a first name, an email or a phone. OpenStreetMap has no
  owner names (licence records do), so a lead with no owner, phone or email
  cannot be imported and is left out rather than sent to fail.
- Phones import most reliably as E.164 (+14795550100); the pages disagree on
  whether dashes and spaces are accepted.
- Several tags share one cell, separated by commas.
- A custom field fills only if it exists in the account before the import, so
  "Lead Score" needs a Number custom field of that name, or it is skipped.

HighLevel matches an imported row to an existing contact by email, then phone,
so a weekly rerun updates last week's contacts instead of doubling them.
"""

from __future__ import annotations

import csv
from collections.abc import Callable
from pathlib import Path

from lead_finder.leads import Lead, split_extension, us_digits


def source(lead: Lead) -> str:
    """Where the lead came from, for HighLevel's Source field."""
    ids = [lead.lead_id, *lead.merged_ids]
    found = []
    if any(i.startswith("osm:") for i in ids):
        found.append("OpenStreetMap")
    if any(i.startswith("ar-license:") for i in ids):
        found.append("Arkansas licence records")
    return f"lead-finder ({' + '.join(found)})"


def e164(phone: str) -> str:
    """`+1 479-555-0100` -> `+14795550100`; an extension is dropped, since
    the field holds a number to dial. Anything that is not a US number is
    kept as written (a +44 number must not become +1 plus its last ten
    digits); HighLevel blanks a phone it cannot parse, which loses less than
    dropping it here would."""
    digits = us_digits(split_extension(phone)[0])
    return f"+1{digits}" if digits else phone


_NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
_NUMERALS = {"ii", "iii", "iv"}


def split_name(full: str) -> tuple[str, str]:
    """'Tom Lee Hart' -> ('Tom', 'Hart'); 'James Martin, Iii' ->
    ('James', 'Martin III'), as the state's table writes a suffix. A middle
    name is dropped: "Hi Tom Lee" reads worse in a text than "Hi Tom"."""
    words = full.replace(",", " ").split()
    if len(words) < 2:
        return full.strip(), ""
    last = words[-1]
    suffix = last.lower().rstrip(".")
    if suffix in _NAME_SUFFIXES and len(words) > 2:
        last = f"{words[-2]} {last.upper() if suffix in _NUMERALS else last}"
    return words[0], last


def tags(lead: Lead) -> str:
    out = ["lead-finder", lead.category]
    if lead.chain:
        out.append("chain")
    if lead.web == "none found":
        out.append("no website found")
    if lead.license:
        out.append("licensed master plumber")
    return ",".join(out)


_TABLE: list[tuple[str, Callable[[Lead], object]]] = [
    ("First Name", lambda lead: split_name(lead.owner)[0]),
    ("Last Name", lambda lead: split_name(lead.owner)[1]),
    # A licence holder with no company on record is a person, not a company.
    ("Company Name", lambda lead: "" if lead.name == lead.owner else lead.name),
    ("Phone", lambda lead: e164(lead.phone)),
    ("Email", lambda lead: lead.email),
    ("Website", lambda lead: lead.website),
    ("Address", lambda lead: lead.street),
    ("City", lambda lead: lead.city),
    ("State", lambda lead: lead.state),
    ("Postal Code", lambda lead: lead.postcode),
    ("Source", source),
    ("Tags", tags),
    ("Lead Score", lambda lead: lead.score),
]

COLUMNS = [name for name, _ in _TABLE]


def write_ghl(leads: list[Lead], path: Path) -> tuple[Path, int]:
    """Returns the path and how many leads were left out for having no owner
    name, no phone and no email."""
    usable = [lead for lead in leads if lead.owner or lead.phone or lead.email]
    path.parent.mkdir(parents=True, exist_ok=True)
    # Plain UTF-8: a byte-order mark can glue itself to the first header
    # (U+FEFF + "Company Name") in importers that do not expect one.
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        writer.writerows([[value(lead) for _, value in _TABLE] for lead in usable])
    return path, len(leads) - len(usable)
