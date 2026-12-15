# AEGIS Sensor Threshold Configuration Implementation Report

## 1. Overview
Implemented Admin-controlled sensor threshold configuration across models, Alembic migrations, validation/audit services, sensor ingestion, alert generation, and `/api/thresholds` endpoints without modifying frontend code.

> **Environment Note:** Local migrations and tests ran against SQLite (`backend/instance/aegis_dev.db` for Flask-Migrate CLI checks and in-memory SQLite for Pytest), because neither PostgreSQL nor Docker is installed locally. Models, constraints, `with_for_update()` locks, and Alembic migrations remain PostgreSQL-compatible.

---

## 2. Database Schema & Migration

### New Models
- **`SensorThreshold`** ([sensor_threshold.py](file:///d:/nectar ai/aegis/backend/app/models/sensor_threshold.py), table `sensor_thresholds`):
  - Scope fields: `asset_id` (nullable FK `assets.id`, `ON DELETE CASCADE`), `asset_type` (nullable `String(80)`), and unique `scope_key` (`ASSET:<asset_id>:<SENSOR>` or `TYPE:<ASSET_TYPE>:<SENSOR>`).
  - Configuration fields: `sensor_type`, `unit`, `min_value`, `max_value`, `warning_threshold`, `critical_threshold`, `comparison_mode` (`ABOVE` or `BELOW`), `enabled` (`Boolean`), `is_demo_default` (`Boolean`), `config_source` (`UCI_DATASET_447_DEMO` vs `ADMIN_CONFIGURED`), `notes`, `updated_by` (FK `users.id`, `ON DELETE SET NULL`), `created_at`, `updated_at`.
- **`SensorThresholdAudit`** ([sensor_threshold_audit.py](file:///d:/nectar ai/aegis/backend/app/models/sensor_threshold_audit.py), table `sensor_threshold_audits`):
  - Immutable audit history storing `threshold_id` (`ON DELETE SET NULL`), `scope_type`, `asset_id`, `asset_type`, `sensor_type`, `action` (`CREATED`, `UPDATED`, `DEACTIVATED`, `ACTIVATED`, `SEEDED_DEMO`), JSON `previous_values`, JSON `new_values`, `changed_by` (FK `users.id`), `reason`, and UTC `created_at`.
- **[asset.py](file:///d:/nectar ai/aegis/backend/app/models/asset.py)** & **[models/\_\_init\_\_.py](file:///d:/nectar ai/aegis/backend/app/models/__init__.py)**:
  - Exported both models and added `Asset.thresholds` relationship.

### Alembic Migration
- **[1fc9b025d758_add_sensor_thresholds_and_sensor_.py](file:///d:/nectar ai/aegis/backend/migrations/versions/1fc9b025d758_add_sensor_thresholds_and_sensor_.py)**:
  - Upgrades from `a295e557bb57` to `1fc9b025d758`.
  - Verified cleanly via `flask db upgrade`, `flask db downgrade a295e557bb57`, and re-`upgrade` on `backend/instance/aegis_dev.db`.

---

## 3. Verified Demo Defaults & Anti-Invention Grounding
- Updated **[sensor_specs.py](file:///d:/nectar ai/aegis/backend/app/utils/sensor_specs.py)** (`UCI_DATASET_DEMO_THRESHOLDS` and `SENSOR_SPECS` view) using the verified observed `[Min, Max]` values and units across `2,205` raw cycles of the UCI Hydraulic Systems Dataset (ID 447) documented in [dataset_report.md](file:///d:/nectar ai/aegis/ml/dataset_report.md) (including `PS4` `[0.0, 10.266]`, `PS5` `[8.318, 10.041]`, `PS6` `[8.268, 9.910]`, `FS2` `[8.764, 10.453]`, `VS1` `[0.483, 2.546]`, `SE` `[0.0, 100.6]`, etc.).
- These defaults are populated idempotently for `asset_type="HYDRAULIC_PUMP"` via `seed_demo_thresholds()` ([cli.py](file:///d:/nectar ai/aegis/backend/app/cli.py), [conftest.py](file:///d:/nectar ai/aegis/backend/tests/conftest.py), or `POST /api/thresholds/demo-defaults`) and are explicitly marked `is_demo_default: true` and `config_source: "UCI_DATASET_447_DEMO"`.
- Any `ADMIN` update replaces `config_source` with `"ADMIN_CONFIGURED"` and clears `is_demo_default`.

---

## 4. Validation, Precedence, Missing-Config Behavior & Alert Integration

Implemented in **[threshold_service.py](file:///d:/nectar ai/aegis/backend/app/services/threshold_service.py)** and integrated into **[sensor_service.py](file:///d:/nectar ai/aegis/backend/app/services/sensor_service.py)**:

1. **Input & Band Consistency Validation**:
   - Rejects booleans, non-numeric values, and `NaN`/`Inf`.
   - Enforces strictly one target scope (`asset_id` OR `asset_type`) and unique `scope_key` (`409 THRESHOLD_ALREADY_EXISTS` on duplicate scope+sensor).
   - Enforces canonical unit matching for known UCI sensors and non-empty units for custom sensors.
   - Enforces `min_value < max_value`, `min_value <= warning_threshold, critical_threshold <= max_value`, plus strict directional ordering:
     - `ABOVE`: `warning_threshold < critical_threshold`
     - `BELOW`: `critical_threshold < warning_threshold`
2. **Threshold Resolution Precedence**:
   - **Per-asset override** (`asset_id == asset.id`) takes precedence over **asset-type default** (`asset_type == asset.asset_type`).
   - If a matching rule exists and is disabled (`enabled=False`), evaluation returns `UNCONFIGURED` (`ASSET_THRESHOLD_DEACTIVATED` or `ASSET_TYPE_THRESHOLD_DEACTIVATED`) rather than silently falling back or passing as normal.
3. **Explicit Behavior When No Threshold Exists**:
   - Sensor telemetry arriving for an `(asset, sensor_type)` with no active threshold is **never silently classified as `NORMAL`**:
     - Telemetry still passes finite numeric & unit validation and is persisted for traceability.
     - Ingestion returns `status: "UNCONFIGURED"`, `threshold_source: "MISSING_CONFIGURATION"`, `configuration_reason`, `unconfigured_count`, and `unconfigured_sensors`.
     - Raises a deduplicated `MEDIUM` operational alert (`THRESHOLD_CONFIG_MISSING_<SENSOR_TYPE>`) via `create_or_update_alert`.
4. **Duplicate Alert Prevention & Historical Alert Preservation**:
   - Uses `create_or_update_alert` so repeated breaches or repeated missing-configuration readings update/escalate active `OPEN`/`ACKNOWLEDGED` alerts instead of creating duplicates.
   - Updating or deactivating thresholds never modifies or deletes historical alerts in `alerts`.

---

## 5. Admin API Endpoints

Exposed in **[thresholds.py](file:///d:/nectar ai/aegis/backend/app/routes/thresholds.py)** and registered in **[routes/\_\_init\_\_.py](file:///d:/nectar ai/aegis/backend/app/routes/__init__.py)** (all protected by `@role_required("ADMIN")`):

| Method & Path | Description |
|---|---|
| `POST /api/thresholds` | Create per-asset or asset-type threshold with `CREATED` audit entry |
| `GET /api/thresholds` | List thresholds with filters (`asset_id`, `asset_type`, `sensor_type`, `enabled`, `scope`, `is_demo_default`) |
| `GET /api/thresholds/<id>` | Get threshold details + audit trail |
| `PATCH` / `PUT /api/thresholds/<id>` | Update bounds/thresholds/mode/enabled state + record `UPDATED` audit diff |
| `POST /api/thresholds/<id>/deactivate` (`DELETE /api/thresholds/<id>`) | Deactivate threshold (`enabled=False`) + record `DEACTIVATED` audit without deleting historical alerts |
| `POST /api/thresholds/<id>/activate` | Re-activate threshold (`enabled=True`) + record `ACTIVATED` audit |
| `GET /api/thresholds/effective/<asset_id>` | Inspect resolved active vs `MISSING_CONFIGURATION` sensors for an asset |
| `GET /api/thresholds/audits` | Query threshold change audit history (`threshold_id`, `asset_id`, `sensor_type`, `limit`) |
| `GET /api/thresholds/<id>/audits` | Query change history for a single threshold |
| `POST /api/thresholds/demo-defaults` | Idempotently populate labelled `UCI_DATASET_447_DEMO` defaults for an `asset_type` |

---

## 6. Verification & Pytest Coverage

Added **[test_thresholds.py](file:///d:/nectar ai/aegis/backend/tests/test_thresholds.py)** (6 comprehensive test functions):
- `test_threshold_endpoints_require_admin_rbac` (`401` unauthenticated, `403` for `MAINTENANCE_MANAGER` and `TECHNICIAN`, `201`/`200` for `ADMIN`)
- `test_threshold_validation_consistency_and_uniqueness` (`min < max`, `ABOVE`/`BELOW` band consistency, bounds containment, unit check, scope XOR, `409` duplicates)
- `test_demo_defaults_labelling_and_per_asset_override_precedence` (`is_demo_default` labelling, per-asset override vs asset-type default, warning/critical escalation, deduplication, `400 PHYSICAL_LIMIT_EXCEEDED`)
- `test_missing_or_deactivated_threshold_never_silently_normal` (unconfigured asset & deactivated rule -> `UNCONFIGURED` + deduplicated `THRESHOLD_CONFIG_MISSING_*` alert -> reactivation)
- `test_historical_alerts_preserved_and_audit_history_recorded` (preserves historical `RESOLVED` and `OPEN` alerts across threshold updates/deactivation; verifies immutable `CREATED`, `UPDATED`, `DEACTIVATED` audit trail)
- `test_below_comparison_mode_triggers_warning_and_critical` (low-limit warning/critical breach verification)

Executed full backend test suite (`.\.venv\Scripts\pytest.exe -v` in `backend`):
- **Result:** **`50 passed` in `50.84s`** (`0` failed, `0` skipped) across all backend API, seed, simulator, ML, work-order, and threshold suites.
