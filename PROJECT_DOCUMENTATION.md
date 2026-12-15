# AEGIS — Complete Project Documentation, Role-by-Role Guide & YouTube Showcase Script

**AEGIS (Intelligent Predictive Maintenance & Asset Reliability Platform)**  
*Tagline: Predict failures. Explain risks. Prevent downtime.*

This document explains every layer of the AEGIS platform in plain, demo-ready detail: the system architecture, database schema, UCI dataset & ML engine, every user role (`ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN`), how every page works end-to-end, real-time WebSockets, controlled model retraining, and a complete scene-by-scene YouTube showcase plan.

---

## 1. Platform Overview & Tech Stack

AEGIS is a **modular monolithic** predictive maintenance application for **industrial hydraulic pumps and circuits**. Instead of treating AI as a black box, it separates:
1. **Deterministic Physical Validation & Admin Thresholds** (sensor bounds, stale-data checks, missing-config alerts)
2. **Unsupervised Novelty Detection** (`IsolationForest` trained only on healthy telemetry)
3. **Supervised Pump Leakage Classification** (`HistGradientBoostingClassifier` `v1.0.0`)
4. **Explainable AI** (`SHAP TreeExplainer` feature attributions)
5. **Transparent Business Risk Prioritization** (`0–100` business urgency index combining condition, anomalies, asset criticality, and open alert/work-order pressure)
6. **Closed-Loop Maintenance Operations & Controlled ML Governance** (work orders, immutable technician logs, explicit verified maintenance outcomes, and Admin-gated model promotion/rollback)

### Technology Stack

| Layer | Technologies Used |
|---|---|
| **Frontend SPA** | React, Vite (`v7.3.8`), Tailwind CSS, Recharts (`vendor-recharts` chunk), Axios, React Router, `lucide-react`, route-level `React.lazy` + `Suspense` |
| **Backend API & WS** | Python 3.12, Flask (Blueprint -> Service -> Model architecture), SQLAlchemy, Flask-Migrate (Alembic), Flask-JWT-Extended, Flask-CORS, `flask-sock` + `simple-websocket`, Gunicorn (`1` worker, `8` `gthread` threads) |
| **Database** | PostgreSQL 16 (`postgres:16-alpine`) in Docker Compose; SQLite supported for isolated local testing |
| **Machine Learning** | Scikit-learn (`HistGradientBoostingClassifier`, `IsolationForest`), Pandas, NumPy, SHAP (`TreeExplainer`), Joblib |
| **Simulator** | Python CLI (`simulator/sensor_simulator.py`) streaming synthetic hydraulic telemetry (`is_simulated=true`) |
| **API Docs** | OpenAPI 3.0.3 (`/api/openapi.json`) + interactive Swagger UI (`/api/docs`) |
| **Deployment** | Docker + Docker Compose (`aegis-postgres`, `aegis-backend`, `aegis-frontend` Nginx reverse proxy with WebSocket support & dynamic Docker DNS `127.0.0.11`) |

---

## 2. System Architecture & Data Flow

```text
[Sensor Simulator / Telemetry]
        │  POST /api/sensors/ingest (ADMIN + Idempotency-Key)
        ▼
[Sensor & Threshold Validation] ──► Checks active per-asset or asset-type rules
        │                           Flags UNCONFIGURED sensors or WARN/CRIT breaches
        │                           Broadcasts `sensor.ingested` & `alert.created` over /api/ws
        ▼
[Prediction Orchestrator]  (POST /api/predictions/run/:asset_id)
        ├── Aggregates recent SensorReading rows -> 119 stats -> selects 55 features (features-v1.0-55sel)
        ├── Layer 1 Validation: checks min history, NaN/Inf, physical bounds, staleness (<= 3600s default)
        ├── Layer 2 Isolation Forest: scores 26 pump-circuit features -> anomaly_score + is_anomaly
        ├── Supervised HistGradientBoosting (v1.0.0): class 0/1/2 + uncalibrated class_probabilities
        ├── SHAP TreeExplainer: per-prediction log-odds contributions + diagnostic text
        └── Heuristic Health Index (0–100) + auto Alert escalation -> broadcasts `prediction.generated`
        ▼
[Business Risk Prioritizer] (GET /api/assets/prioritized)
        └── Combines condition_risk (0–45) + anomaly_risk (0–20) + criticality (5–20) + maintenance history (0–15)
        ▼
[Work Order Dispatch & Field Execution] (/api/work-orders*)
        └── OPEN -> ASSIGNED -> IN_PROGRESS <-> ON_HOLD -> COMPLETED / CANCELLED + immutable MaintenanceLog
        ▼
[Controlled ML Retraining & Governance] (/api/ml/*)
        └── Explicit MaintenanceOutcome verification -> group-split retraining -> Admin approve/reject/rollback
```

---

## 3. Database Schema (12 Tables & Migration Chain)

AEGIS manages **12 SQLAlchemy tables** in PostgreSQL 16 via Alembic (head revision `748d057a13b1`):

