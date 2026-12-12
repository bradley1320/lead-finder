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
- Live 2026-12-01 with `--check-websites`: dentists within 15mi of
  Springdale, AR gave 79 leads, phone 78%, website 84%, email 28%; Tulsa at
  the same radius gave 90 leads, 59% / 52% / 18%.
- `--ghl` (2026-12-01): a HighLevel contact import file beside the CSV, built
  to HighLevel's help pages (E.164 phones, comma tags, a lead with no phone
  and no email left out). Not yet imported into a live account. 71 tests.
- `--licenses` (2026-12-01, with `--what plumber`): Arkansas master plumbers
  from the Department of Health's licensee lookup, with the holder's name,
  phone, town and listed company; no street. Live: 2,944 master rows
  statewide in 3 requests (6 s). Plumbers within 15mi of Van Buren: 0 on
  OpenStreetMap, 125 licensed masters, 122 leads after 3 shared-phone
  merges, all with a phone. Inside Crawford County: 59. 85 tests.
- Weekly runs (2026-12-01): `lead-finder weekly searches.toml` runs a TOML
  list of searches (all validated first; a failure is reported and the rest
  run; exit 1 if any failed), `scripts/schedule-weekly.ps1` registers a
  Monday 7:00 Windows task, `PLAYBOOK.md` is the one-page weekly routine.
  "New" now means first seen today, so a same-day rerun keeps the marks.
  Live: a two-search weekly run (Alma dentists, Crawford County plumbers)
  completed, 59 new. The scheduled task itself is not registered yet. 91 tests.
- Review (2026-12-12), checked against the saved runs and the live licence
  table (3,106 masters): an Overpass timeout (200 with a "runtime error"
  remark) was read as the answer, and the client gave up at 90 s on a query
  allowed 120 s; a bare `tel:+1` link became a Tulsa clinic's phone; the
  two-letter state check matched "OK" and "IN" as words, and ignored the
  lead's own state across a border; accents split names ("jalape o");
  phone extensions broke the phone key; licence leads got a broken map
  link, an "OpenStreetMap" source in HighLevel, "Arkansas" beside "AR", and
  "Martin, Iii" as a last name; an expired Google sign-in could not be
  renewed the documented way (gspread reuses the dead token) and crashed
  `find` with a traceback; a weekly run with no Google setting stopped
  before its first search, double-counted leads two searches share, missed
  bad categories and radii in its up-front check, and its PowerShell log
  was UTF-16 with the failures after the summary. `--no-website` now
  needs `--check-websites`. A second, independent pass found: a name that
  contains its town proved the town by itself (a Springdale, OH namesake
  passed for Springdale, AR); an invisible character in a website tag
  crashed the run (httpx.InvalidURL); the ledger was saved before the CSV,
  so a file open in Excel lost the new marks; a licence record beat the
  mapped business in a merge (no map link, town-centre distance); a weekly
  run by hand could not sign in again; a changed licence table read as
  zero plumbers; `--no-website` kept unchecked licence leads; a rerun by
  hand on a later day blanked the new marks (now `weekly --date`). All fixed,
  126 tests. Live re-check: the 16 sites the Dec 1 Tulsa run verified still
  verify; a Van Buren plumber run gives 123 leads, all states as codes.
  Left as what-ifs, not fixed: generic names in the brand index ("China
  Wok") flagging independents as chains; a comma-joined mailto.

## What's next
The tool was modelled on a real job post asking for a reusable lead system
for owner-operated plumbers. Its #1 ask is the owner's name and a direct
number, not office lines. OpenStreetMap cannot give it; `--licenses` now
does, for Arkansas plumbers. Next:
- To run weekly: register the task (`scripts/schedule-weekly.ps1`) and set
  the Google OAuth app to In production, or the weekly sheet write fails
  after 7 days.
- Multi-office practices: one orthodontist's two offices (Rogers and
  Bentonville) both got the same number read off one site, and the second
  pediatric practice's office got the first one's number. A caller
  reaches the practice either way, but the list dials one desk twice.
- On a chain's site (many locations, many phones) `_fill_contacts` takes the
  first phone it sees, which may be another location's. Skip the phone read
  when the site lists more than a few numbers.
- Try `.net` / town-suffixed domains (`ninjaexpressvanburen.com` style) for
  "none found" leads; measure how many it recovers before keeping it.

## What's blocked
- Nothing.

## Decisions worth remembering
- 2026-12-01: the schedule is a Windows scheduled task, not a GitHub Actions
  cron. A cloud run would need the Google refresh token stored as a repo
  secret and the ledger carried between runs; a local task keeps both on
  the PC. The task runs only while its owner is signed in, so the Google
  sign-in in %APPDATA% is reachable.
- 2026-12-01: licence records keep masters only and drop the street. The
  address of record is usually a home (a father and son apprentice share
  one in Van Buren), and a caller needs name, phone and town. The phones
  are often personal cells: the README says TCPA consent applies to
  automated calls and texts.
- 2026-12-01: the licence list is pulled statewide by licence type (three
  requests) and filtered to the towns OpenStreetMap finds in the search,
  rather than one request per town: fewer requests, and no town-name list
  to keep. The records have no coordinates, so a lead sits at its town's
  centre. The health department's own link to the lookup was dead (404);
  the live table is adhplumbinghvacrlookup.arkansas.gov/
  ProtectiveHealthCodesLicensee, posting to `.../Search`, the fields copied
  from its gridBinder.js. No robots.txt, no posted terms, no export button.
- 2026-12-01: a licensee's town is matched by name, but only to a town of
  their own state, and a hamlet in the search is refused when a village or
  larger of that name exists elsewhere in the state. First live runs put
  licensees from Greenwood MS, Cottonwood AZ and Westville OK at same-named
  places near Fort Smith, and Crawford County's Greenwood hamlet took the 14
  licensees of Greenwood the town (Sebastian County). Checked by ZIP: after
  the fix every lead's ZIP prefix fits its town (729 Arkansas, 749 Oklahoma).
  The towns query gets each state with one is_in over the whole set; is_in
  per town took a minute for 77 towns.
- 2026-11-30: OAuth, not a service account. The Google Cloud project sits in
  an auto-created organization that enforces iam.disableServiceAccountKeyCreation,
  and that block is worth keeping. The consent screen had defaulted to
  Internal, which refuses a gmail.com sign-in (the account is not an org
  member); External + Testing with the owner as the only test user fixed it.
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
- 2026-12-01: an email read off a site is kept only on the site's domain, a
  sibling (first 5 letters match the site's or the name's domain), or a free
  provider. On NWA dentists the old first-address rule wrote example@mail.com
  (a form placeholder) and team@webagency.com (the site's builder) into the
  list; the cost is myoak@parentdentalgroup.com, a parent company's.
- 2026-11-30: a settlement beats a same-named county in geocoding. The first
  live run searched Van Buren County (central AR) and found nothing.
