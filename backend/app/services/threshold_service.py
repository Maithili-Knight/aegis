import math
from typing import Any, Optional

from app.extensions import db
from app.models.asset import Asset
from app.models.sensor_threshold import (
    VALID_COMPARISON_MODES,
    SensorThreshold,
    build_threshold_scope_key,
)
from app.models.sensor_threshold_audit import SensorThresholdAudit
from app.models.user import User
from app.services.asset_service import get_asset_or_404
from app.utils.datetime_utils import utc_now
from app.utils.errors import APIError
from app.utils.sensor_specs import UCI_DATASET_DEMO_THRESHOLDS, normalize_unit

UPDATABLE_THRESHOLD_FIELDS = frozenset(
    {
        "unit",
        "min_value",
        "max_value",
        "warning_threshold",
        "critical_threshold",
        "comparison_mode",
        "enabled",
        "notes",
    }
)


def _parse_finite_float(raw_value: Any, field_name: str) -> float:
    if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
        raise APIError(
            f"{field_name} must be a finite numeric value.",
            400,
            "VALIDATION_ERROR",
        )
    numeric = float(raw_value)
    if not math.isfinite(numeric):
        raise APIError(
            f"{field_name} must be finite (NaN/Inf rejected).",
            400,
            "VALIDATION_ERROR",
        )
    return numeric


def _parse_bool(raw_value: Any, field_name: str) -> bool:
    if not isinstance(raw_value, bool):
        raise APIError(f"{field_name} must be a boolean.", 400, "VALIDATION_ERROR")
    return raw_value


def _validate_sensor_and_unit(sensor_type: Any, raw_unit: Any) -> tuple[str, str]:
    if not isinstance(sensor_type, str) or not sensor_type.strip():
        raise APIError("sensor_type must be a non-empty string.", 400, "VALIDATION_ERROR")
    cleaned_sensor = sensor_type.strip().upper()
    if len(cleaned_sensor) > 32:
        raise APIError("sensor_type must be 32 characters or fewer.", 400, "VALIDATION_ERROR")

    if cleaned_sensor in UCI_DATASET_DEMO_THRESHOLDS:
        canonical = UCI_DATASET_DEMO_THRESHOLDS[cleaned_sensor]["unit"]
        unit = canonical if raw_unit is None else normalize_unit(str(raw_unit), canonical)
        return cleaned_sensor, unit

    if not isinstance(raw_unit, str) or not raw_unit.strip():
        raise APIError(
            f"unit is required for custom sensor_type '{cleaned_sensor}'.",
            400,
            "VALIDATION_ERROR",
        )
    cleaned_unit = raw_unit.strip()
    if len(cleaned_unit) > 24:
        raise APIError("unit must be 24 characters or fewer.", 400, "VALIDATION_ERROR")
    return cleaned_sensor, cleaned_unit


def _validate_threshold_bands(
    sensor_type: str,
    raw_comparison_mode: Any,
    min_value: float,
    max_value: float,
    warning_threshold: float,
    critical_threshold: float,
) -> str:
    if min_value >= max_value:
        raise APIError(
            f"min_value ({min_value}) must be strictly less than max_value ({max_value}).",
            400,
            "VALIDATION_ERROR",
        )

    if raw_comparison_mode is None:
        if sensor_type in UCI_DATASET_DEMO_THRESHOLDS:
            comparison_mode = UCI_DATASET_DEMO_THRESHOLDS[sensor_type]["comparison_mode"]
        else:
            raise APIError(
                f"comparison_mode ('ABOVE' or 'BELOW') is required for sensor_type '{sensor_type}'.",
                400,
                "VALIDATION_ERROR",
            )
    else:
        if not isinstance(raw_comparison_mode, str) or not raw_comparison_mode.strip():
            raise APIError(
                f"comparison_mode must be one of: {', '.join(VALID_COMPARISON_MODES)}.",
                400,
                "VALIDATION_ERROR",
            )
        comparison_mode = raw_comparison_mode.strip().upper()
        if comparison_mode not in VALID_COMPARISON_MODES:
            raise APIError(
                f"Invalid comparison_mode '{raw_comparison_mode}'. Must be ABOVE or BELOW.",
                400,
                "VALIDATION_ERROR",
            )

    if not (min_value <= warning_threshold <= max_value):
        raise APIError(
            f"warning_threshold ({warning_threshold}) must lie within [{min_value}, {max_value}].",
            400,
            "VALIDATION_ERROR",
        )
    if not (min_value <= critical_threshold <= max_value):
        raise APIError(
            f"critical_threshold ({critical_threshold}) must lie within [{min_value}, {max_value}].",
            400,
            "VALIDATION_ERROR",
        )

    if comparison_mode == "ABOVE" and warning_threshold >= critical_threshold:
        raise APIError(
            f"For ABOVE mode on '{sensor_type}', warning_threshold ({warning_threshold}) "
            f"must be strictly less than critical_threshold ({critical_threshold}).",
            400,
            "VALIDATION_ERROR",
        )
    if comparison_mode == "BELOW" and critical_threshold >= warning_threshold:
        raise APIError(
            f"For BELOW mode on '{sensor_type}', critical_threshold ({critical_threshold}) "
            f"must be strictly less than warning_threshold ({warning_threshold}).",
            400,
            "VALIDATION_ERROR",
        )

    return comparison_mode


