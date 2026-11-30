"""The one HTTP client every external call goes through.

Nominatim and Overpass both ask clients to identify themselves; a stock library
User-Agent gets throttled or blocked. Keeping it here means one place to change.
"""

from __future__ import annotations

import httpx

USER_AGENT = "lead-finder/0.1 (small-business lead research; low volume)"


def make_client(timeout: float = 90.0) -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=timeout)
