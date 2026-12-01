"""Write leads to CSV.

Encoded as UTF-8 *with* a byte-order mark: without it, Excel on Windows opens
the file as the local code page and turns "Jose's Cafe" with an accent into
mojibake. Google Sheets ignores the mark. The GoHighLevel file (`ghl.py`) is
written without one: an importer that does not expect it can read it as
part of the first header.
"""

from __future__ import annotations

import csv
from pathlib import Path

from lead_finder.leads import Lead
from lead_finder.table import COLUMNS, as_rows


def write_csv(leads: list[Lead], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        writer.writerows(as_rows(leads))
    return path