def get_threshold_or_404(threshold_id: int) -> SensorThreshold:
    threshold = db.session.get(SensorThreshold, threshold_id)
    if threshold is None:
        raise APIError(
            f"Sensor threshold {threshold_id} not found.",
            404,
            "THRESHOLD_NOT_FOUND",
        )
    return threshold


def create_threshold(payload: dict[str, Any], current_user: User) -> SensorThreshold:
    """Create a per-asset or asset-type sensor threshold with audit logging."""
    if not isinstance(payload, dict):
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    raw_asset_id = payload.get("asset_id")
    raw_asset_type = payload.get("asset_type")
    if (raw_asset_id is None and raw_asset_type is None) or (
        raw_asset_id is not None and raw_asset_type is not None
    ):
        raise APIError(
            "Provide either asset_id (per-asset override) or asset_type (type default), not both.",
            400,
            "VALIDATION_ERROR",
        )

    asset_id: Optional[int] = None
    asset_type: Optional[str] = None
    if raw_asset_id is not None:
        if isinstance(raw_asset_id, bool) or not isinstance(raw_asset_id, int):
            raise APIError("asset_id must be an integer.", 400, "VALIDATION_ERROR")
        get_asset_or_404(raw_asset_id)
        asset_id = raw_asset_id
        scope_type = "ASSET"
    else:
        if not isinstance(raw_asset_type, str) or not raw_asset_type.strip():
            raise APIError("asset_type must be a non-empty string.", 400, "VALIDATION_ERROR")
        asset_type = raw_asset_type.strip().upper()
        if len(asset_type) > 80:
            raise APIError("asset_type must be 80 characters or fewer.", 400, "VALIDATION_ERROR")
        scope_type = "ASSET_TYPE"

    sensor_type, unit = _validate_sensor_and_unit(
        payload.get("sensor_type"), payload.get("unit")
    )
    min_value = _parse_finite_float(payload.get("min_value"), "min_value")
    max_value = _parse_finite_float(payload.get("max_value"), "max_value")
    warning_threshold = _parse_finite_float(
        payload.get("warning_threshold"), "warning_threshold"
    )
    critical_threshold = _parse_finite_float(
        payload.get("critical_threshold"), "critical_threshold"
    )
    comparison_mode = _validate_threshold_bands(
        sensor_type,
        payload.get("comparison_mode"),
        min_value,
        max_value,
        warning_threshold,
        critical_threshold,
    )

    enabled = (
        _parse_bool(payload["enabled"], "enabled")
        if payload.get("enabled") is not None
        else True
    )
    notes = payload.get("notes")
    if notes is not None:
        if not isinstance(notes, str):
            raise APIError("notes must be a string.", 400, "VALIDATION_ERROR")
        notes = notes.strip() or None

    reason = payload.get("reason")
    if reason is not None:
        if not isinstance(reason, str):
            raise APIError("reason must be a string.", 400, "VALIDATION_ERROR")
        reason = reason.strip() or None

    scope_key = build_threshold_scope_key(
        sensor_type=sensor_type, asset_id=asset_id, asset_type=asset_type
    )
    existing = SensorThreshold.query.filter_by(scope_key=scope_key).first()
    if existing is not None:
        raise APIError(
            f"A threshold configuration (ID {existing.id}) already exists for this scope and sensor '{sensor_type}'.",
            409,
            "THRESHOLD_ALREADY_EXISTS",
            details={"existing_threshold_id": existing.id, "scope_key": scope_key},
        )

    now = utc_now()
    threshold = SensorThreshold(
        asset_id=asset_id,
        asset_type=asset_type,
        scope_key=scope_key,
        sensor_type=sensor_type,
        unit=unit,
        min_value=min_value,
        max_value=max_value,
        warning_threshold=warning_threshold,
        critical_threshold=critical_threshold,
        comparison_mode=comparison_mode,
        enabled=enabled,
        is_demo_default=False,
        config_source="ADMIN_CONFIGURED",
        notes=notes,
        updated_by=current_user.id,
        created_at=now,
        updated_at=now,
    )

    try:
        db.session.add(threshold)
        db.session.flush()

        audit = SensorThresholdAudit(
            threshold_id=threshold.id,
            scope_type=scope_type,
            asset_id=asset_id,
            asset_type=asset_type,
            sensor_type=sensor_type,
            action="CREATED",
            previous_values=None,
            new_values=threshold.snapshot(),
            changed_by=current_user.id,
            reason=reason or "Admin created threshold configuration.",
            created_at=now,
        )
        db.session.add(audit)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    return threshold


