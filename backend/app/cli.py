import os
from datetime import date, timedelta

import click
from flask import Flask, current_app
from flask_migrate import upgrade

from app.extensions import db
from app.models import Alert, Asset, MaintenanceLog, SensorReading, User, WorkOrder
from app.services.threshold_service import seed_demo_thresholds
from app.utils.datetime_utils import utc_now


def _seed_password(env_var: str) -> str:
    value = (os.getenv(env_var) or "").strip()
    if current_app.config.get("ENV_NAME") == "production":
        if not value:
            raise RuntimeError(f"{env_var} must be set when seeding in production.")
        lowered = value.lower()
        if len(value) < 12 or "change-me" in lowered or "aegisdev" in lowered or "password" in lowered:
            raise RuntimeError(
                f"{env_var} must be at least 12 characters and not a placeholder value in production."
            )
        return value
    if value:
        return value
    # Local development/demo fallback only; override via environment variables.
    return "AegisDev#2026"


def _demo_user_specs() -> list[tuple[str, str, str, str]]:
    """Return seeded demonstration user tuples using validated environment passwords."""
    return [
        ("Aegis Admin", "admin@aegis.local", "ADMIN", _seed_password("SEED_ADMIN_PASSWORD")),
        (
            "Maya Lin (Manager)",
            "manager@aegis.local",
            "MAINTENANCE_MANAGER",
            _seed_password("SEED_MANAGER_PASSWORD"),
        ),
        (
            "Carlos Reyes (Tech)",
            "tech@aegis.local",
            "TECHNICIAN",
            _seed_password("SEED_TECHNICIAN_PASSWORD"),
        ),
    ]


def sync_seed_passwords() -> int:
    """Update existing seeded user password hashes from SEED_* environment variables."""
    updated = 0
    for _name, email, _role, raw_pw in _demo_user_specs():
        user = User.query.filter_by(email=email).first()
        if user is not None:
            user.set_password(raw_pw)
            updated += 1
    if updated:
        db.session.commit()
    return updated


