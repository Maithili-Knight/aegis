# AEGIS Final Demo Data Audit & Presentation Readiness Report

**Audit Date:** 2026-12-12  
**Target Environment:** Local Development SQLite (`backend/instance/aegis_dev.db`, Alembic head `1fc9b025d758`) + Vite Production Build (`frontend/dist`)

---

## 1. Initial Demo Data Audit & Root Cause Findings

### Pre-Cleanup Database Inspection (`backend/instance/aegis_dev.db`)
Before cleanup, the local SQLite database contained stale Day 1/Day 2 development and simulator probe data created before the Day 3 Work Order and Threshold migrations were populated cleanly:
- `users`: `3` (`admin@aegis.local`, `manager@aegis.local`, `tech@aegis.local`) — legitimate demo role accounts.
- `assets`: `3` (`PUMP-HYD-001`, `PUMP-HYD-002`, `PUMP-HYD-003`).
- `sensor_readings`: `193` (mix of `seed_script`, `simulator:*`, and `simulator_probe`).
- `predictions`: `1` (only `PUMP-HYD-001` scored; `PUMP-HYD-002` and `PUMP-HYD-003` unpredicted).
- `alerts`: `12` open alerts accumulated from older simulator runs.
- `work_orders`: `1` (`IN_PROGRESS` on `PUMP-HYD-002`), `maintenance_logs`: `0`.
- `sensor_thresholds`: `0`, `sensor_threshold_audits`: `0` (UCI demo defaults had not been seeded into that pre-existing DB file).

### Why Previous Screenshots Showed `Unscored` & `PUMP-BRW-004`
- Earlier browser E2E screenshots (`02_manager_prioritization.png`) ran against a test-mutated DB and captured Risk Prioritization **after** creating temporary test asset `PUMP-BRW-004` and **before** running ML predictions on `PUMP-HYD-001` and `PUMP-HYD-002`.
- Consequently, all 4 assets appeared as `Unscored` on `/prioritization` due to missing prediction history rather than any backend bug.

---

## 2. Controlled Cleanup & Genuine Demonstration State Preparation

1. **Controlled Database Reset (`backend/instance/aegis_dev.db`)**:
   - Removed the stale pre-Day-3 `instance/aegis_dev.db` file (containing zero production or non-demo user data).
   - Ran `flask db upgrade` (`<base> -> 1fc9b025d758`) and `flask seed-db`:
     - Created `3` role users, `3` baseline assets (`PUMP-HYD-001`, `PUMP-HYD-002`, `PUMP-HYD-003`), `12` initial seed readings, `1` initial `THRESHOLD_TS1` alert, `1` `IN_PROGRESS` work order + `1` maintenance log, and **`17` `HYDRAULIC_PUMP` UCI Dataset 447 demo default thresholds** (`SEEDED_DEMO`, `is_demo_default=True`).
2. **Threshold Override & Audit Trail (Retaining UCI Demo Defaults)**:
   - Retained all `17` UCI `SEEDED DEMO` asset-type rules untouched.
   - Added `1` Admin per-asset `VS1` override on critical `PUMP-HYD-001` (`[0.483, 2.546] mm/s`, initial warn `1.1`, updated to `1.15`, crit `1.7`), recording immutable `CREATED` and `UPDATED` audit entries alongside `SEEDED_DEMO`.
3. **Genuine Simulated Telemetry & Live ML / SHAP Execution**:
   - Used `simulator.sensor_simulator.generate_cycle_readings` through `POST /api/sensors/ingest`:
     - **`PUMP-HYD-001`** (`HYDRAULIC_PUMP`, `CRITICAL`): ingested `2` `NORMAL` cycles (`source="simulator:normal"`, explicitly tagged `is_simulated=true`), then executed `POST /api/predictions/run/1`.
     - **`PUMP-HYD-002`** (`HYDRAULIC_PUMP`, `HIGH`): ingested `2` `DEGRADING` cycles (`source="simulator:degrading"`, explicitly tagged `is_simulated=true`), triggering genuine threshold breach alerts (`THRESHOLD_TS2`, `THRESHOLD_CE`, etc.), then executed `POST /api/predictions/run/2`.
     - **`PUMP-HYD-003`** (`CENTRIFUGAL_PUMP`, `MEDIUM`): intentionally left with **no predictions and no configured thresholds** to transparently demonstrate honest `Unscored (OPERATIONAL)` and `MISSING CONFIGURATION` behavior.
   - Logged in as Technician (`tech@aegis.local`) and appended `1` `REPAIR_ACTION` log on Work Order #1 (`PUMP-HYD-002`), preserving the seeded `NOTE`.

### Resulting Genuine Demonstration State (Verified Exact API Outputs)

