# AEGIS — Intelligent Predictive Maintenance & Asset Reliability Platform

AEGIS is a modular-monolith predictive maintenance platform for industrial pumps and hydraulic systems. It combines real-time sensor ingestion, Admin-controlled threshold governance, Isolation Forest anomaly detection, supervised internal pump leakage classification (`NO_LEAKAGE`, `WEAK_LEAKAGE`, `SEVERE_LEAKAGE`), SHAP feature attribution, alert deduplication, transparent business risk prioritization, and full-lifecycle work-order management.

---

## 1. System Architecture

```mermaid
flowchart LR
    Sim["Sensor Simulator (Python CLI)"] -->|HTTP POST /api/sensors/ingest| API
    UI["React + Vite + Tailwind SPA"] -->|Axios JWT /api/*| Nginx["Nginx Reverse Proxy (:80 / :5173)"]
    Nginx -->|/api/*| API["Flask Modular Monolith (:5000)"]

    subgraph Backend ["AEGIS Flask Backend"]
        API --> Auth["JWT Auth & Server RBAC"]
        API --> Thresh["Threshold & Audit Service"]
        API --> Pred["Prediction Orchestrator"]
        API --> Risk["Business Risk Prioritizer"]
        API --> WO["Work Order & Log Service"]
        API --> Docs["OpenAPI 3.0.3 & Swagger UI (/api/docs)"]
    end

    subgraph ML ["ML Engine (ml/)"]
        Pred --> Prep["Preprocessing Pipelines (v1.0.0)"]
        Pred --> HGB["HistGradientBoosting Classifier"]
        Pred --> SHAP["SHAP TreeExplainer"]
        Pred --> IF["Isolation Forest Anomaly Detector"]
    end

    Backend --> DB[("PostgreSQL 16 / SQLAlchemy + Alembic")]
```

---

