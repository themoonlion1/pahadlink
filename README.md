# 🏔️ PahadLink

PahadLink is a multi-agent platform for mountain mobility and safety. It helps travelers understand transportation availability, assess route hazards, find local assistance, and get emergency support — even when connectivity is limited.

## V1 Features

- **GO** — Journey planning with mobility prediction, hazard assessment, and alternative route suggestions.
- **KNOW** — Situational awareness via an interactive risk map.
- **HELP** — Universal assistance request flow with nearby service-provider matching.
- **Emergency** — Simulated crash detection with confirmation and auto-escalation.
- **Connectivity** — Offline queue, sync, and a simulated connectivity state (ONLINE / LIMITED / OFFLINE / RELAY_AVAILABLE / NO_RELAY).
- **Multi-agent architecture** — Mobility, Hazard, Assistance, Emergency, Connectivity, and Coordinator agents.

## Architecture

```
React app (frontend/, port 5173)      Streamlit dashboard (port 8501)
        │  /api/... via Vite proxy            │
        └──────────────┬──────────────────────┘
                       ▼
FastAPI Backend (port 8000)
├── Coordinator Agent
│   ├── Mobility Agent
│   ├── Hazard Agent
│   ├── Assistance Agent
│   ├── Emergency Agent
│   └── Connectivity Agent
├── Services (Map, Notification)
├── Communication (Offline queue, Bluetooth mock, Sync)
└── SQLite Database
```

## Setup

