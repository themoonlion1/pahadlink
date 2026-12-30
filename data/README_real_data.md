> **Superseded.** This describes Phase 1, whose rows are now labelled as **demo** data: the timetable
> cites no source document, and the segments were interpolated (32 km, while the mapped road is 72 km).
> For current real data see [`docs/data_sources.md`](../docs/data_sources.md) and
> [`docs/coverage_report.md`](../docs/coverage_report.md).

# Real-data layer — Pilot corridor (Almora → Dwarahat)

Phase 1 of the roadmap replaces **synthetic** data with **real** data on ONE
reference corridor: **Almora → Dwarahat**. This document records exactly what is
real, what is estimated, where it comes from, and how to (re)build it.

It follows the project honesty rule (vision doc §34/§35): *never present
synthetic results as real-world validated performance*, and always label data as
Known / Reported / Estimated / Predicted / Verified / Unverified.

---

## The `source` column is the contract

Every row in `vehicle_availability`, `weather_observations`, `route_segments`,
`incidents` and `community_reports` carries a `source` tag. Nothing on the pilot
corridor is ever left `NULL` or `synthetic`. You can always ask the DB *"how much
of what I'm showing is real?"*:

```sql
SELECT source, COUNT(*) FROM vehicle_availability
WHERE route_id IN (SELECT id FROM routes
                   WHERE origin='Almora' AND destination='Dwarahat')
GROUP BY source;
```

| `source` value     | Meaning                                          | Table(s)               | Reality level |
|--------------------|--------------------------------------------------|------------------------|---------------|
| `real_schedule`    | Digitised operator timetable (departures/hour)   | vehicle_availability   | Reported      |
| `real`             | Hand-mapped route segments (terrain/geometry)    | route_segments         | Reported/Est. |
| `open_meteo`       | Live/observed weather from Open-Meteo            | weather_observations   | Observed      |
| `community_report` | "Bus seen at X", "road blocked" field reports    | community_reports      | Unverified    |
| `synthetic`        | Produced by the random generators (off-corridor) | everything else        | Synthetic     |
| `simulated`        | Legacy tag the old generators wrote              | (being phased out)     | Synthetic     |

The random generators (`generate_large_data.py`, `add_v1_data.py`) now **skip the
pilot corridor** and tag everything they *do* write as `synthetic`, so re-running
them can never re-pollute Almora → Dwarahat.

---

## What is REAL vs ESTIMATED on this corridor

**Real (Reported):**
- **Timetable / availability** — `data/real_timetable_almora_dwarahat.csv`.
  Number of scheduled departures per (day-of-week, hour) for three operators
  (Uttarakhand State Transport, Almora Shared Taxi Union, Local Taxi Operators).
  105 weekly departures aggregated into 81 hourly availability cells.
- **Segment terrain & geometry** — 5 segments tracing Almora → the **Kosi river
  junction** → Dwarahat, with real terrain classes (mountain / steep_mountain /
  valley) and haversine distances from the anchor coordinates.
- **Weather** — Open-Meteo forecast/observations for the mid-corridor point
  (Kosi, 29.6682, 79.5897). No API key required.

**Estimated (clearly flagged, do not treat as survey/measured):**
- **`demand_level`** on availability rows. A timetable tells us how many services
  *depart*; it says nothing about passenger *demand*. `demand_level` is a
  documented estimate (`pilot_corridor.demand_estimate`: 6 at peak hours, else 3)
  because `MobilityAgent` divides by it. Replace with observed ridership once
  community reports accumulate (roadmap Phase 5).
- **Segment `elevation_m` / `slope_degree`** — topographic estimates. Good enough
  to make segment risk *differentiate*; refine with a DEM/GPS track before
  treating as survey-grade. `scripts/poll_open_meteo.py --elevation` overwrites
  them with real Open-Meteo elevation-API values when you are online.
