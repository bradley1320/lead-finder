# Weekly playbook

For whoever works the list each week: you, or a VA. About 20 minutes plus
calling time. No coding needed.

## What already happened

Every Monday at 7:00 the PC ran `lead-finder weekly searches.toml` (if it was
off, it ran at the next start). For each search in `searches.toml` it wrote:

- `out\<what>-<place>.csv`: every lead, best first. `new` = yes means it was
  first found today.
- `out\<what>-<place>-ghl.csv`, if that search has `ghl = true`: the same
  leads, shaped for a GoHighLevel import.
- A tab in the Google Sheet, if that search has a `sheet`.

## 1. Check the run (1 minute)

Open `out\weekly.log` and read the last line: `N done, M failed, K new leads`.

| The log says | Do this |
|---|---|
| `0 failed` | Go on to step 2. |
| `FAILED ... 502` or `504` | OpenStreetMap's free search was busy. Run it again later (below). Leads found earlier today keep their `new` marks. |
| `FAILED ... Google sign-in expired` | Run one search with a sheet by hand and sign in when the browser opens. The message says how to stop it expiring. |
| `FAILED ... the site may have changed` | The state's licence site moved. Every other search still ran. Tell whoever maintains the tool. |

To run it by hand, in PowerShell from the `lead-finder` folder:

```powershell
uv run lead-finder weekly searches.toml
```

## 2. Work the new leads

Filter the `new` column to `yes`. The list is already sorted best first.

- **`chain` = yes**: a franchise location. Skip it unless you sell to
  franchises; the owner is not the person who answers.
- **`owner` filled** (licensed plumbers): ask for them by name.
- **`web` = none found**: no website turned up. It may still have one under
  another name, or only a Facebook page. Check before pitching a website.
- **Licensed plumbers' phones are often personal cells.** Dial by hand.
  Automated calls and marketing texts to a cell phone need the person's prior
  consent (the TCPA), so do not load these numbers into an auto-texter
  without it.

## 3. Import to GoHighLevel (if you use it)

Contacts, then Import, then choose the `-ghl.csv` file.

- The first time, map each column to its field. `Lead Score` maps only if you
  created a Number custom field called Lead Score first.
- Let it update existing contacts: HighLevel matches by email, then phone,
  so last week's leads update instead of doubling.
- Every row is tagged `lead-finder`; filter on that tag, plus `chain`,
  `no website found` or `licensed master plumber` as needed.

## 4. Change what it searches

Edit `searches.toml` (`searches.example.toml` explains each line), then run it
by hand once to check it. A typo stops the run before it searches anything and
says which search is wrong.

## Turning the schedule on or off

- On: `powershell -ExecutionPolicy Bypass -File scripts\schedule-weekly.ps1`
  (add `-Day Tuesday -At 6:30AM` to change when).
- Off: `Unregister-ScheduledTask -TaskName "lead-finder weekly" -Confirm:$false`

Anything published from this data must say: Business data (c) OpenStreetMap
contributors, ODbL.
