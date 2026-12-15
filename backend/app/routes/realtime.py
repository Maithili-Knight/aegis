"""Authenticated WebSocket endpoint for live AEGIS fleet telemetry and workflow events."""

from __future__ import annotations

import json
from typing import Optional

from flask import current_app, request
from flask_jwt_extended import decode_token

from app.extensions import db, sock
from app.models.user import User
from app.services.realtime_service import realtime_hub
from app.utils.datetime_utils import to_utc_iso, utc_now


def _extract_ws_token() -> Optional[str]:
    auth_header = (request.headers.get("Authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        candidate = auth_header[7:].strip()
        if candidate:
            return candidate
    query_token = (request.args.get("token") or "").strip()
    return query_token or None


def _close_unauthorized(ws, reason: str) -> None:
    try:
        ws.send(
            json.dumps(
                {
                    "type": "error",
                    "code": "UNAUTHORIZED",
                    "message": reason,
                }
            )
        )
    except Exception:
        pass
    try:
        ws.close(4401, reason)
    except Exception:
        pass


@sock.route("/api/ws")
def websocket_stream(ws) -> None:
    """Authenticate JWT, enforce RBAC channel subscriptions, and stream live events."""
    token = _extract_ws_token()
    if not token:
        _close_unauthorized(ws, "Authentication token is required.")
        return

    user: Optional[User] = None
    try:
        decoded = decode_token(token)
        user_id = int(decoded.get("sub"))
        user = db.session.get(User, user_id)
    except Exception:
        _close_unauthorized(ws, "Invalid or expired authentication token.")
        db.session.remove()
        return

    if user is None:
        _close_unauthorized(ws, "Authenticated user no longer exists.")
        db.session.remove()
        return

    user_id = user.id
    user_role = user.role
    # Release DB connection immediately so idle sockets never hold pool connections.
    db.session.remove()

    raw_channels = (request.args.get("channels") or "").strip()
    requested_channels = [c.strip() for c in raw_channels.split(",") if c.strip()] if raw_channels else None

    sub = realtime_hub.register(
        ws=ws,
        user_id=user_id,
        role=user_role,
        requested_channels=requested_channels,
    )

    try:
        realtime_hub.send_direct(
            sub,
            {
                "type": "connection.established",
                "timestamp": to_utc_iso(utc_now()),
                "data": {
                    "client_id": sub.client_id,
                    "user_id": user_id,
                    "role": user_role,
                    "channels": sorted(sub.channels),
                },
            },
        )

        while True:
            raw_msg = ws.receive(timeout=25)
            if raw_msg is None:
                # Send lightweight server heartbeat to keep proxies alive and detect closed sockets
                if not realtime_hub.send_direct(
                    sub,
                    {"type": "heartbeat", "timestamp": to_utc_iso(utc_now())},
                ):
                    break
                continue

            try:
                cmd = json.loads(raw_msg)
            except (TypeError, ValueError):
                continue

            if not isinstance(cmd, dict):
                continue

            action = str(cmd.get("action") or "").strip().lower()
            if action == "ping":
                realtime_hub.send_direct(
                    sub,
                    {"type": "pong", "timestamp": to_utc_iso(utc_now())},
                )
            elif action == "subscribe" and isinstance(cmd.get("channels"), list):
                updated = realtime_hub.update_channels(sub.client_id, cmd["channels"])
                realtime_hub.send_direct(
                    sub,
                    {
                        "type": "subscription.updated",
                        "timestamp": to_utc_iso(utc_now()),
                        "data": {"channels": sorted(updated)},
                    },
                )
    except Exception as exc:
        current_app.logger.debug("WebSocket session ended for user %s: %s", user_id, exc)
    finally:
        realtime_hub.unregister(sub.client_id)
