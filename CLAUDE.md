# lead-finder — working notes for Claude

Read `README.md` for what this is and `STATE.md` for where it is. This file is
only what is not obvious from the code. Keep it under 200 lines: past that,
adherence measurably drops.

## Environment
- Windows 11, PowerShell 5.1. `&&` is a parser error; use `;`.
- **uv only.** `uv run`, `uv add`, `uv sync`. Never bare `pip` or `python`.

## Traps
- **Nominatim ranks counties above towns.** "Van Buren, AR" returns Van Buren
  County first. `geocode.py` asks for 5 hits and prefers a settlement; a cached
  bad answer lives in `out/geocode-cache.json` until deleted.
- **Overpass answers 429/504 when busy**, or 200 with a `remark` of "runtime
  error" when a query runs out of time. Neither is "no results"; `fetch`
  retries. Never loop it hard: it is a shared free service (keep radius <= 50mi).
- **gspread reuses a saved OAuth token without checking it.** `sheets.connect`
  checks it first; never call `gspread.oauth` directly.
- **OSM is thin for trades in small towns.** Zero plumbers around Van Buren is
  the data, not a bug. Check a live count before blaming the query.
- **Never scrape Google Maps** for leads, even if a job post asks. Its terms
  forbid it.
- **ODbL attribution** must travel with published output: CLI prints it, the
  Sheet carries it as a note on A1, README states it.
- **`chains.json` is generated.** Never hand-edit it; rerun
  `uv run python -m lead_finder.chains`. It must keep the index's BSD notice.
- Tests use `httpx.MockTransport` (see `tests/conftest.py`); no test may touch
  the network.

## Conventions
- Heavy deps are extras, imported inside the function that needs them.
- No versioned files or directories. No `_v2`, no `thing_final.py`. Edit the
  file; git has the history.
