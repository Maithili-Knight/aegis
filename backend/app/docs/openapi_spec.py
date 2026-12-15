"""OpenAPI 3.0.3 specification builder synchronized with registered AEGIS Flask routes."""

from __future__ import annotations

from typing import Any

from flask import Flask


def _envelope(data_schema: dict[str, Any], message_example: str = "Success") -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["status", "message", "data"],
        "properties": {
            "status": {"type": "string", "example": "success"},
            "message": {"type": "string", "example": message_example},
            "data": data_schema,
            "meta": {"type": "object", "additionalProperties": True},
        },
    }


def _json_resp(description: str, data_schema: dict[str, Any], example_msg: str = "Success") -> dict[str, Any]:
    return {
        "description": description,
        "content": {
            "application/json": {
                "schema": _envelope(data_schema, example_msg),
            }
        },
    }


def _err_ref(status_code: int) -> dict[str, str]:
    mapping = {
        400: "#/components/responses/BadRequest",
        401: "#/components/responses/Unauthorized",
        403: "#/components/responses/Forbidden",
        404: "#/components/responses/NotFound",
        409: "#/components/responses/Conflict",
        422: "#/components/responses/UnprocessableEntity",
        503: "#/components/responses/ServiceUnavailable",
    }
    return {"$ref": mapping[status_code]}


def _op(
    tag: str,
    summary: str,
    description: str,
    roles: list[str],
    responses: dict[str, Any],
    *,
    secured: bool = True,
    parameters: list[dict[str, Any]] | None = None,
    request_body: dict[str, Any] | None = None,
    error_codes: tuple[int, ...] = (400, 401, 403),
) -> dict[str, Any]:
    full_responses = dict(responses)
    for code in error_codes:
        full_responses.setdefault(str(code), _err_ref(code))

    operation: dict[str, Any] = {
        "tags": [tag],
        "summary": summary,
        "description": description,
        "x-allowed-roles": roles if roles else ["PUBLIC"],
        "security": [{"BearerAuth": []}] if secured else [],
        "responses": full_responses,
    }
    if parameters:
        operation["parameters"] = parameters
    if request_body:
        operation["requestBody"] = request_body
    return operation


def _path_param(name: str, description: str) -> dict[str, Any]:
    return {
        "name": name,
        "in": "path",
        "required": True,
        "description": description,
        "schema": {"type": "integer", "minimum": 1},
    }


def _query_param(
    name: str,
    description: str,
    schema_type: str = "string",
    enum: list[str] | None = None,
) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": schema_type}
    if enum:
        schema["enum"] = enum
    return {
        "name": name,
        "in": "query",
        "required": False,
        "description": description,
        "schema": schema,
    }


def _json_body(schema_ref: str | dict[str, Any], required: bool = True) -> dict[str, Any]:
    schema = {"$ref": schema_ref} if isinstance(schema_ref, str) else schema_ref
    return {
        "required": required,
        "content": {"application/json": {"schema": schema}},
    }


