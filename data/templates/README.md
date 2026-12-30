# Field data collection guide

One CSV template per kind of record. Open it in Excel or Google Sheets, fill rows under the
header, and save as **CSV UTF-8**. Lines starting with `#` explain the columns and are ignored.

| Template | Who fills it | One row is |
|---|---|---|
| `bus_timetable` | Coordinator, from a depot notice or an authorised timetable | One scheduled departure |
| `bus_observations` | Observer at the stand | One bus trip, scheduled and actual times |
| `taxi_observations` | Observer at the taxi stand | One wait, whether or not a taxi left |
| `road_closures` | Coordinator (official notice) or observer | One closure |
| `community_reports` | Coordinator, from calls or messages | One sighting |
| `providers` | Coordinator | One provider who agreed to be listed |
| `provider_observations` | Coordinator, after calling or visiting | One check: available? how fast? |
| `landslides` | Coordinator | One past landslide from a dataset you may reuse |

## Rules

1. **Never fill in a guess.** Leave an optional cell empty. If a required value is unknown, leave the row out.
2. **Record the bad results too.** A bus that never came is `not_seen`. A wait that ended without a
   taxi is `departed = no`. Leaving these out makes the service look better than it is.
3. Times are Indian time: `2027-01-15 08:30`, dates `2027-01-15`, clock times 24-hour `17:05`.
   Excel may reformat dates; check before saving.
4. `observer_code` is a code you agree with each observer (`OBS1`). Never a name or phone number.
5. `origin` and `destination` must be spelled as mapped: Almora, Dwarahat, Haldwani, Bageshwar,
   Pithoragarh, Champawat. The import tells you if a place is unknown.
6. Only list a provider who has said yes (`consent_to_list = yes`). Set `checked_on` only if someone
   confirmed the details in person or by phone that day; it marks the provider as verified.
7. A closure counts as official only with both `issuing_authority` and `document_ref`.
8. For `provider_observations`, look up `provider_ref` in a visit list (command below).

## How much is enough

| To show | Needed |
|---|---|
| A bus delay prediction | 5 observed trips of that service |
| A shared-taxi probability | 5 recorded waits within 2 hours of that time of day, in the last 90 days |
| "Present" in the coverage report | 30 bus trips and 30 taxi waits per corridor |

Five is the minimum for showing anything, not a sign of accuracy. Spread observations across
weekdays, weekends, mornings, evenings and seasons.

## Import (PowerShell, from the project folder)

Keep filled files in `data\field\`, which git ignores because they can contain phone numbers.

```powershell
New-Item -ItemType Directory -Force data\field
Copy-Item data\templates\taxi_observations.csv data\field\taxi_2027-01.csv

# 1. Check only. Nothing is written; every problem is listed with its line number.
.\venv\Scripts\python.exe -m scripts.ingest csv taxi_observations data\field\taxi_2027-01.csv --dry-run

# 2. Import. One bad row rejects the whole file...
.\venv\Scripts\python.exe -m scripts.ingest csv taxi_observations data\field\taxi_2027-01.csv

# ...unless you choose to import the good rows and fix the rest later.
.\venv\Scripts\python.exe -m scripts.ingest csv taxi_observations data\field\taxi_2027-01.csv --skip-invalid

# Provider ids to call or visit
.\venv\Scripts\python.exe -m scripts.ingest visit-list --district Almora --out data\field\almora_providers.csv
```

Importing the same file again is safe: unchanged rows are skipped and corrected rows are updated.
The columns that identify a record (for a bus trip: date, operator, origin, destination and
scheduled time) must stay the same for a correction to replace it.
