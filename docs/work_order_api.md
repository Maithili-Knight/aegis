# AEGIS Work Order Management API Reference

Base URL: `/api/work-orders`  
Authentication: Bearer JWT (`Authorization: Bearer <access_token>`) required on all endpoints.

All timestamps use ISO-8601 UTC format. All error responses follow the standard envelope:

```json
{
  "status": "error",
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable description",
    "details": {}
  }
}
```

---

## 1. Role-Based Access Control Matrix

| Action / Endpoint | `ADMIN` | `MAINTENANCE_MANAGER` | `TECHNICIAN` |
|---|---|---|---|
| `POST /api/work-orders` | Allowed | Allowed | `403 FORBIDDEN` |
| `GET /api/work-orders` | All work orders | All work orders | Only `assigned_to == self` (`403` if filtering by another user) |
| `GET /api/work-orders/<id>` | Any work order | Any work order | Only if `assigned_to == self` (else `403`) |
| `PATCH /api/work-orders/<id>` (assign/reassign, priority, due_date, title, description, cancel) | Allowed | Allowed | `403 FORBIDDEN` |
| `PATCH /api/work-orders/<id>` (status `IN_PROGRESS`/`ON_HOLD`/`COMPLETED`, notes, repair_action, completion_summary) | Allowed | Allowed | Only if `assigned_to == self` (else `403`) |
| `POST /api/work-orders/<id>/logs` | Any non-cancelled work order | Any non-cancelled work order | Only if `assigned_to == self` and not `CANCELLED` |
| `GET /api/work-orders/<id>/logs` | Any work order | Any work order | Only if `assigned_to == self` (else `403`) |

---

## 2. Work Order Status Lifecycle & Allowed Transitions

Valid statuses: `OPEN`, `ASSIGNED`, `IN_PROGRESS`, `ON_HOLD`, `COMPLETED`, `CANCELLED`  
Valid priorities: `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` (default: `MEDIUM`)

```text
OPEN
 ├──► ASSIGNED      (ADMIN / MANAGER; requires assigned_to technician)
 ├──► IN_PROGRESS   (ADMIN / MANAGER; requires assigned_to technician)
 └──► CANCELLED     (ADMIN / MANAGER)

ASSIGNED
 ├──► OPEN          (ADMIN / MANAGER when unassigning via assigned_to: null)
 ├──► IN_PROGRESS   (ADMIN / MANAGER / assigned TECHNICIAN)
 ├──► ON_HOLD       (ADMIN / MANAGER / assigned TECHNICIAN)
 ├──► COMPLETED     (ADMIN / MANAGER / assigned TECHNICIAN; sets completed_at)
 └──► CANCELLED     (ADMIN / MANAGER)

IN_PROGRESS
 ├──► ASSIGNED      (ADMIN / MANAGER)
 ├──► ON_HOLD       (ADMIN / MANAGER / assigned TECHNICIAN)
 ├──► COMPLETED     (ADMIN / MANAGER / assigned TECHNICIAN; sets completed_at)
 └──► CANCELLED     (ADMIN / MANAGER)

ON_HOLD
 ├──► ASSIGNED      (ADMIN / MANAGER)
 ├──► IN_PROGRESS   (ADMIN / MANAGER / assigned TECHNICIAN)
 ├──► COMPLETED     (ADMIN / MANAGER / assigned TECHNICIAN; sets completed_at)
 └──► CANCELLED     (ADMIN / MANAGER)

COMPLETED / CANCELLED  ──► Terminal states (further updates return 400 INVALID_STATUS_TRANSITION)
```

---

## 3. Endpoints

### `POST /api/work-orders`
Create a work order from an existing asset (`asset_id`) or alert (`alert_id`).

- **Roles**: `ADMIN`, `MAINTENANCE_MANAGER`
- **Rules**:
  - At least one of `asset_id` or `alert_id` must be supplied. If only `alert_id` is supplied, `asset_id` is derived from the alert. If both are supplied and do not match, returns `400 VALIDATION_ERROR`.
  - If an active work order (`OPEN`, `ASSIGNED`, `IN_PROGRESS`, `ON_HOLD`) already exists for `alert_id`, returns `409 DUPLICATE_WORK_ORDER`.
  - `assigned_to` must reference an existing user with role `TECHNICIAN` (`404 USER_NOT_FOUND` or `400 INVALID_ASSIGNEE`).
  - Initial `status` defaults to `ASSIGNED` if `assigned_to` is provided, otherwise `OPEN`.
  - Records an initial immutable entry in `maintenance_logs` within the same transaction.

