from lead_finder.leads import Lead
from lead_finder.ledger import mark_seen


def _lead(lead_id, merged=()):
    lead = Lead(lead_id, "X", "dentist")
    lead.merged_ids = list(merged)
    return lead


def test_first_run_everything_is_new_second_run_nothing_is(tmp_path):
    db = tmp_path / "ledger.sqlite3"
    assert mark_seen([_lead("osm:node/1"), _lead("osm:node/2")], db, "2026-11-30") == 2

    again = [_lead("osm:node/1"), _lead("osm:node/2"), _lead("osm:node/3")]
    assert mark_seen(again, db, "2026-12-07") == 1
    assert [lead.is_new for lead in again] == [False, False, True]
    assert again[0].first_seen == "2026-11-30"
    assert again[2].first_seen == "2026-12-07"


def test_lead_whose_surviving_id_changed_is_not_new(tmp_path):
    db = tmp_path / "ledger.sqlite3"
    mark_seen([_lead("osm:way/2002")], db, "2026-11-30")
    # Next week the point wins the merge, and the building is the merged id.
    swapped = _lead("osm:node/1001", merged=["osm:way/2002"])
    assert mark_seen([swapped], db, "2026-12-07") == 0
    assert swapped.first_seen == "2026-11-30"


def test_a_rerun_the_same_day_keeps_the_new_marks(tmp_path):
    db = tmp_path / "ledger.sqlite3"
    mark_seen([_lead("osm:node/1")], db, "2026-11-30")
    assert mark_seen([_lead("osm:node/1"), _lead("osm:node/2")], db, "2026-12-07") == 1
    # The weekly run failed halfway; it is run again that afternoon.
    rerun = [_lead("osm:node/1"), _lead("osm:node/2")]
    assert mark_seen(rerun, db, "2026-12-07") == 1
    assert [lead.is_new for lead in rerun] == [False, True]


def test_nothing_is_recorded_if_the_files_cannot_be_written(tmp_path):
    # Last week's CSV still open in Excel: the run fails, and the rerun after
    # closing it must still mark these leads new.
    db = tmp_path / "ledger.sqlite3"

    def locked():
        raise PermissionError("[Errno 13] Permission denied: 'dentist-van-buren-ar.csv'")

    try:
        mark_seen([_lead("osm:node/1")], db, "2026-12-14", then=locked)
    except PermissionError:
        pass
    rerun = [_lead("osm:node/1")]
    assert mark_seen(rerun, db, "2026-12-15") == 1
    assert rerun[0].first_seen == "2026-12-15"
