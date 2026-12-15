# AEGIS Admin & Manager Credentials Guide

Separate reference for **Admin** and **Maintenance Manager** sign-in accounts, password rules, and synchronizing `.env` password updates into the database without resetting stored data.

> **Security Note:** Never commit real passwords or your local `.env` file to Git. Production passwords live exclusively in your gitignored `.env` file (`SEED_ADMIN_PASSWORD` and `SEED_MANAGER_PASSWORD`).

---

## 1. Admin Account (`ADMIN`)

- **Email:** `admin@aegis.local`
- **Login Screen Role Card:** **Admin**
- **Backend Role:** `ADMIN`
- **Password Source:**
  - **Docker / Production (`FLASK_ENV=production`):** `SEED_ADMIN_PASSWORD` in `.env`
  - **Local Development Fallback (`FLASK_ENV=development`, env var unset):** `AegisDev#2026`
- **Access Scope:** User management, asset registration/updates, sensor ingestion, sensor threshold configuration & audit logs, predictions, alerts, work orders, and ML retraining approval/rollback.

---

## 2. Maintenance Manager Account (`MAINTENANCE_MANAGER`)

- **Email:** `manager@aegis.local`
- **Login Screen Role Card:** **Manager**
- **Backend Role:** `MAINTENANCE_MANAGER`
- **Password Source:**
  - **Docker / Production (`FLASK_ENV=production`):** `SEED_MANAGER_PASSWORD` in `.env`
  - **Local Development Fallback (`FLASK_ENV=development`, env var unset):** `AegisDev#2026`
- **Access Scope:** Fleet health dashboard, AI predictions & SHAP explanations, risk prioritization, alert acknowledgement, work-order creation/assignment, and outcome verification / controlled retraining triggers.

---

## 3. Password Rules

- **API / User Login Minimum:** `8+` characters (`auth_service.py`).
- **Production CLI Seed / Sync Rule (`FLASK_ENV=production`):** `SEED_ADMIN_PASSWORD`, `SEED_MANAGER_PASSWORD`, and `SEED_TECHNICIAN_PASSWORD` must be:
  - At least **12 characters** long (`cli.py`)
  - Free of placeholder substrings (`change-me`, `aegisdev`, `password`)

---

## 4. How to Change & Sync Admin / Manager Passwords

Because `flask seed-db` skips updating users that already exist in PostgreSQL (and Docker containers only read `.env` on container recreation), changing `.env` alone does not update existing logins. Use the steps below instead:

### Docker Compose + PostgreSQL 16
1. Update `SEED_ADMIN_PASSWORD` and `SEED_MANAGER_PASSWORD` in `.env` (use **12+ characters**).
2. Reload container environment variables without deleting the PostgreSQL volume:
   ```powershell
   docker compose up -d --wait
   ```
3. Sync the new `.env` passwords onto existing database users:
   ```powershell
   docker compose exec backend flask sync-seed-passwords
   ```
   *(Or run `docker compose exec backend flask seed-db --sync-passwords` when seeding and syncing together.)*

### Local Development (SQLite / Local Python)
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:FLASK_APP = "wsgi.py"
$env:FLASK_ENV = "development"
flask sync-seed-passwords
```

---

## 5. Sign-In Checklist

1. Open `http://localhost:5173`.
2. Select the matching **Admin** or **Manager** role card on the login page (mismatched role selection is rejected by the backend).
3. Enter `admin@aegis.local` or `manager@aegis.local` and your active password.
