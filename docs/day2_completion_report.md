# AEGIS – Day 2 Completion & Engineering Audit Report

## 1. Day 2 Executive Summary

Day 2 delivered the end-to-end Predictive Intelligence, Explainable AI (SHAP), Unsupervised Anomaly Detection, Backend ML Orchestration, and Frontend Predictive Analytics UI for AEGIS:

- **Modeling EDA & Feature Audit**: Verified `119` engineered features across `2,205` cycles (`1,762` train / `443` test, `0` overlapping `block_id`s), audited `stable_flag` warm-up skew (`95.50%` of `stable_flag == 1` rows in train are class `0`) and `PS4` zero-inflation (`50.40%`), and recommended `55` non-redundant features (`ml/reports/eda_report.md`, `ml/reports/feature_summary.csv`).
- **Leakage-Free ML Preprocessing Pipeline**: Built `PumpLeakageFeatureSelector` plus separate unscaled tree and train-scaled linear pipelines (`ml/preprocessing_pipeline.py`, `ml/reports/preprocessing_report.md`).
- **Model Training & Comparison (`v1.0.0`)**: Trained and cross-validated `LogisticRegression`, `RandomForestClassifier`, and `HistGradientBoostingClassifier` using `StratifiedGroupKFold(n_splits=5)` strictly on `train.csv`. Selected `HistGradientBoostingClassifier` (`0.9895` 5-fold CV Macro F1, `0.9923` severe leakage recall).
- **Independent Held-Out Audit**: Audited overall (`0.9797` acc, `0.9708` Macro F1, `0.9200` severe recall), steady-state `stable_flag == 0` (`0.9591` acc, `0.9634` Macro F1), and warm-up `stable_flag == 1` (`1.0000` acc) performance plus error localization in `block_id = 70` / `block_id = 2` (`ml/evaluate.py`, `ml/reports/evaluation_report.md`).
- **SHAP Explainability**: Integrated `shap.TreeExplainer` (`shap 0.54.1`) with global importance (`ml/reports/feature_importance.csv`, `ml/reports/shap_summary.png`), per-class waterfall plots (`0`, `1`, `2`), and reusable `explain_prediction()` (`ml/explain.py`).
- **Unsupervised Anomaly Detection**: Separated deterministic Layer-1 telemetry validation (`MISSING_DATA`, `STALE_DATA`, `INVALID_PHYSICAL_RANGE`, `INSUFFICIENT_HISTORY`) from Layer-2 `IsolationForest` trained exclusively on `978` healthy-pump training cycles (`ml/anomaly.py`, `ml/reports/anomaly_report.md`).
- **Backend ML & Alert APIs**: Extended `Prediction` and `Alert` models + Alembic migration, added `/api/predictions/run/<asset_id>`, `/api/predictions/<asset_id>`, `/latest`, `/explanation`, `/api/alerts`, `/api/alerts/<id>`, and `/api/assets/prioritized` with RBAC, duplicate alert prevention, stale/insufficient-data `422` handling, and `503 MODEL_UNAVAILABLE` resilience.
- **React Frontend Predictive UI**: Integrated live fleet intelligence (`DashboardPage`), asset prediction/anomaly/history (`AssetDetailPage`), SHAP diagnostics (`AiInsightsPage`), alert lifecycle management (`AlertsPage`), and transparent risk ranking (`PrioritizationPage`).

---

## 2. Verification & Test Results

| Verification Check | Command / Scope | Observed Result |
| :--- | :--- | :--- |
| **Full Backend + ML + Simulator Pytest Suite** | `backend\.venv\Scripts\pytest.exe -v` | **36 passed, 0 failed in 35.89s** (`test_health`, `test_auth_rbac`, `test_assets`, `test_sensors`, `test_cli_seed`, `test_simulator`, `test_preprocessing_pipeline`, `test_training`, `test_evaluation`, `test_explain`, `test_anomaly`, `test_predictions_alerts`) |
| **Frontend Production Build** | `npm run build` (`frontend/`) | **Passed in 15.36s** (`2084` modules transformed -> `dist/index.html`, CSS `20.38 kB`, JS `734.30 kB`) |
| **Live E2E Vite + Flask Integration Probe** | Vite (`127.0.0.1:5173`) + Flask (`127.0.0.1:5000`) against `aegis_dev.db` | Vite `200`, CORS `ACAO: http://localhost:5173`, `/api/assets/prioritized` `200` (`3` ranked assets), `/api/predictions/1/latest` condition matched `/explanation` (`True`), `TECHNICIAN` `POST /api/predictions/run/1` rejected (`403`), `/api/alerts` `200` (`12` alerts) |
| **Model Artifacts Verified** | `ml/models/model_registry.json` + `ml/models/v1.0.0/` | All `6` `.joblib` bundles + `training_metadata.json` verified on disk and via `test_training.py` |

