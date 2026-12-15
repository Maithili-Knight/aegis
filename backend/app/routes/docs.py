from flask import Blueprint, Response, current_app, jsonify

from app.docs.openapi_spec import build_openapi_spec

docs_bp = Blueprint("docs", __name__, url_prefix="/api")

SWAGGER_UI_HTML = """<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>AEGIS API — Swagger UI</title>
    <link
      rel="stylesheet"
      href="https://unpkg.com/swagger-ui-dist@5.17.14/swagger-ui.css"
    />
    <style>
      body {
        margin: 0;
        background: #0b1120;
      }
      .aegis-topbar {
        background: #0f172a;
        border-bottom: 1px solid #1e293b;
        color: #f8fafc;
        padding: 12px 24px;
        font-family: system-ui, -apple-system, sans-serif;
        display: flex;
        align-items: center;
        justify-content: space-between;
      }
      .aegis-topbar a {
        color: #2dd4bf;
        font-size: 13px;
        text-decoration: none;
      }
      .swagger-ui .topbar {
        display: none;
      }
    </style>
  </head>
  <body>
    <div class="aegis-topbar">
      <div>
        <strong>AEGIS Predictive Maintenance API</strong>
        <span style="color: #94a3b8; font-size: 13px; margin-left: 10px;">OpenAPI 3.0.3</span>
      </div>
      <a href="/api/openapi.json" target="_blank" rel="noreferrer">Raw OpenAPI JSON (/api/openapi.json)</a>
    </div>
    <div id="swagger-ui"></div>
    <script src="https://unpkg.com/swagger-ui-dist@5.17.14/swagger-ui-bundle.js"></script>
    <script>
      window.onload = function () {
        window.ui = SwaggerUIBundle({
          url: "/api/openapi.json",
          dom_id: "#swagger-ui",
          deepLinking: true,
          persistAuthorization: true,
          displayRequestDuration: true,
          filter: true
        });
      };
    </script>
  </body>
</html>
"""


@docs_bp.get("/openapi.json")
def openapi_json():
    """Serve the live OpenAPI 3.0.3 JSON specification."""
    spec = build_openapi_spec(current_app)
    return jsonify(spec), 200


@docs_bp.get("/docs", strict_slashes=False)
def swagger_ui():
    """Serve interactive Swagger UI documentation."""
    return Response(SWAGGER_UI_HTML, status=200, mimetype="text/html")