def list_thresholds(
    asset_id: Optional[int] = None,
    asset_type: Optional[str] = None,
    sensor_type: Optional[str] = None,
    enabled: Optional[bool] = None,
    scope: Optional[str] = None,
    is_demo_default: Optional[bool] = None,
) -> list[SensorThreshold]:
    """List threshold configurations with optional filters."""
    query = SensorThreshold.query

    if asset_id is not None:
        get_asset_or_404(asset_id)
        query = query.filter(SensorThreshold.asset_id == asset_id)

    if asset_type:
        query = query.filter(SensorThreshold.asset_type == asset_type.strip().upper())

    if sensor_type:
        query = query.filter(SensorThreshold.sensor_type == sensor_type.strip().upper())

    if enabled is not None:
        query = query.filter(SensorThreshold.enabled.is_(enabled))

    if is_demo_default is not None:
        query = query.filter(SensorThreshold.is_demo_default.is_(is_demo_default))

    if scope:
        norm_scope = scope.strip().upper()
        if norm_scope == "ASSET":
            query = query.filter(SensorThreshold.asset_id.isnot(None))
        elif norm_scope == "ASSET_TYPE":
            query = query.filter(SensorThreshold.asset_type.isnot(None))
        else:
            raise APIError(
                "scope filter must be ASSET or ASSET_TYPE.", 400, "VALIDATION_ERROR"
            )

    return query.order_by(
        SensorThreshold.asset_id.asc(),
        SensorThreshold.asset_type.asc(),
        SensorThreshold.sensor_type.asc(),
    ).all()


