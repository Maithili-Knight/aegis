from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now


class MLModelVersion(db.Model):
    """Tracked ML classification model versions supporting controlled promotion & rollback."""

    __tablename__ = "ml_model_versions"

    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.String(32), unique=True, nullable=False, index=True)
    parent_version = db.Column(db.String(32), nullable=True)
    training_run_id = db.Column(
        db.Integer, db.ForeignKey("ml_training_runs.id", ondelete="SET NULL"), nullable=True
    )
    dataset_version = db.Column(db.String(64), nullable=False)
    feature_version = db.Column(db.String(32), nullable=False)
    model_family = db.Column(db.String(64), nullable=False, default="hist_gradient_boosting")
    artifact_path = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(32), nullable=False, index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=False, index=True)
    metrics = db.Column(db.JSON, nullable=True)
    promoted_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    promoted_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    promoter = db.relationship("User", foreign_keys=[promoted_by])

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "parent_version": self.parent_version,
            "training_run_id": self.training_run_id,
            "dataset_version": self.dataset_version,
            "feature_version": self.feature_version,
            "model_family": self.model_family,
            "artifact_path": self.artifact_path,
            "status": self.status,
            "is_active": self.is_active,
            "metrics": self.metrics,
            "promoted_by": self.promoted_by,
            "promoted_by_name": self.promoter.name if self.promoter else None,
            "promoted_at": to_utc_iso(self.promoted_at),
            "created_at": to_utc_iso(self.created_at),
        }
