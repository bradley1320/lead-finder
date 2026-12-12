"""Shared fixtures. Nothing here touches the network: every HTTP call goes to
an httpx.MockTransport that answers from files in tests/fixtures/ or from the
small fake websites a test registers in `client.sites`."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

FIXTURES = Path(__file__).parent / "fixtures"

# Ranked the way the real service ranks "Van Buren, AR": the county first.
NOMINATIM_HIT = [
    {
        "display_name": "Van Buren County, Arkansas, United States",
        "addresstype": "county",
        "osm_type": "relation",
        "osm_id": 1818434,
        "lat": "35.5806",
        "lon": "-92.5149",
    },
    {
        "display_name": "Van Buren, Crawford County, Arkansas, United States",
        "addresstype": "town",
        "osm_type": "relation",
        "osm_id": 6700055,
        "lat": "35.4367587",
        "lon": "-94.3482668",
    },
]
CRAWFORD_HIT = [
    {
        "display_name": "Crawford County, Arkansas, United States",
        "addresstype": "county",
        "osm_type": "relation",
        "osm_id": 1818406,
        "lat": "35.5937",
        "lon": "-94.2416",
    }
]


# Towns an Overpass place query returns around Van Buren.
TOWNS = [
    {
        "type": "node",
        "lat": 35.4368,
        "lon": -94.3483,
        "tags": {"name": "Van Buren", "place": "city"},
    },
    {
        "type": "node",
        "lat": 35.3859,
        "lon": -94.3985,
        "tags": {"name": "Fort Smith", "place": "city"},
    },
    {"type": "node", "lat": 35.4776, "lon": -94.2219, "tags": {"name": "Alma", "place": "city"}},
]


def licensee_table(rows: list[tuple]) -> str:
    """The state's licensee grid as its search answers it: a button cell, then
    ten NOWRAP cells per row."""
    head = "<tr>" + "<th>Licensee Name</th>" * 10 + "</tr>"
    body = "".join(
        "<tr><td><div class='gridButtonColumn'></div></td>"
        + "".join(f"<td NOWRAP>{c}</td>" for c in row)
        + "</tr>"
        for row in rows
    )
    return f"<table>{head}{body}</table><span>Items: {len(rows)}</span>"


def html_page(body: str) -> httpx.Response:
    return httpx.Response(
        200, text=f"<html><body>{body}</body></html>", headers={"content-type": "text/html"}
    )


@pytest.fixture
def overpass_elements() -> list[dict]:
    return json.loads((FIXTURES / "overpass_dentists.json").read_text())["elements"]


@pytest.fixture
def fake_osm(overpass_elements):
    """A client whose Nominatim and Overpass are canned. `calls` records
    host+path of every request; `queries` the Overpass query text; `sites`
    maps host -> {path: Response or exception} for fake business websites;
    `licensees` is the rows the state licence search answers with."""
    calls: list[str] = []
    queries: list[str] = []
    sites: dict[str, dict] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        calls.append(host + request.url.path)
        if host == "nominatim.openstreetmap.org":
            q = request.url.params.get("q", "").lower()
            if "nowhere" in q:
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=CRAWFORD_HIT if "crawford" in q else NOMINATIM_HIT)
        if host == "overpass-api.de":
            query = httpx.QueryParams(request.content.decode()).get("data", "")
            queries.append(query)
            if '"place"' in query:
                return httpx.Response(200, json={"elements": TOWNS})
            return httpx.Response(200, json={"elements": overpass_elements})
        if host == "adhplumbinghvacrlookup.arkansas.gov":
            html = licensee_table(client.licensees)
            return httpx.Response(200, json={"Success": True, "Html": html})
        answer = sites.get(host, {}).get(request.url.path)
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            if host not in sites:
                raise httpx.ConnectError("name does not resolve", request=request)
            return httpx.Response(404)
        return answer

    client = httpx.Client(transport=httpx.MockTransport(handler))
    client.calls, client.queries, client.sites = calls, queries, sites
    client.licensees = []
    yield client
    client.close()