def _build_schemas() -> dict[str, Any]:
    return {
        "ErrorEnvelope": {
            "type": "object",
            "required": ["status", "error"],
            "properties": {
                "status": {"type": "string", "example": "error"},
                "error": {
                    "type": "object",
                    "required": ["code", "message"],
                    "properties": {
                        "code": {"type": "string", "example": "VALIDATION_ERROR"},
                        "message": {"type": "string", "example": "Invalid request payload."},
                        "details": {"nullable": True},
                    },
                },
            },
        },
        "User": {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "example": 1},
                "name": {"type": "string", "example": "Aegis Admin"},
                "email": {"type": "string", "format": "email", "example": "admin@aegis.local"},
                "role": {"type": "string", "enum": ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"]},
                "created_at": {"type": "string", "format": "date-time"},
            },
        },
        "RegisterRequest": {
            "type": "object",
            "required": ["name", "email", "password"],
            "properties": {
                "name": {"type": "string"},
                "email": {"type": "string", "format": "email"},
                "password": {"type": "string", "minLength": 8},
                "role": {
                    "type": "string",
                    "enum": ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                    "description": "Defaults to TECHNICIAN for public registration; assigning non-TECHNICIAN requires ADMIN JWT.",
                },
            },
        },
        "LoginRequest": {
            "type": "object",
            "required": ["email", "password"],
            "properties": {
                "email": {"type": "string", "format": "email"},
                "password": {"type": "string"},
                "expected_role": {
                    "type": "string",
                    "enum": ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                    "description": "Optional role selected in the sign-in UI; verified against the authoritative database role.",
                },
                "remember_me": {
                    "type": "boolean",
                    "default": False,
                    "description": "If true, extends JWT access token validity to 7 days instead of the standard session window.",
                },
            },
        },
        "Asset": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "asset_code": {"type": "string", "example": "PUMP-HYD-001"},
                "name": {"type": "string"},
                "asset_type": {"type": "string", "example": "HYDRAULIC_PUMP"},
                "location": {"type": "string"},
                "manufacturer": {"type": "string", "nullable": True},
                "model": {"type": "string", "nullable": True},
                "installation_date": {"type": "string", "format": "date", "nullable": True},
                "criticality": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"]},
                "status": {
                    "type": "string",
                    "enum": ["OPERATIONAL", "WARNING", "CRITICAL", "UNDER_MAINTENANCE", "DECOMMISSIONED"],
                },
                "created_at": {"type": "string", "format": "date-time"},
            },
        },
        "AssetWriteRequest": {
            "type": "object",
            "required": ["asset_code", "name", "asset_type", "location"],
            "properties": {
                "asset_code": {"type": "string"},
                "name": {"type": "string"},
                "asset_type": {"type": "string"},
                "location": {"type": "string"},
                "manufacturer": {"type": "string", "nullable": True},
                "model": {"type": "string", "nullable": True},
                "installation_date": {"type": "string", "format": "date", "nullable": True},
                "criticality": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"]},
                "status": {
                    "type": "string",
                    "enum": ["OPERATIONAL", "WARNING", "CRITICAL", "UNDER_MAINTENANCE", "DECOMMISSIONED"],
                },
            },
        },
        "SensorReading": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "asset_id": {"type": "integer"},
                "sensor_type": {"type": "string", "example": "PS1"},
                "value": {"type": "number", "format": "double", "example": 160.45},
                "unit": {"type": "string", "example": "bar"},
                "timestamp": {"type": "string", "format": "date-time"},
                "source": {"type": "string", "example": "simulator:normal"},
                "is_simulated": {
                    "type": "boolean",
                    "description": "True when source identifies synthetic/simulator/seed telemetry.",
                },
                "telemetry_origin": {
                    "type": "string",
                    "enum": ["SIMULATED", "LIVE_TELEMETRY"],
                },
                "ingestion_id": {"type": "string"},
            },
        },
        "SensorReadingItem": {
            "type": "object",
            "required": ["sensor_type", "value"],
            "properties": {
                "asset_id": {"type": "integer"},
                "sensor_type": {"type": "string", "example": "PS1"},
                "value": {"type": "number", "format": "double"},
                "unit": {"type": "string"},
                "timestamp": {"type": "string", "format": "date-time"},
                "source": {"type": "string"},
                "ingestion_id": {"type": "string"},
            },
        },
        "SensorIngestRequest": {
            "type": "object",
            "properties": {
                "asset_id": {"type": "integer"},
                "sensor_type": {"type": "string"},
                "value": {"type": "number", "format": "double"},
                "unit": {"type": "string"},
                "timestamp": {"type": "string", "format": "date-time"},
                "source": {"type": "string"},
                "ingestion_id": {"type": "string"},
                "readings": {
                    "type": "array",
                    "items": {"$ref": "#/components/schemas/SensorReadingItem"},
                    "description": "Batch array of sensor readings sharing top-level defaults.",
                },
            },
        },
        "Prediction": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "asset_id": {"type": "integer"},
                "predicted_leakage_class": {"type": "integer", "enum": [0, 1, 2]},
                "predicted_condition": {
                    "type": "string",
                    "enum": ["NO_LEAKAGE", "WEAK_LEAKAGE", "SEVERE_LEAKAGE"],
                },
                "class_probabilities": {
                    "type": "object",
                    "additionalProperties": {"type": "number"},
                },
                "derived_health_score": {
                    "type": "number",
                    "description": "Derived heuristic index (0-100); not a calibrated failure probability.",
                },
                "model_version": {"type": "string", "example": "v1.0.0"},
                "prediction_timestamp": {"type": "string", "format": "date-time"},
                "anomaly_status": {
                    "type": "object",
                    "properties": {
                        "is_anomaly": {"type": "boolean"},
                        "anomaly_score": {"type": "number"},
                        "anomaly_type": {"type": "string"},
                    },
                },
                "data_validity_status": {"type": "string"},
                "score_disclaimer": {"type": "string"},
                "top_contributing_features": {"type": "array", "items": {"type": "object"}},
                "explanation": {"type": "string"},
            },
        },
        "PredictionRunRequest": {
            "type": "object",
            "properties": {
                "window_size": {"type": "integer", "default": 500},
                "min_readings": {"type": "integer", "default": 3},
                "min_distinct_sensors": {"type": "integer", "default": 2},
                "max_staleness_seconds": {"type": "integer", "default": 3600},
                "allow_stale": {"type": "boolean", "default": False},
                "timestamp": {"type": "string", "format": "date-time"},
                "cycle_features": {
                    "type": "object",
                    "additionalProperties": {"type": "number", "nullable": True},
                },
            },
        },
        "Alert": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "asset_id": {"type": "integer"},
                "alert_type": {"type": "string"},
                "severity": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"]},
                "description": {"type": "string"},
                "status": {"type": "string", "enum": ["OPEN", "ACKNOWLEDGED", "RESOLVED"]},
                "created_at": {"type": "string", "format": "date-time"},
                "updated_at": {"type": "string", "format": "date-time"},
            },
        },
        "PrioritizedAsset": {
            "type": "object",
            "properties": {
                "priority_rank": {"type": "integer"},
                "asset": {"$ref": "#/components/schemas/Asset"},
                "risk_score": {"type": "number"},
                "business_risk_score": {"type": "number"},
                "business_score_type": {"type": "string", "example": "BUSINESS_RISK_INDEX_0_100"},
                "priority_tier": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"]},
                "model_scores": {
                    "type": "object",
                    "nullable": True,
                    "properties": {
                        "predicted_leakage_class": {"type": "integer"},
                        "predicted_condition": {"type": "string"},
                        "class_probabilities": {"type": "object"},
                        "derived_health_score": {"type": "number"},
                        "anomaly_score": {"type": "number"},
                        "is_anomaly": {"type": "boolean"},
                        "score_type": {"type": "string", "example": "UN_CALIBRATED_ML_MODEL_OUTPUTS"},
                    },
                },
                "latest_prediction": {"$ref": "#/components/schemas/Prediction"},
                "risk_breakdown": {"type": "object", "additionalProperties": True},
            },
        },
        "MaintenanceLog": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "work_order_id": {"type": "integer"},
                "technician_id": {"type": "integer"},
                "author_name": {"type": "string", "nullable": True},
                "author_role": {"type": "string", "nullable": True},
                "action_type": {
                    "type": "string",
                    "enum": ["NOTE", "ASSIGNMENT", "STATUS_CHANGE", "REPAIR_ACTION", "COMPLETION"],
                },
                "repair_action": {"type": "string", "nullable": True},
                "previous_status": {"type": "string", "nullable": True},
                "new_status": {"type": "string", "nullable": True},
                "notes": {"type": "string"},
                "completion_summary": {"type": "string", "nullable": True},
                "created_at": {"type": "string", "format": "date-time"},
            },
        },
        "WorkOrder": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "asset_id": {"type": "integer"},
                "alert_id": {"type": "integer", "nullable": True},
                "assigned_to": {"type": "integer", "nullable": True},
                "created_by": {"type": "integer"},
                "title": {"type": "string", "nullable": True},
                "priority": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"]},
                "status": {
                    "type": "string",
                    "enum": ["OPEN", "ASSIGNED", "IN_PROGRESS", "ON_HOLD", "COMPLETED", "CANCELLED"],
                },
                "description": {"type": "string"},
                "due_date": {"type": "string", "format": "date-time", "nullable": True},
                "version": {"type": "integer"},
                "created_at": {"type": "string", "format": "date-time"},
                "updated_at": {"type": "string", "format": "date-time"},
                "completed_at": {"type": "string", "format": "date-time", "nullable": True},
                "asset_code": {"type": "string", "nullable": True},
                "assigned_to_name": {"type": "string", "nullable": True},
                "created_by_name": {"type": "string", "nullable": True},
                "maintenance_logs": {
                    "type": "array",
                    "items": {"$ref": "#/components/schemas/MaintenanceLog"},
                },
            },
        },
        "WorkOrderCreateRequest": {
            "type": "object",
            "required": ["description"],
            "properties": {
                "asset_id": {"type": "integer"},
                "alert_id": {"type": "integer"},
                "assigned_to": {"type": "integer"},
                "title": {"type": "string", "maxLength": 160},
                "priority": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"]},
                "status": {"type": "string", "enum": ["OPEN", "ASSIGNED"]},
                "description": {"type": "string"},
                "due_date": {"type": "string", "format": "date-time"},
            },
        },
        "WorkOrderPatchRequest": {
            "type": "object",
            "properties": {
                "version": {"type": "integer", "description": "Optimistic concurrency lock version."},
                "assigned_to": {"type": "integer", "nullable": True},
                "priority": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"]},
                "status": {
                    "type": "string",
                    "enum": ["OPEN", "ASSIGNED", "IN_PROGRESS", "ON_HOLD", "COMPLETED", "CANCELLED"],
                },
                "title": {"type": "string", "nullable": True},
                "description": {"type": "string"},
                "due_date": {"type": "string", "format": "date-time", "nullable": True},
                "notes": {"type": "string"},
                "repair_action": {"type": "string", "maxLength": 200},
                "completion_summary": {"type": "string"},
            },
        },
        "MaintenanceLogCreateRequest": {
            "type": "object",
            "required": ["notes"],
            "properties": {
                "action_type": {
                    "type": "string",
                    "enum": ["NOTE", "ASSIGNMENT", "STATUS_CHANGE", "REPAIR_ACTION", "COMPLETION"],
                },
                "repair_action": {"type": "string", "maxLength": 200},
                "notes": {"type": "string"},
                "completion_summary": {"type": "string"},
            },
        },
        "SensorThreshold": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "scope_type": {"type": "string", "enum": ["ASSET", "ASSET_TYPE"]},
                "asset_id": {"type": "integer", "nullable": True},
                "asset_code": {"type": "string", "nullable": True},
                "asset_type": {"type": "string", "nullable": True},
                "sensor_type": {"type": "string"},
                "unit": {"type": "string"},
                "min_value": {"type": "number"},
                "max_value": {"type": "number"},
                "warning_threshold": {"type": "number"},
                "critical_threshold": {"type": "number"},
                "comparison_mode": {"type": "string", "enum": ["ABOVE", "BELOW"]},
                "enabled": {"type": "boolean"},
                "is_demo_default": {"type": "boolean"},
                "config_source": {"type": "string"},
                "notes": {"type": "string", "nullable": True},
                "updated_by": {"type": "integer", "nullable": True},
                "updated_by_name": {"type": "string", "nullable": True},
                "created_at": {"type": "string", "format": "date-time"},
                "updated_at": {"type": "string", "format": "date-time"},
            },
        },
        "SensorThresholdCreateRequest": {
            "type": "object",
            "required": ["sensor_type", "min_value", "max_value", "warning_threshold", "critical_threshold"],
            "properties": {
                "asset_id": {"type": "integer"},
                "asset_type": {"type": "string"},
                "sensor_type": {"type": "string"},
                "unit": {"type": "string"},
                "min_value": {"type": "number"},
                "max_value": {"type": "number"},
                "warning_threshold": {"type": "number"},
                "critical_threshold": {"type": "number"},
                "comparison_mode": {"type": "string", "enum": ["ABOVE", "BELOW"]},
                "enabled": {"type": "boolean", "default": True},
                "notes": {"type": "string"},
                "reason": {"type": "string"},
            },
        },
        "SensorThresholdUpdateRequest": {
            "type": "object",
            "properties": {
                "unit": {"type": "string"},
                "min_value": {"type": "number"},
                "max_value": {"type": "number"},
                "warning_threshold": {"type": "number"},
                "critical_threshold": {"type": "number"},
                "comparison_mode": {"type": "string", "enum": ["ABOVE", "BELOW"]},
                "enabled": {"type": "boolean"},
                "notes": {"type": "string", "nullable": True},
                "reason": {"type": "string"},
            },
        },
        "SensorThresholdAudit": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "threshold_id": {"type": "integer", "nullable": True},
                "scope_type": {"type": "string", "enum": ["ASSET", "ASSET_TYPE"]},
                "asset_id": {"type": "integer", "nullable": True},
                "asset_type": {"type": "string", "nullable": True},
                "sensor_type": {"type": "string"},
                "action": {
                    "type": "string",
                    "enum": ["CREATED", "UPDATED", "DEACTIVATED", "ACTIVATED", "SEEDED_DEMO"],
                },
                "previous_values": {"type": "object", "nullable": True},
                "new_values": {"type": "object"},
                "changed_by": {"type": "integer", "nullable": True},
                "changed_by_name": {"type": "string", "nullable": True},
                "reason": {"type": "string", "nullable": True},
                "created_at": {"type": "string", "format": "date-time"},
            },
        },
    }