1. Clone the repository.
2. Create a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate   # Windows: venv\Scripts\activate
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Create the database and import real data (about five minutes the first time; needs internet):
   ```bash
   python -m backend.init_db
   python -m scripts.ingest setup
   ```
   To also load the invented demo dataset, see [Pilot and demo data](#pilot-and-demo-data).
5. Start the backend:
   ```bash
   uvicorn backend.main:app --reload
   ```
6. Start the dashboard (in a separate terminal):
   ```bash
   streamlit run dashboard/app.py
   ```
7. Start the React app (a third terminal — this is the main interface; needs Node 22.18+ or 24):
   ```bash
   cd frontend
   npm install
   npm run dev          # http://localhost:5173
   ```

### The frontend and backend are two separate processes

The React app holds no data of its own. Every number on screen is fetched from the
FastAPI backend, so **the backend must be running or every card will report that the
server is unreachable** — the UI itself will still render fine, which makes this look
like a broken app rather than a missing process.

The app requests relative paths (`/api/...`) and Vite proxies them to the backend, so the
browser never makes a cross-origin request and CORS cannot silently break it. See
[`frontend/README.md`](frontend/README.md) if the backend is on a different port.

## Troubleshooting: "the UI loads but there is no data"

1. `curl http://127.0.0.1:8000/health` — if that fails, the backend is not running.
2. Run `python -m scripts.ingest status` to see when each source was last imported, and
   `python -m scripts.ingest setup` if nothing is listed.
3. "No verified timetable or field observation has been collected" is correct, not a fault: no
   authorised timetable has been imported yet. See the [collection guide](data/templates/README.md).
4. Weather marked *stale*? Run `python -m scripts.ingest refresh`, and schedule it.

## Real data (Windows PowerShell)

Run from the project folder. Every command is safe to repeat.

```powershell
# First run: backs up the database, migrates it, then imports every automatic source
.\venv\Scripts\python.exe -m scripts.ingest setup

# Weather. Official warnings and closures are switched off until their owners permit reuse:
# see docs\data_sources.md
.\venv\Scripts\python.exe -m scripts.ingest refresh

# One source, or one corridor
.\venv\Scripts\python.exe -m scripts.ingest weather
.\venv\Scripts\python.exe -m scripts.ingest roads --corridor haldwani-almora

# What was imported, and what is still missing (writes docs\coverage_report.md)
.\venv\Scripts\python.exe -m scripts.ingest status
.\venv\Scripts\python.exe -m scripts.ingest coverage

# Field data
.\venv\Scripts\python.exe -m scripts.ingest csv bus_observations data\field\my_file.csv --dry-run
.\venv\Scripts\python.exe -m scripts.ingest csv bus_observations data\field\my_file.csv
```

Weather goes stale after 6 hours, so refresh regularly while the app is in use:

```powershell
$action  = New-ScheduledTaskAction -Execute "$PWD\venv\Scripts\python.exe" -Argument "-m scripts.ingest refresh" -WorkingDirectory "$PWD"
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName "PahadLink refresh" -Action $action -Trigger $trigger
# Undo: Unregister-ScheduledTask -TaskName "PahadLink refresh"
```

- [Coverage report](docs/coverage_report.md): what is imported per corridor and district
- [Data sources](docs/data_sources.md): licences, limits, labels and the hazard score
- [Field collection guide](data/templates/README.md): CSV templates and rules

To restore a backup, stop the backend and copy a file from `backend\backups\` over `backend\pahadlink.db`.

## Hosted beta

Free: Vercel (frontend and API) and Neon (Postgres). See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).
Paid fallback on Render: [`docs/DEPLOYMENT_RENDER.md`](docs/DEPLOYMENT_RENDER.md).
It is a **controlled beta for invited testers, not an emergency service** and not production-ready.
Local use is unchanged and still runs on `backend/pahadlink.db`.

## Pilot and demo data

Real and invented records share a database but are never mixed. `PAHADLINK_DATA_MODE` picks one:

| Mode | Shows |
|---|---|
| `pilot` (default) | Imported and field-collected data only |
| `demo` | The original invented dataset, under a "DEMO DATA" banner |

```powershell
$env:PAHADLINK_DATA_MODE = "demo"
.\venv\Scripts\python.exe -m uvicorn backend.main:app --port 8000
```

To rebuild the demo dataset: `python -m backend.generate_large_data`, `python -m backend.add_v1_data`
and `python -m backend.seed_transit_data`. These never touch pilot rows. Simulated demo weather:
`python scripts/repair_demo_db.py --apply --seed-demo-weather`.

## Testing

Run the automated test suite (no network needed, never touches your database):
```bash
pytest
```

## Demo Walkthrough

With the backend running in demo mode, walk through the full demonstration scenario (journey query, alternative route, help request, connectivity loss/recovery, emergency detection):
```bash
python scripts/demo.py
```

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Health check |
| GET | `/api/routes` | List all routes |
| POST | `/api/query` | Get mobility + hazard recommendation |
| GET | `/api/transit/board` | Departure board with honest arrival windows |
| GET | `/api/weather/latest` | Latest observation for a corridor, with provenance and age |
| GET | `/api/community-reports` | Recent community sightings for a corridor |
| POST | `/api/community-reports` | Submit a community sighting |
| GET | `/api/warnings` | Official warnings in force (`?origin=&destination=` to scope it) |
| GET | `/api/closures` | Reported road closures, by corridor or district |
| GET | `/api/coverage` | Imported datasets per corridor and district |
| GET | `/api/data/status` | Data mode, sources, licences and last import |
| GET | `/api/risk-map-data` | Route risk data for the map (`?origin=&destination=` to scope it) |
| POST | `/api/help/request` | Create a help request |
| GET | `/api/connectivity/status` | Connectivity state and unsynced messages |
| POST | `/api/connectivity/set-state` † | Manually set connectivity state (demo/testing) |
| POST | `/api/emergency/detect` | Detect crash from sensor data |
| POST | `/api/emergency/respond` | Confirm/cancel an emergency event |
| GET | `/api/emergency/events` † | List recent emergency events |
| POST | `/api/offline/message` † | Store a message offline |
| POST | `/api/offline/sync` † | Sync offline messages |
| GET | `/api/offline/status` | Offline status & nearby devices |

† Simulation only; returns 403 on the hosted beta.

## Project Structure

```
PL-V1/
├── backend/
│   ├── agents/
│   │   ├── mobility/
│   │   ├── hazard/
│   │   ├── assistance/
│   │   ├── emergency/
│   │   ├── connectivity/
│   │   └── coordinator/
│   ├── ingestion/                 # importers for every real source, CSV validation, coverage
│   ├── provenance.py              # data labels, pilot/demo separation, staleness
│   ├── migrate_real_data.py       # backup + schema migration
│   ├── ml/
│   ├── services/
│   ├── communication/
│   ├── pilot_corridor.py          # single source of truth for the real pilot corridor
│   ├── apply_phase1.py            # orchestrates the Phase 1 real-data build
│   ├── migrate_add_segment_source.py
│   ├── define_real_segments.py    # real Almora→Dwarahat segments
│   ├── import_real_timetable.py   # real timetable → VehicleAvailability
│   ├── database.py
│   ├── models.py
│   └── main.py
├── data/
│   ├── templates/                 # field-collection CSV templates and guide
│   ├── real_timetable_almora_dwarahat.csv       # digitised operator timetable
│   ├── community_reports_almora_dwarahat.csv    # synthetic sample reports, invented contacts
│   └── README_real_data.md                      # provenance + honesty notes
├── tests/
├── dashboard/
│   └── app.py
├── frontend/                      # React 19 + Vite + Tailwind app (the main interface)
│   ├── src/App.jsx                # all screens: GO / KNOW / HELP / SOS
│   ├── vite.config.js             # dev proxy: /api + /health -> backend
│   └── .env.example
├── scripts/
│   ├── copy_to_hosted.py          # local pilot data -> hosted Postgres
│   ├── hosted.ps1                 # copy, migrate or refresh the hosted database safely
│   ├── ingest.py                  # all real-data commands
│   ├── demo.py
│   ├── repair_demo_db.py          # fix demo-DB data problems; optional simulated weather
│   ├── poll_open_meteo.py         # kept for old cron jobs; calls ingest.py
│   ├── import_community_reports.py
│   ├── verify_phase1.py           # Phase 1 done-criteria check
│   └── apply_phase1_sqlite.py     # stdlib-only mirror (no SQLAlchemy needed)
├── vercel_app.py, vercel.json, pyproject.toml   # the API on Vercel
├── neon.ts, package.json          # Neon database settings, for the `neon` command line only
├── render.yaml                    # paid fallback: API, Postgres, scheduled refresh
├── requirements-backend.txt       # pinned, for the hosted API only
├── requirements.txt
└── README.md
```

## Data Disclaimer

- **No corridor and no district is fully covered yet.** Five corridors have real roads, weather
  and mapped providers. Official warnings and closures are switched off until reuse is permitted. None has a bus timetable, bus or taxi observations, or
  landslide history. See the [coverage report](docs/coverage_report.md).
- PahadLink **does not contact** hospitals, police or providers. In an emergency call 112 or 108.
- Weather is model output, provider listings are not checked by us, and the hazard weights are not
  validated. See [data sources](docs/data_sources.md).
- The original dataset is invented. Its `real_schedule` timetable cites no source document, so it is
  treated as demo data too.
- Crash detection is **experimental** and uses threshold-based heuristics on
  simulated sensor data — it is not production-grade.
- Offline relay is **simulated** (a local queue + fake nearby-device list); no
  real Bluetooth mesh or BLE/Wi-Fi Direct relay is implemented.
- No predictions in this prototype are validated against real-world outcomes.

## Earlier Phase 1 scripts

`backend.apply_phase1`, `scripts/apply_phase1_sqlite.py` and `scripts.verify_phase1` still work, on
the demo dataset only. Background: [`data/README_real_data.md`](data/README_real_data.md).

## Future Work

- Collect timetables, bus trips and taxi waits; validate the hazard weights against outcomes
- Extend road coverage beyond the first five corridors
- Mobile app with actual sensors
- Trust/verification system for community reports (Phase 5)
- Real offline relay using BLE/Wi-Fi Direct

*Project maintained for educational and research purposes.*