1. **`users`**: `id`, `name`, `email` (unique), `password_hash` (PBKDF2 via Werkzeug), `role` (`ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN`), `created_at`.
2. **`assets`**: `id`, `asset_code` (unique, uppercase), `name`, `asset_type` (e.g. `HYDRAULIC_PUMP`, `CENTRIFUGAL_PUMP`), `location`, `manufacturer`, `model`, `installation_date`, `criticality` (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), `status` (`OPERATIONAL`, `WARNING`, `CRITICAL`, `UNDER_MAINTENANCE`, `DECOMMISSIONED`), `created_at`.
3. **`sensor_readings`**: `id`, `asset_id` (FK), `sensor_type`, `value`, `unit`, `timestamp` (UTC), `source`, `ingestion_id`, `is_simulated` (`SIMULATED` vs `LIVE_TELEMETRY` tracking). Unique `(asset_id, sensor_type, ingestion_id)` prevents duplicate ingestion (`409`).
4. **`predictions`**: `id`, `asset_id` (FK), `predicted_class` (`0`, `1`, `2`), `predicted_condition` (`NO_LEAKAGE`, `WEAK_LEAKAGE`, `SEVERE_LEAKAGE`), `class_probabilities` (JSON), `health_score` (heuristic `0–100`), `model_version`, `top_features` (JSON SHAP drivers), `explanation` (diagnostic summary), `is_anomaly`, `anomaly_score`, `anomaly_type`, `data_validity_status`, `contains_simulated_readings`, `created_at`.
5. **`alerts`**: `id`, `asset_id` (FK), `alert_type` (e.g. `THRESHOLD_TS1`, `THRESHOLD_CONFIG_MISSING_*`, `ML_SENSOR_ANOMALY`, `ML_SEVERE_PUMP_LEAKAGE`), `severity` (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), `description`, `status` (`OPEN`, `ACKNOWLEDGED`, `RESOLVED`), `created_at`. Deduplicates active `OPEN`/`ACKNOWLEDGED` alerts by asset and type.
6. **`work_orders`**: `id`, `asset_id` (FK), `alert_id` (nullable FK), `assigned_to` (FK -> `users`), `created_by` (FK -> `users`), `title`, `priority` (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), `status` (`OPEN`, `ASSIGNED`, `IN_PROGRESS`, `ON_HOLD`, `COMPLETED`, `CANCELLED`), `description`, `due_date`, `version` (optimistic locking + SQL `FOR UPDATE`), `created_at`, `completed_at`. Prevents duplicate active work orders linked to the same active alert (`409`).
7. **`maintenance_logs`**: `id`, `work_order_id` (FK), `technician_id` (FK), `action_type`, `repair_action`, `previous_status`, `new_status`, `notes`, `completion_summary`, `created_at`. Append-only and immutable.
8. **`sensor_thresholds`**: `id`, `asset_id` (nullable FK), `asset_type`, `scope_key` (unique), `sensor_type`, `unit`, `min_value`, `max_value`, `warning_threshold`, `critical_threshold`, `comparison_mode` (`ABOVE` / `BELOW`), `enabled`, `is_demo_default`, `config_source`, `notes`, `updated_by` (FK), `updated_at`.
9. **`sensor_threshold_audits`**: `id`, `threshold_id` (FK), `asset_id`, `asset_type`, `sensor_type`, `action` (`CREATED`, `UPDATED`, `ACTIVATED`, `DEACTIVATED`, `SEEDED_DEMO`), `previous_values` (JSON), `new_values` (JSON), `changed_by` (FK), `reason`, `created_at`.
10. **`maintenance_outcomes`**: `id`, `work_order_id` (unique FK), `asset_id` (FK), `verified_by` (FK), `outcome_category` (`CONFIRMED_FAILURE`, `CONFIRMED_NO_FAILURE`, `INCONCLUSIVE`, `CORRECTIVE_ACTION_PERFORMED`, `PREVENTIVE_MAINTENANCE`), `verified_failure_class` (`0`, `1`, `2`, nullable), `eligible_for_training`, `contains_simulated_telemetry`, `data_quality_passed`, `telemetry_feature_snapshot` (JSON), `notes`, `verified_at`.
11. **`ml_training_runs`**: `id`, `run_uid`, `status` (`INSUFFICIENT_DATA`, `REJECTED_VALIDATION`, `COMPLETED_CANDIDATE`, `FAILED`), `base_model_version`, `candidate_model_version`, `dataset_version`, `feature_version`, `split_strategy`, `verified_outcomes_total`, `eligible_outcomes_used`, `includes_simulated_data`, `baseline_metrics` (JSON), `candidate_metrics` (JSON), `comparison_summary` (JSON), `triggered_by` (FK), `created_at`, `completed_at`.
12. **`ml_model_versions`**: `id`, `version` (unique, e.g. `v1.0.0`), `model_type`, `dataset_version`, `feature_version`, `status` (`ACTIVE`, `CANDIDATE`, `REJECTED`, `ARCHIVED`), `is_active`, `artifact_dir`, `evaluation_metrics` (JSON), `confusion_matrix` (JSON), `approval_notes`, `approved_by` (FK), `created_at`, `approved_at`.

---

## 4. Machine Learning, Explainable AI & Risk Formulas

