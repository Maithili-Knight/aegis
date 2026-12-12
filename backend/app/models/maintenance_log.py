from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now


class MaintenanceLog(db.Model):
    """Technician repair note or status activity attached to a work order."""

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
    notes = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    work_order = db.relationship("WorkOrder", back_populates="maintenance_logs")
    technician = db.relationship("User", back_populates="maintenance_logs")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "work_order_id": self.work_order_id,
            "technician_id": self.technician_id,
            "notes": self.notes,
            "created_at": to_utc_iso(self.created_at),
        }
