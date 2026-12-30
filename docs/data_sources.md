# Data sources, licences and limits

Terms were checked on **30 December 2026**. Check them again before any public or commercial launch.
The same registry drives the app's *Map → Sources* tab (`backend/ingestion/sources.py`).

## Connected

| Source | Used for | Terms | Labelled as |
|---|---|---|---|
| [OpenStreetMap](https://www.openstreetmap.org/copyright) via Overpass | District boundaries, places, hospitals, fuel, mechanics, police | ODbL 1.0: attribution, share-alike for a published derived database | reported, unverified |
| [OSRM demo server](https://github.com/Project-OSRM/osrm-backend/wiki/Demo-server) | Road line, distance, connectivity in each direction | ODbL data; reasonable non-commercial use, max 1 request/second | estimated |
| [Open-Meteo](https://open-meteo.com/en/terms) | Hourly forecast, recent analysis, 30-day history, elevation | CC BY 4.0; free API is non-commercial, under 10,000 calls/day | forecast (future), estimated (past) |

## Switched off until permission is given

| Source | Used for | Terms |
|---|---|---|
| [NDMA SACHET](https://sachet.ndma.gov.in/) | Official warnings, including IMD Dehradun's | Public government feed; **no explicit reuse licence found** |
| [Uttarakhand PWD closures](https://mis.pwduk.in/pwd/roadClosure) | Closures and reopenings | Public government dashboard; **no explicit reuse licence found** |

The importers are kept and tested, but nothing is fetched, shown, scored or copied to a hosted database,
including rows imported earlier. The app says these are not connected, links to the official pages, and
calls an otherwise low score *Partial check*. When the owner agrees in writing, record it here (who, when,
conditions) and change that source's `status` to `"active"` in `backend/ingestion/sources.py`. Also update the
notice in `frontend/src/About.jsx` and its Hindi in `frontend/src/i18n.js`.

## Not connected, and why

| Source | Finding | What to do |
|---|---|---|
| IMD's own API | Access conditions could not be confirmed (documentation unreachable). IMD warnings would arrive through SACHET, once permitted | Ask IMD for API access |
| UTC bus timetable | Interactive form with no reuse licence. Not scraped | Get a timetable from the depot, use `bus_timetable` |
| ISRO/NRSC Bhuvan landslides | Terms prohibit copying, bulk download and redistribution | Request the data from NRSC, use `landslides` |
| NASA COOLR landslides | Feature services returned 404; terms unconfirmed | Try again later, use `landslides` |
| Shared taxis | No dataset exists | Collect with `taxi_observations` |

## Before a public launch

Until point 1 is done, those two sources stay switched off.

1. Get written permission from **NDMA** and **Uttarakhand PWD** to republish their data.
2. Move off the non-commercial services: a paid Open-Meteo plan and your own OSRM server.
3. Keep the attribution text visible, and publish any derived OSM database under ODbL.

## What each dataset cannot tell you

- **Weather** is model output on grid cells several kilometres wide. A valley and the ridge above it can
  share one value. It is never a station reading, so the app never calls it measured.
- **Slope** is the hillside gradient around the road from a terrain model, not a survey of the cutting.
- **PWD closures** give a road name and km post but no coordinates. They are tied to a corridor when at
  least two places in the road's name lie on it, the district and road class agree, and no place listed
  between them lies elsewhere. The result means "somewhere on this stretch" and is worded that way.
  Village roads (VR, ODR) are never matched automatically. The page also shows officers' names and
  phone numbers; these are discarded during parsing and never stored.
- **Warnings** cover whole districts. Where the text says "plains of" a district, segments above 600 m are excluded.
- **Providers** are community-mapped. Presence does not mean open, and most have no phone number.
- **Driving times** from OSRM are unrealistic on hill roads, so they are not imported.

## How records are labelled

Every imported row stores `dataset` (`pilot` or `demo`), `data_class`, `source`, `source_ref`,
`external_id`, `verification_status`, `observed_at`, `imported_at` and `last_seen_at`. A unique index on
`(source, external_id)` prevents duplicates.

| `data_class` | Meaning |
|---|---|
| measured | A person or instrument recorded it at the time |
| reported | Someone or an authority stated it |
| estimated | Calculated, or model output about the past |
| forecast | A statement about the future |
| synthetic, simulated | Invented for demonstration; never shown in pilot mode |

| Data | Treated as stale after |
|---|---|
| Warnings | 3 hours |
| Weather | 6 hours |
| Closures | 24 hours |
| Bus and taxi observations | 30 days |
| Providers | 180 days |
| Roads | 1 year |

Stale weather is not used for scoring. A segment that would score low without fresh weather is
shown as "Insufficient data".

## Hazard score

`segment_rules_v1` adds points per segment: terrain (up to 30), weather (40), warning (25), closure
history (10), landslide history (15), traveller reports (10), plus 60 for an active closure or 30 for a
partial one, halved when the exact location is unknown. 40 is Moderate and 70 is High. The weights
are **judgement calls that have not been validated**. The existing machine-learning model was trained
on synthetic labels, so it is not used on real corridors.
