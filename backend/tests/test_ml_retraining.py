import json
import shutil
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pytest

from app import create_app
from app.extensions import db
from app.models import Asset, SensorReading, User, WorkOrder
from app.services.threshold_service import seed_demo_thresholds
from app.utils.datetime_utils import utc_now

REPO_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = REPO_ROOT / "ml" / "data" / "processed"
REPO_MODELS_DIR = REPO_ROOT / "ml" / "models"


@pytest.fixture()
def ml_env(tmp_path):
    """Create isolated Flask app with copied model registry and UCI train/test splits."""
    isolated_models = tmp_path / "models"
    shutil.copytree(REPO_MODELS_DIR / "v1.0.0", isolated_models / "v1.0.0")
    reg_data = json.loads((REPO_MODELS_DIR / "model_registry.json").read_text(encoding="utf-8"))
    (isolated_models / "model_registry.json").write_text(
        json.dumps(reg_data, indent=2), encoding="utf-8"
    )

    app = create_app("testing")
    app.config.update(
        ML_MODELS_DIR=str(isolated_models),
        ML_MODEL_VERSION="v1.0.0",
        ML_PROCESSED_DIR=str(PROCESSED_DIR),
    )

    with app.app_context():
        db.create_all()
        admin = User(name="ML Admin", email="mladmin@test.local", role="ADMIN")
        admin.set_password("StrongPassword!1")
        mgr = User(name="ML Manager", email="mlmgr@test.local", role="MAINTENANCE_MANAGER")
        mgr.set_password("StrongPassword!1")
        tech = User(name="ML Tech", email="mltech@test.local", role="TECHNICIAN")
        tech.set_password("StrongPassword!1")
        db.session.add_all([admin, mgr, tech])
        db.session.commit()

        seed_demo_thresholds(asset_type="HYDRAULIC_PUMP", actor_user_id=admin.id)

        client = app.test_client()

        def headers_for(email: str) -> dict[str, str]:
            r = client.post("/api/auth/login", json={"email": email, "password": "StrongPassword!1"})
            return {"Authorization": f"Bearer {r.get_json()['data']['access_token']}"}

        yield {
            "app": app,
            "client": client,
            "models_dir": isolated_models,
            "admin_id": admin.id,
            "mgr_id": mgr.id,
            "tech_id": tech.id,
            "admin_headers": headers_for("mladmin@test.local"),
            "mgr_headers": headers_for("mlmgr@test.local"),
            "tech_headers": headers_for("mltech@test.local"),
        }
        db.session.remove()
        db.drop_all()


def _create_completed_wo_with_readings(
    asset_id: int,
    creator_id: int,
    tech_id: int,
    label_row: pd.Series | None,
    minutes_offset: int,
    source: str = "field_daq",
    completed: bool = True,
) -> WorkOrder:
    ts_done = utc_now() - timedelta(minutes=minutes_offset)
    wo = WorkOrder(
        asset_id=asset_id,
        assigned_to=tech_id,
        created_by=creator_id,
        title=f"Inspection #{minutes_offset}",
        priority="HIGH",
        status="COMPLETED" if completed else "IN_PROGRESS",
        description="Pump seal & flow diagnostic task",
        created_at=ts_done - timedelta(hours=1),
        updated_at=ts_done,
        completed_at=ts_done if completed else None,
    )
    db.session.add(wo)
    db.session.flush()

    if label_row is not None:
        # Ingest realistic multi-sample cycle readings (3 samples per channel matching UCI stats)
        sensors = (
            "PS1", "PS2", "PS3", "PS4", "PS5", "PS6",
            "EPS1", "FS1", "FS2",
            "TS1", "TS2", "TS3", "TS4",
            "VS1", "CE", "CP", "SE",
        )
        for idx, sensor in enumerate(sensors):
            s_min = float(label_row[f"{sensor}_min"])
            s_mean = float(label_row[f"{sensor}_mean"])
            s_max = float(label_row[f"{sensor}_max"])
            for sample_i, val in enumerate((s_min, s_mean, s_max)):
                reading = SensorReading(
                    asset_id=asset_id,
                    sensor_type=sensor,
                    value=val,
                    unit="unit",
                    timestamp=ts_done - timedelta(seconds=120 - idx * 3 - sample_i),
                    source=source,
                    ingestion_id=f"wo-{wo.id}-{sensor}-{sample_i}-{minutes_offset}",
                )
                db.session.add(reading)
    db.session.commit()
    return wo


