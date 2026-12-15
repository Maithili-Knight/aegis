# AEGIS Docker Compose & PostgreSQL 16 Runtime Verification Report

**Verification Date:** 2026-12-12  
**Final Verdict:** **PASS**

---

## 1. Host Environment, Docker & Compose Versions

| Component | Verified Output |
|---|---|
| **Docker Engine** | `Docker version 29.10.1, build c48360f` (`linux x86_64` via Docker Desktop WSL 2 backend) |
| **Docker Compose** | `Docker Compose version v5.8.1` |
| **PostgreSQL Container Image** | `postgres:16-alpine` (`postgres (PostgreSQL) 16.16` on `x86_64-pc-linux-musl`) |
| **Persistent Named Volume** | `aegis_postgres_data` (`local` driver -> mounted at `/var/lib/postgresql/data`) |
| **Local `.env` Hygiene** | Created gitignored `.env` (`git check-ignore -v .env` -> `.gitignore:14:.env`) with distinct 64-char hex `SECRET_KEY` and `JWT_SECRET_KEY`, 40-char URL-safe `POSTGRES_PASSWORD`, and non-placeholder `SEED_*_PASSWORD` values; validated via `docker compose config -q` (`exit 0`). Secrets are never logged or committed. |

---

## 2. Image Build Status & Container Health

