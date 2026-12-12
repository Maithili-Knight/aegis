from typing import Any

from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now

VALID_ROLES = ("ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN")


class User(db.Model):
    """Platform user with role-based access control."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(32), nullable=False, default="TECHNICIAN")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    assigned_work_orders = db.relationship(
        "WorkOrder",
        foreign_keys="WorkOrder.assigned_to",
        back_populates="assignee",
        lazy="select",
    )
    created_work_orders = db.relationship(
        "WorkOrder",
        foreign_keys="WorkOrder.created_by",
        back_populates="creator",
        lazy="select",
    )
    maintenance_logs = db.relationship(
        "MaintenanceLog",
        back_populates="technician",
        lazy="select",
    )

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "role": self.role,
            "created_at": to_utc_iso(self.created_at),
        }
