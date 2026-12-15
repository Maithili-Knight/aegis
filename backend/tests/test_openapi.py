import re


def _flask_rule_to_openapi_path(rule_str: str) -> str:
    return re.sub(r"<(?:[^:>]+:)?([^>]+)>", r"{\1}", rule_str)


def _collect_refs(node, found: set[str]) -> None:
    if isinstance(node, dict):
        if "$ref" in node and isinstance(node["$ref"], str):
            found.add(node["$ref"])
        for val in node.values():
            _collect_refs(val, found)
    elif isinstance(node, list):
        for item in node:
            _collect_refs(item, found)


def test_swagger_ui_loads_cleanly(client):
    resp = client.get("/api/docs")
    assert resp.status_code == 200
    assert "text/html" in resp.content_type
    html = resp.get_data(as_text=True)
    assert "swagger-ui" in html
    assert "/api/openapi.json" in html
    assert "SwaggerUIBundle" in html


def test_openapi_json_is_valid_synchronized_and_complete(app, client):
    resp = client.get("/api/openapi.json")
    assert resp.status_code == 200
    spec = resp.get_json()

    assert spec["openapi"] == "3.0.3"
    assert spec["info"]["title"]
    assert "uncalibrated" in spec["info"]["description"].lower()
    assert "simulated" in spec["info"]["description"].lower()

    # Security scheme check
    bearer = spec["components"]["securitySchemes"]["BearerAuth"]
    assert bearer["type"] == "http"
    assert bearer["scheme"] == "bearer"
    assert bearer["bearerFormat"] == "JWT"

    # All required HTTP error responses documented
    for resp_name in (
        "BadRequest",
        "Unauthorized",
        "Forbidden",
        "NotFound",
        "Conflict",
        "UnprocessableEntity",
        "ServiceUnavailable",
    ):
        assert resp_name in spec["components"]["responses"]

    # Validate every internal $ref resolves to a defined component
    refs: set[str] = set()
    _collect_refs(spec, refs)
    assert len(refs) > 0
    for ref in refs:
        assert ref.startswith("#/components/")
        _, section, name = ref.split("/", 3)[1:]
        assert name in spec["components"][section], f"Unresolved $ref: {ref}"

    # Verify 100% route & HTTP method parity with live Flask app.url_map
    registered_pairs: set[tuple[str, str]] = set()
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        oa_path = _flask_rule_to_openapi_path(rule.rule)
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            registered_pairs.add((oa_path, method.lower()))

    documented_pairs: set[tuple[str, str]] = set()
    for path, methods_dict in spec["paths"].items():
        for method in methods_dict:
            documented_pairs.add((path, method.lower()))

    missing_from_spec = registered_pairs - documented_pairs
    extra_in_spec = documented_pairs - registered_pairs
    assert not missing_from_spec, f"Undocumented Flask routes: {missing_from_spec}"
    assert not extra_in_spec, f"Phantom OpenAPI routes: {extra_in_spec}"

    # Verify specific required status codes are documented where applicable
    assert "409" in spec["paths"]["/api/sensors/ingest"]["post"]["responses"]
    assert "422" in spec["paths"]["/api/predictions/run/{asset_id}"]["post"]["responses"]
    assert "503" in spec["paths"]["/api/predictions/run/{asset_id}"]["post"]["responses"]
    assert "409" in spec["paths"]["/api/work-orders"]["post"]["responses"]
    assert "409" in spec["paths"]["/api/work-orders/{work_order_id}"]["patch"]["responses"]
    assert "409" in spec["paths"]["/api/thresholds"]["post"]["responses"]
