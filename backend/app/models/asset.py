from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now

VALID_CRITICALITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
VALID_ASSET_STATUSES = (
    "OPERATIONAL",
    "WARNING",
    "CRITICAL",
    "UNDER_MAINTENANCE",
    "DECOMMISSIONED",
)


class Asset(db.Model):
    """Industrial pump or hydraulic asset monitored by AEGIS."""

    __tablename__ = "assets"

    id = db.Column(db.Integer, primary_key=True)
    asset_code = db.Column(db.String(64), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    asset_type = db.Column(db.String(80), nullable=False)
    location = db.Column(db.String(150), nullable=False)
    manufacturer = db.Column(db.String(120), nullable=True)
    model = db.Column(db.String(120), nullable=True)
    installation_date = db.Column(db.Date, nullable=True)
    criticality = db.Column(db.String(20), nullable=False, default="MEDIUM")
    status = db.Column(db.String(30), nullable=False, default="OPERATIONAL")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    sensor_readings = db.relationship(
        "SensorReading",
        back_populates="asset",
        cascade="all, delete-orphan",
        lazy="select",
    )
    predictions = db.relationship(
        "Prediction",
        back_populates="asset",
        cascade="all, delete-orphan",
        lazy="select",
    )
    alerts = db.relationship(
        "Alert",
        back_populates="asset",
        cascade="all, delete-orphan",
        lazy="select",
    )
    work_orders = db.relationship(
        "WorkOrder",
        back_populates="asset",
        cascade="all, delete-orphan",
        lazy="select",
    )
    thresholds = db.relationship(
        "SensorThreshold",
        back_populates="asset",
        cascade="all, delete-orphan",
        lazy="select",
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "asset_code": self.asset_code,
            "name": self.name,
            "asset_type": self.asset_type,
            "location": self.location,
            "manufacturer": self.manufacturer,
            "model": self.model,
            "installation_date": (
                self.installation_date.isoformat() if self.installation_date else None
            ),
            "criticality": self.criticality,
            "status": self.status,
            "created_at": to_utc_iso(self.created_at),
        }