| Rank | Asset | Risk Score (Tier) | Predicted Condition | Derived Health Index | Anomaly Status | Alerts / WOs |
|---:|---|---|---|---:|---|---|
| **#1** | `PUMP-HYD-002` | `89.29` (`CRITICAL`) | `SEVERE_LEAKAGE` | `15.57 / 100` | `ML_BEHAVIORAL_ANOMALY` (`0.8147`) | Open threshold + ML alerts, `WO #1` (`IN_PROGRESS`, `2` logs) |
| **#2** | `PUMP-HYD-001` | `47.59` (`MEDIUM`) | `NO_LEAKAGE` | `88.92 / 100` | `ML_BEHAVIORAL_ANOMALY` (`0.7296`) | Open `ML_SENSOR_ANOMALY` alert (illustrating anomaly != failure) |
| **#3** | `PUMP-HYD-003` | `20.0` (`LOW`) | `Unscored (OPERATIONAL)` | `—` | `—` | Unconfigured (`17` `MISSING_CONFIGURATION` sensors) |

- Total final counts in `instance/aegis_dev.db`: `3` users, `3` assets (zero `PUMP-BRW-004` test artifacts), `7` alerts, `1` work order, `2` maintenance logs, `18` thresholds (`17` UCI demo defaults + `1` Admin override).

---

## 3. UI & Updated Screenshot Audit *(screenshots removed 2026-12-15)*

Inspected all updated views rendered by live Flask + Vite preview in headless Google Chrome (`1440x900` desktop & `390x844` mobile) with **`0` console errors**, **`0` page exceptions**, **`0` document horizontal overflow**, and verified `1440x900` table fit (`scrollWidth === clientWidth`):
- `01_dashboard.png` — Dashboard showing `Registered Assets: 3`, condition distribution (`1` No Leakage, `1` Severe Leakage, `1` Unscored), prioritized assets, and open alerts.
- `02_assets.png` — Clean Asset Registry (`PUMP-HYD-001..003`).
- `03_risk_prioritization.png` — Ranked fleet risk breakdown (`CRITICAL`, `MEDIUM`, `LOW`) with honest `Unscored (OPERATIONAL)` on `PUMP-HYD-003`, clean 2-line `Explanation of Ranking`, and zero table horizontal scroll (`1134px` / `1134px`).
- `04_ai_insights_shap.png` — `PUMP-HYD-002` `Class 2 SEVERE LEAKAGE`, uncalibrated confidence bars, SHAP diagnostic summary, and Recharts bar chart.
- `05_sensors_monitoring.png` — `PUMP-HYD-001` `PS1` telemetry with `Active Limit (ASSET TYPE DEFAULT)` banner and `simulator:normal` provenance.
- `06_alerts.png` — Active operational alerts list at `1440x900` with zero horizontal scroll (`1119px` / `1119px`) and all `7` `Acknowledge` / `Resolve` / `Work Order` buttons fully visible and clickable.
- `07_work_order_detail.png` — Technician view of Work Order #1 (`IN PROGRESS`) with `NOTE` + `REPAIR ACTION` chronological timeline.
- `08_thresholds_audit.png` — Admin Threshold Audit History (`UPDATED`, `CREATED`, `SEEDED DEMO`).
- `08b_thresholds_coverage_missing.png` — Missing configuration coverage alert for `PUMP-HYD-003` (`Configured: 0`, `Unconfigured: 17`).
- `09_users_management.png` — Admin user directory (`ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN`).
- `10_mobile_responsive_nav.png` — Mobile `390x844` drawer scoped to `TECHNICIAN` routes.

---

## 4. Final Verification Results

- **Backend Pytest Suite (`backend\.venv\Scripts\pytest.exe -p no:cacheprovider -v`):** **`57 passed` in `55.24s`** (`0` failed, `0` skipped, **`0` warnings** after replacing deprecated `get_engine()` in `backend/migrations/env.py`; Alembic head verified at `1fc9b025d758`).
- **Frontend Production Build (`npm run build` in `frontend`):** **Exited `0`** (`vite v7.3.8`, `✓ 2087 modules transformed.`, `✓ built in 13.69s`, entry `index-D1ZmYw-m.js` `21.39 kB` / `6.42 kB` gzip).
- **Browser E2E & Role-Based Checks (`run_browser_e2e.ps1` on isolated scratch DB):** **`23 / 23` PASSED** in `45s` covering `ADMIN`, `MAINTENANCE_MANAGER`, and `TECHNICIAN` logins, RBAC UI & API enforcement (`403`), work-order & threshold workflows, missing/stale telemetry handling, lazy chunk loading, and mobile `390x844` responsiveness.

---

## 5. Remaining Limitations

1. **Local SQLite Screenshot Run vs Live PostgreSQL 16 Docker Runtime:** The local screenshot/demo-cleanup pass above ran against SQLite (`backend/instance/aegis_dev.db`). Full Docker Compose + live PostgreSQL 16 (`postgres:16-alpine`) runtime verification was subsequently completed and documented in [docker_postgres_runtime_report.md](file:///d:/nectar ai/aegis/docs/docker_postgres_runtime_report.md).
2. **Simulated vs Live Plant Telemetry:** Demonstration telemetry was generated by AEGIS's synthetic simulator (`is_simulated=true`) rather than physical industrial plant sensors; model predictions reflect patterns learned on UCI Dataset 447 (`2,205` cycles) and include explicit uncalibrated-score disclaimers.