def update_threshold(
    threshold_id: int,
    payload: dict[str, Any],
    current_user: User,
) -> SensorThreshold:
    """Update threshold limits, comparison mode, unit, or enabled status atomically."""
    if not isinstance(payload, dict):
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    if not UPDATABLE_THRESHOLD_FIELDS.intersection(payload.keys()):
        raise APIError(
            "At least one updatable threshold field is required.",
            400,
            "VALIDATION_ERROR",
        )

    reason = payload.get("reason")
    if reason is not None:
        if not isinstance(reason, str):
            raise APIError("reason must be a string.", 400, "VALIDATION_ERROR")
        reason = reason.strip() or None

    try:
        threshold = (
            SensorThreshold.query.filter_by(id=threshold_id).with_for_update().first()
        )
        if threshold is None:
            raise APIError(
                f"Sensor threshold {threshold_id} not found.",
                404,
                "THRESHOLD_NOT_FOUND",
            )

        previous_snapshot = threshold.snapshot()

        if "unit" in payload:
            _, new_unit = _validate_sensor_and_unit(
                threshold.sensor_type, payload["unit"]
            )
        else:
            new_unit = threshold.unit

        new_min = (
            _parse_finite_float(payload["min_value"], "min_value")
            if "min_value" in payload
            else threshold.min_value
        )
        new_max = (
            _parse_finite_float(payload["max_value"], "max_value")
            if "max_value" in payload
            else threshold.max_value
        )
        new_warn = (
            _parse_finite_float(payload["warning_threshold"], "warning_threshold")
            if "warning_threshold" in payload
            else threshold.warning_threshold
        )
        new_crit = (
            _parse_finite_float(payload["critical_threshold"], "critical_threshold")
            if "critical_threshold" in payload
            else threshold.critical_threshold
        )
        raw_mode = (
            payload["comparison_mode"]
            if "comparison_mode" in payload
            else threshold.comparison_mode
        )
        new_mode = _validate_threshold_bands(
            threshold.sensor_type,
            raw_mode,
            new_min,
            new_max,
            new_warn,
            new_crit,
        )

        new_enabled = (
            _parse_bool(payload["enabled"], "enabled")
            if "enabled" in payload
            else threshold.enabled
        )
        if "notes" in payload:
            raw_notes = payload["notes"]
            if raw_notes is not None and not isinstance(raw_notes, str):
                raise APIError("notes must be a string or null.", 400, "VALIDATION_ERROR")
            new_notes = raw_notes.strip() or None if isinstance(raw_notes, str) else None
        else:
            new_notes = threshold.notes

        old_enabled = threshold.enabled
        now = utc_now()

        threshold.unit = new_unit
        threshold.min_value = new_min
        threshold.max_value = new_max
        threshold.warning_threshold = new_warn
        threshold.critical_threshold = new_crit
        threshold.comparison_mode = new_mode
        threshold.enabled = new_enabled
        threshold.notes = new_notes
        threshold.is_demo_default = False
        threshold.config_source = "ADMIN_CONFIGURED"
        threshold.updated_by = current_user.id
        threshold.updated_at = now

        if old_enabled and not new_enabled:
            action = "DEACTIVATED"
        elif not old_enabled and new_enabled:
            action = "ACTIVATED"
        else:
            action = "UPDATED"

        audit = SensorThresholdAudit(
            threshold_id=threshold.id,
            scope_type="ASSET" if threshold.asset_id is not None else "ASSET_TYPE",
            asset_id=threshold.asset_id,
            asset_type=threshold.asset_type,
            sensor_type=threshold.sensor_type,
            action=action,
            previous_values=previous_snapshot,
            new_values=threshold.snapshot(),
            changed_by=current_user.id,
            reason=reason or f"Admin {action.lower()} threshold configuration.",
            created_at=now,
        )
        db.session.add(audit)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    return threshold


def set_threshold_enabled(
    threshold_id: int,
    enabled: bool,
    current_user: User,
    reason: Optional[str] = None,
) -> tuple[SensorThreshold, bool]:
    """Activate or deactivate a threshold configuration and record audit history."""
    threshold = get_threshold_or_404(threshold_id)
    if threshold.enabled == enabled:
        return threshold, False

    updated = update_threshold(
        threshold_id,
        {
            "enabled": enabled,
            "reason": reason
            or (
                "Admin activated threshold configuration."
                if enabled
                else "Admin deactivated threshold configuration."
            ),
        },
        current_user,
    )
    return updated, True


def list_threshold_audits(
    threshold_id: Optional[int] = None,
    asset_id: Optional[int] = None,
    sensor_type: Optional[str] = None,
    limit: int = 100,
) -> list[SensorThresholdAudit]:
    """Retrieve immutable threshold change audit entries newest-first."""
    query = SensorThresholdAudit.query

    if threshold_id is not None:
        get_threshold_or_404(threshold_id)
        query = query.filter(SensorThresholdAudit.threshold_id == threshold_id)

    if asset_id is not None:
        get_asset_or_404(asset_id)
        query = query.filter(SensorThresholdAudit.asset_id == asset_id)

    if sensor_type:
        query = query.filter(
            SensorThresholdAudit.sensor_type == sensor_type.strip().upper()
        )

    bounded_limit = max(1, min(limit, 500))
    return (
        query.order_by(
            SensorThresholdAudit.created_at.desc(), SensorThresholdAudit.id.desc()
        )
        .limit(bounded_limit)
        .all()
    )


