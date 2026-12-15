from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now


class MLTrainingRun(db.Model):
    """Audit record for controlled model retraining evaluations and promotion decisions."""

    __tablename__ = "ml_training_runs"

    id = db.Column(db.Integer, primary_key=True)
    run_code = db.Column(db.String(64), unique=True, nullable=False, index=True)
    triggered_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    base_model_version = db.Column(db.String(32), nullable=False)
    candidate_model_version = db.Column(db.String(32), nullable=True, index=True)
    dataset_version = db.Column(db.String(64), nullable=False)
    feature_version = db.Column(db.String(32), nullable=False)
    status = db.Column(db.String(32), nullable=False, index=True)
    split_strategy = db.Column(db.String(120), nullable=False)
    candidate_summary = db.Column(db.JSON, nullable=False)
    metrics = db.Column(db.JSON, nullable=True)
    validation_passed = db.Column(db.Boolean, nullable=False, default=False)
    validation_gates = db.Column(db.JSON, nullable=False)
    comparison_summary = db.Column(db.JSON, nullable=True)
    artifact_dir = db.Column(db.String(255), nullable=True)
    approval_notes = db.Column(db.Text, nullable=True)
    approved_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    trigger_user = db.relationship("User", foreign_keys=[triggered_by])
    approver = db.relationship("User", foreign_keys=[approved_by])

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "run_code": self.run_code,
            "triggered_by": self.triggered_by,
            "triggered_by_name": self.trigger_user.name if self.trigger_user else None,
            "base_model_version": self.base_model_version,
            "candidate_model_version": self.candidate_model_version,
            "dataset_version": self.dataset_version,
            "feature_version": self.feature_version,
            "status": self.status,
            "split_strategy": self.split_strategy,
            "candidate_summary": self.candidate_summary,
            "metrics": self.metrics,
            "validation_passed": self.validation_passed,
            "validation_gates": self.validation_gates,
            "comparison_summary": self.comparison_summary,
            "artifact_dir": self.artifact_dir,
            "approval_notes": self.approval_notes,
            "approved_by": self.approved_by,
            "approved_by_name": self.approver.name if self.approver else None,
            "approved_at": to_utc_iso(self.approved_at),
            "created_at": to_utc_iso(self.created_at),
        }
