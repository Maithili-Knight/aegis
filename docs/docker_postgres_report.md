# AEGIS Docker Compose & PostgreSQL 16 Deployment Report

## 1. Architecture & Configuration Changes Delivered

### Docker Build Context & Backend Container ([backend/Dockerfile](file:///d:/nectar ai/aegis/backend/Dockerfile), [docker-entrypoint.sh](file:///d:/nectar ai/aegis/backend/docker-entrypoint.sh), [.dockerignore](file:///d:/nectar ai/aegis/.dockerignore))
- **Fixed ML Package & Model Artifact Access**:
  - Updated `backend` build context in [docker-compose.yml](file:///d:/nectar ai/aegis/docker-compose.yml) to `.` (repository root) using `dockerfile: backend/Dockerfile`.
  - Copies `backend/` to `/app/backend/` and `ml/` (including [ml/\_\_init\_\_.py](file:///d:/nectar ai/aegis/ml/__init__.py), ML modules, `ml/models/model_registry.json`, and `ml/models/v1.0.0/*`) to `/app/ml/`.
  - Added `.dockerignore` to exclude `ml/data/`, `ml/notebooks/`, `ml/reports/`, `.env`, `.venv/`, `frontend/node_modules/`, `frontend/dist/`, and local `*.db` files from Docker images.
  - Set `PYTHONPATH=/app:/app/backend`, `FLASK_APP=wsgi.py`, `AEGIS_ML_MODELS_DIR=/app/ml/models`, and `AEGIS_ML_MODEL_VERSION=v1.0.0`.
- **Runtime Hardening & WSGI Serving**:
  - Added `libgomp1` (OpenMP runtime required by scikit-learn tree models) and `gunicorn>=23.0,<24.0` ([requirements.txt](file:///d:/nectar ai/aegis/backend/requirements.txt)).
  - Configured non-root user `appuser`, CRLF line-ending normalization (`sed -i 's/\r$//'`) on `docker-entrypoint.sh`, and container `HEALTHCHECK` polling `http://127.0.0.1:5000/api/health`.

### PostgreSQL 16 & Compose Orchestration ([docker-compose.yml](file:///d:/nectar ai/aegis/docker-compose.yml), [.env.example](file:///d:/nectar ai/aegis/.env.example))
- **PostgreSQL 16 (`db` service)**: Uses `postgres:16-alpine` with persistent named volume `postgres_data:/var/lib/postgresql/data` and `pg_isready` health check.
- **No Hardcoded Secrets**: Removed default password fallbacks from `docker-compose.yml`; required variables (`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `SECRET_KEY`, `JWT_SECRET_KEY`) load from `.env`.
- **Service Dependencies**: `backend` waits on `db` (`condition: service_healthy`); `frontend` waits on `backend` (`condition: service_healthy`).
- **PostgreSQL-Native Migration Defaults**: Updated boolean server defaults in [sensor_threshold.py](file:///d:/nectar ai/aegis/backend/app/models/sensor_threshold.py) and [1fc9b025d758_add_sensor_thresholds_and_sensor_.py](file:///d:/nectar ai/aegis/backend/migrations/versions/1fc9b025d758_add_sensor_thresholds_and_sensor_.py) to `db.true()` / `db.false()` (`sa.true()` / `sa.false()`).

### Frontend-to-Backend Docker Networking ([frontend/Dockerfile](file:///d:/nectar ai/aegis/frontend/Dockerfile), [frontend/nginx.conf](file:///d:/nectar ai/aegis/frontend/nginx.conf))
- Converted `frontend/Dockerfile` into a multi-stage build (`node:20-alpine` -> `nginx:1.27-alpine`) passing `ARG VITE_API_BASE_URL=/api`.
- Configured `nginx.conf` to serve the SPA (`try_files $uri $uri/ /index.html;`) and reverse-proxy `/api/` -> `http://backend:5000/api/` inside the Docker network, with an Nginx health check.

### Production Secret & Database Enforcement ([config.py](file:///d:/nectar ai/aegis/backend/app/config.py), [cli.py](file:///d:/nectar ai/aegis/backend/app/cli.py))
- `ProductionConfig.validate()` enforces:
  - `SECRET_KEY`, `JWT_SECRET_KEY`, and `DATABASE_URL` must all be non-empty.
  - `SECRET_KEY` and `JWT_SECRET_KEY` must each be >= 32 characters, distinct, have >= 8 unique characters, and must not contain placeholder/default substrings (`change-me`, `dev-only`, `placeholder`, `changeme`, `replace-me`, `replace-with`, `default-secret`, `secret-key`, `aegisdev`, `123456`, `password`).
  - `DATABASE_URL` cannot use SQLite and must start with `postgresql://`, `postgresql+psycopg://`, or `postgresql+psycopg2://`.
- Production CLI seeding (`_seed_password`) enforces >= 12 non-placeholder characters on `SEED_ADMIN_PASSWORD`, `SEED_MANAGER_PASSWORD`, and `SEED_TECHNICIAN_PASSWORD`.

---

## 2. Reproducible Deployment, Migration & Seeding Instructions

Run on a host with **Docker Engine** and **Docker Compose v2**:

```bash
# 1. Create environment configuration from template
cp .env.example .env

# 2. Generate distinct strong secrets for SECRET_KEY and JWT_SECRET_KEY
python -c "import secrets; print('SECRET_KEY=' + secrets.token_hex(32)); print('JWT_SECRET_KEY=' + secrets.token_hex(32))"
# Update SECRET_KEY, JWT_SECRET_KEY, POSTGRES_PASSWORD, and SEED_*_PASSWORD in .env

# 3. Build all container images
docker compose build

# 4. Start PostgreSQL 16 and backend (automatically runs `flask db upgrade` via AUTO_MIGRATE=true)
docker compose up -d db backend

# 5. Explicitly verify migration revision against PostgreSQL
docker compose exec backend flask db upgrade
docker compose exec backend flask db current

# 6. Seed demonstration users, assets, initial telemetry, alerts, work order, and UCI demo thresholds
docker compose exec backend flask seed-db

# 7. Start the frontend Nginx container
docker compose up -d frontend

# 8. Check service health & test ML model loading inside backend container
docker compose ps
docker compose exec backend python -c "from ml.explain import explain_prediction; from ml.anomaly import detect_anomaly; print('ML package & artifacts loaded successfully')"
```

### Container Verification Commands (Post-Startup)
Once running on a Docker host (`http://localhost:5173/api` or `http://localhost:5000/api`):
1. `GET /api/health` -> verify `"database": "connected"`.
2. `POST /api/auth/login` -> obtain Admin JWT token (`admin@aegis.local`).
3. `GET /api/assets` -> verify seeded pumps (`PUMP-HYD-001`..`003`).
4. `POST /api/sensors/ingest` -> ingest a fresh timestamped pump batch (`PS1`, `PS2`, `PS3`, `EPS1`, `FS1`, `VS1`, `SE`).
5. `POST /api/predictions/run/<asset_id>` & `GET /api/predictions/<asset_id>/explanation` -> verify persisted ML prediction, Isolation Forest anomaly score, and SHAP features.
6. `GET /api/alerts`, `GET /api/assets/prioritized`, `POST /api/work-orders` -> verify operational pipeline end-to-end against PostgreSQL.

---

## 3. Actual Local Verification Results

### What Was Executed & Passed
1. **Pytest Suite (`backend\.venv\Scripts\pytest.exe -v`)**:
   - **Result:** **`55 passed` in `59.23s`** (`0` failed, `0` skipped; 1 Flask-SQLAlchemy `get_engine` deprecation warning from `migrations/env.py`).
   - Added [test_production_config.py](file:///d:/nectar ai/aegis/backend/tests/test_production_config.py):
     - `test_production_config_rejects_missing_placeholder_and_weak_secrets`: verified rejection of missing vars, `<32` char JWT keys, placeholder strings, identical `SECRET_KEY == JWT_SECRET_KEY`, and SQLite `DATABASE_URL` in `ProductionConfig.validate()`.
     - `test_alembic_migrations_compile_cleanly_for_postgresql_dialect`: verified offline Alembic compilation (`command.upgrade(cfg, "head", sql=True)`) using `postgresql+psycopg://` dialect produces valid PostgreSQL DDL (`sensor_thresholds`, `sensor_threshold_audits`, `work_orders`, `maintenance_logs`, `DEFAULT true`, `DEFAULT false`).

### Unresolved Issues / Verification Blocked by Local Host Environment
- **Docker Compose & Live PostgreSQL 16 Verification Not Executed Here:**
  - Checked locally: `docker`, `docker compose`, and `psql` are **not installed** on this Windows environment (`C:\Program Files\Docker\Docker\resources\bin\docker.exe` absent, `C:\Program Files\PostgreSQL` absent, `wsl` access denied).
  - Therefore, `docker compose build`, `docker compose up`, live `postgres:16-alpine` container health checks, live PostgreSQL `flask db upgrade`, `flask seed-db`, and live container HTTP API calls could **not** be executed in this environment and are **not claimed as verified against a live PostgreSQL instance**.
  - Execute the commands in Section 2 on a Docker-enabled host to complete live container sign-off.
