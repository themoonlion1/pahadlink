# Fixes — 2026-08-23

Starting symptom: *"frontend and backend are both separated, UI loads but no data."*

That symptom had more than one cause, and most of them were invisible because the app
degrades quietly — a card with a dash in it looks the same whether the request failed, the
database is empty, or the data simply aged out. Each fix below therefore does two things:
corrects the behaviour, and makes the remaining absence say why it's absent.

---

## 1. The frontend could not reach the backend (the main "no data" cause)

`src/App.jsx` called `http://127.0.0.1:8000` directly, so every request was cross-origin
and depended on `backend/main.py` naming the frontend's exact port in its CORS list. It
named only `5173`. Vite, on finding 5173 busy, moves to 5174 without much fuss — at which
point the browser blocks **every** request, the UI renders perfectly, and each card
reports the server unreachable. One busy port produced an app that looked broken.

- **`frontend/vite.config.js`** — proxy `/api` and `/health` to the backend. The app now
  requests relative paths, so the browser only ever talks to its own origin and CORS is
  not involved at all. `strictPort: true` makes a busy 5173 fail loudly instead of
  silently relocating.
- **`frontend/src/App.jsx`** — `API_BASE` defaults to same-origin (`""`), overridable with
  `VITE_API_BASE` for deployments where the API lives elsewhere.
- **`backend/main.py`** — CORS now accepts any `localhost`/`127.0.0.1` port via
  `allow_origin_regex`, so calling the backend directly also works.
- Network failures now say `the backend isn't reachable. Start it with: uvicorn
  backend.main:app --reload` instead of the browser's generic "Failed to fetch".

## 2. Every bus timetable claimed to run only on Tuesdays

`backend/seed_transit_data.py` stamped `day_of_week=today.weekday()` on all 26 schedules,
so they all carried whichever weekday the seeder happened to run on. Meanwhile
`_get_next_scheduled_departure` ignored `day_of_week` entirely — two bugs that cancelled
out, until either was fixed alone.

- **`seed_transit_data.py`** — writes `day_of_week=None`, which means "runs daily".
- **`agents/transit/agent.py`** — the departure lookup now honours `day_of_week`
  (`NULL` = daily) and looks ahead up to 8 days, so it finds the next real service rather
  than only today's.
- **`scripts/repair_demo_db.py`** *(new)* — fixes the existing database. Applied to the
  shipped `backend/pahadlink.db`: 26 rows now run daily.

Verified by simulating the lookup for every weekday: both corridor services now return a
departure on all seven days.

## 3. Trip history silently aged out from under the app

Delay statistics used a 7-day window measured from `datetime.now()`, against a database
whose newest trip is 2026-08-17. On 2026-08-23 that window held 6 trips. From **2026-08-25
onward it would have held zero** — no window label, "from 0 past trips", no error, for no
reason other than the calendar advancing.

- **`agents/transit/agent.py`** — a widening lookback ladder (7 → 30 → 90 → all history).
  It stops at the first window with data and reports which one it used, so a 90-day sample
  is never passed off as this week's.
- The UI now prints the window ("from 28 past trips (last 30 days)") and flags a sample
  whose newest trip is over two days old as historical rather than current.

Verified across simulated dates: the old code yields 0 trips from 2026-08-25 onward, the
new code yields 28 (median +17 min) at every date tested, out to 2026-12-21.

## 4. "Accident" could never match a responder

The Accident button sends `problem_type="police"`, and there is no police provider in the
database — 62 providers across medical, towing, puncture, fuel, general, mechanic, food,
accommodation and electric_charge, but no police. Every accident request therefore fell
through to "no provider matched".

- **`agents/assistance/agent.py`** — a documented fallback chain (police → towing, medical,
  general) and a widening radius (20 km → 50 km). Failing an exact match it returns the
  nearest useful responder **plus** a `match` block recording what was asked for versus
  what was found.
- **`App.jsx`** — when the match isn't exact, both the help screen and the SOS screen say
  so plainly: *"This is a towing provider, not police. No police responder was registered
  nearby."* In an emergency the difference between a medic and a mechanic is not a detail
  to smooth over.

## 5. Weather showed a bare "No reading yet"

True, but unhelpful — the pilot corridor Almora→Dwarahat has 0 weather observations by
design (Phase 1 purged synthetic rows so it would carry only real data), and the Open-Meteo
poller has never been run.

- **`backend/main.py`** — `/api/weather/latest` now returns a `reason`, a
  `how_to_populate` command, plus `age_hours`, `stale` (>6h) and `is_real_observation`.
- **`App.jsx`** — a provenance chip on any value that could be mistaken for a live
  measurement: *measured* / *timetable* / *community* / *simulated*.
- **`scripts/repair_demo_db.py --seed-demo-weather`** — optional simulated readings for
  demos, written as `source='simulated'` and labelled as such in the UI. **Not applied to
  the shipped database**, because `scripts/verify_phase1.py` requires the corridor to be
  free of simulated rows; that choice stays yours.

## 6. A corridor with two roads showed an arbitrary one

Almora→Dwarahat has two routes: a mountain road (base hazard 35) and a valley road (16).
The UI picked whichever `.find()` returned first, so the same corridor could show a safe
score while a hazardous variant existed.

- **`services/map_service.py`** — risk rows now carry `route_id`, `terrain_type`,
  `distance_km`, `confidence` and `reasons`.
- **`App.jsx`** — `pickCorridorRisk` selects the **worst** variant and says "worst of 2
  routes". For a safety tool, optimism by accident is the wrong failure mode.

## 7. Performance and a stale-props bug

- `/api/risk-map-data` ran the hazard model once per route — 63 predictions to fill one
  card. It now accepts `origin`/`destination`; the home screen requests one origin (5
  predictions, 13× fewer) and the live map one corridor (2).
- The home screen's data effect had an empty dependency array, so swapping From/To left
  the previous corridor's numbers on screen. It now re-fetches.
- `/api/routes` returned no `id` field despite ordering mattering; it now returns `id`,
  terrain, elevation, slope and base hazard, ordered by id.

## 8. Connectivity reported itself offline while online

`agents/connectivity/agent.py` computed `is_offline` as
`state in (...) or unsynced_count > 0`, so a single queued message made the app report
itself offline immediately after successfully talking to the server. A sync backlog and a
lost connection are different facts; they're now reported separately as `is_offline` and
`has_pending_sync`.

---

## What is verified, and what isn't

Verified in this environment:

- every Python file compiles (`compileall` across `backend/`, `scripts/`, `dashboard/`, `tests/`)
- `repair_demo_db.py` end-to-end: dry run → apply → idempotent re-run → purge
- the transit departure and delay-ladder logic re-implemented against the repaired
  database, across all seven weekdays and out to +120 days
- `App.jsx` structurally sound (brackets and JSX elements balanced); the checker was
  itself tested against five deliberately broken copies and caught all five
- every path the app requests exists as a backend route; no hardcoded backend origin remains

**Not** verified here: the sandbox has no package-registry access (both pip and npm return
403), so `pytest`, `uvicorn` and `npm run build` could not be run. Please run locally:

```bash
pytest -q
uvicorn backend.main:app --reload
cd frontend && npm install && npm run build
```

The frontend fixes are structural and behavioural rather than speculative, but a real
build is the authority and I could not run one.