### Builds Executed
1. Full uncached build: `docker compose build --no-cache` -> exited `0` (`aegis-frontend` and `aegis-backend` built).
2. Targeted backend rebuilds after live runtime bug fixes ([requirements.txt](file:///d:/nectar ai/aegis/backend/requirements.txt) & [config.py](file:///d:/nectar ai/aegis/backend/app/config.py)): `docker compose build backend` -> exited `0`.

### Container Startup & Health Verification (`docker compose up -d --wait` & `docker compose ps`)
- `aegis-postgres` (`postgres:16-alpine`): **Up (healthy)** (`pg_isready` on `5432`)
- `aegis-backend` (`aegis-backend`): **Up (healthy)** (`Gunicorn 23.0.0`, `gthread`, running as non-root `uid=100(appuser) gid=101(app)`, `/app/backend/docker-entrypoint.sh` health check `/api/health -> 200`, all `7` ML files present under `/app/ml/models/v1.0.0`)
- `aegis-frontend` (`aegis-frontend`): **Up (healthy)** (`Nginx 1.27.5`, serving Vite production SPA and proxying `/api/` -> `http://backend:5000/api/` on host port `5173`)

---

## 3. PostgreSQL Database Connectivity & Alembic Migration Status

- **Flask SQLAlchemy Engine Dialect (`create_app()` in `aegis-backend`):**
  - `DIALECT= postgresql DRIVER= psycopg` (`psycopg-3.3.10`, `SQLAlchemy-2.0.59`, `FLASK_ENV=production`)
- **Alembic Migrations (`Context impl PostgresqlImpl`):**
  - `docker-entrypoint.sh` cleanly applied all 4 revisions against PostgreSQL 16 on initial startup (`<base> -> 1c86f0c9f808 -> 1ec530bff37b -> a295e557bb57 -> 1fc9b025d758`).
  - `docker compose exec -T backend flask db current` -> **`1fc9b025d758 (head)`**
- **Demonstration Seed (`docker compose exec -T backend flask seed-db`):**
  - `{'users': 3, 'assets': 3, 'sensor_readings': 12, 'alerts': 1, 'work_orders': 1, 'maintenance_logs': 1, 'demo_thresholds': 17}`

---

## 4. Live Application & ML Verification Results (Against PostgreSQL 16 + Nginx Proxy)

Executed end-to-end against `http://127.0.0.1:5173` (Nginx SPA + Nginx `/api/` proxy -> Gunicorn -> PostgreSQL 16) and `http://127.0.0.1:5000/api/health`:

| Verification Area | Outcome | Observed Runtime Evidence |
|---|---|---|
| **Nginx SPA, Health & OpenAPI** | **PASS** | `GET /` (`200`), `GET /api/health` via proxy & direct (`200`), `GET /api/docs` (`200` Swagger UI), `GET /api/openapi.json` (`200`, OpenAPI `3.0.3`). |
| **Auth & Server-Side RBAC** | **PASS** | Logged in as all `3` seeded users (`ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN`); `TECHNICIAN` received `403` on `/api/thresholds`, `/api/predictions/run/1`, `/api/assets` (`POST`); `MAINTENANCE_MANAGER` received `403` on `/api/thresholds`. |
| **Assets, Ingestion & Idempotency** | **PASS** | `GET /api/assets` (`3` assets), non-numeric (`400`) & physical-bounds exceedance (`400`) rejected, duplicate `(asset_id, sensor_type, ingestion_id)` rejected (`409 DUPLICATE_SUBMISSION`). |
| **Missing Threshold Config** | **PASS** | Ingesting `PS1=145.0` on unconfigured `PUMP-HYD-003` (`CENTRIFUGAL_PUMP`) returned `unconfigured_count=1`, `threshold_evaluations[0].status="UNCONFIGURED"`, and created missing-config alert. |
| **Thresholds & Audit History** | **PASS** | Created/updated per-asset `VS1` override on `PUMP-HYD-001` (`warn: 1.1 -> 1.15`); verified immutable audit entries (`GET /api/thresholds/audits`, `23` total entries recorded). |
| **ML, SHAP & Isolation Forest** | **PASS** | Ingested simulated `NORMAL` cycles (`PUMP-HYD-001`) and `DEGRADING` cycles (`PUMP-HYD-002`); `POST /api/predictions/run/1` -> `NO_LEAKAGE` (`health=89.03`); `POST /api/predictions/run/2` -> `SEVERE_LEAKAGE` (`health=11.61`, Isolation Forest `anomaly_score=0.7941`, top SHAP contributor `EPS1_max`, `explanation` retrieved). |
| **Alert Deduplication & Prioritization** | **PASS** | Re-running prediction on `PUMP-HYD-002` preserved active alert count (`alerts=9`, duplicate ML alerts suppressed); `GET /api/assets/prioritized` ranked `PUMP-HYD-002` `#1` (`business_risk_score=88.88`). |
| **Work-Order Lifecycle & Logs** | **PASS** | Created `WO #3` from `Alert #8` (`CRITICAL`), confirmed `409` duplicate active-alert guard, assigned technician (`OPEN -> ASSIGNED`), transitioned `IN_PROGRESS -> COMPLETED`, preserved `6` immutable logs. |

---

## 5. PostgreSQL Volume Persistence Verification (`aegis_postgres_data`)

Verified volume mount via `docker inspect aegis-postgres`: `volume aegis_postgres_data -> /var/lib/postgresql/data`.

1. **Controlled Probe Creation:** `POST /api/assets` created `PUMP-PG-PERSIST` (`id=5`).
2. **Application Container Restart (`docker compose restart backend frontend`):** `GET /api/assets/5` succeeded (`200`, `PUMP-PG-PERSIST`).
3. **PostgreSQL Container Restart (`docker compose restart db`):** `GET /api/assets/5` succeeded immediately on the first request after recovery (`200`, `PUMP-PG-PERSIST`) with zero database connection errors.
4. **Controlled Cleanup:** Deleted only probe `PUMP-PG-PERSIST` (`DELETE /api/assets/5 -> 200`, follow-up `GET -> 404`), leaving `aegis_postgres_data` intact with verified PostgreSQL row counts:
   - `users=3`, `assets=3`, `sensor_readings=184`, `predictions=6`, `alerts=9`, `work_orders=3`, `maintenance_logs=11`, `sensor_thresholds=18`.

---

## 6. Failures Caught & Fixes Applied During Verification

1. **Missing `matplotlib` in Backend Image (`MODEL_UNAVAILABLE` on first ML call):**
   - **Cause:** [explain.py](file:///d:/nectar%20ai/aegis/ml/explain.py) imports `matplotlib` at module level for report plotting, but `matplotlib` was absent from [requirements.txt](file:///d:/nectar%20ai/aegis/backend/requirements.txt).
   - **Fix:** Added `matplotlib>=3.8` (`matplotlib-3.11.2` installed in rebuilt `aegis-backend`), restoring live SHAP + `HistGradientBoostingClassifier` inference inside the container.
2. **Stale Pooled Connection After `db` Restart (`psycopg.errors.AdminShutdown` 500 on first request):**
   - **Cause:** After `docker compose restart db`, Gunicorn's existing SQLAlchemy pool attempted to reuse closed TCP sockets before discovering the DB restart.
   - **Fix:** Added `SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 300}` to `ProductionConfig` in [config.py](file:///d:/nectar%20ai/aegis/backend/app/config.py), verified by an error-free immediate `200` response following `docker compose restart db`.
3. **Post-Edit Host Unit Suite (`backend\.venv\Scripts\pytest.exe -p no:cacheprovider -v`):**
   - **Result:** **`57 passed` in `63.34s`** (`0` failed, `0` skipped, `0` warnings).

---

## 7. Remaining Non-Blocking Notes / Limitations

1. **Matplotlib Temp Cache Log Notice:** Non-root `appuser` home `/nonexistent` is not writable, so `matplotlib` logs one startup message falling back to `/tmp/matplotlib-*`; functional impact is none (setting `MPLCONFIGDIR=/tmp/matplotlib` would silence it cleanly).
2. **Docker Socket Sandbox Boundary:** On this Windows host, Docker CLI/named-pipe access (`npipe:////./pipe/docker_engine`) and container loopback calls require running outside the restricted terminal sandbox.
3. **Simulated Telemetry & UCI Scope:** Verification used synthetic telemetry (`is_simulated=true`) generated by AEGIS's simulator rather than live industrial field sensors.
