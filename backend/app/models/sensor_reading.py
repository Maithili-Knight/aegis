from typing import Any

from app.extensions import db
from app.utils.datetime_utils import to_utc_iso, utc_now


class SensorReading(db.Model):
    """Time-series telemetry measurement linked to an industrial asset."""

    __tablename__ = "sensor_readings"
    __table_args__ = (
        db.UniqueConstraint(
            "asset_id",
            "sensor_type",
            "ingestion_id",
            name="uq_sensor_reading_asset_type_ingestion",
        ),
        db.Index("ix_sensor_readings_asset_type_ts", "asset_id", "sensor_type", "timestamp"),
    )

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(
        db.Integer, db.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sensor_type = db.Column(db.String(32), nullable=False, index=True)
    value = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(32), nullable=False)
    timestamp = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    source = db.Column(db.String(64), nullable=False, default="sensor_api")
    ingestion_id = db.Column(db.String(128), nullable=False, index=True)

    asset = db.relationship("Asset", back_populates="sensor_readings")

    @property
    def is_simulated(self) -> bool:
        src = (self.source or "").strip().lower()
        return src.startswith(("simulator", "seed", "synthetic"))

    def to_dict(self) -> dict[str, Any]:
        simulated = self.is_simulated
        return {
            "id": self.id,
            "asset_id": self.asset_id,
            "sensor_type": self.sensor_type,
            "value": self.value,
            "unit": self.unit,
            "timestamp": to_utc_iso(self.timestamp),
            "source": self.source,
            "is_simulated": simulated,
            "telemetry_origin": "SIMULATED" if simulated else "LIVE_TELEMETRY",
            "ingestion_id": self.ingestion_id,
        }
