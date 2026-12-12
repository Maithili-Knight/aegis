from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now


class Prediction(db.Model):
    """Machine-learning health prediction record for an asset."""

    __tablename__ = "predictions"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(
        db.Integer, db.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    health_score = db.Column(db.Float, nullable=False)
    predicted_condition = db.Column(db.String(64), nullable=False)
    model_version = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    asset = db.relationship("Asset", back_populates="predictions")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "asset_id": self.asset_id,
            "health_score": self.health_score,
            "predicted_condition": self.predicted_condition,
            "model_version": self.model_version,
            "created_at": to_utc_iso(self.created_at),
        }