### Failed Tests
- **0 failed tests** at Day 2 sign-off. *(During development, an initial run of `test_anomaly.py` caught a missing upper-bound check on `SE_rms` in `validate_sensor_payload()`, which was immediately fixed and verified passing.)*

---

## 3. Git Commit History (Verified Milestones)

- `b94202c` — `chore: initialize project config, Docker setup, and Flask skeleton`
- `3fc575f` — `feat(ml): add reproducible UCI hydraulic dataset preprocessing and EDA report`
- `1478da1` — `feat(backend): add database schema, migrations, RBAC auth, assets, sensors, and seed CLI`
- `7e7f4a8` — `feat(simulator): add multi-mode hydraulic pump sensor simulator and tests`
- `d9ed2db` — `feat(frontend): initialize React Vite Tailwind dashboard and API integration`
- `f3687cb` — `feat(ml): add EDA, preprocessing pipeline, training, evaluation, SHAP, and anomaly modules`
- `f8b98e2` — `feat(backend): integrate ML predictions, SHAP explanations, alerts, and risk prioritization APIs`
- `10853a5` — `feat(frontend): integrate predictive health, SHAP insights, alerts, and risk prioritization UI`

*(All sensitive/bulky artifacts—`.env`, `*.db`, `.venv/`, `node_modules/`, `dist/`, and `ml/data/`—remain excluded via `.gitignore`.)*

---

## 4. Unresolved Issues, Limitations & Remaining Work

### Unresolved Environment / Operational Gaps
1. **No Local PostgreSQL / Docker Daemon on Host**: All local runtime tests and live probes executed against SQLite (`aegis_dev.db` and `:memory:` with `PRAGMA foreign_keys=ON`). PostgreSQL 16 compatibility (`psycopg[binary]`, Alembic migrations) must be executed once Docker or a PostgreSQL instance is running.
2. **Container Build Context for `ml/`**: `docker-compose.yml` mounts `./backend` as the build context for `backend`; before running `docker compose up --build`, copy/mount `ml/models` and `ml/` into the backend image or configure `AEGIS_ML_MODELS_DIR` volume mount so containerized Flask can import `ml.*` and load `ml/models/v1.0.0/`.
3. **Model & Data Scope Limitations**:
   - Trained on single-rig 60 s cycle statistics (`27` test blocks); severe leakage recall on unseen block `block_id = 70` highlights sensitivity to superimposed multi-component faults.
   - `derived_health_score` and softmax `class_probabilities` are uncalibrated model outputs (explicitly disclaimed across API and UI).
   - Frontend Vite bundle emits a `> 500 kB` chunk warning due to Recharts (`734.30 kB`).

### Remaining Work (Day 3 & Day 4)
1. **Work Order & Maintenance Log APIs + UI (Day 3)**: Implement `POST/GET/PATCH /api/work-orders` (`MAINTENANCE_MANAGER` creation & technician assignment; `TECHNICIAN` status updates, repair notes in `maintenance_logs`, and completion), replacing the Day 1 preview in `WorkOrdersPage.jsx`.
2. **Admin Sensor Threshold Configuration & Swagger/OpenAPI Docs (Day 3/4)**: Add configurable per-asset sensor thresholds API/UI and interactive Swagger/OpenAPI specification (`/api/docs`).
3. **Docker Compose & PostgreSQL Verification (Day 4)**: Mount `ml/` in `docker-compose.yml`, run `flask init-db` + `flask seed-db` against PostgreSQL 16, and verify full containerized stack.
