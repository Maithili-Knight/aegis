from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now

VALID_WORK_ORDER_PRIORITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
VALID_WORK_ORDER_STATUSES = ("OPEN", "IN_PROGRESS", "COMPLETED", "CANCELLED")


class WorkOrder(db.Model):
    """Maintenance work order assigned to a technician for an asset."""

    __tablename__ = "work_orders"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(
        db.Integer, db.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_to = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    priority = db.Column(db.String(20), nullable=False, default="MEDIUM")
    status = db.Column(db.String(30), nullable=False, default="OPEN")
    description = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    asset = db.relationship("Asset", back_populates="work_orders")
    assignee = db.relationship(
        "User", foreign_keys=[assigned_to], back_populates="assigned_work_orders"
    )
    creator = db.relationship(
        "User", foreign_keys=[created_by], back_populates="created_work_orders"
    )
    maintenance_logs = db.relationship(
        "MaintenanceLog",
        back_populates="work_order",
        cascade="all, delete-orphan",
        lazy="select",
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "asset_id": self.asset_id,
            "assigned_to": self.assigned_to,
            "created_by": self.created_by,
            "priority": self.priority,
            "status": self.status,
            "description": self.description,
            "created_at": to_utc_iso(self.created_at),
            "completed_at": to_utc_iso(self.completed_at),
        }
