from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now

VALID_COMPARISON_MODES = ("ABOVE", "BELOW")


def build_threshold_scope_key(
    sensor_type: str,
    asset_id: int | None = None,
    asset_type: str | None = None,
) -> str:
    """Build deterministic uniqueness key for per-asset or asset-type thresholds."""
    normalized_sensor = sensor_type.strip().upper()
    if asset_id is not None:
        return f"ASSET:{asset_id}:{normalized_sensor}"
    if asset_type is not None:
        return f"TYPE:{asset_type.strip().upper()}:{normalized_sensor}"
    raise ValueError("Either asset_id or asset_type must be provided.")


class SensorThreshold(db.Model):
    """Admin-controlled operating limits and alert thresholds for a sensor."""

    __tablename__ = "sensor_thresholds"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(
        db.Integer,
        db.ForeignKey("assets.id", name="fk_sensor_thresholds_asset_id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    asset_type = db.Column(db.String(80), nullable=True, index=True)
    scope_key = db.Column(db.String(160), nullable=False, unique=True)
    sensor_type = db.Column(db.String(32), nullable=False, index=True)
    unit = db.Column(db.String(24), nullable=False)
    min_value = db.Column(db.Float, nullable=False)
    max_value = db.Column(db.Float, nullable=False)
    warning_threshold = db.Column(db.Float, nullable=False)
    critical_threshold = db.Column(db.Float, nullable=False)
    comparison_mode = db.Column(db.String(16), nullable=False, default="ABOVE")
    enabled = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    is_demo_default = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    config_source = db.Column(
        db.String(64), nullable=False, default="ADMIN_CONFIGURED", server_default="ADMIN_CONFIGURED"
    )
    notes = db.Column(db.Text, nullable=True)
    updated_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", name="fk_sensor_thresholds_updated_by", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    asset = db.relationship("Asset", back_populates="thresholds")
    updater = db.relationship("User", foreign_keys=[updated_by])
    audits = db.relationship(
        "SensorThresholdAudit",
        back_populates="threshold",
        order_by="SensorThresholdAudit.created_at.desc(), SensorThresholdAudit.id.desc()",
        lazy="select",
    )

    def snapshot(self) -> dict[str, Any]:
        """Serializable configuration snapshot for immutable audit logs."""
        return {
            "asset_id": self.asset_id,
            "asset_type": self.asset_type,
            "sensor_type": self.sensor_type,
            "unit": self.unit,
            "min_value": self.min_value,
            "max_value": self.max_value,
            "warning_threshold": self.warning_threshold,
            "critical_threshold": self.critical_threshold,
            "comparison_mode": self.comparison_mode,
            "enabled": self.enabled,
            "is_demo_default": self.is_demo_default,
            "config_source": self.config_source,
            "notes": self.notes,
        }

    def to_dict(self, include_audits: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "scope_type": "ASSET" if self.asset_id is not None else "ASSET_TYPE",
            "asset_id": self.asset_id,
            "asset_code": self.asset.asset_code if self.asset else None,
            "asset_type": self.asset_type,
            "sensor_type": self.sensor_type,
            "unit": self.unit,
            "min_value": self.min_value,
            "max_value": self.max_value,
            "warning_threshold": self.warning_threshold,
            "critical_threshold": self.critical_threshold,
            "comparison_mode": self.comparison_mode,
            "enabled": self.enabled,
            "is_demo_default": self.is_demo_default,
            "config_source": self.config_source,
            "notes": self.notes,
            "updated_by": self.updated_by,
            "updated_by_name": self.updater.name if self.updater else None,
            "created_at": to_utc_iso(self.created_at),
            "updated_at": to_utc_iso(self.updated_at),
        }
        if include_audits:
            payload["audits"] = [audit.to_dict() for audit in self.audits]
        return payload