def seed_database() -> dict[str, int]:
    """Idempotently populate demonstration users, assets, readings, alerts, and work orders."""
    created_counts = {
        "users": 0,
        "assets": 0,
        "sensor_readings": 0,
        "alerts": 0,
        "work_orders": 0,
        "maintenance_logs": 0,
        "demo_thresholds": 0,
    }

    demo_users = _demo_user_specs()

    users_by_email: dict[str, User] = {}
    for name, email, role, raw_pw in demo_users:
        user = User.query.filter_by(email=email).first()
        if user is None:
            user = User(name=name, email=email, role=role)
            user.set_password(raw_pw)
            db.session.add(user)
            created_counts["users"] += 1
        users_by_email[email] = user

    db.session.flush()

    demo_assets = [
        {
            "asset_code": "PUMP-HYD-001",
            "name": "Main Hydraulic Axial Piston Pump A",
            "asset_type": "HYDRAULIC_PUMP",
            "location": "Plant 1 - Press Line A",
            "manufacturer": "Bosch Rexroth",
            "model": "A10VSO-71",
            "installation_date": date(2023, 4, 15),
            "criticality": "CRITICAL",
            "status": "OPERATIONAL",
        },
        {
            "asset_code": "PUMP-HYD-002",
            "name": "Secondary Cooling Loop Pump B",
            "asset_type": "HYDRAULIC_PUMP",
            "location": "Plant 1 - Press Line B",
            "manufacturer": "Parker Hannifin",
            "model": "PV063R1K1",
            "installation_date": date(2022, 11, 2),
            "criticality": "HIGH",
            "status": "WARNING",
        },
        {
            "asset_code": "PUMP-HYD-003",
            "name": "Booster Feed Pump C",
            "asset_type": "CENTRIFUGAL_PUMP",
            "location": "Plant 2 - Manifold Bay",
            "manufacturer": "Eaton Vickers",
            "model": "PVQ45-B2",
            "installation_date": date(2024, 1, 20),
            "criticality": "MEDIUM",
            "status": "OPERATIONAL",
        },
    ]

    assets_by_code: dict[str, Asset] = {}
    for spec in demo_assets:
        asset = Asset.query.filter_by(asset_code=spec["asset_code"]).first()
        if asset is None:
            asset = Asset(**spec)
            db.session.add(asset)
            created_counts["assets"] += 1
        assets_by_code[spec["asset_code"]] = asset

    db.session.flush()

    now = utc_now()
    seed_readings = [
        ("PUMP-HYD-001", "PS1", 159.4, "bar", "seed-p1-ps1"),
        ("PUMP-HYD-001", "EPS1", 2468.0, "W", "seed-p1-eps1"),
        ("PUMP-HYD-001", "FS1", 6.62, "l/min", "seed-p1-fs1"),
        ("PUMP-HYD-001", "TS1", 44.8, "C", "seed-p1-ts1"),
        ("PUMP-HYD-001", "VS1", 0.59, "mm/s", "seed-p1-vs1"),
        ("PUMP-HYD-001", "SE", 59.3, "%", "seed-p1-se"),
        ("PUMP-HYD-002", "PS1", 163.2, "bar", "seed-p2-ps1"),
        ("PUMP-HYD-002", "EPS1", 2685.0, "W", "seed-p2-eps1"),
        ("PUMP-HYD-002", "FS1", 5.45, "l/min", "seed-p2-fs1"),
        ("PUMP-HYD-002", "TS1", 56.4, "C", "seed-p2-ts1"),
        ("PUMP-HYD-002", "VS1", 0.78, "mm/s", "seed-p2-vs1"),
        ("PUMP-HYD-002", "SE", 46.2, "%", "seed-p2-se"),
    ]

    for idx, (code, s_type, val, unit, ing_id) in enumerate(seed_readings):
        asset = assets_by_code[code]
        exists = SensorReading.query.filter_by(
            asset_id=asset.id, sensor_type=s_type, ingestion_id=ing_id
        ).first()
        if exists is None:
            db.session.add(
                SensorReading(
                    asset_id=asset.id,
                    sensor_type=s_type,
                    value=val,
                    unit=unit,
                    timestamp=now - timedelta(minutes=5 - (idx % 5)),
                    source="seed_script",
                    ingestion_id=ing_id,
                )
            )
            created_counts["sensor_readings"] += 1

    pump2 = assets_by_code["PUMP-HYD-002"]
    if Alert.query.filter_by(asset_id=pump2.id, alert_type="THRESHOLD_TS1").first() is None:
        db.session.add(
            Alert(
                asset_id=pump2.id,
                alert_type="THRESHOLD_TS1",
                severity="HIGH",
                description="TS1 oil temperature 56.40 C exceeded upper threshold (55.0 C).",
                status="OPEN",
            )
        )
        created_counts["alerts"] += 1

    manager = users_by_email["manager@aegis.local"]
    tech = users_by_email["tech@aegis.local"]
    existing_wo = WorkOrder.query.filter_by(asset_id=pump2.id).first()
    if existing_wo is None:
        existing_wo = WorkOrder(
            asset_id=pump2.id,
            assigned_to=tech.id,
            created_by=manager.id,
            priority="HIGH",
            status="IN_PROGRESS",
            description="Inspect cooling loop valve and internal pump seals on PUMP-HYD-002.",
        )
        db.session.add(existing_wo)
        db.session.flush()
        created_counts["work_orders"] += 1

        db.session.add(
            MaintenanceLog(
                work_order_id=existing_wo.id,
                technician_id=tech.id,
                notes="Initial inspection started; oil temperature elevated above baseline.",
            )
        )
        created_counts["maintenance_logs"] += 1

    db.session.commit()
    created_counts["demo_thresholds"] = seed_demo_thresholds(
        asset_type="HYDRAULIC_PUMP", actor_user_id=None
    )
    return created_counts


def register_cli_commands(flask_app: Flask) -> None:
    """Register database initialization and seeding CLI commands."""

    @flask_app.cli.command("init-db")
    def init_db_command() -> None:
        """Apply Alembic database migrations."""
        upgrade()
        click.echo("Database migrations applied successfully.")

    @flask_app.cli.command("seed-db")
    @click.option(
        "--sync-passwords",
        is_flag=True,
        default=False,
        help="Also update existing seeded users' passwords from SEED_* environment variables.",
    )
    def seed_db_command(sync_passwords: bool) -> None:
        """Seed demonstration users, assets, readings, alerts, and work orders."""
        counts = seed_database()
        if sync_passwords:
            updated = sync_seed_passwords()
            click.echo(f"Seed completed: {counts}; passwords synced: {updated}")
            return
        click.echo(f"Seed completed: {counts}")

    @flask_app.cli.command("sync-seed-passwords")
    def sync_seed_passwords_command() -> None:
        """Sync existing seeded user passwords from SEED_* environment variables."""
        updated = sync_seed_passwords()
        click.echo(f"Synced passwords for {updated} seeded user(s).")
