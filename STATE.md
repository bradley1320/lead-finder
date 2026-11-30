# State

*Keep this current. A stale state block is worse than none, because the agent
believes it.*

## What's done
- `find`: geocode (Nominatim, cached) -> Overpass search -> normalize -> merge
  duplicates -> score -> new-lead ledger -> CSV. 36 tests, no network in tests.
- Live run 2026-11-30, Van Buren AR 25mi: dentists 18 leads (phone 28%,
  website 33%), auto repair 29 leads (phone 28%, website 14%).
- Google Sheets writer, tested against a fake client only.
- `--in "<county or town>"`: Overpass area search inside a mapped boundary.
- `--check-websites`: guessed-domain discovery with verification (phone, or
  name + street/town/state incl. abbreviation), contact-page read for
  phone/email, robots.txt honoured. `--no-website` filter. 52 tests.
- Live 2026-11-30, inside Crawford County: restaurants 25 (7 listed, 1 more
  found, 17 none found), salons 11 (all none found), dentists 2, auto 3. All
  five verified finds were checked by hand and are the right businesses.

## What's next
- Try `.net` / town-suffixed domains (`ninjaexpressvanburen.com` style) for
  "none found" leads; measure how many it recovers before keeping it.
- Run the Sheets writer against a real sheet, then screenshot it for the
  Upwork portfolio entry.
- Weekly schedule (Windows Task Scheduler or a GitHub Actions cron).
- A second source for trades OSM lacks (state licensing board lookups), as a
  pluggable source next to `overpass.py`.

## What's blocked
- Live Sheets test needs a Google Cloud service account key, which the user
  creates (it is an access key; not something to create on their behalf).

## Decisions worth remembering
- 2026-11-30: a guessed domain needs proof, not just a 200. Name alone is
  refused: dentalcentral.com can be another state's Dental Central. Phone, or
  name plus street/town/state, is required.
- 2026-11-30: OpenStreetMap, not Google Maps. Scraping Google Maps breaks its
  terms, and a portfolio piece that does so is a liability, not proof.
- 2026-11-30: merge on phone OR (name minus suffixes AND within 250 m). Name
  alone merged two "Main Street Dental"s in different towns; distance alone
  merged neighbours in one strip mall.
- 2026-11-30: a settlement beats a same-named county in geocoding. The first
  live run searched Van Buren County (central AR) and found nothing.
