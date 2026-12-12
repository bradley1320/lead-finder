import httpx
import pytest

from lead_finder.overpass import (
    READ_TIMEOUT,
    OverpassError,
    build_area_query,
    build_places_query,
    build_query,
    fetch,
)


def test_area_query_searches_inside_the_relation_boundary():
    q = build_area_query([("craft", "plumber")], 1818406)
    assert "area(id:3601818406)->.a;" in q
    assert 'nwr["craft"="plumber"](area.a);' in q


def test_query_has_one_clause_per_filter_with_the_same_circle():
    q = build_query([("amenity", "dentist"), ("healthcare", "dentist")], 35.4, -94.3, 40000)
    assert q.count("(around:40000,35.400000,-94.300000)") == 2
    assert 'nwr["amenity"="dentist"]' in q and 'nwr["healthcare"="dentist"]' in q
    assert q.endswith("out center tags;")


def test_busy_server_is_retried_then_answered():
    answers = iter(
        [
            httpx.Response(429),
            httpx.Response(504),
            httpx.Response(200, json={"elements": [{"id": 1}]}),
        ]
    )
    client = httpx.Client(transport=httpx.MockTransport(lambda r: next(answers)))
    waits = []
    assert fetch("q", client, sleep=waits.append) == [{"id": 1}]
    assert waits == [10.0, 20.0]


def test_still_busy_after_the_last_attempt_raises():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    with pytest.raises(httpx.HTTPStatusError):
        fetch("q", client, attempts=2, sleep=lambda s: None)


TIMED_OUT = {
    "elements": [{"id": 1}],  # whatever it had found before it stopped
    "remark": 'runtime error: Query timed out in "query" at line 1 after 61 seconds.',
}


def test_a_query_stopped_part_way_is_retried_not_read_as_the_answer():
    answers = iter(
        [httpx.Response(200, json=TIMED_OUT), httpx.Response(200, json={"elements": []})]
    )
    client = httpx.Client(transport=httpx.MockTransport(lambda r: next(answers)))
    waits = []
    assert fetch("q", client, sleep=waits.append) == []
    assert waits == [10.0]


def test_a_query_stopped_part_way_every_time_raises():
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=TIMED_OUT))
    )
    with pytest.raises(OverpassError, match="timed out"):
        fetch("q", client, attempts=2, sleep=lambda s: None)


def test_the_client_waits_longer_than_the_server_may_take():
    seen = []

    def handler(request):
        seen.append(request.extensions["timeout"]["read"])
        return httpx.Response(200, json={"elements": []})

    query = build_places_query(35.4, -94.3, 40000)
    assert "[timeout:120]" in query  # the slowest query here
    fetch(query, httpx.Client(transport=httpx.MockTransport(handler), timeout=90.0))
    assert seen == [READ_TIMEOUT] and READ_TIMEOUT > 120