def _build_responses() -> dict[str, Any]:
    err_content = {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}}
    return {
        "BadRequest": {"description": "Validation error, malformed JSON, or invalid physical limit.", "content": err_content},
        "Unauthorized": {"description": "Missing, invalid, or expired JWT Bearer token.", "content": err_content},
        "Forbidden": {"description": "Authenticated user role lacks permission or ownership for this operation.", "content": err_content},
        "NotFound": {"description": "Target resource does not exist.", "content": err_content},
        "Conflict": {"description": "Duplicate key, idempotency conflict, or concurrent version conflict.", "content": err_content},
        "UnprocessableEntity": {"description": "Insufficient sensor history or stale telemetry data.", "content": err_content},
        "ServiceUnavailable": {"description": "Database unreachable or ML model artifacts unavailable.", "content": err_content},
    }


def build_openapi_spec(app: Flask | None = None) -> dict[str, Any]:
    """Build the OpenAPI 3.0.3 specification reflecting live AEGIS API behavior."""
    paths: dict[str, Any] = {
        "/api/health": {
            "get": _op(
                "Health",
                "API and database health check",
                "Verifies API liveness and executes `SELECT 1` against the configured database.",
                [],
                {
                    "200": _json_resp(
                        "Healthy",
                        {
                            "type": "object",
                            "properties": {
                                "service": {"type": "string"},
                                "database": {"type": "string"},
                                "environment": {"type": "string"},
                            },
                        },
                        "AEGIS API is healthy",
                    )
                },
                secured=False,
                error_codes=(503,),
            )
        },
        "/api/ws": {
            "get": _op(
                "Realtime",
                "WebSocket real-time telemetry and workflow stream",
                "Upgrades to an authenticated WebSocket (`?token=<jwt>` or `Authorization: Bearer <jwt>`). Streams `sensor.ingested`, `prediction.generated`, `alert.created`, `alert.updated`, `work_order.created`, `work_order.assigned`, `work_order.status_changed`, `maintenance_log.recorded`, and model lifecycle events subject to server-side RBAC.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {
                    "101": {"description": "Switching Protocols to authenticated WebSocket stream."},
                    "200": {"description": "WebSocket handshake descriptor."},
                },
                parameters=[
                    _query_param("token", "Bearer JWT access token (browser WebSocket auth)"),
                    _query_param("channels", "Comma-separated channels: sensors,predictions,alerts,work_orders,models"),
                ],
                error_codes=(401, 403),
            )
        },
        "/api/auth/register": {
            "post": _op(
                "Authentication",
                "Register user account",
                "Public requests default to `TECHNICIAN`; provisioning `ADMIN` or `MAINTENANCE_MANAGER` requires a valid `ADMIN` Bearer token.",
                ["PUBLIC", "ADMIN"],
                {"201": _json_resp("User registered", {"type": "object", "properties": {"user": {"$ref": "#/components/schemas/User"}}})},
                secured=False,
                request_body=_json_body("#/components/schemas/RegisterRequest"),
                error_codes=(400, 403, 409),
            )
        },
        "/api/auth/login": {
            "post": _op(
                "Authentication",
                "Authenticate and issue JWT access token",
                "Validates email/password against PBKDF2 hash, checks optional `expected_role` against the database role (returning `403 ROLE_MISMATCH` on mismatch), and issues a Bearer JWT.",
                [],
                {
                    "200": _json_resp(
                        "Authenticated",
                        {
                            "type": "object",
                            "properties": {
                                "access_token": {"type": "string"},
                                "token_type": {"type": "string", "example": "Bearer"},
                                "expires_in_seconds": {"type": "integer"},
                                "remember_me": {"type": "boolean"},
                                "user": {"$ref": "#/components/schemas/User"},
                            },
                        },
                    )
                },
                secured=False,
                request_body=_json_body("#/components/schemas/LoginRequest"),
                error_codes=(400, 401, 403),
            )
        },
        "/api/auth/me": {
            "get": _op(
                "Authentication",
                "Get current authenticated user",
                "Returns the profile of the JWT Bearer user.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Current user", {"type": "object", "properties": {"user": {"$ref": "#/components/schemas/User"}}})},
                error_codes=(401,),
            )
        },
        "/api/users": {
            "get": _op(
                "Users",
                "List platform users",
                "Restricted to `ADMIN` and `MAINTENANCE_MANAGER`.",
                ["ADMIN", "MAINTENANCE_MANAGER"],
                {"200": _json_resp("Users list", {"type": "object", "properties": {"users": {"type": "array", "items": {"$ref": "#/components/schemas/User"}}}})},
                parameters=[_query_param("role", "Optional role filter", enum=["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"])],
                error_codes=(400, 401, 403),
            )
        },
        "/api/assets": {
            "get": _op(
                "Assets & Prioritization",
                "List industrial assets",
                "Returns registered pumps/assets filterable by status, criticality, and asset_type.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Asset list", {"type": "object", "properties": {"assets": {"type": "array", "items": {"$ref": "#/components/schemas/Asset"}}}})},
                parameters=[
                    _query_param("status", "Filter by operational status"),
                    _query_param("criticality", "Filter by criticality"),
                    _query_param("asset_type", "Filter by asset type"),
                ],
                error_codes=(400, 401),
            ),
            "post": _op(
                "Assets & Prioritization",
                "Register new industrial asset",
                "Restricted to `ADMIN`. Enforces unique `asset_code`.",
                ["ADMIN"],
                {"201": _json_resp("Asset created", {"type": "object", "properties": {"asset": {"$ref": "#/components/schemas/Asset"}}})},
                request_body=_json_body("#/components/schemas/AssetWriteRequest"),
                error_codes=(400, 401, 403, 409),
            ),
        },
        "/api/assets/prioritized": {
            "get": _op(
                "Assets & Prioritization",
                "Rank assets by maintenance risk priority",
                "Returns business risk prioritization (`business_risk_score` / `BUSINESS_RISK_INDEX_0_100`) clearly separated from uncalibrated ML outputs (`model_scores` / `UN_CALIBRATED_ML_MODEL_OUTPUTS`).",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {
                    "200": _json_resp(
                        "Prioritized asset ranking",
                        {
                            "type": "object",
                            "properties": {
                                "formula": {"type": "string"},
                                "assets": {"type": "array", "items": {"$ref": "#/components/schemas/PrioritizedAsset"}},
                            },
                        },
                    )
                },
                error_codes=(401,),
            )
        },
        "/api/assets/{asset_id}": {
            "get": _op(
                "Assets & Prioritization",
                "Get asset by ID",
                "Retrieve full metadata for a registered asset.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Asset retrieved", {"type": "object", "properties": {"asset": {"$ref": "#/components/schemas/Asset"}}})},
                parameters=[_path_param("asset_id", "Target asset ID")],
                error_codes=(401, 404),
            ),
            "put": _op(
                "Assets & Prioritization",
                "Update asset",
                "Restricted to `ADMIN`.",
                ["ADMIN"],
                {"200": _json_resp("Asset updated", {"type": "object", "properties": {"asset": {"$ref": "#/components/schemas/Asset"}}})},
                parameters=[_path_param("asset_id", "Target asset ID")],
                request_body=_json_body("#/components/schemas/AssetWriteRequest"),
                error_codes=(400, 401, 403, 404, 409),
            ),
            "delete": _op(
                "Assets & Prioritization",
                "Delete asset",
                "Restricted to `ADMIN`.",
                ["ADMIN"],
                {"200": _json_resp("Asset deleted", {"type": "object", "properties": {"deleted_asset_id": {"type": "integer"}}})},
                parameters=[_path_param("asset_id", "Target asset ID")],
                error_codes=(401, 403, 404),
            ),
        },
        "/api/sensors/ingest": {
            "post": _op(
                "Sensors",
                "Ingest single or batch sensor readings",
                "Restricted to `ADMIN`. Validates numeric finiteness, physical limits from configured thresholds, and `ingestion_id` idempotency. Readings from `simulator*`, `seed*`, or `synthetic*` sources are flagged `is_simulated=true` (`telemetry_origin=SIMULATED`). Missing or deactivated thresholds flag `status=UNCONFIGURED` and emit deduplicated `THRESHOLD_CONFIG_MISSING_*` alerts.",
                ["ADMIN"],
                {
                    "201": _json_resp(
                        "Sensor readings ingested",
                        {
                            "type": "object",
                            "properties": {
                                "ingested_count": {"type": "integer"},
                                "alerts_triggered": {"type": "integer"},
                                "unconfigured_count": {"type": "integer"},
                                "unconfigured_sensors": {"type": "array", "items": {"type": "string"}},
                                "threshold_evaluations": {"type": "array", "items": {"type": "object"}},
                                "readings": {"type": "array", "items": {"$ref": "#/components/schemas/SensorReading"}},
                            },
                        },
                    )
                },
                request_body=_json_body("#/components/schemas/SensorIngestRequest"),
                error_codes=(400, 401, 403, 404, 409),
            )
        },
        "/api/sensors/{asset_id}": {
            "get": _op(
                "Sensors",
                "Get sensor history for an asset",
                "Returns newest-first sensor telemetry with explicit `is_simulated` and `telemetry_origin` labels.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Sensor history", {"type": "object", "properties": {"readings": {"type": "array", "items": {"$ref": "#/components/schemas/SensorReading"}}}})},
                parameters=[
                    _path_param("asset_id", "Target asset ID"),
                    _query_param("sensor_type", "Optional sensor channel filter"),
                    _query_param("limit", "Maximum readings (1-1000)", schema_type="integer"),
                ],
                error_codes=(400, 401, 404),
            )
        },
        "/api/sensors/{asset_id}/latest": {
            "get": _op(
                "Sensors",
                "Get latest reading per sensor channel",
                "Returns the newest reading for each sensor channel recorded for the asset.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Latest readings", {"type": "object", "properties": {"readings": {"type": "array", "items": {"$ref": "#/components/schemas/SensorReading"}}}})},
                parameters=[_path_param("asset_id", "Target asset ID")],
                error_codes=(401, 404),
            )
        },
        "/api/predictions/run/{asset_id}": {
            "post": _op(
                "Predictions & Explainability",
                "Run pump leakage prediction, anomaly check, and SHAP explanation",
                "Restricted to `ADMIN` and `MAINTENANCE_MANAGER`. Rejects stale (`422 STALE_SENSOR_DATA`), insufficient (`422 INSUFFICIENT_DATA`), or invalid (`400`) telemetry, and returns `503 MODEL_UNAVAILABLE` if model artifacts fail to load. Reports `contains_simulated_readings` and uncalibrated `SCORE_DISCLAIMER`.",
                ["ADMIN", "MAINTENANCE_MANAGER"],
                {
                    "201": _json_resp(
                        "Prediction created",
                        {
                            "type": "object",
                            "properties": {
                                "prediction": {"$ref": "#/components/schemas/Prediction"},
                                "alerts_processed": {"type": "array", "items": {"type": "object"}},
                                "contains_simulated_readings": {"type": "boolean"},
                                "telemetry_origin": {"type": "string", "enum": ["SIMULATED", "LIVE_OR_UPLOADED"]},
                            },
                        },
                    )
                },
                parameters=[_path_param("asset_id", "Target asset ID")],
                request_body=_json_body("#/components/schemas/PredictionRunRequest", required=False),
                error_codes=(400, 401, 403, 404, 422, 503),
            )
        },
        "/api/predictions/{asset_id}": {
            "get": _op(
                "Predictions & Explainability",
                "Get prediction history for an asset",
                "Returns persisted historical ML predictions and SHAP summaries newest-first.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Prediction history", {"type": "object", "properties": {"predictions": {"type": "array", "items": {"$ref": "#/components/schemas/Prediction"}}}})},
                parameters=[
                    _path_param("asset_id", "Target asset ID"),
                    _query_param("limit", "Maximum predictions (1-500)", schema_type="integer"),
                ],
                error_codes=(400, 401, 404),
            )
        },
        "/api/predictions/{asset_id}/latest": {
            "get": _op(
                "Predictions & Explainability",
                "Get latest prediction for an asset",
                "Returns the most recent persisted ML prediction for the asset.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Latest prediction", {"type": "object", "properties": {"prediction": {"$ref": "#/components/schemas/Prediction"}}})},
                parameters=[_path_param("asset_id", "Target asset ID")],
                error_codes=(401, 404),
            )
        },
        "/api/predictions/{asset_id}/explanation": {
            "get": _op(
                "Predictions & Explainability",
                "Get latest SHAP explanation for an asset",
                "Returns SHAP top contributing features, contribution directions, and human-readable diagnostic summary from the latest prediction.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("SHAP explanation", {"type": "object", "properties": {"explanation": {"type": "object"}}})},
                parameters=[_path_param("asset_id", "Target asset ID")],
                error_codes=(401, 404),
            )
        },
        "/api/alerts": {
            "get": _op(
                "Alerts",
                "List alerts",
                "Lists active and historical threshold/ML/anomaly/unconfigured alerts filterable by `asset_id`, `status`, and `severity`.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Alerts list", {"type": "object", "properties": {"alerts": {"type": "array", "items": {"$ref": "#/components/schemas/Alert"}}}})},
                parameters=[
                    _query_param("asset_id", "Filter by asset ID", schema_type="integer"),
                    _query_param("status", "Filter by status", enum=["OPEN", "ACKNOWLEDGED", "RESOLVED"]),
                    _query_param("severity", "Filter by severity", enum=["LOW", "MEDIUM", "HIGH", "CRITICAL"]),
                ],
                error_codes=(400, 401, 404),
            )
        },
        "/api/alerts/{alert_id}": {
            "get": _op(
                "Alerts",
                "Get alert by ID",
                "Retrieve a single alert.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Alert detail", {"type": "object", "properties": {"alert": {"$ref": "#/components/schemas/Alert"}}})},
                parameters=[_path_param("alert_id", "Target alert ID")],
                error_codes=(401, 404),
            ),
            "patch": _op(
                "Alerts",
                "Update alert status",
                "Restricted to `ADMIN` and `MAINTENANCE_MANAGER`.",
                ["ADMIN", "MAINTENANCE_MANAGER"],
                {"200": _json_resp("Alert updated", {"type": "object", "properties": {"alert": {"$ref": "#/components/schemas/Alert"}}})},
                parameters=[_path_param("alert_id", "Target alert ID")],
                request_body=_json_body(
                    {
                        "type": "object",
                        "required": ["status"],
                        "properties": {"status": {"type": "string", "enum": ["OPEN", "ACKNOWLEDGED", "RESOLVED"]}},
                    }
                ),
                error_codes=(400, 401, 403, 404),
            ),
        },
        "/api/work-orders": {
            "post": _op(
                "Work Orders & Maintenance Logs",
                "Create work order",
                "Restricted to `ADMIN` and `MAINTENANCE_MANAGER`. Enforces `TECHNICIAN` assignee role and prevents duplicate active work orders for the same `alert_id` (`409`).",
                ["ADMIN", "MAINTENANCE_MANAGER"],
                {"201": _json_resp("Work order created", {"type": "object", "properties": {"work_order": {"$ref": "#/components/schemas/WorkOrder"}}})},
                request_body=_json_body("#/components/schemas/WorkOrderCreateRequest"),
                error_codes=(400, 401, 403, 404, 409),
            ),
            "get": _op(
                "Work Orders & Maintenance Logs",
                "List work orders",
                "`ADMIN` and `MAINTENANCE_MANAGER` view all work orders; `TECHNICIAN` is strictly scoped to work orders assigned to themselves.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Work order list", {"type": "object", "properties": {"work_orders": {"type": "array", "items": {"$ref": "#/components/schemas/WorkOrder"}}}})},
                parameters=[
                    _query_param("status", "Filter by work order status", enum=["OPEN", "ASSIGNED", "IN_PROGRESS", "ON_HOLD", "COMPLETED", "CANCELLED"]),
                    _query_param("priority", "Filter by priority", enum=["LOW", "MEDIUM", "HIGH", "CRITICAL"]),
                    _query_param("asset_id", "Filter by asset ID", schema_type="integer"),
                    _query_param("alert_id", "Filter by alert ID", schema_type="integer"),
                    _query_param("assigned_to", "Filter by technician ID (restricted for technicians)", schema_type="integer"),
                    _query_param("limit", "Maximum rows (1-500)", schema_type="integer"),
                ],
                error_codes=(400, 401, 403, 404),
            ),
        },
        "/api/work-orders/{work_order_id}": {
            "get": _op(
                "Work Orders & Maintenance Logs",
                "Get work order detail with logs",
                "Technicians can only retrieve work orders assigned to them.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Work order detail", {"type": "object", "properties": {"work_order": {"$ref": "#/components/schemas/WorkOrder"}}})},
                parameters=[_path_param("work_order_id", "Work order ID")],
                error_codes=(401, 403, 404),
            ),
            "patch": _op(
                "Work Orders & Maintenance Logs",
                "Update work order assignment, metadata, or status",
                "Uses optimistic locking (`version`) + row locking. `ADMIN`/`MAINTENANCE_MANAGER` manage assignment, priority, metadata, and cancellation; assigned `TECHNICIAN` may only transition permitted workflow statuses (`IN_PROGRESS`, `ON_HOLD`, `COMPLETED`) and record notes/repair summaries.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Work order updated", {"type": "object", "properties": {"work_order": {"$ref": "#/components/schemas/WorkOrder"}}})},
                parameters=[_path_param("work_order_id", "Work order ID")],
                request_body=_json_body("#/components/schemas/WorkOrderPatchRequest"),
                error_codes=(400, 401, 403, 404, 409),
            ),
        },
        "/api/work-orders/{work_order_id}/logs": {
            "post": _op(
                "Work Orders & Maintenance Logs",
                "Append immutable maintenance log entry",
                "Appends a repair note or action without modifying historical entries. Rejected on `CANCELLED` work orders (`400`) and unassigned technicians (`403`).",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"201": _json_resp("Maintenance log recorded", {"type": "object", "properties": {"log": {"$ref": "#/components/schemas/MaintenanceLog"}}})},
                parameters=[_path_param("work_order_id", "Work order ID")],
                request_body=_json_body("#/components/schemas/MaintenanceLogCreateRequest"),
                error_codes=(400, 401, 403, 404),
            ),
            "get": _op(
                "Work Orders & Maintenance Logs",
                "List chronological maintenance logs",
                "Technicians may only read logs for work orders assigned to them.",
                ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
                {"200": _json_resp("Maintenance logs", {"type": "object", "properties": {"logs": {"type": "array", "items": {"$ref": "#/components/schemas/MaintenanceLog"}}}})},
                parameters=[_path_param("work_order_id", "Work order ID")],
                error_codes=(401, 403, 404),
            ),
        },
        "/api/thresholds": {
            "post": _op(
                "Sensor Thresholds",
                "Create sensor threshold configuration",
                "Restricted to `ADMIN`. Supports per-asset override (`asset_id`) or asset-type default (`asset_type`) with `min < max` and band consistency validation.",
                ["ADMIN"],
                {"201": _json_resp("Threshold created", {"type": "object", "properties": {"threshold": {"$ref": "#/components/schemas/SensorThreshold"}}})},
                request_body=_json_body("#/components/schemas/SensorThresholdCreateRequest"),
                error_codes=(400, 401, 403, 404, 409),
            ),
            "get": _op(
                "Sensor Thresholds",
                "List configured sensor thresholds",
                "Restricted to `ADMIN`.",
                ["ADMIN"],
                {"200": _json_resp("Thresholds list", {"type": "object", "properties": {"thresholds": {"type": "array", "items": {"$ref": "#/components/schemas/SensorThreshold"}}}})},
                parameters=[
                    _query_param("asset_id", "Filter by asset ID", schema_type="integer"),
                    _query_param("asset_type", "Filter by asset type"),
                    _query_param("sensor_type", "Filter by sensor code"),
                    _query_param("enabled", "Filter by enabled state", schema_type="boolean"),
                    _query_param("scope", "Filter by scope", enum=["ASSET", "ASSET_TYPE"]),
                    _query_param("is_demo_default", "Filter demo defaults", schema_type="boolean"),
                ],
                error_codes=(400, 401, 403, 404),
            ),
        },
        "/api/thresholds/{threshold_id}": {
            "get": _op(
                "Sensor Thresholds",
                "Get threshold rule with audit history",
                "Restricted to `ADMIN`.",
                ["ADMIN"],
                {"200": _json_resp("Threshold retrieved", {"type": "object", "properties": {"threshold": {"$ref": "#/components/schemas/SensorThreshold"}}})},
                parameters=[_path_param("threshold_id", "Threshold ID")],
                error_codes=(401, 403, 404),
            ),
            "patch": _op(
                "Sensor Thresholds",
                "Update sensor threshold rule",
                "Restricted to `ADMIN`. Preserves historical alerts and appends an immutable `SensorThresholdAudit` record.",
                ["ADMIN"],
                {"200": _json_resp("Threshold updated", {"type": "object", "properties": {"threshold": {"$ref": "#/components/schemas/SensorThreshold"}}})},
                parameters=[_path_param("threshold_id", "Threshold ID")],
                request_body=_json_body("#/components/schemas/SensorThresholdUpdateRequest"),
                error_codes=(400, 401, 403, 404),
            ),
            "put": _op(
                "Sensor Thresholds",
                "Update sensor threshold rule (PUT alias)",
                "Restricted to `ADMIN`. Identical semantics to `PATCH /api/thresholds/{threshold_id}`.",
                ["ADMIN"],
                {"200": _json_resp("Threshold updated", {"type": "object", "properties": {"threshold": {"$ref": "#/components/schemas/SensorThreshold"}}})},
                parameters=[_path_param("threshold_id", "Threshold ID")],
                request_body=_json_body("#/components/schemas/SensorThresholdUpdateRequest"),
                error_codes=(400, 401, 403, 404),
            ),
            "delete": _op(
                "Sensor Thresholds",
                "Deactivate threshold rule (soft delete)",
                "Restricted to `ADMIN`. Sets `enabled=false` while preserving audit trail and historical alerts.",
                ["ADMIN"],
                {"200": _json_resp("Threshold deactivated", {"type": "object", "properties": {"threshold": {"$ref": "#/components/schemas/SensorThreshold"}, "changed": {"type": "boolean"}}})},
                parameters=[_path_param("threshold_id", "Threshold ID")],
                error_codes=(401, 403, 404),
            ),
        },
        "/api/thresholds/{threshold_id}/deactivate": {
            "post": _op(
                "Sensor Thresholds",
                "Deactivate threshold rule",
                "Restricted to `ADMIN`. Stops threshold enforcement and logs `DEACTIVATED` audit entry without deleting historical alerts.",
                ["ADMIN"],
                {"200": _json_resp("Threshold deactivated", {"type": "object", "properties": {"threshold": {"$ref": "#/components/schemas/SensorThreshold"}, "changed": {"type": "boolean"}}})},
                parameters=[_path_param("threshold_id", "Threshold ID")],
                request_body=_json_body({"type": "object", "properties": {"reason": {"type": "string"}}}, required=False),
                error_codes=(401, 403, 404),
            )
        },
        "/api/thresholds/{threshold_id}/activate": {
            "post": _op(
                "Sensor Thresholds",
                "Activate threshold rule",
                "Restricted to `ADMIN`. Re-enables threshold enforcement and logs `ACTIVATED` audit entry.",
                ["ADMIN"],
                {"200": _json_resp("Threshold activated", {"type": "object", "properties": {"threshold": {"$ref": "#/components/schemas/SensorThreshold"}, "changed": {"type": "boolean"}}})},
                parameters=[_path_param("threshold_id", "Threshold ID")],
                request_body=_json_body({"type": "object", "properties": {"reason": {"type": "string"}}}, required=False),
                error_codes=(401, 403, 404),
            )
        },
        "/api/thresholds/effective/{asset_id}": {
            "get": _op(
                "Sensor Thresholds",
                "Resolve effective sensor thresholds for an asset",
                "Restricted to `ADMIN`. Reports active overrides/defaults and explicitly flags missing or disabled channels as `MISSING_CONFIGURATION`.",
                ["ADMIN"],
                {
                    "200": _json_resp(
                        "Effective thresholds resolved",
                        {
                            "type": "object",
                            "properties": {
                                "asset_id": {"type": "integer"},
                                "asset_code": {"type": "string"},
                                "asset_type": {"type": "string"},
                                "configured_count": {"type": "integer"},
                                "unconfigured_count": {"type": "integer"},
                                "effective_thresholds": {"type": "array", "items": {"type": "object"}},
                            },
                        },
                    )
                },
                parameters=[_path_param("asset_id", "Target asset ID")],
                error_codes=(401, 403, 404),
            )
        },
        "/api/thresholds/audits": {
            "get": _op(
                "Sensor Thresholds",
                "List threshold change audit history",
                "Restricted to `ADMIN`.",
                ["ADMIN"],
                {"200": _json_resp("Threshold audit logs", {"type": "object", "properties": {"audits": {"type": "array", "items": {"$ref": "#/components/schemas/SensorThresholdAudit"}}}})},
                parameters=[
                    _query_param("threshold_id", "Filter by threshold ID", schema_type="integer"),
                    _query_param("asset_id", "Filter by asset ID", schema_type="integer"),
                    _query_param("sensor_type", "Filter by sensor type"),
                    _query_param("limit", "Maximum rows (1-500)", schema_type="integer"),
                ],
                error_codes=(400, 401, 403, 404),
            )
        },
        "/api/thresholds/{threshold_id}/audits": {
            "get": _op(
                "Sensor Thresholds",
                "List change audits for one threshold",
                "Restricted to `ADMIN`.",
                ["ADMIN"],
                {"200": _json_resp("Threshold audit logs", {"type": "object", "properties": {"audits": {"type": "array", "items": {"$ref": "#/components/schemas/SensorThresholdAudit"}}}})},
                parameters=[
                    _path_param("threshold_id", "Threshold ID"),
                    _query_param("limit", "Maximum rows (1-500)", schema_type="integer"),
                ],
                error_codes=(400, 401, 403, 404),
            )
        },
        "/api/thresholds/demo-defaults": {
            "post": _op(
                "Sensor Thresholds",
                "Seed UCI Dataset 447 demonstration thresholds",
                "Restricted to `ADMIN`. Idempotently populates initial asset-type defaults grounded in verified UCI Dataset 447 ranges, clearly labelled `is_demo_default=true` (`UCI_DATASET_447_DEMO`).",
                ["ADMIN"],
                {
                    "201": _json_resp(
                        "Demo defaults created",
                        {
                            "type": "object",
                            "properties": {
                                "asset_type": {"type": "string"},
                                "created_count": {"type": "integer"},
                                "is_demo_default": {"type": "boolean"},
                                "config_source": {"type": "string"},
                            },
                        },
                    )
                },
                request_body=_json_body({"type": "object", "properties": {"asset_type": {"type": "string", "default": "HYDRAULIC_PUMP"}}}, required=False),
                error_codes=(400, 401, 403),
            )
        },
        "/api/ml/overview": {
            "get": _op(
                "ML Governance & Retraining",
                "Retrieve ML version registry, training runs, and candidate readiness",
                "Restricted to `ADMIN` and `MAINTENANCE_MANAGER`.",
                ["ADMIN", "MAINTENANCE_MANAGER"],
                {"200": _json_resp("ML governance overview", {"type": "object"})},
                error_codes=(401, 403),
            )
        },
        "/api/ml/outcomes": {
            "get": _op(
                "ML Governance & Retraining",
                "List verified maintenance outcomes and unverified completed work orders",
                "Restricted to `ADMIN` and `MAINTENANCE_MANAGER`.",
                ["ADMIN", "MAINTENANCE_MANAGER"],
                {"200": _json_resp("Outcomes listed", {"type": "object"})},
                error_codes=(401, 403),
            ),
            "post": _op(
                "ML Governance & Retraining",
                "Verify a COMPLETED work order outcome for controlled ML retraining",
                "Requires explicit outcome_category (`CONFIRMED_FAILURE`, `CONFIRMED_NO_FAILURE`, `INCONCLUSIVE`, `CORRECTIVE_ACTION_PERFORMED`, `PREVENTIVE_MAINTENANCE`) and verification notes. Captures telemetry snapshot and enforces eligibility rules.",
                ["ADMIN", "MAINTENANCE_MANAGER"],
                {"201": _json_resp("Outcome recorded", {"type": "object"})},
                request_body=_json_body({"type": "object"}),
                error_codes=(400, 401, 403, 404, 409),
            ),
        },
        "/api/ml/retrain": {
            "post": _op(
                "ML Governance & Retraining",
                "Execute controlled ML retraining from verified maintenance outcomes",
                "Evaluates data sufficiency, operating-condition-grouped split, metrics comparison against the active model, and promotion gates without auto-promoting.",
                ["ADMIN", "MAINTENANCE_MANAGER"],
                {"200": _json_resp("Retraining evaluation result", {"type": "object"})},
                request_body=_json_body({"type": "object"}, required=False),
                error_codes=(400, 401, 403, 503),
            )
        },
        "/api/ml/models/{version}/approve": {
            "post": _op(
                "ML Governance & Retraining",
                "Approve and promote a validated candidate model version",
                "Restricted to `ADMIN`. Requires all evaluation gates passed.",
                ["ADMIN"],
                {"200": _json_resp("Model promoted", {"type": "object"})},
                parameters=[{"name": "version", "in": "path", "required": True, "schema": {"type": "string"}}],
                request_body=_json_body({"type": "object"}, required=False),
                error_codes=(400, 401, 403, 404, 422, 503),
            )
        },
        "/api/ml/models/{version}/reject": {
            "post": _op(
                "ML Governance & Retraining",
                "Reject a candidate model version",
                "Restricted to `ADMIN`.",
                ["ADMIN"],
                {"200": _json_resp("Model rejected", {"type": "object"})},
                parameters=[{"name": "version", "in": "path", "required": True, "schema": {"type": "string"}}],
                request_body=_json_body({"type": "object"}, required=False),
                error_codes=(400, 401, 403, 404),
            )
        },
        "/api/ml/models/{version}/rollback": {
            "post": _op(
                "ML Governance & Retraining",
                "Roll back active production model to an earlier verified version",
                "Restricted to `ADMIN`.",
                ["ADMIN"],
                {"200": _json_resp("Model rolled back", {"type": "object"})},
                parameters=[{"name": "version", "in": "path", "required": True, "schema": {"type": "string"}}],
                request_body=_json_body({"type": "object"}, required=False),
                error_codes=(400, 401, 403, 404, 422, 503),
            )
        },
        "/api/openapi.json": {
            "get": _op(
                "Documentation",
                "Retrieve raw OpenAPI 3.0.3 JSON specification",
                "Returns the machine-readable OpenAPI 3.0.3 document for AEGIS.",
                [],
                {"200": {"description": "OpenAPI 3.0.3 JSON document", "content": {"application/json": {"schema": {"type": "object"}}}}},
                secured=False,
                error_codes=(),
            )
        },
        "/api/docs": {
            "get": _op(
                "Documentation",
                "Interactive Swagger UI",
                "Serves the interactive Swagger UI explorer backed by `/api/openapi.json`.",
                [],
                {"200": {"description": "Swagger UI HTML page", "content": {"text/html": {"schema": {"type": "string"}}}}},
                secured=False,
                error_codes=(),
            )
        },
    }

    return {
        "openapi": "3.0.3",
        "info": {
            "title": "AEGIS Intelligent Predictive Maintenance API",
            "version": "1.0.0",
            "description": (
                "Modular monolithic REST API for industrial pump monitoring, physical & threshold "
                "validation, Isolation Forest anomaly detection, internal pump leakage ML prediction, "
                "SHAP diagnostic explanations, business risk prioritization, alerts, and work orders.\n\n"
                "**Data Provenance & Score Governance:**\n"
                "- Telemetry submitted via `simulator*`, `seed*`, or `synthetic*` sources is explicitly flagged "
                "`is_simulated=true` (`telemetry_origin=SIMULATED`).\n"
                "- Supervised `class_probabilities` and `derived_health_score` (0–100) are uncalibrated model outputs "
                "accompanied by `SCORE_DISCLAIMER` and are kept separate from `business_risk_score` (`BUSINESS_RISK_INDEX_0_100`)."
            ),
        },
        "servers": [
            {"url": "/", "description": "Current origin (local Flask or Docker Nginx proxy)"},
        ],
        "tags": [
            {"name": "Health"},
            {"name": "Authentication"},
            {"name": "Users"},
            {"name": "Assets & Prioritization"},
            {"name": "Sensors"},
            {"name": "Predictions & Explainability"},
            {"name": "Alerts"},
            {"name": "Work Orders & Maintenance Logs"},
            {"name": "Sensor Thresholds"},
            {"name": "ML Governance & Retraining"},
            {"name": "Realtime"},
            {"name": "Documentation"},
        ],
        "components": {
            "securitySchemes": {
                "BearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "JWT",
                    "description": "Obtain an access token via `POST /api/auth/login`.",
                }
            },
            "schemas": _build_schemas(),
            "responses": _build_responses(),
        },
        "paths": paths,
    }