### Dataset & Anti-Leakage Split
- **Source:** Official UCI *Condition Monitoring of Hydraulic Systems* dataset (Dataset 447).
- **Scale:** `2,205` hydraulic test cycles, `17` physical sensor channels (`PS1`–`PS6`, `EPS1`, `FS1`–`FS2`, `TS1`–`TS4`, `VS1`, `CE`, `CP`, `SE`), `119` engineered features (`7` cycle summary statistics: `mean`, `std`, `min`, `max`, `rms`, `range`, `cv`), grouped into `194` contiguous operating-condition blocks (`block_id`).
- **Target (`internal_pump_leakage`):** `0` = No Leakage (Healthy), `1` = Weak Leakage, `2` = Severe Leakage.
- **Zero Data Leakage Split:** `StratifiedGroupKFold` grouped by `block_id` produced `1,762` training rows (`167` blocks) and `443` untouched test rows (`27` blocks) with **0 overlapping blocks** and **0 overlapping cycles**. `stable_flag` is excluded from model features and kept strictly for subgroup audit evaluation.

### Production Classifier (`v1.0.0`: `HistGradientBoostingClassifier`)
- **Feature Set:** `55` selected features (`features-v1.0-55sel`).
- **Verified Held-Out Test Performance (`metrics.json`):**
  - Overall Test Accuracy: **`97.97%`** (`0.9797`), Macro F1: **`0.9708`**, Severe Leakage Recall: **`0.92`** (`9` errors out of `443` cycles; `8` severe-leakage false negatives, `0` warm-up misclassifications).
  - Steady-State Subgroup (`stable_flag = 0`, `220` rows): Accuracy **`95.91%`**, Macro F1 **`0.9634`**.

### SHAP Explanations (`ml/explain.py`)
- Uses `shap.TreeExplainer` on the actual trained `HistGradientBoostingClassifier`.
- Returns positive and negative **log-odds contributions** for the predicted class, exact feature values, directional impact (supports vs opposes predicted class), and human-readable diagnostic summaries.
- Explicitly states **correlation/attribution only — not causal proof**.

### Isolation Forest Anomaly Detection (`ml/anomaly.py`)
- Two strict layers:
  1. **Layer 1 (`validate_sensor_payload`):** Checks history count, rejects booleans/`NaN`/`Inf`, validates physical transducer limits, and checks timestamp staleness (`STALE_DATA` if older than `3600s` in backend prediction config / `300s` default in standalone module). Short-circuits before ML if invalid (`validation_passed=False`).
  2. **Layer 2 (`detect_anomaly`):** `RobustScaler` + `IsolationForest(n_estimators=200, contamination=0.05)` fit **only on `978` healthy training cycles (`internal_pump_leakage == 0`)** across `26` pump-circuit features (`SE`, `FS1`, `EPS1`, `PS1`–`PS3`, `VS1`). Outputs `anomaly_score`, `raw_decision_score`, `is_anomaly`, and MAD-ranked `affected_sensors`.
- **Important governance rule:** Anomaly does not automatically mean mechanical failure.

### Exact Backend Scoring Formulas
- **Heuristic Health Index (`0–100` in `prediction_service.py`):**
  - Let $p_1, p_2$ be predicted probabilities for Weak (`1`) and Severe (`2`) leakage.
  - $\text{severity\_index} = \min(1.0, \max(0.0, 0.5\,p_1 + 1.0\,p_2))$
  - $\text{anomaly\_penalty} = 0.15 \times \text{anomaly\_score}$ (only if `validation_passed` and `is_anomaly`), else $0$
  - $\text{health\_score} = \text{clamp}_{[0, 100]}\big(100 \times (1 - \text{severity\_index}) \times (1 - \text{anomaly\_penalty})\big)$
  - *Clearly labelled as an uncalibrated heuristic index — not a calibrated failure probability and not RUL.*
- **Business Risk Prioritization (`0–100` in `asset_service.py`):**
  - **Condition Risk (`0–45`):** From latest prediction (`0 -> 5`, `1 -> 25`, `2 -> 45`) or asset status fallback (`OPERATIONAL=10`, `UNDER_MAINTENANCE=20`, `WARNING=25`, `CRITICAL=45`, `DECOMMISSIONED=0`).
  - **Anomaly Risk (`0–20`):** `(20 if is_anomaly else 10) * anomaly_score` (`0` if unscored).
  - **Asset Criticality (`5–20`):** `LOW=5`, `MEDIUM=10`, `HIGH=15`, `CRITICAL=20`.
  - **Maintenance History Risk (`0–15`):** $\min(9, 3 \times \text{open\_alerts}) + (4\text{ if open\_work\_orders} > 0) + (2\text{ if open\_alerts} > 0\text{ and logs} == 0) - (2\text{ credit if recent completed WO in 14d and 0 open alerts})$.
  - **Tiers:** `CRITICAL >= 75`, `HIGH >= 50`, `MEDIUM >= 25`, `LOW < 25`.

---

## 5. Role-Based Access Control (RBAC) Matrix

Security is enforced server-side on every REST endpoint (`@role_required`) and WebSocket stream (`/api/ws`), alongside frontend route guards (`ProtectedRoute`).

### Three Roles & Landing Pages