def test_outcome_verification_rules_and_insufficient_data_guard(ml_env):
    client = ml_env["client"]
    admin_h = ml_env["admin_headers"]
    mgr_h = ml_env["mgr_headers"]
    tech_h = ml_env["tech_headers"]

    # RBAC checks
    assert client.get("/api/ml/overview", headers=tech_h).status_code == 403
    assert client.post("/api/ml/retrain", headers=tech_h, json={}).status_code == 403
    assert client.post("/api/ml/models/v1.0.0/approve", headers=mgr_h, json={}).status_code == 403

    asset = Asset(
        asset_code="PUMP-RET-001",
        name="Retrain Asset 1",
        asset_type="HYDRAULIC_PUMP",
        location="Bay R1",
        criticality="HIGH",
        status="OPERATIONAL",
    )
    db.session.add(asset)
    db.session.commit()

    train_df = pd.read_csv(PROCESSED_DIR / "train.csv")
    row_ok = train_df[train_df["internal_pump_leakage"] == 0].iloc[0]

    wo_open = _create_completed_wo_with_readings(
        asset.id, ml_env["mgr_id"], ml_env["tech_id"], row_ok, minutes_offset=10, completed=False
    )
    wo_no_telem = _create_completed_wo_with_readings(
        asset.id, ml_env["mgr_id"], ml_env["tech_id"], None, minutes_offset=500, completed=True
    )
    wo_inc = _create_completed_wo_with_readings(
        asset.id, ml_env["mgr_id"], ml_env["tech_id"], row_ok, minutes_offset=20, completed=True
    )
    wo_pm = _create_completed_wo_with_readings(
        asset.id, ml_env["mgr_id"], ml_env["tech_id"], row_ok, minutes_offset=30, completed=True
    )

    # Open work order cannot be verified
    r_open = client.post(
        "/api/ml/outcomes",
        headers=mgr_h,
        json={
            "work_order_id": wo_open.id,
            "outcome_category": "CONFIRMED_NO_FAILURE",
            "verification_notes": "Should fail because not completed",
        },
    )
    assert r_open.status_code == 400
    assert r_open.get_json()["error"]["code"] == "WORK_ORDER_NOT_COMPLETED"

    # CONFIRMED_FAILURE without verified_leakage_class 1 or 2 rejected
    r_bad_fail = client.post(
        "/api/ml/outcomes",
        headers=mgr_h,
        json={
            "work_order_id": wo_inc.id,
            "outcome_category": "CONFIRMED_FAILURE",
            "verified_leakage_class": 0,
            "verification_notes": "Invalid fault class",
        },
    )
    assert r_bad_fail.status_code == 400

    # INCONCLUSIVE & PREVENTIVE_MAINTENANCE must be excluded from training labels
    r_inc = client.post(
        "/api/ml/outcomes",
        headers=mgr_h,
        json={
            "work_order_id": wo_inc.id,
            "outcome_category": "INCONCLUSIVE",
            "verification_notes": "External valve noise interfered with inspection.",
        },
    )
    assert r_inc.status_code == 201
    assert r_inc.get_json()["data"]["outcome"]["eligible_for_training"] is False

    r_pm = client.post(
        "/api/ml/outcomes",
        headers=mgr_h,
        json={
            "work_order_id": wo_pm.id,
            "outcome_category": "PREVENTIVE_MAINTENANCE",
            "verification_notes": "Routine quarterly filter swap.",
        },
    )
    assert r_pm.status_code == 201
    assert r_pm.get_json()["data"]["outcome"]["eligible_for_training"] is False

    # Insufficient telemetry -> verified record excluded automatically
    r_notel = client.post(
        "/api/ml/outcomes",
        headers=mgr_h,
        json={
            "work_order_id": wo_no_telem.id,
            "outcome_category": "CONFIRMED_NO_FAILURE",
            "verification_notes": "No telemetry available in prior window.",
        },
    )
    assert r_notel.status_code == 201
    assert r_notel.get_json()["data"]["outcome"]["data_quality_status"] == "INSUFFICIENT_DATA"
    assert r_notel.get_json()["data"]["outcome"]["eligible_for_training"] is False

    # Retrain with insufficient eligible candidates -> INSUFFICIENT_DATA, no candidate promoted
    ret = client.post("/api/ml/retrain", headers=admin_h, json={})
    assert ret.status_code == 200
    run_data = ret.get_json()["data"]["training_run"]
    assert run_data["status"] == "INSUFFICIENT_DATA"
    assert run_data["candidate_model_version"] is None
    assert client.get("/api/ml/overview", headers=admin_h).get_json()["data"]["active_model"]["version"] == "v1.0.0"


