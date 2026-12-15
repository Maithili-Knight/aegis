from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now

VALID_THRESHOLD_AUDIT_ACTIONS = (
    "CREATED",
    "UPDATED",
    "DEACTIVATED",
    "ACTIVATED",
    "SEEDED_DEMO",
)


class SensorThresholdAudit(db.Model):
    """Immutable audit log of sensor threshold configuration changes."""

    __tablename__ = "sensor_threshold_audits"

    id = db.Column(db.Integer, primary_key=True)
    threshold_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "sensor_thresholds.id",
            name="fk_threshold_audits_threshold_id",
            ondelete="SET NULL",
        ),
        nullable=True,
        index=True,
    )
    scope_type = db.Column(db.String(20), nullable=False)
    asset_id = db.Column(db.Integer, nullable=True, index=True)
    asset_type = db.Column(db.String(80), nullable=True, index=True)
    sensor_type = db.Column(db.String(32), nullable=False, index=True)
    action = db.Column(db.String(32), nullable=False)
    previous_values = db.Column(db.JSON, nullable=True)
    new_values = db.Column(db.JSON, nullable=False)
    changed_by = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            name="fk_threshold_audits_changed_by",
            ondelete="SET NULL",
        ),
        nullable=True,
        index=True,
    )
    reason = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    threshold = db.relationship("SensorThreshold", back_populates="audits")
    actor = db.relationship("User", foreign_keys=[changed_by])

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "threshold_id": self.threshold_id,
            "scope_type": self.scope_type,
            "asset_id": self.asset_id,
            "asset_type": self.asset_type,
            "sensor_type": self.sensor_type,
            "action": self.action,
            "previous_values": self.previous_values,
            "new_values": self.new_values,
            "changed_by": self.changed_by,
            "changed_by_name": self.actor.name if self.actor else None,
            "reason": self.reason,
            "created_at": to_utc_iso(self.created_at),
        }