| Role | Login Card | Default Landing Route | Sidebar Sections Visible |
|---|---|---|---|
| **`ADMIN`** | **Admin** | `/dashboard` | Overview & Assets (`Dashboard`, `Assets`, `Sensor Monitoring`), Predictive Intelligence (`Risk Prioritization`, `AI Insights`, `Model Retraining`), Maintenance Operations (`Alerts`, `Work Orders`), Administration (`Sensor Thresholds`, `Audit History`, `User Management`) |
| **`MAINTENANCE_MANAGER`** | **Manager** | `/dashboard` | Overview & Assets (`Dashboard`, `Assets`, `Sensor Monitoring`), Predictive Intelligence (`Risk Prioritization`, `AI Insights`, `Model Retraining`), Maintenance Operations (`Alerts`, `Work Orders`) |
| **`TECHNICIAN`** | **Technician** | `/work-orders` | Overview & Assets (`Dashboard`, `Assets`, `Sensor Monitoring`), Maintenance Operations (`My Work Orders`) |

### Permission Matrix Across Features

| Capability | `ADMIN` | `MAINTENANCE_MANAGER` | `TECHNICIAN` |
|---|:---:|:---:|:---:|
| View Dashboard, Assets, Asset Detail, Sensor Monitoring | Yes | Yes | Yes |
| Register, Edit, Delete Assets (`/api/assets`) | **Yes** | No | No |
| Ingest Sensor Telemetry (`POST /api/sensors/ingest`) | **Yes** | No | No |
| View Risk Prioritization & AI/SHAP Insights | Yes | Yes | View-only predictions via asset APIs; `/prioritization` & `/ai-insights` restricted |
| Trigger ML Prediction (`POST /api/predictions/run/:id`) | **Yes** | **Yes** | No (`403`) |
| View & Acknowledge/Resolve Alerts (`/api/alerts*`) | **Yes** | **Yes** | `/alerts` page & PATCH restricted |
| Create, Assign, Reassign, Prioritize, Cancel Work Orders | **Yes** | **Yes** | No (`403`) |
| View Work Orders | All | All | **Assigned to self only** |
| Start/Hold/Complete Work Orders & Add Repair Logs | All | All | **Assigned to self only** (must be `ASSIGNED` / `IN_PROGRESS` / `ON_HOLD`) |
| Configure/Toggle Sensor Thresholds & View Audit Trail | **Yes** | No (`403`) | No (`403`) |
| Provision Users (`/api/auth/register` non-tech, `/api/users`) | **Yes** | List users only (`GET /api/users`) | No (`403`) |
| Verify Maintenance Outcomes & Trigger Retraining | **Yes** | **Yes** | No (`403`) |
| Approve, Reject, Rollback Candidate ML Models | **Yes** | No (`403`) | No (`403`) |
| WebSocket Channels (`/api/ws`) | All 5 (`sensors`, `predictions`, `alerts`, `work_orders`, `models`) | All 5 | `sensors`, `predictions`, and **own assigned** `work_orders` only |

---

## 6. Page-by-Page Breakdown (How Every Screen Works)

### Public Authentication Pages

#### 1. Login Page (`/login` — `LoginPage.jsx`)
- **Role Selection:** 3 role cards (**Admin**, **Manager**, **Technician**). The selected role is sent as `expected_role` to `POST /api/auth/login`. The backend checks credentials against PostgreSQL **and rejects role mismatches** (`403`), preventing users from impersonating another role via UI selection.
- **Controls:** Email input, Password input with show/hide toggle, **Keep me signed in on this device (7 days)** (`localStorage` when checked, `sessionStorage` when unchecked), and Sign In submit button.
- **Redirect:** Sends `ADMIN` & `MAINTENANCE_MANAGER` to `/dashboard`, and `TECHNICIAN` to `/work-orders`.

#### 2. Registration Page (`/register` — `RegisterPage.jsx`)
- **Behavior:** Self-registration creates **`TECHNICIAN` accounts only** (`POST /api/auth/register`). Privilege escalation attempts to register `ADMIN` or `MAINTENANCE_MANAGER` publicly are blocked by the backend (`403`).

---

### Core Layout Shell (`Layout.jsx`)
- **Left Sidebar:** Role-filtered navigation links, AEGIS branding, tagline, user profile card (`name`, `email`, role badge), and **Sign out** button.
- **Top Bar:** Dynamic page title + breadcrumb, **`Live Sync`** WebSocket status pill (green when connected to `/api/ws`), **`API Connected`** indicator (`/api/health`), and toast notification stack for real-time incoming events (deduplicated by `event_id`).

---

### Overview & Asset Pages (All Authenticated Roles)

