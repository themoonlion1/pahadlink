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
4. Initialize the database:
   ```bash
   python -m backend.init_db
   ```
5. Generate data:
   ```bash
   python -m backend.generate_large_data
   python -m backend.add_v1_data
   ```
6. (Optional) Train the hazard ML model:
   ```bash
   python -m backend.ml.train_hazard_model
   ```
7. Start the backend:
   ```bash
   uvicorn backend.main:app --reload
   ```
8. Start the dashboard (in a separate terminal):
   ```bash
   streamlit run dashboard/app.py
   ```
9. Start the React app (a third terminal — this is the main interface):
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
2. Empty database? Run steps 4–5 above, plus `python -m backend.seed_transit_data`.
3. Cards that say *no observations recorded for this corridor yet* are being honest, not
   broken. The pilot corridor Almora → Dwarahat deliberately carries only real data, and
   real weather only arrives once you run the poller:
   ```bash
   python scripts/poll_open_meteo.py --backfill 3      # needs internet
   ```
   Offline, or you just want a populated demo? Insert clearly-labelled simulated readings:
   ```bash
   python scripts/repair_demo_db.py                              # report only, no changes
   python scripts/repair_demo_db.py --apply                      # fix schedule weekdays
   python scripts/repair_demo_db.py --apply --seed-demo-weather  # + simulated weather
   python scripts/repair_demo_db.py --apply --purge-demo-weather # undo the above
   ```
   Simulated rows are tagged `source='simulated'` and the UI labels them as simulated —
   they are never presented as measurements.

## Testing

Run the automated test suite:
```bash
pytest
```

## Demo Walkthrough

With the backend running, walk through the full demonstration scenario (journey query, alternative route, help request, connectivity loss/recovery, emergency detection):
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
| GET | `/api/risk-map-data` | Route risk data for the map (`?origin=&destination=` to scope it) |
| POST | `/api/help/request` | Create a help request |
| GET | `/api/connectivity/status` | Connectivity state and unsynced messages |
| POST | `/api/connectivity/set-state` | Manually set connectivity state (demo/testing) |
| POST | `/api/emergency/detect` | Detect crash from sensor data |
| POST | `/api/emergency/respond` | Confirm/cancel an emergency event |
| GET | `/api/emergency/events` | List recent emergency events |
| POST | `/api/offline/message` | Store a message offline |
| POST | `/api/offline/sync` | Sync offline messages |
| GET | `/api/offline/status` | Offline status & nearby devices |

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
│   ├── real_timetable_almora_dwarahat.csv       # digitised operator timetable
│   ├── community_reports_almora_dwarahat.csv    # sample community sightings export
│   └── README_real_data.md                      # provenance + honesty notes
├── tests/
├── dashboard/
│   └── app.py
├── frontend/                      # React 19 + Vite + Tailwind app (the main interface)
│   ├── src/App.jsx                # all screens: GO / KNOW / HELP / SOS
│   ├── vite.config.js             # dev proxy: /api + /health -> backend
│   └── .env.example
├── scripts/
│   ├── demo.py
│   ├── repair_demo_db.py          # fix demo-DB data problems; optional simulated weather
│   ├── poll_open_meteo.py         # real weather feed (free, no key)
│   ├── import_community_reports.py
│   ├── verify_phase1.py           # Phase 1 done-criteria check
│   └── apply_phase1_sqlite.py     # stdlib-only mirror (no SQLAlchemy needed)
├── requirements.txt
└── README.md
```

## Data Disclaimer

- The **pilot corridor Almora → Dwarahat** now runs on **real-sourced** data:
  a digitised operator timetable (`real_schedule`), hand-mapped route segments
  (`real`), live Open-Meteo weather (`open_meteo`), and community sightings
  (`community_report`). Every row carries an honest `source` tag; some fields
  (passenger `demand_level`, segment slope/elevation) are **clearly-flagged
  estimates**, not measurements. See [`data/README_real_data.md`](data/README_real_data.md).
- **All other routes** still use **synthetic** data (tagged `source='synthetic'`/
  `simulated`), generated for demonstration. The random generators deliberately
  skip the pilot corridor so they can never re-pollute it.
- Crash detection is **experimental** and uses threshold-based heuristics on
  simulated sensor data — it is not production-grade.
- Offline relay is **simulated** (a local queue + fake nearby-device list); no
  real Bluetooth mesh or BLE/Wi-Fi Direct relay is implemented.
- No predictions in this prototype are validated against real-world outcomes.

## Real-data layer (Phase 1)

To build/verify the real corridor data (idempotent):

```bash
python -m backend.apply_phase1        # real segments + timetable, purge synthetic on corridor
python -m scripts.verify_phase1       # exit 0 = PASS (no NULL / no synthetic on corridor)
python scripts/poll_open_meteo.py --backfill 14   # real weather (free, no API key)
python scripts/import_community_reports.py         # load community sightings CSV
```

No SQLAlchemy installed? Use the stdlib mirror: `python scripts/apply_phase1_sqlite.py`.
Full provenance and honesty notes: [`data/README_real_data.md`](data/README_real_data.md).

## Future Work

- Real route/weather data integration — **started**: live on the Almora → Dwarahat
  pilot corridor (Phase 1). Next: extend to more corridors.
- Wire real segment risk into the Hazard Agent (schema + real segments exist; scoring is Phase 2).
- Mobile app with actual sensors
- Trust/verification system for community reports (Phase 5)
- Real offline relay using BLE/Wi-Fi Direct

*Project maintained for educational and research purposes.*