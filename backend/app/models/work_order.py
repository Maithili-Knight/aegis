from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now

VALID_WORK_ORDER_PRIORITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
VALID_WORK_ORDER_STATUSES = (
    "OPEN",
    "ASSIGNED",
    "IN_PROGRESS",
    "ON_HOLD",
    "COMPLETED",
    "CANCELLED",
)
ACTIVE_WORK_ORDER_STATUSES = ("OPEN", "ASSIGNED", "IN_PROGRESS", "ON_HOLD")
TERMINAL_WORK_ORDER_STATUSES = ("COMPLETED", "CANCELLED")


class WorkOrder(db.Model):
    """Maintenance work order assigned to a technician for an asset or alert."""

    __tablename__ = "work_orders"
    __table_args__ = (
        db.Index("ix_work_orders_alert_status", "alert_id", "status"),
    )

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(
        db.Integer, db.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alert_id = db.Column(
        db.Integer,
        db.ForeignKey("alerts.id", name="fk_work_orders_alert_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assigned_to = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title = db.Column(db.String(160), nullable=True)
    priority = db.Column(db.String(20), nullable=False, default="MEDIUM")
    status = db.Column(db.String(30), nullable=False, default="OPEN")
    description = db.Column(db.Text, nullable=False)
    due_date = db.Column(db.DateTime(timezone=True), nullable=True)
    version = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=True, default=utc_now, onupdate=utc_now
    )
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    asset = db.relationship("Asset", back_populates="work_orders")
    alert = db.relationship("Alert", back_populates="work_orders")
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
        order_by="MaintenanceLog.created_at.asc(), MaintenanceLog.id.asc()",
        lazy="select",
    )

    def to_dict(self, include_logs: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "asset_id": self.asset_id,
            "alert_id": self.alert_id,
            "assigned_to": self.assigned_to,
            "created_by": self.created_by,
            "title": self.title,
            "priority": self.priority,
            "status": self.status,
            "description": self.description,
            "due_date": to_utc_iso(self.due_date),
            "version": self.version,
            "created_at": to_utc_iso(self.created_at),
            "updated_at": to_utc_iso(self.updated_at or self.created_at),
            "completed_at": to_utc_iso(self.completed_at),
            "asset_code": self.asset.asset_code if self.asset else None,
            "assigned_to_name": self.assignee.name if self.assignee else None,
            "created_by_name": self.creator.name if self.creator else None,
        }
        if include_logs:
            payload["maintenance_logs"] = [log.to_dict() for log in self.maintenance_logs]
        return payload
