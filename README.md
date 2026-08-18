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
User (Streamlit Dashboard)
        │
        ▼
FastAPI Backend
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
| GET | `/api/risk-map-data` | Route risk data for the map |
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
│   ├── database.py
│   ├── models.py
│   └── main.py
├── tests/
├── dashboard/
│   └── app.py
├── scripts/
│   └── demo.py
├── requirements.txt
└── README.md
```

## Data Disclaimer

- All route, weather, incident, and service-provider data is **synthetic**, generated for demonstration purposes.
- Crash detection is **experimental** and uses threshold-based heuristics on simulated sensor data — it is not production-grade.
- Offline relay is **simulated** (a local queue + fake nearby-device list); no real Bluetooth mesh or BLE/Wi-Fi Direct relay is implemented.
- No predictions in this prototype are validated against real-world data.

## Future Work

- Real route/weather data integration
- Mobile app with actual sensors
- Trust/verification system for community reports
- Route-segment-level hazard scoring (schema exists; not yet wired into the Hazard Agent)
- Real offline relay using BLE/Wi-Fi Direct

*Project maintained for educational and research purposes.*