#### 3. Dashboard (`/dashboard` — `DashboardPage.jsx`)
- **Role Banner & Quick Actions:** Shows a role-tailored workspace banner (e.g., `Administrator Governance Workspace` with quick links to Users/Assets/Thresholds/Audit History, `Maintenance Manager Operations Workspace` with links to Risk Ranking/AI Insights/Alerts/Work Orders, or Technician view).
- **6 Fleet KPI Cards:** `Total Assets`, `Healthy Assets`, `At-Risk Assets`, `Critical Assets`, `Open Alerts` (with critical unacknowledged count), `Active Work Orders` (`OPEN`/`ASSIGNED`/`IN_PROGRESS`/`ON_HOLD`).
- **Asset Health & Leakage Condition Distribution:** Segmented bar & counts for `No Leakage (Healthy)`, `Weak Leakage`, `Severe Leakage`, and `Unscored`.
- **Risk Prioritization Overview & Active Open Alerts:** Top ranked pumps (`business_risk_score`, `ML condition`, `health index`) beside active alert cards + recent maintenance work orders.
- **Real-Time Sync:** Automatically refreshes on `sensor.ingested`, `prediction.generated`, `alert.created`, `alert.updated`, `work_order.*`, and `maintenance_log.recorded`.

#### 4. Assets (`/assets` — `AssetsPage.jsx`)
- **List & Filters:** Search/filter assets by status (`OPERATIONAL`, `WARNING`, `CRITICAL`, `UNDER_MAINTENANCE`, `DECOMMISSIONED`), criticality, and asset type. Clicking any asset opens `/assets/:id`.
- **Admin Controls (`ADMIN` only):** `+ Register Asset` modal (`POST /api/assets` with unique uppercase `asset_code`), inline **Edit** (`PUT /api/assets/:id`), and **Delete** confirmation (`DELETE /api/assets/:id`). Managers and Technicians see read-only fleet details.

#### 5. Asset Detail (`/assets/:id` — `AssetDetailPage.jsx`)
Organized into **8 structured diagnostic sections** for one specific asset:
1. **Asset Overview:** Asset code, location, manufacturer, model, installation date, criticality, operational status.
2. **Current Health Status:** Latest heuristic health index (`0–100`), telemetry provenance (`SIMULATED` vs `LIVE_TELEMETRY` badges), and `Run AI Diagnostic` button (`POST /api/predictions/run/:id` — visible to `ADMIN` and `MAINTENANCE_MANAGER`).
3. **Latest Sensor Readings & Channel Trend:** Interactive sensor tiles (`PS1`–`PS6`, `EPS1`, `FS1`–`FS2`, `TS1`–`TS4`, `VS1`, `CE`, `CP`, `SE`); clicking a sensor plots its historical Recharts line chart. Also renders missing-threshold (`UNCONFIGURED`) indicators.
4. **AI Prediction (Internal Pump Leakage):** Predicted class (`NO_LEAKAGE`, `WEAK_LEAKAGE`, `SEVERE_LEAKAGE`), class probability bars, and model version (`v1.0.0`).
5. **Anomaly Detection:** Isolation Forest status (`NORMAL` vs `ML_BEHAVIORAL_ANOMALY`), normalized anomaly score, and affected sensors.
6. **SHAP-Based Explanation:** Top contributing features with log-odds impact bars and human-readable diagnostic summary.
7. **Alert History:** All alerts linked to this asset (and quick link to create a work order for `ADMIN`/`MAINTENANCE_MANAGER`).
8. **Maintenance History & Prediction Log:** Past predictions and work orders associated with the asset.

#### 6. Sensor Monitoring (`/sensors` — `SensorsPage.jsx`)
- **Asset & Channel Selector:** Pick an asset and inspect live telemetry readings (`GET /api/sensors/:id/latest` & `/api/sensors/:id`), Recharts channel time-series plot, simulated vs live origin badges, and recent raw reading table.
- **Manual Ingestion Form (`ADMIN` only):** Lets an Admin submit single sensor readings (`POST /api/sensors/ingest` with `Idempotency-Key`), immediately triggering threshold evaluation, alert generation/deduplication, and a live `sensor.ingested` WebSocket broadcast.

---

### Predictive Intelligence Pages (`ADMIN` & `MAINTENANCE_MANAGER` Only)

#### 7. Risk Prioritization (`/prioritization` — `PrioritizationPage.jsx`)
- **Transparent Ranking Formula Banner:** Displays the exact 4-component `0–100` scoring breakdown (`condition_risk + anomaly_risk + criticality_risk + maintenance_history_risk`).
- **Ranked Table:** Lists all assets sorted from `#1` highest risk down, showing `Priority Tier`, `Business Risk Score`, `ML Condition`, `Anomaly Status`, `Asset Criticality`, `Health Index`, and an explicit **Explanation of Ranking** column detailing exact points from each component.
- **Live Updates:** Refreshes automatically when predictions, alerts, or work orders change.

#### 8. AI Insights (`/ai-insights` — `AiInsightsPage.jsx`)
- **Asset Selector & Trigger:** Choose any asset and click **Run AI Prediction** (`POST /api/predictions/run/:id`), handling insufficient-history and stale-data (`422`) states cleanly with an optional stale-override flag where permitted.
- **Model Probabilities vs. Business Risk Card:** Displays uncalibrated class probabilities (`No Leakage`, `Weak Leakage`, `Severe Leakage`), heuristic health index (`"Heuristic index (not calibrated)"`), Isolation Forest anomaly status/score, and governance disclaimers (no RUL, no causal claim).
- **SHAP Visual Attribution:** Horizontal Recharts bar chart showing **Teal bars** (features supporting the predicted class) vs **Red bars** (features opposing it), paired with a **Diagnostic Breakdown** card and an exact table of **Top Contributing Sensor Features** (`TreeExplainer` log-odds values).

