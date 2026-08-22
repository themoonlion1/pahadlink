# PahadLink — Code Review & Gap Analysis

*Prepared 2026-08-22. Covers the V0/V1 prototype in this repository, assessed against the PahadLink vision document (sections 1–41).*

---

## 1. Executive summary

PahadLink's prototype is in **good shape for its stage**. It is a genuinely working multi-agent
backend (FastAPI + SQLAlchemy + SQLite) with a Streamlit dashboard, a trained hazard model, a
simulated offline/relay layer, and a real test suite at both the agent and HTTP levels. The code
shows signs of **careful, honest engineering** — several non-trivial bugs have already been found
and fixed (see §2), and the README is candid about what is synthetic vs. real.

The single biggest gap between the code and the vision is this: **the most "train/flight-like"
component — the `TransitAgent` — is fully written but not connected to anything.** It is not called
by the Coordinator, not exposed by any API endpoint, and not shown in the dashboard. The flagship
transit experience described in vision §§6–12 is therefore unreachable by a user today. Closing
that gap is the highest-value next step, and it is mostly *wiring*, not new invention.

The second theme is **the hazard ML model is currently circular** — it is trained to reproduce the
exact hand-written formula it is meant to improve on — and it reports only MAE, not the
precision/recall/F1/ROC-AUC that the vision (§36) asks for on a safety-critical task.

Everything below is prioritized so you can pick the order of attack.

---

## 2. What is already working well (keep this)

- **Clean agent separation.** `CoordinatorAgent` orchestrates `MobilityAgent`, `HazardAgent`,
  `AssistanceAgent`, `ConnectivityAgent`. Each agent owns its own logic and DB access. This matches
  the vision's architecture (§§28, 32) closely.
- **Honesty about uncertainty is already in the code.** `HazardAgent.compute_risk_score` returns a
  `confidence`, human-readable `reasons` (explainability), a banded `status`, and it persists a
  `RiskAssessment` row that deliberately separates *observed condition* vs. *predicted probability*
  vs. *derived score*. That is exactly the discipline vision §34 calls for.
- **Real bugs were found and fixed** (visible in code comments, and confirmed by reading):
  - Connectivity state used to be stuck at `ONLINE` because a new agent was created per request;
    it is now persisted through the `ConnectivityEvent` table.
  - The offline endpoints delegate to `ConnectivityAgent` rather than duplicating logic.
  - `tests/conftest.py` uses `StaticPool` so the in-memory SQLite DB is shared across the
    TestClient threadpool — a subtle, correct fix.
  - Seed scripts *guarantee* the demo corridor (Almora↔Dwarahat) has an alternative route and
    nearby providers, so the demo can't fail on random-seed luck.
- **Tests exist at two levels**: agent unit tests (`tests/test_*_agent.py`, `test_coordinator.py`)
  and HTTP/API tests (`tests/test_api.py`).
- **Data honesty**: the README's Data Disclaimer correctly labels everything synthetic/experimental.

---

## 3. Current system vs. vision (at a glance)

| Vision capability | Implemented? | Where |
|---|---|---|
| GO — journey recommendation | ✅ Partial | `CoordinatorAgent.query` (uses Mobility + Hazard) |
| KNOW — risk map / situational awareness | ✅ Partial | `services/map_service.py`, dashboard |
| HELP — assistance matching | ✅ Yes | `AssistanceAgent`, `/api/help/request` |
| Rescue — manual SOS + crash detect | ✅ Prototype | `EmergencyAgent`, `crash_detector.py` |
| Rescue — auto-escalation | ⚠️ Exists but not wired into the app | `emergency_monitor.py` (separate manual script) |
| Transit board (train/flight style) | ⚠️ **Written but orphaned** | `TransitAgent` — not called anywhere |
| Arrival **window** + confidence (e.g. 08:11–08:17) | ❌ Not yet (point estimate only) | `TransitAgent` computes std but never uses it |
| Shared-taxi availability probability | ✅ In TransitAgent (but orphaned) | `TransitAgent.get_transit_board` |
| Route **segment**-level risk | ❌ Not wired (schema + data exist) | `RouteSegment` seeded; `HazardAgent` ignores it |
| Community incident reporting + loop | ❌ Model only, no endpoint/ingestion | `CommunityReport` table (0 rows) |
| Connectivity states + offline queue + sync | ✅ Simulated | `ConnectivityAgent`, `communication/` |
| Device-to-device relay | ⚠️ Mock only | `bluetooth_mock.py` (returns fake device names) |
| Hazard ML with proper metrics | ⚠️ Circular target, MAE only | `ml/train_hazard_model.py` |

---

## 4. Findings, prioritized

### HIGH — biggest value, worth doing first

**H1. `TransitAgent` is orphaned — the flagship transit experience is unreachable.**
`TransitAgent` (`backend/agents/transit/agent.py`) computes exactly the train/flight-style board the
vision wants: next scheduled departure, historical median/std delay, a confidence that grows with
sample count, and a semi-scheduled *availability probability* (`1 - exp(-20/freq)`). But:
- `CoordinatorAgent` never imports or calls it (it uses `MobilityAgent` instead).
- `backend/main.py` has **no** `/api/transit/...` endpoint.
- The dashboard never shows it.
So all of that logic is dead code from the user's perspective. **Fix: wire it in** — add a transit
board endpoint, and have the Coordinator include transit intelligence in the GO response.

**H2. Arrival is a point estimate, not a window.** `TransitAgent` computes `std_delay` but then only
returns `predicted_departure = next_dep + median_delay`. The vision repeatedly asks for a *range*
with confidence ("08:11–08:17", §§7, 8, 34) precisely to avoid false precision. **Fix:** return a
`[low, high]` window (e.g. median ± 1·std, or the IQR of observed delays) plus the point estimate.
This is a small change with high demo value.

