"""Remembers which leads earlier runs already found, so a weekly run can say
what is new. A small SQLite file: one row per OSM id ever seen.

A lead's id can change between runs when duplicates merge differently (the
point gains a phone number and now beats the building outline), so a lead
counts as already seen if *any* of its merged ids is in the ledger.

"New" means first seen today, not "never seen before this run": a weekly run
that fails halfway and is rerun the same day must not lose the new marks of
the searches that had already finished.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from lead_finder.leads import Lead

_SCHEMA = """
CREATE TABLE IF NOT EXISTS seen (
    lead_id    TEXT PRIMARY KEY,
    first_seen TEXT NOT NULL,
    last_seen  TEXT NOT NULL
)
"""


def mark_seen(
    leads: list[Lead], db_path: Path, today: str, then: Callable[[], None] | None = None
) -> int:
    """Sets first_seen / is_new on each lead; returns how many are new.

    `then` runs before the ledger is saved, and if it raises nothing is
    saved. Pass the step that writes the files: a CSV still open in Excel
    cannot be overwritten, and if the leads were recorded as seen anyway,
    the rerun would find nothing new and the new marks would be lost.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    new = 0
    with closing(sqlite3.connect(db_path)) as con, con:
        con.execute(_SCHEMA)
        for lead in leads:
            ids = [lead.lead_id, *lead.merged_ids]
            marks = ",".join("?" * len(ids))
            row = con.execute(
                f"SELECT MIN(first_seen) FROM seen WHERE lead_id IN ({marks})", ids
            ).fetchone()
            lead.first_seen = row[0] or today
            lead.is_new = lead.first_seen == today
            new += lead.is_new
            con.executemany(
                "INSERT INTO seen (lead_id, first_seen, last_seen) VALUES (?, ?, ?) "
                "ON CONFLICT(lead_id) DO UPDATE SET last_seen = excluded.last_seen",
                [(i, lead.first_seen, today) for i in ids],
            )
        if then is not None:
            then()  # inside the transaction: an exception here rolls it back
    return new
