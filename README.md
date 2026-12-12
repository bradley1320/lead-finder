# lead-finder

Finds local businesses of one type around a place, merges duplicates, scores
each one by how reachable it is, and writes a ranked lead list to CSV or a
Google Sheet. Re-run it weekly and it marks which leads are new.

```bash
uv sync
uv run lead-finder find --what dentist --near "Fort Smith, AR" --radius 25mi
uv run lead-finder find --what restaurant --in "Crawford County, AR" --check-websites
uv run lead-finder find --what hair-salon --in "Crawford County, AR" --check-websites --no-website
uv run lead-finder categories        # the presets; any OSM tag works too: --what shop=bakery
```

`--near` searches a circle; `--in` searches inside a county's or town's mapped
border. `--check-websites` finds sites OpenStreetMap does not list and reads
them for missing phones and emails; `--no-website` then keeps only businesses
with no site found, which is a prospect list for selling websites. It needs
`--check-websites`: without the check, "no website" would only mean
OpenStreetMap lists none.

**State:** search, boundary search, merge, score, website check, CSV and the
new-lead ledger and the Google Sheets writer work end to end against the live
services, and are tested (126 tests, no network). See [STATE.md](STATE.md).

## What a run looks like

```
Van Buren, Crawford County, Arkansas, United States: dentist within 25mi
  23 on OpenStreetMap, 5 skipped (no name or location), 0 duplicates merged, 18 leads, 18 new today
  with phone 28%, website 33%, email 0%, street address 44%
  wrote out\dentist-van-buren-ar.csv
```

The completeness line is the point: it says how much of the list a caller can
actually use before anyone pays for it.

## How it works