def test_controlled_retraining_evaluation_approval_and_rollback_lifecycle(ml_env):
    client = ml_env["client"]
    admin_h = ml_env["admin_headers"]
    mgr_h = ml_env["mgr_headers"]

    train_df = pd.read_csv(PROCESSED_DIR / "train.csv")
    healthy_rows = train_df[train_df["internal_pump_leakage"] == 0].head(3)
    severe_rows = train_df[train_df["internal_pump_leakage"] == 2].head(3)

    # Create 6 independent assets / episodes with non-simulated verified telemetry
    for idx in range(6):
        is_severe = idx >= 3
        sample_row = severe_rows.iloc[idx - 3] if is_severe else healthy_rows.iloc[idx]
        asset = Asset(
            asset_code=f"PUMP-RET-{10 + idx}",
            name=f"Retrain Pump {idx}",
            asset_type="HYDRAULIC_PUMP",
            location=f"Plant {idx}",
            criticality="HIGH",
            status="OPERATIONAL",
        )
        db.session.add(asset)
        db.session.commit()

        wo = _create_completed_wo_with_readings(
            asset.id,
            ml_env["mgr_id"],
            ml_env["tech_id"],
            sample_row,
            minutes_offset=10 + idx * 5,
            source="field_daq",
            completed=True,
        )
        resp = client.post(
            "/api/ml/outcomes",
            headers=mgr_h,
            json={
                "work_order_id": wo.id,
                "outcome_category": "CONFIRMED_FAILURE" if is_severe else "CONFIRMED_NO_FAILURE",
                "verified_leakage_class": 2 if is_severe else 0,
                "verification_notes": "Confirmed via teardown inspection.",
            },
        )
        assert resp.status_code == 201
        assert resp.get_json()["data"]["outcome"]["eligible_for_training"] is True

    # Trigger controlled retraining (must NOT auto-promote!)
    retrain_resp = client.post(
        "/api/ml/retrain",
        headers=mgr_h,
        json={"include_simulated": False, "min_new_samples": 6},
    )
    assert retrain_resp.status_code == 200
    retrain_data = retrain_resp.get_json()["data"]
    run = retrain_data["training_run"]
    assert run["status"] == "AWAITING_APPROVAL", f"Gates={run['validation_gates']} Comp={run['comparison_summary']}"
    assert run["validation_passed"] is True
    assert run["candidate_model_version"] == "v1.1.0"
    assert run["dataset_version"].startswith("ds-uci1762-wo6-")
    assert run["feature_version"] == "features-v1.0-55sel"
    assert run["metrics"]["candidate"]["uci_heldout"]["confusion_matrix"] is not None
    assert run["metrics"]["candidate"]["per_class"]["2"]["recall"] is not None

    # Active production model MUST still be v1.0.0 before Admin approval
    ov_before = client.get("/api/ml/overview", headers=admin_h).get_json()["data"]
    assert ov_before["active_model"]["version"] == "v1.0.0"

    # Manager cannot approve
    assert client.post("/api/ml/models/v1.1.0/approve", headers=mgr_h, json={}).status_code == 403

    # Admin approves v1.1.0 -> active becomes v1.1.0 in DB and model_registry.json
    app_resp = client.post(
        "/api/ml/models/v1.1.0/approve",
        headers=admin_h,
        json={"notes": "Approved after non-regression verification."},
    )
    assert app_resp.status_code == 200
    assert app_resp.get_json()["data"]["active_model"]["version"] == "v1.1.0"

    reg_after = json.loads((ml_env["models_dir"] / "model_registry.json").read_text(encoding="utf-8"))
    assert reg_after["active_version"] == "v1.1.0"

    # Verify live prediction uses v1.1.0
    first_asset = Asset.query.filter_by(asset_code="PUMP-RET-10").first()
    # Add fresh timestamp reading so prediction passes staleness check
    fresh_ts = utc_now().isoformat()
    ingest_res = client.post(
        "/api/sensors/ingest",
        headers=admin_h,
        json={
            "asset_id": first_asset.id,
            "ingestion_id": "post-promote-check-1",
            "source": "field_daq",
            "readings": [
                {"sensor_type": "PS1", "value": float(healthy_rows.iloc[0]["PS1_mean"]), "timestamp": fresh_ts},
                {"sensor_type": "FS1", "value": float(healthy_rows.iloc[0]["FS1_mean"]), "timestamp": fresh_ts},
                {"sensor_type": "SE", "value": float(healthy_rows.iloc[0]["SE_mean"]), "timestamp": fresh_ts},
            ],
        },
    )
    assert ingest_res.status_code == 201
    pred_v11 = client.post(f"/api/predictions/run/{first_asset.id}", headers=mgr_h, json={})
    assert pred_v11.status_code == 201
    assert pred_v11.get_json()["data"]["prediction"]["model_version"] == "v1.1.0"

    # Admin rolls back to v1.0.0 -> live prediction switches back cleanly
    rb_resp = client.post(
        "/api/ml/models/v1.0.0/rollback",
        headers=admin_h,
        json={"notes": "Rolling back to verified UCI baseline."},
    )
    assert rb_resp.status_code == 200
    assert rb_resp.get_json()["data"]["active_model"]["version"] == "v1.0.0"

    pred_v10 = client.post(f"/api/predictions/run/{first_asset.id}", headers=mgr_h, json={})
    assert pred_v10.status_code == 201
    assert pred_v10.get_json()["data"]["prediction"]["model_version"] == "v1.0.0"