## 2. Database Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ work_orders : "creates / assigned_to"
    users ||--o{ maintenance_logs : "authors"
    users ||--o{ sensor_thresholds : "updates"
    users ||--o{ sensor_threshold_audits : "audits"

    assets ||--o{ sensor_readings : "emits"
    assets ||--o{ predictions : "receives"
    assets ||--o{ alerts : "triggers"
    assets ||--o{ work_orders : "targets"
    assets ||--o{ sensor_thresholds : "overrides"

    alerts ||--o{ work_orders : "spawns"
    work_orders ||--o{ maintenance_logs : "records"
    sensor_thresholds ||--o{ sensor_threshold_audits : "tracks"

    users {
        int id PK
        string name
        string email UK
        string password_hash
        string role
        datetime created_at
    }
    assets {
        int id PK
        string asset_code UK
        string name
        string asset_type
        string location
        string criticality
        string status
        datetime created_at
    }
    sensor_readings {
        int id PK
        int asset_id FK
        string sensor_type
        float value
        string unit
        datetime timestamp
        string source
        string ingestion_id
    }
    predictions {
        int id PK
        int asset_id FK
        int predicted_class
        string predicted_condition
        json class_probabilities
        float health_score
        string model_version
        json top_features
        text explanation
        bool is_anomaly
        float anomaly_score
        string anomaly_type
        string data_validity_status
    }
    alerts {
        int id PK
        int asset_id FK
        string alert_type
        string severity
        text description
        string status
        datetime created_at
    }
    work_orders {
        int id PK
        int asset_id FK
        int alert_id FK
        int assigned_to FK
        int created_by FK
        string title
        string priority
        string status
        text description
        datetime due_date
        int version
        datetime completed_at
    }
    maintenance_logs {
        int id PK
        int work_order_id FK
        int technician_id FK
        string action_type
        string repair_action
        string previous_status
        string new_status
        text notes
        text completion_summary
        datetime created_at
    }
    sensor_thresholds {
        int id PK
        int asset_id FK
        string asset_type
        string scope_key UK
        string sensor_type
        string unit
        float min_value
        float max_value
        float warning_threshold
        float critical_threshold
        string comparison_mode
        bool enabled
        bool is_demo_default
        int updated_by FK
    }
    sensor_threshold_audits {
        int id PK
        int threshold_id FK
        string scope_type
        int asset_id
        string asset_type
        string sensor_type
        string action
        json previous_values
        json new_values
        int changed_by FK
        text reason
    }
```

---

## 3. Technology Stack & Role Matrix

- **Frontend:** React 18, Vite 7 (route-level `React.lazy` + `Suspense`), Tailwind CSS, React Router v7, Axios, Recharts, Lucide React
- **Backend:** Python, Flask, Flask-SQLAlchemy, Flask-Migrate (Alembic), Flask-JWT-Extended, Flask-CORS, Gunicorn
- **Database:** PostgreSQL 16 (Docker/Production) · SQLite (isolated local dev/test fallback)
- **ML & XAI:** Scikit-learn, Pandas, NumPy, Joblib, SHAP (`TreeExplainer`), Isolation Forest
- **Documentation & Testing:** OpenAPI 3.0.3 (`/api/openapi.json`), Swagger UI (`/api/docs`), Pytest, Chrome CDP E2E

### User Roles (Server-Side RBAC)
- **`ADMIN`**: Full access — user provisioning, asset registration/updates/deletion, sensor ingestion, per-asset & asset-type sensor threshold rules/audits, predictions, alerts, and work orders.
- **`MAINTENANCE_MANAGER`**: Monitor fleet health & prioritized risk rankings, run ML/SHAP predictions, acknowledge/resolve alerts, create/assign/reassign/prioritize/cancel work orders, inspect users.
- **`TECHNICIAN`**: View assets, sensor telemetry, alerts, predictions/explanations, and **only self-assigned work orders**; update permitted task statuses (`IN_PROGRESS`, `ON_HOLD`, `COMPLETED`), append immutable repair notes, and complete assigned work orders.

---

## 4. Machine Learning Grounding & Governance

- **Dataset:** Official UCI *Condition Monitoring of Hydraulic Systems* (Dataset ID 447, `2,205` 60-second working cycles, `17` sensor channels, `194` contiguous condition blocks).
- **Leakage-Free Splitting:** `StratifiedGroupKFold` grouped by `block_id` (`1,762` train rows across `167` blocks; `443` held-out test rows across `27` blocks; `0` overlapping blocks or cycles; `stable_flag` excluded from model features).
- **Selected Model (`v1.0.0`, `HistGradientBoostingClassifier`, 55 features):**
  - 5-fold CV OOF macro F1: `0.9895` (`0.9923` severe recall)
  - Held-out Test (`443` rows): Accuracy `0.9797`, Macro F1 `0.9708`, Severe Leakage Recall `0.92`
  - Steady-State Slice (`stable_flag = 0`, `220` rows): Accuracy `0.9591`, Macro F1 `0.9634`
- **Transparency Safeguards:**
  - Simulated telemetry (`simulator*`, `seed*`, `synthetic*`) is explicitly flagged `is_simulated=true` (`telemetry_origin=SIMULATED`) and is never presented as live industrial plant telemetry.
  - Supervised `class_probabilities` and `derived_health_score` (0–100) carry explicit `SCORE_DISCLAIMER` text stating they are **uncalibrated model outputs**, kept separate from `business_risk_score` (`BUSINESS_RISK_INDEX_0_100`). AEGIS makes **no** Remaining Useful Life (RUL) predictions.

---

## 5. Quickstart

### Option A: Docker Compose + PostgreSQL 16 (Recommended for Full Stack)

```bash
cp .env.example .env
# Generate distinct 64-char hex keys and replace placeholders in .env:
python -c "import secrets; print('SECRET_KEY=' + secrets.token_hex(32)); print('JWT_SECRET_KEY=' + secrets.token_hex(32))"

docker compose build
docker compose up -d db backend
docker compose exec backend flask db current
docker compose exec backend flask seed-db
docker compose up -d frontend
```

- Frontend (Nginx + React SPA): `http://localhost:5173`
- Backend API & Health: `http://localhost:5000/api/health`
- Interactive Swagger UI: `http://localhost:5000/api/docs` (or `http://localhost:5173/api/docs`)

### Option B: Local Development (Backend + Frontend)

**Backend:**
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
set FLASK_APP=wsgi.py
flask db upgrade
flask seed-db
flask run --host=0.0.0.0 --port=5000
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev
```

**Run Automated Tests & Build:**
```bash
cd backend && pytest -v
cd ../frontend && npm run build
```

---

## 6. Key Documentation Index

- [Final Submission Readiness Report](file:///d:/nectar ai/aegis/docs/final_submission_readiness_report.md)
- [Final Engineering Audit](file:///d:/nectar ai/aegis/docs/final_engineering_audit.md)
- [Final Demo Data Audit](file:///d:/nectar ai/aegis/docs/final_demo_data_audit.md)
- [Docker & PostgreSQL 16 Runtime Report](file:///d:/nectar ai/aegis/docs/docker_postgres_runtime_report.md)
- [OpenAPI & Swagger Endpoint Checklist](file:///d:/nectar ai/aegis/docs/openapi_report.md)
- [Work Order API Reference](file:///d:/nectar ai/aegis/docs/work_order_api.md) & [Implementation Report](file:///d:/nectar ai/aegis/docs/work_order_implementation_report.md)
- [Sensor Threshold Implementation Report](file:///d:/nectar ai/aegis/docs/sensor_threshold_report.md)
- [Docker Compose & PostgreSQL Setup Report](file:///d:/nectar ai/aegis/docs/docker_postgres_report.md)
- [Browser E2E & Optimization Report](file:///d:/nectar ai/aegis/docs/browser_e2e_report.md)
- [Dataset Exploration Report](file:///d:/nectar ai/aegis/ml/dataset_report.md)