def seed_demo_thresholds(
    asset_type: str = "HYDRAULIC_PUMP",
    actor_user_id: Optional[int] = None,
) -> int:
    """Idempotently populate demo defaults grounded in UCI Dataset 447 observed ranges."""
    normalized_type = asset_type.strip().upper()
    if not normalized_type:
        raise APIError("asset_type must be a non-empty string.", 400, "VALIDATION_ERROR")

    created_count = 0
    now = utc_now()

    for sensor_type, spec in UCI_DATASET_DEMO_THRESHOLDS.items():
        scope_key = build_threshold_scope_key(
            sensor_type=sensor_type, asset_type=normalized_type
        )
        existing = SensorThreshold.query.filter_by(scope_key=scope_key).first()
        if existing is not None:
            continue

        threshold = SensorThreshold(
            asset_id=None,
            asset_type=normalized_type,
            scope_key=scope_key,
            sensor_type=sensor_type,
            unit=spec["unit"],
            min_value=spec["min"],
            max_value=spec["max"],
            warning_threshold=spec["warn"],
            critical_threshold=spec["crit"],
            comparison_mode=spec["comparison_mode"],
            enabled=True,
            is_demo_default=True,
            config_source="UCI_DATASET_447_DEMO",
            notes=(
                "Initial demonstration threshold grounded in observed UCI Hydraulic Systems "
                "Dataset (ID 447) min/max bounds; editable or deactivatable by ADMIN."
            ),
            updated_by=actor_user_id,
            created_at=now,
            updated_at=now,
        )
        db.session.add(threshold)
        db.session.flush()

        db.session.add(
            SensorThresholdAudit(
                threshold_id=threshold.id,
                scope_type="ASSET_TYPE",
                asset_id=None,
                asset_type=normalized_type,
                sensor_type=sensor_type,
                action="SEEDED_DEMO",
                previous_values=None,
                new_values=threshold.snapshot(),
                changed_by=actor_user_id,
                reason="Initial demo configuration seeded from verified UCI Dataset 447 ranges.",
                created_at=now,
            )
        )
        created_count += 1

    db.session.commit()
    return created_count


def resolve_effective_threshold(asset: Asset, sensor_type: str) -> dict[str, Any]:
    """Resolve active threshold precedence: per-asset override -> asset-type default -> UNCONFIGURED."""
    cleaned_sensor = sensor_type.strip().upper()
    normalized_type = (asset.asset_type or "").strip().upper()

    per_asset = SensorThreshold.query.filter_by(
        asset_id=asset.id, sensor_type=cleaned_sensor
    ).first()
    if per_asset is not None:
        if per_asset.enabled:
            return {
                "configured": True,
                "threshold": per_asset,
                "source": "ASSET_OVERRIDE",
                "reason": "ACTIVE_ASSET_OVERRIDE",
            }
        return {
            "configured": False,
            "threshold": None,
            "source": "MISSING_CONFIGURATION",
            "reason": "ASSET_THRESHOLD_DEACTIVATED",
        }

    type_default = SensorThreshold.query.filter_by(
        asset_id=None, asset_type=normalized_type, sensor_type=cleaned_sensor
    ).first()
    if type_default is not None:
        if type_default.enabled:
            return {
                "configured": True,
                "threshold": type_default,
                "source": "ASSET_TYPE_DEFAULT",
                "reason": "ACTIVE_ASSET_TYPE_DEFAULT",
            }
        return {
            "configured": False,
            "threshold": None,
            "source": "MISSING_CONFIGURATION",
            "reason": "ASSET_TYPE_THRESHOLD_DEACTIVATED",
        }

    return {
        "configured": False,
        "threshold": None,
        "source": "MISSING_CONFIGURATION",
        "reason": "NO_THRESHOLD_CONFIGURED",
    }


