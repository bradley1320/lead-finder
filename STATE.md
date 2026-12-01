# State

*Keep this current. A stale state block is worse than none, because the agent
believes it.*

## What's done
- `find`: geocode (Nominatim, cached) -> Overpass search -> normalize -> merge
  duplicates -> score -> new-lead ledger -> CSV. 36 tests, no network in tests.
- Live run 2026-11-30, Van Buren AR 25mi: dentists 18 leads (phone 28%,
  website 33%), auto repair 29 leads (phone 28%, website 14%).
- Google Sheets writer via OAuth (Desktop-app client, spreadsheets scope only),
  verified live 2026-11-30: Crawford County restaurants written to a real
  sheet with bold frozen header, auto-fit columns, attribution note on A1.
  Sign-in happens before the slow work, so a bad credential fails fast. 56 tests.
- `--in "<county or town>"`: Overpass area search inside a mapped boundary.
- `--check-websites`: guessed-domain discovery with verification (phone, or
  name + street/town/state incl. abbreviation), contact-page read for
  phone/email, robots.txt honoured. `--no-website` filter. 52 tests.
- Live 2026-11-30, inside Crawford County: restaurants 25 (7 listed, 1 more
  found, 17 none found), salons 11 (all none found), dentists 2, auto 3. All
  five verified finds were checked by hand and are the right businesses.

- Chain detection by name (2026-12-01): US brand names from the
  name-suggestion-index, limited to the lead's kind of business plus close
  kinds, bundled as `chains.json`. On the saved Nov 30 runs it adds Whataburger
  (no `brand` tag) and agrees with every tagged chain.
- Near-name merge (2026-12-01): "La Heurta", a patio roof traced 40 m from
  La Huerta (1915 Main St, Van Buren) with no phone or street, now merges in.
  63 tests.

## What's next
- Portfolio: the 2026-12-01 sheet screenshot (24 restaurants, `chain` beside
  `name`) is retaken but not yet on Upwork; the user wants to discuss it first.
- On a chain's site (many locations, many phones) `_fill_contacts` takes the
  first phone it sees, which may be another location's. Skip the phone read
  when the site lists more than a few numbers.
- Try `.net` / town-suffixed domains (`ninjaexpressvanburen.com` style) for
  "none found" leads; measure how many it recovers before keeping it.
- Weekly schedule (Windows Task Scheduler or a GitHub Actions cron).
- A second source for trades OSM lacks (state licensing board lookups), as a
  pluggable source next to `overpass.py`.

## What's blocked
- Nothing.

## Decisions worth remembering
- 2026-11-30: OAuth, not a service account. The user's Cloud project sits in an
  auto-created organization that enforces iam.disableServiceAccountKeyCreation,
  and that block is worth keeping. The consent screen had defaulted to
  Internal, which refuses a gmail.com sign-in (the account is not an org
  member); External + Testing with the user as the only test user fixed it.
- 2026-11-30: a guessed domain needs proof, not just a 200. Name alone is
  refused: dentalcentral.com can be another state's Dental Central. Phone, or
  name plus street/town/state, is required.
- 2026-11-30: OpenStreetMap, not Google Maps. Scraping Google Maps breaks its
  terms, and a portfolio piece that does so is a liability, not proof.
- 2026-11-30: merge on phone OR (name minus suffixes AND within 250 m). Name
  alone merged two "Main Street Dental"s in different towns; distance alone
  merged neighbours in one strip mall.
- 2026-12-01: a near-same name (difflib ratio >= 0.85) merges only within
  250 m AND when one side has neither phone nor street. There are three real
  La Huertas (two in Fort Smith, one in Van Buren); fuzzy names without the
  distance and bare-record conditions would fold real locations together.
- 2026-12-01: brand names are matched within the lead's kind of business, not
  across all kinds. Across all kinds, "Finish Line" (a Van Buren body shop)
  matched the shoe chain. Cracker Barrel, Chili's and Waffle House DO carry a
  `brand` tag here; only Whataburger lacked one (an earlier note said all four
  did, which was wrong).
- 2026-11-30: a settlement beats a same-named county in geocoding. The first
  live run searched Van Buren County (central AR) and found nothing.
