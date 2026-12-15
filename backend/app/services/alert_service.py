from typing import Any, Optional

from app.extensions import db
from app.models.alert import VALID_ALERT_SEVERITIES, VALID_ALERT_STATUSES, Alert
from app.services.asset_service import get_asset_or_404
from app.services.realtime_service import emit_realtime_event
from app.utils.datetime_utils import utc_now
from app.utils.errors import APIError

SEVERITY_RANK = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
    "CRITICAL": 4,
}


def create_or_update_alert(
    asset_id: int,
    alert_type: str,
    severity: str,
    description: str,
) -> tuple[Alert, bool]:
    """Create an OPEN alert unless an active OPEN/ACKNOWLEDGED alert of the same type exists.

    Returns (alert, created_new) to prevent duplicate alert spam.
    """
    normalized_severity = severity.strip().upper()
    if normalized_severity not in VALID_ALERT_SEVERITIES:
        normalized_severity = "MEDIUM"

    existing = (
        Alert.query.filter(
            Alert.asset_id == asset_id,
            Alert.alert_type == alert_type,
            Alert.status.in_(("OPEN", "ACKNOWLEDGED")),
        )
        .order_by(Alert.created_at.desc(), Alert.id.desc())
        .first()
    )

    if existing is not None:
        if SEVERITY_RANK.get(normalized_severity, 0) > SEVERITY_RANK.get(existing.severity, 0):
            existing.severity = normalized_severity
        existing.description = description
        existing.updated_at = utc_now()
        return existing, False

    alert = Alert(
        asset_id=asset_id,
        alert_type=alert_type,
        severity=normalized_severity,
        description=description,
        status="OPEN",
    )
    db.session.add(alert)
    return alert, True


def list_alerts(
    asset_id: Optional[int] = None,
    status: Optional[str] = None,
    severity: Optional[str] = None,
    limit: int = 100,
) -> list[Alert]:
    """List alerts with optional asset_id, status, and severity filters."""
    query = Alert.query

    if asset_id is not None:
        get_asset_or_404(asset_id)
        query = query.filter_by(asset_id=asset_id)

    if status:
        norm_status = status.strip().upper()
        if norm_status not in VALID_ALERT_STATUSES:
            raise APIError(
                f"Invalid alert status '{status}'. Must be one of: {', '.join(VALID_ALERT_STATUSES)}.",
                400,
                "VALIDATION_ERROR",
            )
        query = query.filter_by(status=norm_status)

    if severity:
        norm_sev = severity.strip().upper()
        if norm_sev not in VALID_ALERT_SEVERITIES:
            raise APIError(
                f"Invalid alert severity '{severity}'. Must be one of: {', '.join(VALID_ALERT_SEVERITIES)}.",
                400,
                "VALIDATION_ERROR",
            )
        query = query.filter_by(severity=norm_sev)

    bounded_limit = max(1, min(limit, 500))
    return query.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(bounded_limit).all()


def get_alert_or_404(alert_id: int) -> Alert:
    """Fetch an alert by ID or raise 404."""
    if alert_id <= 0:
        raise APIError(f"Alert with id {alert_id} was not found.", 404, "ALERT_NOT_FOUND")
    alert = db.session.get(Alert, alert_id)
    if alert is None:
        raise APIError(f"Alert with id {alert_id} was not found.", 404, "ALERT_NOT_FOUND")
    return alert


def update_alert_status(alert_id: int, data: dict[str, Any]) -> Alert:
    """Update an alert's workflow status (OPEN -> ACKNOWLEDGED -> RESOLVED)."""
    if not isinstance(data, dict):
        raise APIError("Request body must be a JSON object.", 400, "VALIDATION_ERROR")

    alert = get_alert_or_404(alert_id)
    raw_status = (data.get("status") or "").strip().upper()
    if raw_status not in VALID_ALERT_STATUSES:
        raise APIError(
            f"status must be one of: {', '.join(VALID_ALERT_STATUSES)}.",
            400,
            "VALIDATION_ERROR",
        )

    alert.status = raw_status
    alert.updated_at = utc_now()
    db.session.commit()

    emit_realtime_event(
        "alert.updated",
        {
            "alert_id": alert.id,
            "asset_id": alert.asset_id,
            "alert_type": alert.alert_type,
            "severity": alert.severity,
            "status": alert.status,
        },
    )
    return alert
