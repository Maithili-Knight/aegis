from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now

VALID_LOG_ACTION_TYPES = (
    "NOTE",
    "ASSIGNMENT",
    "STATUS_CHANGE",
    "REPAIR_ACTION",
    "COMPLETION",
)


class MaintenanceLog(db.Model):
    """Immutable technician repair note, status transition, or completion activity."""

    __tablename__ = "maintenance_logs"

    id = db.Column(db.Integer, primary_key=True)
    work_order_id = db.Column(
        db.Integer,
        db.ForeignKey("work_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    technician_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    action_type = db.Column(
        db.String(40), nullable=False, default="NOTE", server_default="NOTE"
    )
    repair_action = db.Column(db.String(200), nullable=True)
    previous_status = db.Column(db.String(30), nullable=True)
    new_status = db.Column(db.String(30), nullable=True)
    notes = db.Column(db.Text, nullable=False)
    completion_summary = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    work_order = db.relationship("WorkOrder", back_populates="maintenance_logs")
    technician = db.relationship("User", back_populates="maintenance_logs")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "work_order_id": self.work_order_id,
            "technician_id": self.technician_id,
            "author_name": self.technician.name if self.technician else None,
            "author_role": self.technician.role if self.technician else None,
            "action_type": self.action_type,
            "repair_action": self.repair_action,
            "previous_status": self.previous_status,
            "new_status": self.new_status,
            "notes": self.notes,
            "completion_summary": self.completion_summary,
            "created_at": to_utc_iso(self.created_at),
        }