| Stage | Module | What it does |
|---|---|---|
| Place | `geocode.py` | Nominatim turns "Van Buren, AR" into coordinates, preferring a town over a same-named county, and caches the answer |
| Search | `overpass.py` | One Overpass query for every tag in the category within the radius; retries when the shared server is busy |
| Clean | `leads.py` | Phone numbers to `+1 479-555-0100`, websites given a scheme, address assembled |
| Merge | `leads.py` | Same phone, or same name (minus "LLC", punctuation) within 250 m, is one business. A nearly-same name (a typo) within 250 m merges too, but only when one record has neither phone nor street. The fuller record wins and inherits the other's fields |
| Websites | `websites.py` | For a lead with no site, guesses the domain from the name and accepts it only if the page shows the same phone, or the same name with its street, town or state (the lead's own state if it has one; a two-letter code only in an address like "Tulsa, OK 74103", since OK, IN and OR are also ordinary words). Reads the homepage (and a contact page) for a missing phone or email. An email is taken only on the business's own domain (or one sharing its first letters with the site or the name), or at a free provider like Gmail: another company's address on the page is usually the web designer's. robots.txt honoured, at most 3 requests per site |
| Licences | `licenses.py` | With `--licenses`: Arkansas master plumbers from the state's licence lookup, placed at their town, merged like any other record |
| Score | `leads.py` | phone 40, website 25, email 15, street 10, hours 5, +5 if not a chain; 100 max |
| Remember | `ledger.py` | SQLite of every id ever seen, so a lead is `new` only on the day it is first found |
| Write | `csv_out.py`, `sheets.py`, `ghl.py` | Same columns to the CSV and the sheet; CSV carries a BOM so Excel reads accents correctly. `--ghl` adds a HighLevel import file |

Chains are flagged in a `chain` column; `--no-chains` drops them. A chain is
a record with OpenStreetMap's `brand` tag, or a name that the
[name-suggestion-index](https://github.com/osmlab/name-suggestion-index) lists
as a US brand of the same kind of business. Mappers often skip the tag:
Whataburger in Crawford County has none. "Same kind" matters, because across
all kinds a local body shop called Finish Line matches the shoe-store chain.
Restaurants also check fast food and cafés, and auto repair checks tyre shops.
The brand names ship in `src/lead_finder/chains.json` (BSD-3-Clause, notice
inside); refresh it with `uv run python -m lead_finder.chains`.

## Google Sheets

```powershell
uv sync --extra sheets
$env:GOOGLE_OAUTH_CLIENT_FILE = "C:\Users\you\.secrets\lead-finder-oauth-client.json"
uv run lead-finder find --what dentist --near "Fort Smith, AR" --sheet <SHEET_ID>
```

In Google Cloud: enable the Sheets API, set up the OAuth consent screen, and
create an OAuth client of type **Desktop app**; download its JSON. Under
**Google Auth Platform → Audience**, the user type must be **External** (in
Testing, with your own Gmail added as a test user): **Internal** refuses any
account that is not a member of the project's organization, which a gmail.com
account never is, even when it owns that organization. The first
run opens a browser to sign in, and the token is kept in
`%APPDATA%\gspread\authorized_user.json`, outside the repo. Only the
spreadsheets scope is requested. Each run checks that saved sign-in before
searching, and if it has expired, opens the browser to sign in again
(gspread on its own would reuse the dead token and fail after the search).

A service account also works (`GOOGLE_SERVICE_ACCOUNT_FILE`, sheet shared with
its email), but new Google Cloud organizations block service-account key
downloads by default (`iam.disableServiceAccountKeyCreation`), and that block
is worth keeping.

Each run replaces the tab named `<what> - <place>`, so the sheet mirrors the
latest run.

## GoHighLevel

`--ghl` also writes `<name>-ghl.csv` beside the main CSV, shaped for
HighLevel's contact import (Contacts, then Import): `Company Name`, `Phone` as
`+14795550100`, `Email`, `Website`, `Address`, `City`, `State`, `Postal Code`,
`Source`, `Tags` and `Lead Score`. The tags are `lead-finder`, the kind of
business, and `chain` or `no website found` where they apply, so dropping
franchises or pulling a website-sales list is one tag filter in HighLevel.

- HighLevel refuses a contact with no name, email or phone, and only licence
  records (below) carry a person's name, so a lead with no owner, phone or
  email is left out. The run says how many. Pair it with `--check-websites`: for dentists within
  15mi of Springdale, AR it raised the importable contacts from 23 of 79 to
  62 of 79.
- `Lead Score` fills only if a Number custom field of that name exists before
  the import. Otherwise leave that column unmapped.
- HighLevel matches a row to an existing contact by email, then phone, so a
  weekly rerun updates last week's contacts instead of doubling them. Two
  offices that share one phone become one contact for the same reason.

The file follows HighLevel's published import rules; it has not yet been
imported into a live HighLevel account.

## Licensed plumbers (Arkansas)

OpenStreetMap has almost no plumbers and never an owner's name. `--licenses`
(with `--what plumber`) adds Arkansas's master plumbers from the Department of
Health's public licensee lookup: the licence holder's name, the phone they gave
the state, their town, and their company when they listed one.

```bash
uv run lead-finder find --what plumber --near "Van Buren, AR" --radius 15mi --licenses --ghl
```

- **Masters only.** Journeymen and apprentices work under a master, and
  inspectors work for cities, so a master licence is the nearest the records
  come to "owns the business". Expired licences are dropped.
- **No street addresses.** The address of record is usually the licensee's
  home, and a caller needs a name, a number and a town. Each lead sits at its
  town's centre (towns come from one OpenStreetMap query), so its distance is
  the town's.
- **Town names are matched with care.** A licensee matches a town only in
  their own state: Arkansas licenses plumbers who live in Greenwood,
  Mississippi. And a hamlet inside the search does not take licensees whose
  town of that name is a larger place elsewhere: Crawford County has a hamlet
  called Greenwood, but its 14 "Greenwood" licensees live in the town of 9,500
  in Sebastian County. The towns query can take a minute when Overpass is busy.
- A licensee whose phone matches a mapped business merges into it and lends it
  the owner's name. The GoHighLevel file gets `First Name` and `Last Name`.
- With `--check-websites`, a licensee with a company name gets the usual
  domain guess; one listed under their own name does not, because
  johnsmith.com is some other John Smith's.
- **The phones are often personal cells.** Automated calls and marketing texts
  to a cell phone need the person's prior consent under the TCPA. Check that
  before texting a list.
- Three requests per run: about 3,000 masters statewide, 1,000 per request.
  The state's site has changed before (its own link to the search was dead in
  December 2026); if it changes again the run stops with a message instead of
  reporting zero plumbers.

## Weekly runs

List the searches once in `searches.toml` (copy `searches.example.toml`; each
key is a `find` option without its dashes), then:

```powershell
uv run lead-finder weekly searches.toml                                 # every search, now
powershell -ExecutionPolicy Bypass -File scripts\schedule-weekly.ps1   # every Monday 7:00
```

The schedule is a Windows scheduled task that runs as you while you are
signed in, catches up at the next start if the PC was off, and appends to
`out\weekly.log` (`--log`, so the run writes its own log in order, ending
with the summary line). Every search is checked before any runs, options,
category and radius alike, so a typo costs a second, not a morning. A search
that fails (Overpass busy, a site changed) is reported and the rest still
run. "New" means first seen today, so rerunning a half-failed Monday keeps
the new marks; a lead two overlapping searches both find counts once.

Google sign-ins from an OAuth app left in **Testing** expire after 7 days, so
a weekly sheet write fails on its second week unless the app is set to **In
production** (Google Auth Platform, Audience; an unverified app still works
for its owner). A scheduled run (`--log`) never opens a browser: with no
working sign-in, its sheet searches still write their CSV and GoHighLevel
files and are logged as failed. Running `weekly` by hand, without `--log`,
opens the browser to sign in again.

The ledger is saved only after the files are written, so a run that fails
because last week's CSV is still open in Excel can simply be rerun. A rerun
on a later day takes `--date <the failed run's date>` (it is on the log's
last line); without it, the leads that run found count as seen before and
lose their `new` marks.

[PLAYBOOK.md](PLAYBOOK.md) is the one page for whoever works the list each
Monday: check the log, work the new leads, import to GoHighLevel.

## Limits, stated plainly

- **Coverage depends on OpenStreetMap volunteers.** Around Van Buren, AR there
  are dozens of dentists, lawyers and auto shops but no plumbers or
  electricians, and only about a quarter of businesses have a phone number.
  Cities are far better mapped than small towns.
- **Inside Crawford County itself the map is sparse**: 25 restaurants, 11
  salons, 3 auto shops, 2 lawyers. Most of the area's businesses sit across the
  line in Fort Smith (Sebastian County), so `--near "Van Buren, AR"` finds more.
- **"none found" is not "has no website".** It means no guessed `.com`
  checked out. The business may use another name, a `.net`, or only Facebook.
  Confirm before pitching.
- **Chain flags miss small chains.** A three-location local group has no
  `brand` tag and is not in the brand index, so it reads as independent.
- **No owner names, except licensed Arkansas plumbers.** OSM records
  businesses, not people. Licence records name people, but each state runs its
  own lookup, and only Arkansas plumbing is wired in.
- **No Google Maps.** Scraping it breaks Google's terms; this uses open data on purpose.

Business data (c) OpenStreetMap contributors, available under the
[Open Database License](https://www.openstreetmap.org/copyright). Anything you
publish from it must carry that attribution.

## Licence

Shared as a portfolio sample: all rights reserved, see [LICENSE](LICENSE).
