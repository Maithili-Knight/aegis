from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now

VALID_OUTCOME_CATEGORIES = (
    "CONFIRMED_FAILURE",
    "CONFIRMED_NO_FAILURE",
    "INCONCLUSIVE",
    "CORRECTIVE_ACTION_PERFORMED",
    "PREVENTIVE_MAINTENANCE",
)


class MaintenanceOutcome(db.Model):
    """Explicitly verified engineering outcome for a completed maintenance work order.

    A closed work order never becomes an ML training label automatically. Only records
    with explicit root-cause verification (`label_verified=True` and valid telemetry)
    are eligible for controlled retraining.
    """

    __tablename__ = "maintenance_outcomes"

    id = db.Column(db.Integer, primary_key=True)
    work_order_id = db.Column(
        db.Integer,
        db.ForeignKey("work_orders.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    asset_id = db.Column(
        db.Integer,
        db.ForeignKey("assets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    prediction_id = db.Column(
        db.Integer,
        db.ForeignKey("predictions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    outcome_category = db.Column(db.String(40), nullable=False, index=True)
    verified_leakage_class = db.Column(db.Integer, nullable=True)
    label_verified = db.Column(db.Boolean, nullable=False, default=False)
    eligible_for_training = db.Column(db.Boolean, nullable=False, default=False, index=True)
    exclusion_reason = db.Column(db.String(255), nullable=True)
    verification_notes = db.Column(db.Text, nullable=False)
    operating_group = db.Column(db.String(120), nullable=False)
    telemetry_window_start = db.Column(db.DateTime(timezone=True), nullable=True)
    telemetry_window_end = db.Column(db.DateTime(timezone=True), nullable=True)
    reading_count = db.Column(db.Integer, nullable=False, default=0)
    distinct_sensor_count = db.Column(db.Integer, nullable=False, default=0)
    contains_simulated = db.Column(db.Boolean, nullable=False, default=False)
    data_quality_status = db.Column(db.String(40), nullable=False, default="INSUFFICIENT_DATA")
    feature_snapshot = db.Column(db.JSON, nullable=True)
    verified_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    verified_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    work_order = db.relationship("WorkOrder", backref=db.backref("outcome", uselist=False))
    asset = db.relationship("Asset")
    verifier = db.relationship("User", foreign_keys=[verified_by])

    def to_dict(self, include_features: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "work_order_id": self.work_order_id,
            "asset_id": self.asset_id,
            "asset_code": self.asset.asset_code if self.asset else None,
            "prediction_id": self.prediction_id,
            "outcome_category": self.outcome_category,
            "verified_leakage_class": self.verified_leakage_class,
            "label_verified": self.label_verified,
            "eligible_for_training": self.eligible_for_training,
            "exclusion_reason": self.exclusion_reason,
            "verification_notes": self.verification_notes,
            "operating_group": self.operating_group,
            "telemetry_window_start": to_utc_iso(self.telemetry_window_start),
            "telemetry_window_end": to_utc_iso(self.telemetry_window_end),
            "reading_count": self.reading_count,
            "distinct_sensor_count": self.distinct_sensor_count,
            "contains_simulated": self.contains_simulated,
            "data_quality_status": self.data_quality_status,
            "verified_by": self.verified_by,
            "verified_by_name": self.verifier.name if self.verifier else None,
            "verified_at": to_utc_iso(self.verified_at),
            "created_at": to_utc_iso(self.created_at),
        }
        if include_features:
            payload["feature_snapshot"] = self.feature_snapshot
        return payload