def evaluate_sensor_reading_against_threshold(
    asset: Asset,
    sensor_type: str,
    numeric_value: float,
    raw_unit: Optional[Any],
) -> dict[str, Any]:
    """Validate physical range and classify threshold status without silent missing-config fallback."""
    cleaned_sensor = sensor_type.strip().upper()
    resolution = resolve_effective_threshold(asset, cleaned_sensor)

    if not resolution["configured"]:
        # Validate unit against known UCI catalog when applicable, otherwise require unit string.
        if cleaned_sensor in UCI_DATASET_DEMO_THRESHOLDS:
            canonical = UCI_DATASET_DEMO_THRESHOLDS[cleaned_sensor]["unit"]
            unit = (
                canonical
                if raw_unit is None
                else normalize_unit(str(raw_unit), canonical)
            )
        elif raw_unit is not None and isinstance(raw_unit, str) and raw_unit.strip():
            unit = raw_unit.strip()
        else:
            raise APIError(
                f"unit is required for sensor_type '{cleaned_sensor}' when no threshold is configured.",
                400,
                "VALIDATION_ERROR",
            )

        return {
            "unit": unit,
            "configured": False,
            "threshold_id": None,
            "threshold_source": resolution["source"],
            "configuration_reason": resolution["reason"],
            "status": "UNCONFIGURED",
            "alert_type": f"THRESHOLD_CONFIG_MISSING_{cleaned_sensor}",
            "alert_severity": "MEDIUM",
            "alert_description": (
                f"No active threshold configured for sensor '{cleaned_sensor}' on asset "
                f"{asset.asset_code} ({resolution['reason']}); reading {numeric_value:.2f} {unit} "
                f"cannot be classified as normal."
            ),
            "is_demo_default": False,
        }

    threshold: SensorThreshold = resolution["threshold"]
    unit = (
        threshold.unit
        if raw_unit is None
        else normalize_unit(str(raw_unit), threshold.unit)
    )

    if numeric_value < threshold.min_value or numeric_value > threshold.max_value:
        raise APIError(
            message=(
                f"Sensor '{cleaned_sensor}' value {numeric_value} is outside configured "
                f"limits [{threshold.min_value}, {threshold.max_value}] {threshold.unit}."
            ),
            status_code=400,
            error_code="PHYSICAL_LIMIT_EXCEEDED",
        )

    status = "NORMAL"
    alert_severity = None
    alert_description = None

    if threshold.comparison_mode == "ABOVE":
        if numeric_value >= threshold.critical_threshold:
            status = "CRITICAL"
            alert_severity = "CRITICAL"
            alert_description = (
                f"{cleaned_sensor} reading {numeric_value:.2f} {unit} reached critical threshold "
                f"(>= {threshold.critical_threshold} {unit})."
            )
        elif numeric_value > threshold.warning_threshold:
            status = "WARNING"
            alert_severity = "HIGH"
            alert_description = (
                f"{cleaned_sensor} reading {numeric_value:.2f} {unit} exceeded warning threshold "
                f"(> {threshold.warning_threshold} {unit})."
            )
    else:
        if numeric_value <= threshold.critical_threshold:
            status = "CRITICAL"
            alert_severity = "CRITICAL"
            alert_description = (
                f"{cleaned_sensor} reading {numeric_value:.2f} {unit} dropped to critical threshold "
                f"(<= {threshold.critical_threshold} {unit})."
            )
        elif numeric_value < threshold.warning_threshold:
            status = "WARNING"
            alert_severity = "HIGH"
            alert_description = (
                f"{cleaned_sensor} reading {numeric_value:.2f} {unit} dropped below warning threshold "
                f"(< {threshold.warning_threshold} {unit})."
            )

    return {
        "unit": unit,
        "configured": True,
        "threshold_id": threshold.id,
        "threshold_source": resolution["source"],
        "configuration_reason": resolution["reason"],
        "status": status,
        "alert_type": f"THRESHOLD_{cleaned_sensor}" if alert_severity else None,
        "alert_severity": alert_severity,
        "alert_description": alert_description,
        "is_demo_default": threshold.is_demo_default,
    }


def get_asset_effective_thresholds(asset_id: int) -> dict[str, Any]:
    """Return effective resolved thresholds and missing-config status for an asset."""
    asset = get_asset_or_404(asset_id)

    sensor_names = set(UCI_DATASET_DEMO_THRESHOLDS.keys())
    asset_custom = SensorThreshold.query.filter_by(asset_id=asset.id).all()
    type_custom = SensorThreshold.query.filter_by(
        asset_id=None, asset_type=(asset.asset_type or "").strip().upper()
    ).all()
    for row in [*asset_custom, *type_custom]:
        sensor_names.add(row.sensor_type)

    resolved = []
    configured_count = 0
    unconfigured_count = 0

    for sensor_name in sorted(sensor_names):
        res = resolve_effective_threshold(asset, sensor_name)
        if res["configured"]:
            configured_count += 1
            threshold_dict = res["threshold"].to_dict()
        else:
            unconfigured_count += 1
            threshold_dict = None

        resolved.append(
            {
                "sensor_type": sensor_name,
                "configured": res["configured"],
                "source": res["source"],
                "reason": res["reason"],
                "threshold": threshold_dict,
            }
        )

    return {
        "asset_id": asset.id,
        "asset_code": asset.asset_code,
        "asset_type": asset.asset_type,
        "configured_count": configured_count,
        "unconfigured_count": unconfigured_count,
        "effective_thresholds": resolved,
    }
