from typing import Any, Optional

from sqlalchemy import update

from app.extensions import db
from app.models.maintenance_log import VALID_LOG_ACTION_TYPES, MaintenanceLog
from app.models.user import User
from app.models.work_order import (
    ACTIVE_WORK_ORDER_STATUSES,
    TERMINAL_WORK_ORDER_STATUSES,
    VALID_WORK_ORDER_PRIORITIES,
    VALID_WORK_ORDER_STATUSES,
    WorkOrder,
)
from app.services.alert_service import get_alert_or_404
from app.services.asset_service import get_asset_or_404
from app.services.realtime_service import emit_realtime_event
from app.utils.datetime_utils import utc_now
from app.utils.errors import APIError
from app.utils.sensor_specs import parse_utc_timestamp

MANAGER_TRANSITIONS: dict[str, set[str]] = {
    "OPEN": {"ASSIGNED", "IN_PROGRESS", "CANCELLED"},
    "ASSIGNED": {"OPEN", "IN_PROGRESS", "ON_HOLD", "COMPLETED", "CANCELLED"},
    "IN_PROGRESS": {"ASSIGNED", "ON_HOLD", "COMPLETED", "CANCELLED"},
    "ON_HOLD": {"ASSIGNED", "IN_PROGRESS", "COMPLETED", "CANCELLED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}

TECHNICIAN_TRANSITIONS: dict[str, set[str]] = {
    "OPEN": set(),
    "ASSIGNED": {"IN_PROGRESS", "ON_HOLD", "COMPLETED"},
    "IN_PROGRESS": {"ON_HOLD", "COMPLETED"},
    "ON_HOLD": {"IN_PROGRESS", "COMPLETED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}

TECHNICIAN_FORBIDDEN_FIELDS = frozenset(
    {"asset_id", "alert_id", "assigned_to", "priority", "due_date", "title", "description"}
)
ALLOWED_PATCH_FIELDS = frozenset(
    {
        "title",
        "description",
        "priority",
        "due_date",
        "assigned_to",
        "status",
        "notes",
        "repair_action",
        "completion_summary",
    }
)


def _parse_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise APIError(f"{field_name} must be an integer.", 400, "VALIDATION_ERROR")
    return value


def _parse_non_empty_str(value: Any, field_name: str, max_len: Optional[int] = None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise APIError(f"{field_name} must be a non-empty string.", 400, "VALIDATION_ERROR")
    cleaned = value.strip()
    if max_len is not None and len(cleaned) > max_len:
        raise APIError(
            f"{field_name} must be at most {max_len} characters.", 400, "VALIDATION_ERROR"
        )
    return cleaned


def _parse_due_date(raw_due_date: Any):
    if raw_due_date is None:
        return None
    if not isinstance(raw_due_date, str) or not raw_due_date.strip():
        raise APIError(
            "due_date must be a valid ISO-8601 UTC timestamp string or null.",
            400,
            "INVALID_TIMESTAMP",
        )
    return parse_utc_timestamp(raw_due_date, fallback=None)


def _validate_priority(raw_priority: Any) -> str:
    if not isinstance(raw_priority, str) or not raw_priority.strip():
        raise APIError(
            f"priority must be one of: {', '.join(VALID_WORK_ORDER_PRIORITIES)}.",
            400,
            "VALIDATION_ERROR",
        )
    normalized = raw_priority.strip().upper()
    if normalized not in VALID_WORK_ORDER_PRIORITIES:
        raise APIError(
            f"Invalid priority '{raw_priority}'. Must be one of: {', '.join(VALID_WORK_ORDER_PRIORITIES)}.",
            400,
            "VALIDATION_ERROR",
        )
    return normalized


def _validate_technician_assignee(assignee_id: Any) -> User:
    tech_id = _parse_int(assignee_id, "assigned_to")
    user = db.session.get(User, tech_id)
    if user is None:
        raise APIError(f"User {tech_id} not found.", 404, "USER_NOT_FOUND")
    if user.role != "TECHNICIAN":
        raise APIError(
            "Work orders can only be assigned to users with the TECHNICIAN role.",
            400,
            "INVALID_ASSIGNEE",
        )
    return user


def _ensure_no_active_alert_work_order(alert_id: int) -> None:
    existing = (
        WorkOrder.query.filter(
            WorkOrder.alert_id == alert_id,
            WorkOrder.status.in_(ACTIVE_WORK_ORDER_STATUSES),
        )
        .order_by(WorkOrder.id.desc())
        .first()
    )
    if existing is not None:
        raise APIError(
            f"An active work order (ID {existing.id}) already exists for alert {alert_id}.",
            409,
            "DUPLICATE_WORK_ORDER",
            details={"existing_work_order_id": existing.id, "alert_id": alert_id},
        )


def _enforce_work_order_access(work_order: WorkOrder, current_user: User) -> None:
    if current_user.role == "TECHNICIAN" and work_order.assigned_to != current_user.id:
        raise APIError(
            "You are not authorized to access a work order not assigned to you.",
            403,
            "FORBIDDEN",
        )


def get_work_order_or_404(work_order_id: int) -> WorkOrder:
    work_order = db.session.get(WorkOrder, work_order_id)
    if work_order is None:
        raise APIError(f"Work order {work_order_id} not found.", 404, "WORK_ORDER_NOT_FOUND")
    return work_order


def get_work_order_for_user(work_order_id: int, current_user: User) -> WorkOrder:
    work_order = get_work_order_or_404(work_order_id)
    _enforce_work_order_access(work_order, current_user)
    return work_order


def create_work_order(payload: dict[str, Any], current_user: User) -> WorkOrder:
    """Create a work order from an asset or alert with transactional audit logging."""
    if not isinstance(payload, dict):
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    raw_asset_id = payload.get("asset_id")
    raw_alert_id = payload.get("alert_id")
    if raw_asset_id is None and raw_alert_id is None:
        raise APIError(
            "Either asset_id or alert_id is required to create a work order.",
            400,
            "VALIDATION_ERROR",
        )

    asset_id = _parse_int(raw_asset_id, "asset_id") if raw_asset_id is not None else None
    alert_id = _parse_int(raw_alert_id, "alert_id") if raw_alert_id is not None else None

    if alert_id is not None:
        alert = get_alert_or_404(alert_id)
        if asset_id is not None and alert.asset_id != asset_id:
            raise APIError(
                f"Alert {alert_id} belongs to asset {alert.asset_id}, not asset {asset_id}.",
                400,
                "VALIDATION_ERROR",
            )
        asset_id = alert.asset_id
        _ensure_no_active_alert_work_order(alert_id)

    asset = get_asset_or_404(asset_id)

    description = _parse_non_empty_str(payload.get("description"), "description")
    title = (
        _parse_non_empty_str(payload.get("title"), "title", max_len=160)
        if payload.get("title") is not None
        else None
    )
    priority = (
        _validate_priority(payload["priority"])
        if payload.get("priority") is not None
        else "MEDIUM"
    )
    due_date = _parse_due_date(payload.get("due_date"))

    raw_assigned_to = payload.get("assigned_to")
    assignee = (
        _validate_technician_assignee(raw_assigned_to)
        if raw_assigned_to is not None
        else None
    )

    raw_status = payload.get("status")
    if raw_status is None:
        status = "ASSIGNED" if assignee is not None else "OPEN"
    else:
        if not isinstance(raw_status, str) or not raw_status.strip():
            raise APIError("status must be a valid work order status.", 400, "VALIDATION_ERROR")
        status = raw_status.strip().upper()
        if status not in ("OPEN", "ASSIGNED"):
            raise APIError(
                "New work orders must start in OPEN or ASSIGNED status.",
                400,
                "INVALID_STATUS_TRANSITION",
            )
        if status == "ASSIGNED" and assignee is None:
            raise APIError(
                "assigned_to technician is required when creating a work order in ASSIGNED status.",
                400,
                "VALIDATION_ERROR",
            )
        if status == "OPEN" and assignee is not None:
            raise APIError(
                "Work order created with assigned_to cannot have status OPEN; omit status or set ASSIGNED.",
                400,
                "VALIDATION_ERROR",
            )

    now = utc_now()
    work_order = WorkOrder(
        asset_id=asset.id,
        alert_id=alert_id,
        assigned_to=assignee.id if assignee else None,
        created_by=current_user.id,
        title=title,
        priority=priority,
        status=status,
        description=description,
        due_date=due_date,
        version=1,
        created_at=now,
        updated_at=now,
    )

    try:
        db.session.add(work_order)
        db.session.flush()

        initial_action = "ASSIGNMENT" if assignee is not None else "STATUS_CHANGE"
        initial_note = (
            f"Work order created and assigned to {assignee.name} ({assignee.email})."
            if assignee is not None
            else "Work order created in OPEN status."
        )
        initial_log = MaintenanceLog(
            work_order_id=work_order.id,
            technician_id=current_user.id,
            action_type=initial_action,
            previous_status=None,
            new_status=status,
            notes=initial_note,
            created_at=now,
        )
        db.session.add(initial_log)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    targets = {work_order.assigned_to} if work_order.assigned_to else None
    emit_realtime_event(
        "work_order.created",
        {
            "work_order_id": work_order.id,
            "asset_id": work_order.asset_id,
            "asset_code": work_order.asset.asset_code if work_order.asset else None,
            "priority": work_order.priority,
            "status": work_order.status,
            "assigned_to": work_order.assigned_to,
            "assigned_to_name": work_order.assignee.name if work_order.assignee else None,
        },
        target_user_ids=targets,
    )
    if work_order.assigned_to is not None:
        emit_realtime_event(
            "work_order.assigned",
            {
                "work_order_id": work_order.id,
                "asset_id": work_order.asset_id,
                "asset_code": work_order.asset.asset_code if work_order.asset else None,
                "assigned_to": work_order.assigned_to,
                "assigned_to_name": work_order.assignee.name if work_order.assignee else None,
                "status": work_order.status,
            },
            target_user_ids={work_order.assigned_to},
        )

    return work_order


def list_work_orders(
    current_user: User,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    asset_id: Optional[int] = None,
    alert_id: Optional[int] = None,
    assigned_to: Optional[int] = None,
    limit: int = 100,
) -> list[WorkOrder]:
    """List work orders filtered by query params and scoped by user role."""
    query = WorkOrder.query

    if current_user.role == "TECHNICIAN":
        if assigned_to is not None and assigned_to != current_user.id:
            raise APIError(
                "Technicians cannot list work orders assigned to other users.",
                403,
                "FORBIDDEN",
            )
        query = query.filter(WorkOrder.assigned_to == current_user.id)
    elif assigned_to is not None:
        query = query.filter(WorkOrder.assigned_to == assigned_to)

    if asset_id is not None:
        get_asset_or_404(asset_id)
        query = query.filter(WorkOrder.asset_id == asset_id)

    if alert_id is not None:
        get_alert_or_404(alert_id)
        query = query.filter(WorkOrder.alert_id == alert_id)

    if status:
        norm_status = status.strip().upper()
        if norm_status not in VALID_WORK_ORDER_STATUSES:
            raise APIError(
                f"Invalid status '{status}'. Must be one of: {', '.join(VALID_WORK_ORDER_STATUSES)}.",
                400,
                "VALIDATION_ERROR",
            )
        query = query.filter(WorkOrder.status == norm_status)

    if priority:
        norm_priority = _validate_priority(priority)
        query = query.filter(WorkOrder.priority == norm_priority)

    bounded_limit = max(1, min(limit, 500))
    return (
        query.order_by(WorkOrder.created_at.desc(), WorkOrder.id.desc())
        .limit(bounded_limit)
        .all()
    )


def update_work_order(
    work_order_id: int,
    payload: dict[str, Any],
    current_user: User,
) -> WorkOrder:
    """Update work order assignment, metadata, or status inside an atomic transaction."""
    if not isinstance(payload, dict):
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    if current_user.role == "TECHNICIAN":
        forbidden = TECHNICIAN_FORBIDDEN_FIELDS.intersection(payload.keys())
        if forbidden:
            raise APIError(
                f"Technicians cannot modify restricted fields: {', '.join(sorted(forbidden))}.",
                403,
                "FORBIDDEN",
            )

    mutable_keys = ALLOWED_PATCH_FIELDS.intersection(payload.keys())
    if not mutable_keys:
        raise APIError(
            "At least one valid updatable field is required.",
            400,
            "VALIDATION_ERROR",
        )

    try:
        work_order = (
            WorkOrder.query.filter_by(id=work_order_id).with_for_update().first()
        )
        if work_order is None:
            raise APIError(f"Work order {work_order_id} not found.", 404, "WORK_ORDER_NOT_FOUND")

        _enforce_work_order_access(work_order, current_user)

        expected_version = work_order.version
        if "version" in payload:
            client_version = _parse_int(payload["version"], "version")
            if client_version != expected_version:
                raise APIError(
                    "Work order was modified concurrently. Refresh and retry with the latest version.",
                    409,
                    "CONCURRENT_MODIFICATION",
                    details={"expected_version": expected_version, "provided_version": client_version},
                )

        if work_order.status in TERMINAL_WORK_ORDER_STATUSES:
            raise APIError(
                f"Work order is already in terminal status '{work_order.status}' and cannot be updated.",
                400,
                "INVALID_STATUS_TRANSITION",
            )

        now = utc_now()
        updates: dict[str, Any] = {}
        logs_to_add: list[MaintenanceLog] = []

        old_status = work_order.status
        old_assigned_to = work_order.assigned_to
        new_assigned_to = old_assigned_to
        assignee_obj: Optional[User] = None

        if "assigned_to" in payload:
            raw_assignee = payload["assigned_to"]
            if raw_assignee is None:
                new_assigned_to = None
            else:
                assignee_obj = _validate_technician_assignee(raw_assignee)
                new_assigned_to = assignee_obj.id
            if new_assigned_to != old_assigned_to:
                updates["assigned_to"] = new_assigned_to

        if "title" in payload:
            updates["title"] = (
                _parse_non_empty_str(payload["title"], "title", max_len=160)
                if payload["title"] is not None
                else None
            )

        if "description" in payload:
            updates["description"] = _parse_non_empty_str(payload["description"], "description")

        if "priority" in payload:
            updates["priority"] = _validate_priority(payload["priority"])

        if "due_date" in payload:
            updates["due_date"] = _parse_due_date(payload["due_date"])

        # Determine target status
        requested_status: Optional[str] = None
        if "status" in payload:
            raw_status = payload["status"]
            if not isinstance(raw_status, str) or not raw_status.strip():
                raise APIError("status must be a non-empty string.", 400, "VALIDATION_ERROR")
            requested_status = raw_status.strip().upper()
            if requested_status not in VALID_WORK_ORDER_STATUSES:
                raise APIError(
                    f"Invalid status '{raw_status}'. Must be one of: {', '.join(VALID_WORK_ORDER_STATUSES)}.",
                    400,
                    "VALIDATION_ERROR",
                )
        elif "assigned_to" in payload and new_assigned_to is not None and old_status == "OPEN":
            requested_status = "ASSIGNED"

        new_status = old_status
        if requested_status is not None and requested_status != old_status:
            if current_user.role == "TECHNICIAN":
                if requested_status in ("OPEN", "CANCELLED"):
                    raise APIError(
                        f"Technicians cannot transition a work order to '{requested_status}'.",
                        403,
                        "FORBIDDEN",
                    )
                allowed = TECHNICIAN_TRANSITIONS.get(old_status, set())
            else:
                allowed = MANAGER_TRANSITIONS.get(old_status, set())

            if requested_status not in allowed:
                raise APIError(
                    f"Invalid status transition from '{old_status}' to '{requested_status}'.",
                    400,
                    "INVALID_STATUS_TRANSITION",
                )
            new_status = requested_status
            updates["status"] = new_status
        elif requested_status == old_status and len(mutable_keys) == 1:
            raise APIError(
                f"Work order is already in status '{old_status}'.",
                400,
                "INVALID_STATUS_TRANSITION",
            )

        # Cross-field consistency between status and assigned_to
        if new_status in ("ASSIGNED", "IN_PROGRESS", "ON_HOLD") and new_assigned_to is None:
            raise APIError(
                f"Work order in status '{new_status}' must have an assigned technician.",
                400,
                "VALIDATION_ERROR",
            )
        if new_status == "OPEN" and new_assigned_to is not None:
            raise APIError(
                "Cannot have an assigned technician when status is OPEN.",
                400,
                "VALIDATION_ERROR",
            )

        if new_status == "COMPLETED":
            updates["completed_at"] = now

        notes = (
            _parse_non_empty_str(payload["notes"], "notes")
            if payload.get("notes") is not None
            else None
        )
        repair_action = (
            _parse_non_empty_str(payload["repair_action"], "repair_action", max_len=200)
            if payload.get("repair_action") is not None
            else None
        )
        completion_summary = (
            _parse_non_empty_str(payload["completion_summary"], "completion_summary")
            if payload.get("completion_summary") is not None
            else None
        )

        # Record immutable history logs
        if "assigned_to" in updates:
            if new_assigned_to is None:
                assign_msg = "Work order unassigned."
            elif old_assigned_to is None:
                assign_msg = f"Assigned to {assignee_obj.name} ({assignee_obj.email})."
            else:
                assign_msg = (
                    f"Reassigned from user {old_assigned_to} to {assignee_obj.name} ({assignee_obj.email})."
                )
            logs_to_add.append(
                MaintenanceLog(
                    work_order_id=work_order.id,
                    technician_id=current_user.id,
                    action_type="ASSIGNMENT",
                    previous_status=old_status,
                    new_status=new_status,
                    notes=assign_msg,
                    created_at=now,
                )
            )

        if new_status != old_status:
            if new_status == "COMPLETED":
                action_type = "COMPLETION"
                log_note = completion_summary or notes or "Work order marked completed."
            else:
                action_type = "STATUS_CHANGE"
                log_note = notes or f"Status transitioned from {old_status} to {new_status}."
            logs_to_add.append(
                MaintenanceLog(
                    work_order_id=work_order.id,
                    technician_id=current_user.id,
                    action_type=action_type,
                    repair_action=repair_action,
                    previous_status=old_status,
                    new_status=new_status,
                    notes=log_note,
                    completion_summary=completion_summary if new_status == "COMPLETED" else None,
                    created_at=now,
                )
            )
        elif notes is not None or repair_action is not None:
            logs_to_add.append(
                MaintenanceLog(
                    work_order_id=work_order.id,
                    technician_id=current_user.id,
                    action_type="REPAIR_ACTION" if repair_action else "NOTE",
                    repair_action=repair_action,
                    previous_status=old_status,
                    new_status=old_status,
                    notes=notes or f"Recorded repair action: {repair_action}",
                    created_at=now,
                )
            )

        updates["updated_at"] = now
        updates["version"] = expected_version + 1

        result = db.session.execute(
            update(WorkOrder)
            .where(WorkOrder.id == work_order.id, WorkOrder.version == expected_version)
            .values(**updates)
        )
        if result.rowcount != 1:
            raise APIError(
                "Concurrent modification detected while updating work order.",
                409,
                "CONCURRENT_MODIFICATION",
            )

        for entry in logs_to_add:
            db.session.add(entry)

        db.session.commit()
        db.session.expire(work_order)
    except Exception:
        db.session.rollback()
        raise

    updated_wo = get_work_order_or_404(work_order_id)
    targets = {uid for uid in (old_assigned_to, updated_wo.assigned_to) if uid is not None}
    if "assigned_to" in updates:
        emit_realtime_event(
            "work_order.assigned",
            {
                "work_order_id": updated_wo.id,
                "asset_id": updated_wo.asset_id,
                "asset_code": updated_wo.asset.asset_code if updated_wo.asset else None,
                "assigned_to": updated_wo.assigned_to,
                "assigned_to_name": updated_wo.assignee.name if updated_wo.assignee else None,
                "status": updated_wo.status,
            },
            target_user_ids=targets,
        )
    if new_status != old_status:
        emit_realtime_event(
            "work_order.status_changed",
            {
                "work_order_id": updated_wo.id,
                "asset_id": updated_wo.asset_id,
                "asset_code": updated_wo.asset.asset_code if updated_wo.asset else None,
                "previous_status": old_status,
                "status": updated_wo.status,
                "assigned_to": updated_wo.assigned_to,
            },
            target_user_ids=targets,
        )
    elif logs_to_add:
        emit_realtime_event(
            "maintenance_log.recorded",
            {
                "work_order_id": updated_wo.id,
                "asset_id": updated_wo.asset_id,
                "asset_code": updated_wo.asset.asset_code if updated_wo.asset else None,
                "action_type": logs_to_add[-1].action_type,
                "status": updated_wo.status,
            },
            target_user_ids=targets,
        )

    return updated_wo


def add_maintenance_log(
    work_order_id: int,
    payload: dict[str, Any],
    current_user: User,
) -> MaintenanceLog:
    """Append an immutable maintenance log entry to an authorized work order."""
    if not isinstance(payload, dict):
        raise APIError("Valid JSON request body is required.", 400, "INVALID_JSON")

    notes = _parse_non_empty_str(payload.get("notes"), "notes")
    repair_action = (
        _parse_non_empty_str(payload["repair_action"], "repair_action", max_len=200)
        if payload.get("repair_action") is not None
        else None
    )
    completion_summary = (
        _parse_non_empty_str(payload["completion_summary"], "completion_summary")
        if payload.get("completion_summary") is not None
        else None
    )

    raw_action_type = payload.get("action_type")
    if raw_action_type is None:
        action_type = "REPAIR_ACTION" if repair_action else "NOTE"
    else:
        if not isinstance(raw_action_type, str) or not raw_action_type.strip():
            raise APIError("action_type must be a valid log action type.", 400, "VALIDATION_ERROR")
        action_type = raw_action_type.strip().upper()
        if action_type not in VALID_LOG_ACTION_TYPES:
            raise APIError(
                f"Invalid action_type '{raw_action_type}'. Must be one of: {', '.join(VALID_LOG_ACTION_TYPES)}.",
                400,
                "VALIDATION_ERROR",
            )

    try:
        work_order = (
            WorkOrder.query.filter_by(id=work_order_id).with_for_update().first()
        )
        if work_order is None:
            raise APIError(f"Work order {work_order_id} not found.", 404, "WORK_ORDER_NOT_FOUND")

        _enforce_work_order_access(work_order, current_user)

        if work_order.status == "CANCELLED":
            raise APIError(
                "Cannot add maintenance logs to a cancelled work order.",
                400,
                "WORK_ORDER_CLOSED",
            )

        now = utc_now()
        log_entry = MaintenanceLog(
            work_order_id=work_order.id,
            technician_id=current_user.id,
            action_type=action_type,
            repair_action=repair_action,
            previous_status=work_order.status,
            new_status=work_order.status,
            notes=notes,
            completion_summary=completion_summary,
            created_at=now,
        )
        work_order.updated_at = now
        db.session.add(log_entry)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    targets = {work_order.assigned_to} if work_order.assigned_to else None
    emit_realtime_event(
        "maintenance_log.recorded",
        {
            "work_order_id": work_order.id,
            "log_id": log_entry.id,
            "asset_id": work_order.asset_id,
            "asset_code": work_order.asset.asset_code if work_order.asset else None,
            "action_type": log_entry.action_type,
            "author_name": log_entry.technician.name if log_entry.technician else None,
        },
        target_user_ids=targets,
    )

    return log_entry


def list_maintenance_logs(work_order_id: int, current_user: User) -> list[MaintenanceLog]:
    """Retrieve immutable chronological maintenance history for an authorized work order."""
    work_order = get_work_order_for_user(work_order_id, current_user)
    return (
        MaintenanceLog.query.filter_by(work_order_id=work_order.id)
        .order_by(MaintenanceLog.created_at.asc(), MaintenanceLog.id.asc())
        .all()
    )
