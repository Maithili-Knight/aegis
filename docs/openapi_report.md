# AEGIS OpenAPI 3.0.3 & Swagger UI Documentation Report

## 1. Implementation Overview

- **OpenAPI Version:** `3.0.3` ([openapi_spec.py](file:///d:/nectar ai/aegis/backend/app/docs/openapi_spec.py))
- **Swagger UI Endpoint:** `GET /api/docs` ([docs.py](file:///d:/nectar ai/aegis/backend/app/routes/docs.py)) — interactive explorer backed by `/api/openapi.json` with `persistAuthorization: true` for Bearer JWT testing.
- **Raw OpenAPI JSON Endpoint:** `GET /api/openapi.json` — serves the live OpenAPI 3.0.3 specification directly from Flask.
- **Blueprint Registration:** `docs_bp` registered in [routes/\_\_init\_\_.py](file:///d:/nectar ai/aegis/backend/app/routes/__init__.py).

### Authentication, RBAC & Governance Documentation Included
- **JWT Bearer Security (`BearerAuth`)**: Configured in `components.securitySchemes.BearerAuth` (`type: http`, `scheme: bearer`, `bearerFormat: JWT`) and applied to all protected endpoints.
- **Role-Based Permissions**: Every operation documents allowed roles via `x-allowed-roles` and endpoint descriptions (`ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN`, or `PUBLIC`), including technician ownership rules on `/api/work-orders*`.
- **Consistent Error Responses**: `components.schemas.ErrorEnvelope` and reusable `components.responses` document `400` (`BadRequest`), `401` (`Unauthorized`), `403` (`Forbidden`), `404` (`NotFound`), `409` (`Conflict`), `422` (`UnprocessableEntity`), and `503` (`ServiceUnavailable`) mapped per route to match actual backend behavior.
- **Data Provenance & Score Disclaimers**: Explicitly documents `is_simulated` / `telemetry_origin` (`SIMULATED` vs `LIVE_TELEMETRY`), `contains_simulated_readings` on predictions, `UNCONFIGURED` / `THRESHOLD_CONFIG_MISSING_*` behavior for missing sensor thresholds, and separation of uncalibrated ML `model_scores` (`derived_health_score`, `SCORE_DISCLAIMER`) from `business_risk_score` (`BUSINESS_RISK_INDEX_0_100`).

---

## 2. Synchronized Endpoint Coverage Checklist

Verified programmatically against Flask's `app.url_map` in [test_openapi.py](file:///d:/nectar ai/aegis/backend/tests/test_openapi.py) (`0` undocumented routes, `0` phantom routes):

| Tag | Method | Path | Allowed Roles | Documented Errors |
|---|---|---|---|---|
| Health | `GET` | `/api/health` | `PUBLIC` | `503` |
| Authentication | `POST` | `/api/auth/register` | `PUBLIC`, `ADMIN` (elevated role) | `400`, `403`, `409` |
| Authentication | `POST` | `/api/auth/login` | `PUBLIC` | `400`, `401` |
| Authentication | `GET` | `/api/auth/me` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `401` |
| Users | `GET` | `/api/users` | `ADMIN`, `MAINTENANCE_MANAGER` | `400`, `401`, `403` |
| Assets & Prioritization | `GET` | `/api/assets` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `400`, `401` |
| Assets & Prioritization | `POST` | `/api/assets` | `ADMIN` | `400`, `401`, `403`, `409` |
| Assets & Prioritization | `GET` | `/api/assets/prioritized` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `401` |
| Assets & Prioritization | `GET` | `/api/assets/{asset_id}` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `401`, `404` |
| Assets & Prioritization | `PUT` | `/api/assets/{asset_id}` | `ADMIN` | `400`, `401`, `403`, `404`, `409` |
| Assets & Prioritization | `DELETE` | `/api/assets/{asset_id}` | `ADMIN` | `401`, `403`, `404` |
| Sensors | `POST` | `/api/sensors/ingest` | `ADMIN` | `400`, `401`, `403`, `404`, `409` |
| Sensors | `GET` | `/api/sensors/{asset_id}` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `400`, `401`, `404` |
| Sensors | `GET` | `/api/sensors/{asset_id}/latest` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `401`, `404` |
| Predictions & Explainability | `POST` | `/api/predictions/run/{asset_id}` | `ADMIN`, `MAINTENANCE_MANAGER` | `400`, `401`, `403`, `404`, `422`, `503` |
| Predictions & Explainability | `GET` | `/api/predictions/{asset_id}` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `400`, `401`, `404` |
| Predictions & Explainability | `GET` | `/api/predictions/{asset_id}/latest` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `401`, `404` |
| Predictions & Explainability | `GET` | `/api/predictions/{asset_id}/explanation` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `401`, `404` |
| Alerts | `GET` | `/api/alerts` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `400`, `401`, `404` |
| Alerts | `GET` | `/api/alerts/{alert_id}` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` | `401`, `404` |
| Alerts | `PATCH` | `/api/alerts/{alert_id}` | `ADMIN`, `MAINTENANCE_MANAGER` | `400`, `401`, `403`, `404` |
| Work Orders & Logs | `POST` | `/api/work-orders` | `ADMIN`, `MAINTENANCE_MANAGER` | `400`, `401`, `403`, `404`, `409` |
| Work Orders & Logs | `GET` | `/api/work-orders` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` (self) | `400`, `401`, `403`, `404` |
| Work Orders & Logs | `GET` | `/api/work-orders/{work_order_id}` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` (assigned) | `401`, `403`, `404` |
| Work Orders & Logs | `PATCH` | `/api/work-orders/{work_order_id}` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` (assigned) | `400`, `401`, `403`, `404`, `409` |
| Work Orders & Logs | `POST` | `/api/work-orders/{work_order_id}/logs` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` (assigned) | `400`, `401`, `403`, `404` |
| Work Orders & Logs | `GET` | `/api/work-orders/{work_order_id}/logs` | `ADMIN`, `MAINTENANCE_MANAGER`, `TECHNICIAN` (assigned) | `401`, `403`, `404` |
| Sensor Thresholds | `POST` | `/api/thresholds` | `ADMIN` | `400`, `401`, `403`, `404`, `409` |
| Sensor Thresholds | `GET` | `/api/thresholds` | `ADMIN` | `400`, `401`, `403`, `404` |
| Sensor Thresholds | `GET` | `/api/thresholds/{threshold_id}` | `ADMIN` | `401`, `403`, `404` |
| Sensor Thresholds | `PATCH` | `/api/thresholds/{threshold_id}` | `ADMIN` | `400`, `401`, `403`, `404` |
| Sensor Thresholds | `PUT` | `/api/thresholds/{threshold_id}` | `ADMIN` | `400`, `401`, `403`, `404` |
| Sensor Thresholds | `DELETE` | `/api/thresholds/{threshold_id}` | `ADMIN` | `401`, `403`, `404` |
| Sensor Thresholds | `POST` | `/api/thresholds/{threshold_id}/deactivate` | `ADMIN` | `401`, `403`, `404` |
| Sensor Thresholds | `POST` | `/api/thresholds/{threshold_id}/activate` | `ADMIN` | `401`, `403`, `404` |
| Sensor Thresholds | `GET` | `/api/thresholds/effective/{asset_id}` | `ADMIN` | `401`, `403`, `404` |
| Sensor Thresholds | `GET` | `/api/thresholds/audits` | `ADMIN` | `400`, `401`, `403`, `404` |
| Sensor Thresholds | `GET` | `/api/thresholds/{threshold_id}/audits` | `ADMIN` | `400`, `401`, `403`, `404` |
| Sensor Thresholds | `POST` | `/api/thresholds/demo-defaults` | `ADMIN` | `400`, `401`, `403` |
| Documentation | `GET` | `/api/openapi.json` | `PUBLIC` | `—` |
| Documentation | `GET` | `/api/docs` | `PUBLIC` | `—` |

---

## 3. Verification Results

Ran the full backend test suite (`backend\.venv\Scripts\pytest.exe -v`):
- **Result:** **`57 passed` in `66.57s`** (`0` failed, `0` skipped; 1 Flask-SQLAlchemy deprecation warning from `migrations/env.py`).
- **[test_openapi.py](file:///d:/nectar ai/aegis/backend/tests/test_openapi.py)** verified:
  - `GET /api/docs` returns HTTP `200` (`text/html`) rendering `#swagger-ui` and `SwaggerUIBundle` pointing to `/api/openapi.json`.
  - `GET /api/openapi.json` returns HTTP `200`, valid OpenAPI `3.0.3` JSON, valid `BearerAuth` security scheme, all error response components (`400`, `401`, `403`, `404`, `409`, `422`, `503`), zero broken internal `$ref` links, and exact parity with every registered Flask route/method.

### Operational Note
- Interactive Swagger UI assets (`swagger-ui.css` and `swagger-ui-bundle.js` v5.17.14) load from `unpkg.com` in the browser; completely air-gapped networks without internet access should vendor `swagger-ui-dist` locally or query `/api/openapi.json` directly.