#### 9. Model Retraining & Governance (`/model-ops` — `ModelGovernancePage.jsx`)
Contains **4 top KPI cards** (`Active Production Model`, `Eligible Outcomes (Non-Sim)`, `Eligible (Incl. Simulated)`, `Training Runs`) and **3 workflow tabs**:
- **Tab 1 — `1. Verified Maintenance Outcomes`:**
  - Lists completed work orders awaiting outcome review plus previously verified outcomes (`GET /api/ml/outcomes`).
  - **Verify Outcome Modal (`ADMIN` / `MAINTENANCE_MANAGER`):** Explicitly classifies a `COMPLETED` work order as `CONFIRMED_FAILURE` (requires class `0`/`1`/`2`), `CONFIRMED_NO_FAILURE` (`Class 0`), `CORRECTIVE_ACTION_PERFORMED`, `INCONCLUSIVE`, or `PREVENTIVE_MAINTENANCE`. Automatically snapshots telemetry features and checks whether telemetry was `SIMULATED` and data quality passed.
- **Tab 2 — `2. Retraining & Readiness`:**
  - Shows a readiness guard banner: requires **at least 6 eligible verified outcomes across at least 2 leakage classes** (`ml/retrain.py`).
  - Optional checkbox: *Include eligible outcomes from SIMULATED telemetry* (clearly flagged in run metadata; unchecked by default).
  - Clicking **Run Controlled Retraining** (`POST /api/ml/retrain`) logs an `INSUFFICIENT_DATA` audited run if criteria aren't met, OR trains a candidate `HistGradientBoostingClassifier` using operating-condition-grouped splitting (`GroupKFold` / `StratifiedGroupKFold`) without touching active `v1.0.0`.
  - Displays the **Retraining Run History** table (`run_uid`, dataset version/hash, split strategy, outcome counts, status).
- **Tab 3 — `3. Model Comparison, Approval & Rollback`:**
  - Displays the **Model Version Registry** table and side-by-side **Held-Out Evaluation Comparison** (Accuracy, Macro F1, Severe Leakage Recall, and 3x3 Confusion Matrices for Active Baseline vs Candidate).
  - **`ADMIN`-only Actions:** **Approve & Promote** (`POST /api/ml/models/:version/approve`), **Reject** (`POST /api/ml/models/:version/reject`), or **Rollback** (`POST /api/ml/models/:version/rollback`) with mandatory audit notes.

---

### Maintenance Operations Pages

