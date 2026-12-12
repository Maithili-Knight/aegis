from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now

SCORE_DISCLAIMER = (
    "Derived heuristic health index (0-100) and uncalibrated model class scores; "
    "not a calibrated real-world failure probability."
)


class Prediction(db.Model):
    """Machine-learning health prediction, SHAP explanation, and anomaly snapshot."""

    __tablename__ = "predictions"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(
        db.Integer, db.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    predicted_class = db.Column(db.Integer, nullable=False, default=0)
    predicted_condition = db.Column(db.String(64), nullable=False)
    class_probabilities = db.Column(db.JSON, nullable=False, default=dict)
    health_score = db.Column(db.Float, nullable=False)
    model_version = db.Column(db.String(64), nullable=False)
    top_features = db.Column(db.JSON, nullable=False, default=list)
    explanation = db.Column(db.Text, nullable=False, default="")
    is_anomaly = db.Column(db.Boolean, nullable=False, default=False)
    anomaly_score = db.Column(db.Float, nullable=False, default=0.0)
    anomaly_type = db.Column(db.String(64), nullable=False, default="NORMAL")
    data_validity_status = db.Column(db.String(64), nullable=False, default="VALID")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    asset = db.relationship("Asset", back_populates="predictions")

    def to_dict(self, include_explanation: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "asset_id": self.asset_id,
            "predicted_leakage_class": self.predicted_class,
            "predicted_condition": self.predicted_condition,
            "class_probabilities": self.class_probabilities,
            "derived_health_score": self.health_score,
            "model_version": self.model_version,
            "prediction_timestamp": to_utc_iso(self.created_at),
            "anomaly_status": {
                "is_anomaly": self.is_anomaly,
                "anomaly_score": self.anomaly_score,
                "anomaly_type": self.anomaly_type,
            },
            "data_validity_status": self.data_validity_status,
            "score_disclaimer": SCORE_DISCLAIMER,
        }
        if include_explanation:
            payload["top_contributing_features"] = self.top_features
            payload["explanation"] = self.explanation
        return payload

    def to_explanation_dict(self) -> dict[str, Any]:
        return {
            "prediction_id": self.id,
            "asset_id": self.asset_id,
            "predicted_leakage_class": self.predicted_class,
            "predicted_condition": self.predicted_condition,
            "class_probabilities": self.class_probabilities,
            "model_version": self.model_version,
            "prediction_timestamp": to_utc_iso(self.created_at),
            "top_contributing_features": self.top_features,
            "explanation": self.explanation,
            "score_disclaimer": SCORE_DISCLAIMER,
        }