**H3. The hazard ML target is circular.** `ml/train_hazard_model.py` builds the training label as
`0.3·base + 0.5·weather_risk + 0.2·incident_risk` — *the same weighted formula* the fallback
(`risk_engine.calculate_weighted_risk`) already computes. So the RandomForest is trained to imitate a
deterministic linear formula; its low MAE is meaningless and it adds no information. Also:
- The dataset is only **one row per route (63 rows)** — it uses `get_latest_weather` per route, so
  the 7,000 weather observations and 170 incidents are almost entirely unused.
- Only **MAE** is reported. The vision (§36) explicitly wants Precision/Recall/F1/ROC-AUC and a
  confusion matrix, **recall-weighted** because it is safety-critical.
- The `confidence` heuristic `min(0.9, 0.5 + |pred−50|/100)` is arbitrary and, perversely, assigns
  *higher* confidence to more extreme scores.
**Fix (ML phase):** reframe hazard as a **classification** problem ("did/should a hazard event occur
on this route in this time window?"), generate a realistic per-(route, time-window) dataset from the
existing weather/incident history with genuine noise and nonlinearity, train with a train/test split
+ cross-validation, and report the full metric suite with recall emphasis and feature importances.

### MEDIUM

**M1. Read paths have write side-effects.** `HazardAgent.compute_risk_score` inserts a
`RiskAssessment` row **and commits** on every call. `map_service.get_route_risk_data` calls it for
*every* route on *every* dashboard map load, and `CoordinatorAgent._find_alternative_route` calls it
once per candidate alternative. Net effect: a single `/api/query` or map refresh performs several DB
writes/commits. **Fix:** split a pure `compute_risk_score()` (no side effects) from an explicit
`persist_risk_assessment()`, and only persist when you actually want a stored record.

**M2. Two parallel "availability" models.** `VehicleAvailability` + `MobilityAgent` (10,416 synthetic
hourly rows) vs. `TransitRoute/Schedule/Trip` + `TransitAgent`. The Coordinator currently uses only
the weaker one. The vision (§10) wants unified *decision support* ("wait for bus vs. shared taxi vs.
local taxi"). **Fix:** let the Coordinator present transit options and mobility availability together.

**M3. Auto-escalation isn't part of the running app.** `AlertManager.escalate_if_needed` is only
invoked by `emergency_monitor.py`, a separate blocking `while True` script that must be started by
hand and isn't mentioned in the README. As shipped, an unconfirmed "detected" crash never escalates.
**Fix:** document it, and/or run it as a FastAPI background task / startup thread.

**M4. Community intelligence loop is missing.** `CommunityReport` exists (0 rows) but there's no
endpoint to submit a report and nothing feeds community reports into hazard confidence
(vision §§20–21). This is a natural V2 feature.

### LOW / polish

- **L1.** `datetime.utcnow()` is deprecated (Py 3.12+) and the codebase mixes `datetime.now()`
  (local) with `utcnow()` — e.g. transit trips use `now()`, events use `utcnow()`. Pick one
  (timezone-aware UTC) to avoid subtle off-by-hours bugs in delay math.
- **L2.** `HazardPredictor` reloads the pickle from disk on every `HazardAgent()` construction, i.e.
  every request. Cache the loaded model at module level.
- **L3.** `backend/main.py` imports `OfflineManager`, `SyncManager`, `BluetoothMock` at the top but
  never uses them (dead imports).
- **L4.** `MobilityAgent.recommend_departure_window` iterates `range(0, 23, 2)`, which never covers
  hour 23 and pairs windows oddly. Minor.
- **L5.** `MobilityPredictor.predict` is a stub that always returns `0.5` (documented TODO).
- **L6.** Unused `time` import and inconsistent 2-/3-space indentation in `transit/agent.py`
  (valid, but worth normalizing).

---

## 5. Recommended build plan (what happens next in this engagement)

1. **Feature build (task 2):**
   - **H1 + H2:** Give `TransitAgent` an arrival *window* + reliability metadata; add a
     `/api/transit/board` endpoint; have the Coordinator's GO response include transit options.
   - **H-segment:** Wire `RouteSegment` risk into `HazardAgent` so a route reports per-segment risk
     ("where is the danger"), matching vision §§13–15.
   - **M1:** Separate pure computation from persistence so these features don't multiply DB writes.
2. **ML strengthening (task 3):** Rebuild `train_hazard_model.py` around an honest classification
   task with a real train/test split, cross-validation, and the full metric suite (recall-weighted),
   saving metrics + feature importances to disk. Prototype/validate the data-generation and metric
   math with numpy first.
3. **Report / pitch deck (task 4):** Capture vision, architecture, the new features, and the honest
   ML results.
4. **Verification (task 5):** Because this sandbox has no internet to install FastAPI/SQLAlchemy/
   scikit-learn, final verification is a set of commands **you** run locally (`pytest`, the demo
   script, the training script), plus any pure-logic self-checks that can run with only numpy.

---

## 6. How to run & verify locally (reference)

```bash
# from repo root, with your venv activated
pip install -r requirements.txt
python -m backend.init_db
python -m backend.generate_large_data
python -m backend.add_v1_data
python -m backend.seed_transit_data        # needed for the transit board
python -m backend.ml.train_hazard_model    # (re)train the hazard model
uvicorn backend.main:app --reload          # terminal 1
streamlit run dashboard/app.py             # terminal 2
pytest -q                                  # run the test suite
python scripts/demo.py                     # end-to-end walkthrough (backend must be up)
```

*All data remains synthetic; no metric in this prototype is validated against real-world outcomes.*
