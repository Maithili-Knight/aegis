"""Thread-safe, RBAC-scoped WebSocket broadcast hub for live AEGIS telemetry & operations."""

from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from app.utils.datetime_utils import to_utc_iso, utc_now

ALLOWED_CHANNELS_BY_ROLE: dict[str, frozenset[str]] = {
    "ADMIN": frozenset({"sensors", "predictions", "alerts", "work_orders", "models"}),
    "MAINTENANCE_MANAGER": frozenset(
        {"sensors", "predictions", "alerts", "work_orders", "models"}
    ),
    "TECHNICIAN": frozenset({"sensors", "predictions", "work_orders"}),
}

EVENT_CHANNEL_MAP: dict[str, str] = {
    "sensor.ingested": "sensors",
    "prediction.generated": "predictions",
    "alert.created": "alerts",
    "alert.updated": "alerts",
    "work_order.created": "work_orders",
    "work_order.assigned": "work_orders",
    "work_order.status_changed": "work_orders",
    "maintenance_log.recorded": "work_orders",
    "model.retrained": "models",
    "model.promoted": "models",
    "model.rolled_back": "models",
}


@dataclass
class _Subscriber:
    client_id: str
    ws: Any
    user_id: int
    role: str
    channels: set[str] = field(default_factory=set)
    send_lock: threading.Lock = field(default_factory=threading.Lock)


class RealtimeHub:
    """In-memory WebSocket connection registry with per-role channel enforcement."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._subscribers: dict[str, _Subscriber] = {}

    @staticmethod
    def allowed_channels_for_role(role: str) -> frozenset[str]:
        return ALLOWED_CHANNELS_BY_ROLE.get(role, frozenset())

    def resolve_channels(self, role: str, requested: Optional[list[str]] = None) -> set[str]:
        allowed = self.allowed_channels_for_role(role)
        if not requested:
            return set(allowed)
        cleaned = {str(ch).strip().lower() for ch in requested if str(ch).strip()}
        return cleaned.intersection(allowed)

    def register(
        self,
        ws: Any,
        user_id: int,
        role: str,
        requested_channels: Optional[list[str]] = None,
    ) -> _Subscriber:
        client_id = uuid.uuid4().hex
        channels = self.resolve_channels(role, requested_channels)
        sub = _Subscriber(
            client_id=client_id,
            ws=ws,
            user_id=user_id,
            role=role,
            channels=channels,
        )
        with self._lock:
            self._subscribers[client_id] = sub
        return sub

    def update_channels(self, client_id: str, requested_channels: list[str]) -> set[str]:
        with self._lock:
            sub = self._subscribers.get(client_id)
            if sub is None:
                return set()
            sub.channels = self.resolve_channels(sub.role, requested_channels)
            return set(sub.channels)

    def unregister(self, client_id: str) -> None:
        with self._lock:
            self._subscribers.pop(client_id, None)

    def connected_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def send_direct(self, sub: _Subscriber, payload: dict[str, Any]) -> bool:
        encoded = json.dumps(payload, default=str)
        try:
            with sub.send_lock:
                sub.ws.send(encoded)
            return True
        except Exception:
            self.unregister(sub.client_id)
            return False

    def broadcast(
        self,
        event_type: str,
        data: dict[str, Any],
        target_user_ids: Optional[set[int]] = None,
    ) -> int:
        channel = EVENT_CHANNEL_MAP.get(event_type)
        if not channel:
            return 0

        envelope = {
            "event_id": uuid.uuid4().hex,
            "type": event_type,
            "channel": channel,
            "timestamp": to_utc_iso(utc_now()),
            "data": data,
        }

        with self._lock:
            candidates = list(self._subscribers.values())

        delivered = 0
        for sub in candidates:
            if channel not in self.allowed_channels_for_role(sub.role):
                continue
            if channel not in sub.channels:
                continue

            # Technicians only receive work-order and maintenance-log updates assigned to them.
            if channel == "work_orders" and sub.role == "TECHNICIAN":
                if not target_user_ids or sub.user_id not in target_user_ids:
                    continue

            if self.send_direct(sub, envelope):
                delivered += 1

        return delivered


realtime_hub = RealtimeHub()


def emit_realtime_event(
    event_type: str,
    data: dict[str, Any],
    target_user_ids: Optional[set[int]] = None,
) -> int:
    """Best-effort post-commit WebSocket broadcast."""
    try:
        return realtime_hub.broadcast(event_type, data, target_user_ids=target_user_ids)
    except Exception:
        return 0