**Request body:**
```json
{
  "asset_id": 2,
  "alert_id": 5,
  "assigned_to": 3,
  "title": "Inspect hydraulic pump seals",
  "priority": "HIGH",
  "description": "Investigate predicted severe internal pump leakage.",
  "due_date": "2026-12-20T14:00:00Z"
}
```

**Response (`201 Created`):**
```json
{
  "status": "success",
  "message": "Work order created successfully.",
  "data": {
    "work_order": {
      "id": 12,
      "asset_id": 2,
      "alert_id": 5,
      "assigned_to": 3,
      "created_by": 2,
      "title": "Inspect hydraulic pump seals",
      "priority": "HIGH",
      "status": "ASSIGNED",
      "description": "Investigate predicted severe internal pump leakage.",
      "due_date": "2026-12-20T14:00:00Z",
      "version": 1,
      "created_at": "2026-12-12T10:15:00Z",
      "updated_at": "2026-12-12T10:15:00Z",
      "completed_at": null,
      "asset_code": "PUMP-HYD-002",
      "assigned_to_name": "Tech User",
      "created_by_name": "Manager User",
      "maintenance_logs": []
    }
  }
}
```

---

### `GET /api/work-orders`
List work orders with optional filters.

- **Roles**: `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN`
- **Query parameters**:
  - `status`: `OPEN | ASSIGNED | IN_PROGRESS | ON_HOLD | COMPLETED | CANCELLED`
  - `priority`: `LOW | MEDIUM | HIGH | CRITICAL`
  - `asset_id`: integer (returns `404` if asset does not exist)
  - `alert_id`: integer (returns `404` if alert does not exist)
  - `assigned_to`: integer (`TECHNICIAN` cannot filter by another user's ID -> `403`)
  - `limit`: integer (`1` to `500`, default `100`)
- **Response (`200 OK`)**: `data.work_orders` array and `meta.count`.

---

### `GET /api/work-orders/<id>`
Retrieve a single work order including chronological `maintenance_logs`.

- **Roles**: `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` (assigned only)
- **Errors**: `404 WORK_ORDER_NOT_FOUND`, `403 FORBIDDEN`

---

### `PATCH /api/work-orders/<id>`
Update work order assignment, metadata, or transition status atomically.

- **Roles**: `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` (assigned only, restricted fields)
- **Concurrency control**:
  - Uses row-level locking (`SELECT ... FOR UPDATE` on PostgreSQL) and an optimistic `version` counter.
  - Include `"version": <current_version>` in the JSON body; stale versions return `409 CONCURRENT_MODIFICATION`.
- **Automatic audit trail**:
  - Assignment changes record an `ASSIGNMENT` log.
  - Status changes record a `STATUS_CHANGE` or `COMPLETION` log (with `previous_status` and `new_status`).
  - Providing `notes` or `repair_action` alongside metadata updates records a `NOTE` or `REPAIR_ACTION` log without overwriting earlier entries.

---

### `POST /api/work-orders/<id>/logs`
Append an immutable maintenance log entry (notes, repair actions, or follow-up completion notes).

- **Roles**: `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` (assigned only)
- **Request body**:
```json
{
  "action_type": "REPAIR_ACTION",
  "repair_action": "Replaced proportional valve Viton seal kit",
  "notes": "Verified zero circuit leakage at 180 bar nominal test pressure."
}
```
- **Rules**:
  - `notes` is required and must be a non-empty string.
  - `action_type` defaults to `REPAIR_ACTION` if `repair_action` is present, otherwise `NOTE`.
  - Valid `action_type` values: `NOTE`, `ASSIGNMENT`, `STATUS_CHANGE`, `REPAIR_ACTION`, `COMPLETION`.
  - Rejected on `CANCELLED` work orders (`400 WORK_ORDER_CLOSED`).
- **Response (`201 Created`)**: `data.log`

---

### `GET /api/work-orders/<id>/logs`
List immutable chronological maintenance history for a work order.

- **Roles**: `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` (assigned only)
- **Response (`200 OK`)**: `data.logs` array ordered oldest-first and `meta.count`.