#### 10. Alerts (`/alerts` — `AlertsPage.jsx` — `ADMIN` & `MAINTENANCE_MANAGER`)
- **4 KPI Cards:** `Open Alerts`, `Active Critical`, `Acknowledged`, `Resolved`.
- **Filters & Sorting:** Filter by Status (`OPEN`, `ACKNOWLEDGED`, `RESOLVED`) and Severity (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`), and sort by newest or severity.
- **Action Controls:** Each row shows Severity badge, Asset link, parsed Alert Type & Description, Recommended Action, Status, Timestamp, **Acknowledge** / **Resolve** buttons (`PATCH /api/alerts/:id`), and **Create Work Order** shortcut (navigates to `/work-orders` pre-linked to that alert/asset).

#### 11. Work Orders (`/work-orders` — `WorkOrdersPage.jsx` — All Roles, Scoped by RBAC)
- **Role Behavior:** `ADMIN` and `MAINTENANCE_MANAGER` see all work orders and can click **+ Create Work Order** (`POST /api/work-orders` from an asset or open alert, selecting Priority, Assignee Technician, Due Date, Title, Description). `TECHNICIAN` sees **"My Work Orders"** filtered strictly by the backend to work orders assigned to them.
- **View Modes & Filters:** Toggle between **Table View** and **Card View**; filter by Status, Priority, Asset, or Assigned Technician.

#### 12. Work Order Detail (`/work-orders/:id` — `WorkOrderDetailPage.jsx` — All Roles, Ownership Enforced)
- **Header & Lifecycle Stepper:** Visualizes the 6-state workflow (`OPEN -> ASSIGNED -> IN_PROGRESS <-> ON_HOLD -> COMPLETED / CANCELLED`) with optimistic concurrency (`version` field) preventing stale overwrites (`409`).
- **Role-Specific Actions:**
  - `ADMIN` / `MAINTENANCE_MANAGER`: Reassign technician, change priority/due date, transition status, cancel work order (with confirmation modal), or add notes.
  - `TECHNICIAN` (assigned technician only; another technician gets `403`): **Start Work** (`IN_PROGRESS`), **Put On Hold** (`ON_HOLD`), **Complete Work Order** (`COMPLETED` — requires `completion_summary`), and **Add Repair Note** (`POST /api/work-orders/:id/logs`).
- **Linked Context & Immutable Timeline:** Shows linked Asset & Alert cards plus the chronological **Maintenance Activity Timeline** (`action_type`, status transition badges, technician name, repair action, notes, UTC timestamps).

---

### Administration Pages (`ADMIN` Only)

#### 13. Sensor Thresholds & Audit History (`/thresholds` and `/thresholds?tab=audits` — `ThresholdsPage.jsx`)
Three dedicated tabs inside `ThresholdsPage.jsx`:
- **Tab 1 — Threshold Rules:** View, search, create (`+ New Threshold`), edit, **Activate / Deactivate** rules (`per-asset` overrides take precedence over `asset-type` defaults). Validates `min_value < max_value` and `warning` vs `critical` direction consistency (`ABOVE` vs `BELOW`). Includes **Load UCI Demo Defaults** button (`POST /api/thresholds/demo-defaults`) marked `SEEDED DEMO` (`UCI_DATASET_447_DEMO`).
- **Tab 2 — Asset Coverage & Missing Rules:** Select any asset to inspect effective thresholds across all 17 hydraulic channels; sensors with no active rule are explicitly highlighted as **`UNCONFIGURED`** (never silently treated as normal).
- **Tab 3 — Change Audit History (`/thresholds?tab=audits`):** Immutable log (`GET /api/thresholds/audits`) filtering by sensor type and showing `CREATED`, `UPDATED`, `ACTIVATED`, `DEACTIVATED`, and `SEEDED DEMO` diffs (`previous_values -> new_values`), actor name, reason, and timestamp.

#### 14. User Management (`/users` — `UsersPage.jsx`)
- **Directory:** Lists all registered users (`GET /api/users`) with Role badges and creation timestamps.
- **`+ Provision User` Modal (`ADMIN` only):** Creates new `ADMIN`, `MAINTENANCE_MANAGER`, or `TECHNICIAN` accounts via `POST /api/auth/register` (using Admin JWT authorization).

---

## 7. Real-Time WebSockets (`/api/ws`) & Industrial Simulator

### Live WebSocket Stream
- **Endpoint:** `ws://localhost:5173/api/ws?token=<JWT>` (proxied through Nginx with `Upgrade` headers and `3600s` read timeout).
- **Security:** Rejects missing, invalid, or expired JWTs with WebSocket close code `4401`.
- **RBAC Filtering:** `ADMIN` and `MAINTENANCE_MANAGER` receive `sensors`, `predictions`, `alerts`, `work_orders`, and `models` events. `TECHNICIAN` connections strip `alerts` and `models`, and only receive `work_orders` events targeting work orders assigned to them.
- **Event Types Broadcast (Post-Commit Only):** `sensor.ingested`, `prediction.generated`, `alert.created`, `alert.updated`, `work_order.created`, `work_order.assigned`, `work_order.status_changed`, `maintenance_log.recorded`, `model.retrained`, `model.promoted`, `model.rolled_back`.

### Sensor Simulator (`simulator/sensor_simulator.py`)
- Streams realistic synthetic telemetry (`is_simulated=true`, `telemetry_origin="SIMULATED"`) using UCI baseline means/stds plus per-asset calibration offsets.
- **5 Operating Modes:** `NORMAL`, `DEGRADING` (progressive drift), `ANOMALOUS` (pressure/vibration spikes), `MISSING_DATA` (drops readings), `DELAYED_DATA` (backdated timestamps testing staleness checks).
- **Example Command:**
  ```powershell
  $env:AEGIS_SIM_EMAIL = "admin@aegis.local"
  $env:AEGIS_SIM_PASSWORD = "<your-admin-password>"
  backend\.venv\Scripts\python.exe -m simulator.sensor_simulator `
    --api-url http://localhost:5173/api `
    --cycles 5 --interval 1.5 `
    --asset-mode 1=NORMAL --asset-mode 2=DEGRADING --asset-mode 3=ANOMALOUS
  ```

---

## 8. YouTube Video Showcase Script (Step-by-Step Recording Plan)

Follow this **7-scene (~8–10 minute)** demo order to show every role and every technical highlight cleanly without awkward jumping:

### Scene 1 — Introduction & Architecture Hook (0:00 – 1:00)
- **On Screen:** Open [README.md](file:///d:/nectar%20ai/aegis/README.md) or `/login` (`http://localhost:5173/login`).
- **Talking Points:**
  - Introduce **AEGIS**: an AI-powered predictive maintenance platform for industrial hydraulic pumps built with React + Vite + Tailwind, Flask, PostgreSQL 16, Scikit-learn, SHAP, Isolation Forest, and WebSockets in Docker Compose.
  - Highlight the **3 role-based sign-in cards** (`Admin`, `Manager`, `Technician`) and explain that backend JWT verification rejects any role mismatch (`expected_role` vs PostgreSQL user role).

### Scene 2 — Admin Role: Governance, Thresholds & Live Simulator (1:00 – 3:00)
- **Sign in as Admin (`admin@aegis.local` + Admin card).**
- **Show:**
  1. **Dashboard (`/dashboard`):** Point out `Live Sync` (WebSocket) and `API Connected` pills, 6 fleet KPIs, health distribution bar, and Risk Prioritization table.
  2. **Assets (`/assets`) & User Management (`/users`):** Show asset registration/editing and user provisioning.
  3. **Sensor Thresholds (`/thresholds`):** Show UCI Dataset 447 `SEEDED DEMO` rules, click **Asset Coverage & Missing Rules** to show explicit **`UNCONFIGURED`** warnings, edit/create a per-asset rule, then switch to **Audit History** (`/thresholds?tab=audits`) to show the immutable change diff.
  4. **Sensor Monitoring (`/sensors`) + Simulator:** Run `simulator.sensor_simulator` in a terminal while staying on `/sensors` or `/dashboard` to show real-time toast alerts and live UI updates arriving over WebSockets without refreshing!

### Scene 3 — Maintenance Manager Role: Risk, AI Insights & SHAP Explainability (3:00 – 5:30)
- **Sign out -> Sign in as Manager (`manager@aegis.local` + Manager card).**
- **Show:**
  1. Notice the **Administration** sidebar section disappears automatically (RBAC UI + server enforcement).
  2. **Risk Prioritization (`/prioritization`):** Explain the transparent `0–100` formula (`condition + anomaly + criticality + maintenance history`) and show why `PUMP-HYD-002` ranks `#1`.
  3. **AI Insights (`/ai-insights`):** Select `PUMP-HYD-002`, click **Run AI Prediction**, and walk through:
     - Supervised `HistGradientBoostingClassifier` class (`SEVERE_LEAKAGE`) vs Isolation Forest anomaly score.
     - **SHAP Log-Odds Bar Chart** (Teal supporting vs Red opposing sensor features like `SE_rms`, `FS1_mean`, `PS1_min`).
     - Emphasize engineering rigor: clearly point out `"Heuristic index (not calibrated)"`, SHAP attribution != causation, and no fabricated RUL claims.
  4. **Alerts (`/alerts`) -> Work Order Dispatch:** Acknowledge an alert and click **Create Work Order**, assigning it to **Carlos Reyes (Tech)** (`tech@aegis.local`) with `HIGH` priority.

### Scene 4 — Technician Role: Field Execution & Immutable Logs (5:30 – 7:00)
- **Sign out -> Sign in as Technician (`tech@aegis.local` + Technician card).**
- **Show:**
  1. Lands directly on **My Work Orders** (`/work-orders`), filtered exclusively to assigned tasks (Alerts, AI Insights, Prioritization, and Thresholds are hidden and blocked at the API level).
  2. Open the assigned Work Order (`/work-orders/:id`), click **Start Work** (`IN_PROGRESS`), post a repair note (`POST /api/work-orders/:id/logs`), and click **Complete Work Order** with a completion summary.
  3. Show the **Maintenance Activity Timeline** preserving every status change and technician log immutably.

### Scene 5 — Controlled ML Retraining & Governance (`/model-ops`) (7:00 – 8:30)
- **Switch back to Manager or Admin -> open Model Retraining (`/model-ops`).**
- **Show:**
  1. **Tab 1 (`Verified Maintenance Outcomes`):** Explain why closing a work order does *not* automatically retrain the model — select the completed work order and record a `CONFIRMED_FAILURE` or `CONFIRMED_NO_FAILURE` verification (showing the `SIMULATED` telemetry badge).
  2. **Tab 2 (`Retraining & Readiness`):** Click **Run Controlled Retraining** with fewer than 6 non-simulated outcomes to demonstrate the **`INSUFFICIENT_DATA`** safety gate (protecting production `v1.0.0`).
  3. **Tab 3 (`Model Comparison, Approval & Rollback`):** Show confusion matrices, held-out comparison, and explain **Admin-only** Approve/Reject/Rollback governance.

### Scene 6 — Jupyter Notebook & Swagger OpenAPI (8:30 – 9:30)
- **Show:**
  1. Open [aegis_model_development.ipynb](file:///d:/nectar%20ai/aegis/ml/notebooks/aegis_model_development.ipynb) in VS Code / Jupyter showing all 18 reproducible sections (UCI data loading, `block_id` anti-leakage split, model comparison, confusion matrix, severe-leakage error audit, SHAP summary, and Isolation Forest).
  2. Open `http://localhost:5173/api/docs` in the browser to show the full OpenAPI 3.0.3 Swagger documentation.

---

## 9. Related Documentation & Reference Files

- Running & Docker Guide: [RUN.md](file:///d:/nectar%20ai/aegis/RUN.md)
- Admin & Manager Credentials Guide: [ADMIN_MANAGER_CREDENTIALS.md](file:///d:/nectar%20ai/aegis/ADMIN_MANAGER_CREDENTIALS.md)
- Repository Overview & Diagrams: [README.md](file:///d:/nectar%20ai/aegis/README.md)
- Final Engineering Audit: [final_engineering_audit.md](file:///d:/nectar%20ai/aegis/docs/final_engineering_audit.md)
- ML Training & Evaluation Reports: [training_report.md](file:///d:/nectar%20ai/aegis/ml/reports/training_report.md), [evaluation_report.md](file:///d:/nectar%20ai/aegis/ml/reports/evaluation_report.md), [shap_report.md](file:///d:/nectar%20ai/aegis/ml/reports/shap_report.md), [anomaly_report.md](file:///d:/nectar%20ai/aegis/ml/reports/anomaly_report.md)