- **Intermediate segment coordinates** — interpolated along the real anchors
  (Almora / Kosi / Dwarahat), i.e. an approximate centreline, not a GPS track.

⚠️ **The timetable times are a best-effort digitisation and must be
field-verified before anyone relies on them operationally.**

---

## Single source of truth

All real corridor facts live in **`backend/pilot_corridor.py`** (pure stdlib, no
SQLAlchemy import) so the importer, segment builder, weather poller and verifier
can never drift apart:

- corridor identity (`Almora → Dwarahat`), `source` constants,
- anchor coordinates + haversine, the 5 segment definitions,
- the timetable CSV loader and the `demand_estimate` function.

---

## How to (re)build the real-data layer

From the repo root, in your project venv:

```bash
# 1. Apply Phase 1 to the SQLAlchemy DB (idempotent):
python -m backend.apply_phase1
#    (migrate route_segments.source → real segments → real timetable →
#     purge synthetic weather/incidents/availability on the corridor)

# 2. Confirm the done-criteria (exit 0 = PASS):
python -m scripts.verify_phase1

# 3. Populate REAL weather (needs internet; free, no key):
python scripts/poll_open_meteo.py --backfill 14   # ~2 weeks of history, once
python scripts/poll_open_meteo.py                 # append current obs
#    schedule the append every 3h, e.g. cron:  0 */3 * * *
python scripts/poll_open_meteo.py --elevation     # (optional) DEM-refine slopes

# 4. Load community sightings (Google Form / bot CSV export):
python scripts/import_community_reports.py [path/to/export.csv]
```

### No SQLAlchemy installed?

Everything above has a **stdlib-sqlite3 mirror** that needs nothing but Python:

```bash
python scripts/apply_phase1_sqlite.py            # applies steps 1,2,4 + verifies
python scripts/apply_phase1_sqlite.py --no-community
```

This is the exact path used to apply Phase 1 to the bundled `backend/pahadlink.db`,
so the shipped DB already **passes** `verify_phase1`.

---

## Community observation logging

> **The bundled file is synthetic demonstration data.** Its reports and contact details are invented:
> they describe no real event or person, and the contacts are placeholders (`sample-contact-1` and so on).
> The importer loads it as demo data only. Never put real form responses in this file, because the
> repository is public. Keep them in `data/field/`, which git ignores.

`data/community_reports_almora_dwarahat.csv` is a sample **Google-Form export**
(the importer matches columns by keyword, so the form can ask friendly
questions). Recommended form fields:

| Form question                                   | Becomes                         |
|-------------------------------------------------|---------------------------------|
| Timestamp (auto)                                | `created_at`                    |
| What did you see? (bus / taxi / road problem)   | `report_type` (auto-classified) |
| Where? (stop or landmark)                       | nearest segment (best-effort)   |
| Approx time you saw it                          | part of `description`           |
| Which direction was it going?                   | route direction                 |
| How serious is it? (1–5)                        | `severity`                      |
| Any other details?                              | `description`                   |
| Contact (optional)                              | anonymised `user_id` hash only  |

**Privacy:** reporter names / phone numbers are **never stored**. A contact
string, if given, is only hashed into a stable anonymous `user_id` so one
person's repeat reports group together. A single report gets `confidence = 0.5`
(unverified); corroboration / `verified_count` bumping is roadmap Phase 5.

Run the importer nightly (cron) to turn new form responses into
`community_report` rows.

---

## Done-criteria (Phase 1)

Querying `vehicle_availability`, `weather_observations` and `route_segments`
filtered to Almora ↔ Dwarahat returns **zero `source IS NULL`** rows and **zero
rows written by the random generators** (`synthetic`/`simulated`).
`scripts/verify_phase1.py` checks this and exits non-zero on any violation.

> Note: after cleanup, corridor weather is legitimately **empty** until the
> Open-Meteo poller runs — 0 rows still satisfies the "no synthetic" criterion.
