# AEGIS Running Procedure

Step-by-step instructions to run **AEGIS** using **Docker Compose + PostgreSQL 16** (recommended) or **Local Development** (Flask + React Vite), plus how to seed demo data, stream synthetic telemetry, and run automated tests.

---

## Option 1: Docker Compose + PostgreSQL 16 (Recommended)

### Prerequisites
- Docker Desktop (Windows/macOS) or Docker Engine + Docker Compose v2 (Linux)
- Ports `5173` (Frontend Nginx), `5000` (Backend Flask API), and `5432` (PostgreSQL 16) available

### 0. Clone the Repository (New Computer)
```bash
git clone https://github.com/Maithili-Knight/aegis.git
cd aegis
```

### 1. Create and Configure `.env`
From the cloned repository root (`aegis/`):

```powershell
# PowerShell (Windows)
Copy-Item .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

Replace every placeholder value in `.env` before starting (`FLASK_ENV=production` rejects placeholder strings, short keys, or matching `SECRET_KEY` and `JWT_SECRET_KEY`):

- Generate distinct random hex keys for `SECRET_KEY` and `JWT_SECRET_KEY`:
  ```bash
  python -c "import secrets; print('SECRET_KEY=' + secrets.token_hex(32)); print('JWT_SECRET_KEY=' + secrets.token_hex(32))"
  ```
- Set a strong URL-safe `POSTGRES_PASSWORD` (and mirror it in `DATABASE_URL` if running local host tools against port `5432`).
- Set strong non-placeholder `SEED_ADMIN_PASSWORD`, `SEED_MANAGER_PASSWORD`, and `SEED_TECHNICIAN_PASSWORD` values (at least 12 characters, without `"change-me"`, `"aegisdev"`, or `"password"`).

> Never commit `.env` to Git (`.gitignore` excludes `.env`).

### 2. Build and Start Services
```powershell
docker compose up -d --build --wait
```

Verify all containers (`aegis-postgres`, `aegis-backend`, `aegis-frontend`) are healthy, Alembic migrations reached head (`748d057a13b1`), and `auto-seed` ran on first boot:

```powershell
docker compose ps
docker compose exec backend flask db current
docker compose logs --tail=25 backend
```

### 3. Automatic & Manual Demonstration Seeding
When `AUTO_SEED=true` (the default in `docker-compose.yml`), a **fresh empty database** automatically populates all 3 role accounts, 3 pumps (`PUMP-HYD-001..003`), simulated baseline readings, live ML/SHAP predictions, alerts, work orders, and UCI demo thresholds on first startup (`flask auto-seed`)—while skipping untouched if any users or assets already exist.

To run the base idempotent seed manually (or sync updated `.env` passwords):

```powershell
docker compose exec backend flask seed-db --sync-passwords
```

### 4. Access the Application
- **Web Dashboard (Nginx + React SPA):** `http://localhost:5173`
- **Backend API Health Check:** `http://localhost:5000/api/health` (or `http://localhost:5173/api/health` via Nginx proxy)
- **Interactive Swagger UI:** `http://localhost:5173/api/docs` (or `http://localhost:5000/api/docs`)
- **OpenAPI 3.0.3 JSON:** `http://localhost:5173/api/openapi.json`

### 5. Stop Services (Preserving Database Data)
```bash
docker compose down
```
> Keep `docker compose down` without `-v` so the `aegis_postgres_data` volume preserves your PostgreSQL data across restarts. Only add `-v` if you intentionally want a completely clean empty database.

---

## Option 2: Local Development (Without Docker)

Uses local SQLite (`backend/instance/aegis_dev.db`) by default unless `DATABASE_URL` points to PostgreSQL.

### 1. Start the Backend (Flask)

**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:FLASK_APP = "wsgi.py"
$env:FLASK_ENV = "development"
flask db upgrade
flask seed-db
flask run --host=0.0.0.0 --port=5000
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export FLASK_APP=wsgi.py
export FLASK_ENV=development
flask db upgrade
flask seed-db
flask run --host=0.0.0.0 --port=5000
```

### 2. Start the Frontend (Vite + React)
Open a second terminal at the repository root:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

> Optional production preview: run `npm run build` followed by `npx vite preview --host 127.0.0.1 --port 5173` (while Flask is running on port `5000`).

---

## Demo Accounts & Roles

| Role | Email | Password Source | Permissions |
|---|---|---|---|
| `ADMIN` | `admin@aegis.local` | `SEED_ADMIN_PASSWORD` in `.env` (dev fallback: `AegisDev#2026`) | Users, assets, sensor ingestion, thresholds & audits, predictions, alerts, work orders |
| `MAINTENANCE_MANAGER` | `manager@aegis.local` | `SEED_MANAGER_PASSWORD` in `.env` (dev fallback: `AegisDev#2026`) | Fleet health, risk prioritization, ML/SHAP inference, alerts, work-order creation/assignment |
| `TECHNICIAN` | `tech@aegis.local` | `SEED_TECHNICIAN_PASSWORD` in `.env` (dev fallback: `AegisDev#2026`) | View assets/telemetry/predictions and manage/log **only assigned** work orders |

---

## Streaming Synthetic Telemetry (Optional)

Run the industrial hydraulic sensor simulator from the repository root (`d:\nectar ai\aegis`):

```powershell
# PowerShell (example targeting Docker Nginx API or local Flask API on :5000)
$env:AEGIS_SIM_EMAIL = "admin@aegis.local"
$env:AEGIS_SIM_PASSWORD = "<your-admin-password>"
backend\.venv\Scripts\python.exe -m simulator.sensor_simulator `
  --api-url http://127.0.0.1:5000/api `
  --cycles 5 --interval 1.0 `
  --asset-mode 1=NORMAL --asset-mode 2=DEGRADING --asset-mode 3=ANOMALOUS
```

Press `Ctrl+C` (`SIGINT`) to stop gracefully. Synthetic readings are automatically tagged `is_simulated=true` (`telemetry_origin=SIMULATED`).

---

## Running Automated Tests & Production Build

```powershell
# Backend unit & integration tests (isolated in-memory SQLite)
cd backend
.\.venv\Scripts\pytest.exe -v

# Frontend production bundle check
cd ..\frontend
npm run build
```

---

## Troubleshooting

- **Production Secret Errors on Startup:** Ensure `FLASK_ENV=production` has distinct `SECRET_KEY` and `JWT_SECRET_KEY` (`>= 32` chars each) and no placeholder substrings (`change-me`, `placeholder`, `default-secret`, `aegisdev`, `password`).
- **PostgreSQL Connection Rejected:** Verify `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB` in `.env` match what the `aegis_postgres_data` volume was initialized with.
- **First ML Prediction Delay (~5–15s inside Docker):** Matplotlib builds a temporary font cache under `/tmp/matplotlib-*` on the first prediction call per worker; subsequent predictions run quickly.
