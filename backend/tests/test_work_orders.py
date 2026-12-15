from app.extensions import db
from app.models import Alert, Asset, MaintenanceLog, User, WorkOrder


def _create_user_with_headers(client, name: str, email: str, role: str):
    user = User(name=name, email=email, role=role)
    user.set_password("Password123!")
    db.session.add(user)
    db.session.commit()

    resp = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    token = resp.get_json()["data"]["access_token"]
    return user, {"Authorization": f"Bearer {token}"}


def _create_alert(asset_id: int, severity: str = "HIGH") -> Alert:
    alert = Alert(
        asset_id=asset_id,
        alert_type="ML_SEVERE_LEAKAGE",
        severity=severity,
        description="Severe hydraulic internal pump leakage predicted.",
        status="OPEN",
    )
    db.session.add(alert)
    db.session.commit()
    return alert


def test_work_order_requires_authentication(client):
    resp = client.get("/api/work-orders")
    assert resp.status_code == 401


def test_create_work_order_from_asset_and_from_alert(
    client, manager_headers, admin_headers, sample_asset
):
    tech_user, _ = _create_user_with_headers(
        client, "Tech One", "tech1@test.local", "TECHNICIAN"
    )

    # Create unassigned OPEN work order directly from asset
    resp_open = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": sample_asset.id,
            "title": "Inspect suction strainer",
            "priority": "MEDIUM",
            "description": "Routine hydraulic pump suction strainer check.",
            "due_date": "2026-12-20T14:00:00Z",
        },
    )
    assert resp_open.status_code == 201
    wo_open = resp_open.get_json()["data"]["work_order"]
    assert wo_open["status"] == "OPEN"
    assert wo_open["assigned_to"] is None
    assert wo_open["priority"] == "MEDIUM"
    assert wo_open["version"] == 1
    assert wo_open["due_date"] == "2026-12-20T14:00:00Z"
    assert len(wo_open["maintenance_logs"]) == 1
    assert wo_open["maintenance_logs"][0]["action_type"] == "STATUS_CHANGE"

    # Create ASSIGNED work order from alert (asset_id automatically derived from alert)
    alert = _create_alert(sample_asset.id, severity="CRITICAL")
    resp_alert = client.post(
        "/api/work-orders",
        headers=admin_headers,
        json={
            "alert_id": alert.id,
            "assigned_to": tech_user.id,
            "priority": "CRITICAL",
            "description": "Investigate critical pump leakage alert.",
        },
    )
    assert resp_alert.status_code == 201
    wo_alert = resp_alert.get_json()["data"]["work_order"]
    assert wo_alert["asset_id"] == sample_asset.id
    assert wo_alert["alert_id"] == alert.id
    assert wo_alert["status"] == "ASSIGNED"
    assert wo_alert["assigned_to"] == tech_user.id
    assert len(wo_alert["maintenance_logs"]) == 1
    assert wo_alert["maintenance_logs"][0]["action_type"] == "ASSIGNMENT"


def test_prevent_duplicate_active_work_order_for_alert_and_allow_after_cancel(
    client, manager_headers, sample_asset
):
    alert = _create_alert(sample_asset.id)

    first = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "alert_id": alert.id,
            "priority": "HIGH",
            "description": "First response for alert.",
        },
    )
    assert first.status_code == 201
    wo_id = first.get_json()["data"]["work_order"]["id"]

    # Duplicate active work order on same alert -> 409
    dup = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "alert_id": alert.id,
            "priority": "HIGH",
            "description": "Duplicate response.",
        },
    )
    assert dup.status_code == 409
    assert dup.get_json()["error"]["code"] == "DUPLICATE_WORK_ORDER"

    # Cancel first work order
    cancel_resp = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=manager_headers,
        json={"status": "CANCELLED", "notes": "False alarm superseded."},
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.get_json()["data"]["work_order"]["status"] == "CANCELLED"

    # Creating a new work order for the alert is now permitted
    followup = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "alert_id": alert.id,
            "priority": "HIGH",
            "description": "Follow-up work order after cancellation.",
        },
    )
    assert followup.status_code == 201


def test_work_order_input_validation_and_404_errors(
    client, manager_headers, admin_headers, sample_asset
):
    # Neither asset_id nor alert_id
    resp = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={"description": "Missing target"},
    )
    assert resp.status_code == 400

    # Non-existent asset
    resp = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={"asset_id": 99999, "description": "Missing asset"},
    )
    assert resp.status_code == 404

    # Non-existent alert
    resp = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={"alert_id": 99999, "description": "Missing alert"},
    )
    assert resp.status_code == 404

    # Mismatched asset_id and alert_id
    other_asset = Asset(
        asset_code="PUMP-TEST-002",
        name="Secondary Pump",
        asset_type="HYDRAULIC_PUMP",
        location="Bay 2",
        criticality="MEDIUM",
        status="OPERATIONAL",
    )
    db.session.add(other_asset)
    db.session.commit()
    alert = _create_alert(sample_asset.id)
    resp = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": other_asset.id,
            "alert_id": alert.id,
            "description": "Mismatched asset",
        },
    )
    assert resp.status_code == 400

    # Assigning to a non-technician (MAINTENANCE_MANAGER / ADMIN) fails
    manager_user = User.query.filter_by(email="manager@test.local").first()
    resp = client.post(
        "/api/work-orders",
        headers=admin_headers,
        json={
            "asset_id": sample_asset.id,
            "assigned_to": manager_user.id,
            "description": "Invalid assignee role",
        },
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "INVALID_ASSIGNEE"

    # Invalid priority / due_date / starting status
    resp = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": sample_asset.id,
            "priority": "URGENT",
            "description": "Bad priority",
        },
    )
    assert resp.status_code == 400

    resp = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": sample_asset.id,
            "due_date": "not-a-timestamp",
            "description": "Bad due date",
        },
    )
    assert resp.status_code == 400

    resp = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": sample_asset.id,
            "status": "COMPLETED",
            "description": "Cannot start completed",
        },
    )
    assert resp.status_code == 400


def test_technician_rbac_scoping_and_forbidden_operations(
    client, manager_headers, technician_headers, sample_asset
):
    tech1 = User.query.filter_by(email="tech@test.local").first()
    tech2, tech2_headers = _create_user_with_headers(
        client, "Tech Two", "tech2@test.local", "TECHNICIAN"
    )

    # Technician cannot create work orders
    create_resp = client.post(
        "/api/work-orders",
        headers=technician_headers,
        json={"asset_id": sample_asset.id, "description": "Unauthorized creation"},
    )
    assert create_resp.status_code == 403

    # Manager creates: WO assigned to tech1, WO assigned to tech2, and unassigned WO
    wo1_id = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": sample_asset.id,
            "assigned_to": tech1.id,
            "description": "Task for Tech 1",
        },
    ).get_json()["data"]["work_order"]["id"]

    wo2_id = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": sample_asset.id,
            "assigned_to": tech2.id,
            "description": "Task for Tech 2",
        },
    ).get_json()["data"]["work_order"]["id"]

    wo_unassigned_id = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": sample_asset.id,
            "description": "Unassigned task",
        },
    ).get_json()["data"]["work_order"]["id"]

    # Tech1 list only shows wo1
    list_t1 = client.get("/api/work-orders", headers=technician_headers)
    assert list_t1.status_code == 200
    t1_ids = [w["id"] for w in list_t1.get_json()["data"]["work_orders"]]
    assert t1_ids == [wo1_id]

    # Tech1 querying ?assigned_to=tech2 gets 403
    list_other = client.get(
        f"/api/work-orders?assigned_to={tech2.id}", headers=technician_headers
    )
    assert list_other.status_code == 403

    # Tech1 cannot view, update, or log on Tech2's or unassigned work order
    for forbidden_id in (wo2_id, wo_unassigned_id):
        assert client.get(f"/api/work-orders/{forbidden_id}", headers=technician_headers).status_code == 403
        assert (
            client.get(f"/api/work-orders/{forbidden_id}/logs", headers=technician_headers).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/work-orders/{forbidden_id}",
                headers=technician_headers,
                json={"status": "IN_PROGRESS"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/work-orders/{forbidden_id}/logs",
                headers=technician_headers,
                json={"notes": "Unauthorized note"},
            ).status_code
            == 403
        )

    # Tech1 cannot edit manager-only fields or cancel/reopen their own work order
    assert (
        client.patch(
            f"/api/work-orders/{wo1_id}",
            headers=technician_headers,
            json={"priority": "CRITICAL"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/work-orders/{wo1_id}",
            headers=technician_headers,
            json={"assigned_to": tech2.id},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/work-orders/{wo1_id}",
            headers=technician_headers,
            json={"status": "CANCELLED"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/work-orders/{wo1_id}",
            headers=technician_headers,
            json={"status": "OPEN"},
        ).status_code
        == 403
    )

    # Tech2 sees only wo2
    list_t2 = client.get("/api/work-orders", headers=tech2_headers)
    assert list_t2.status_code == 200
    assert [w["id"] for w in list_t2.get_json()["data"]["work_orders"]] == [wo2_id]


def test_full_lifecycle_transitions_reassignment_and_immutable_logs(
    client, manager_headers, technician_headers, sample_asset
):
    tech1 = User.query.filter_by(email="tech@test.local").first()
    tech2, tech2_headers = _create_user_with_headers(
        client, "Tech Two", "tech2@test.local", "TECHNICIAN"
    )

    # 1. Manager creates OPEN work order
    wo = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": sample_asset.id,
            "priority": "MEDIUM",
            "description": "Replace proportional valve seal.",
        },
    ).get_json()["data"]["work_order"]
    wo_id = wo["id"]
    assert wo["status"] == "OPEN"

    # Invalid jump OPEN -> COMPLETED
    bad_jump = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=manager_headers,
        json={"status": "COMPLETED"},
    )
    assert bad_jump.status_code == 400
    assert bad_jump.get_json()["error"]["code"] == "INVALID_STATUS_TRANSITION"

    # 2. Manager assigns to tech1 & raises priority -> auto-transitions OPEN -> ASSIGNED
    assigned = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=manager_headers,
        json={"assigned_to": tech1.id, "priority": "HIGH"},
    )
    assert assigned.status_code == 200
    assert assigned.get_json()["data"]["work_order"]["status"] == "ASSIGNED"
    assert assigned.get_json()["data"]["work_order"]["priority"] == "HIGH"

    # 3. Manager reassigns to tech2
    reassigned = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=manager_headers,
        json={"assigned_to": tech2.id},
    )
    assert reassigned.status_code == 200
    assert reassigned.get_json()["data"]["work_order"]["assigned_to"] == tech2.id

    # Tech1 lost access after reassignment
    assert client.get(f"/api/work-orders/{wo_id}", headers=technician_headers).status_code == 403

    # 4. Tech2 starts work -> IN_PROGRESS
    started = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=tech2_headers,
        json={"status": "IN_PROGRESS", "notes": "Isolating hydraulic circuit."},
    )
    assert started.status_code == 200
    assert started.get_json()["data"]["work_order"]["status"] == "IN_PROGRESS"

    # 5. Tech2 puts ON_HOLD, adds repair log, resumes IN_PROGRESS, adds another note
    on_hold = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=tech2_headers,
        json={"status": "ON_HOLD", "notes": "Waiting for replacement Viton seal kit."},
    )
    assert on_hold.status_code == 200

    resumed = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=tech2_headers,
        json={"status": "IN_PROGRESS", "notes": "Parts arrived, resuming repair."},
    )
    assert resumed.status_code == 200

    log_resp = client.post(
        f"/api/work-orders/{wo_id}/logs",
        headers=tech2_headers,
        json={
            "repair_action": "Installed Viton seal kit and torqued housing bolts.",
            "notes": "Pressure-tested circuit at 180 bar with zero weep.",
        },
    )
    assert log_resp.status_code == 201
    assert log_resp.get_json()["data"]["log"]["action_type"] == "REPAIR_ACTION"

    # 6. Tech2 completes work order
    completed = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=tech2_headers,
        json={
            "status": "COMPLETED",
            "completion_summary": "Seal replaced and verified under operating pressure.",
        },
    )
    assert completed.status_code == 200
    comp_wo = completed.get_json()["data"]["work_order"]
    assert comp_wo["status"] == "COMPLETED"
    assert comp_wo["completed_at"] is not None

    # Terminal state cannot be reopened or transitioned again
    reopen = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=manager_headers,
        json={"status": "IN_PROGRESS"},
    )
    assert reopen.status_code == 400
    assert reopen.get_json()["error"]["code"] == "INVALID_STATUS_TRANSITION"

    # All historical logs were preserved in chronological order without overwriting
    logs_resp = client.get(f"/api/work-orders/{wo_id}/logs", headers=tech2_headers)
    assert logs_resp.status_code == 200
    logs = logs_resp.get_json()["data"]["logs"]
    assert len(logs) == 9
    assert "Isolating hydraulic circuit." in [entry["notes"] for entry in logs]
    assert "Pressure-tested circuit at 180 bar with zero weep." in [
        entry["notes"] for entry in logs
    ]
    assert logs[-1]["action_type"] == "COMPLETION"
    assert logs[-1]["completion_summary"] == "Seal replaced and verified under operating pressure."


def test_optimistic_concurrency_conflict_returns_409(
    client, manager_headers, technician_headers, sample_asset
):
    tech1 = User.query.filter_by(email="tech@test.local").first()
    wo = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": sample_asset.id,
            "priority": "LOW",
            "description": "Concurrent update test.",
        },
    ).get_json()["data"]["work_order"]
    wo_id = wo["id"]
    initial_version = wo["version"]
    assert initial_version == 1

    # First manager update succeeds with version=1 -> version becomes 2
    first_update = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=manager_headers,
        json={
            "version": initial_version,
            "assigned_to": tech1.id,
            "priority": "HIGH",
        },
    )
    assert first_update.status_code == 200
    assert first_update.get_json()["data"]["work_order"]["version"] == 2

    # Second concurrent update carrying stale version=1 -> 409 CONFLICT
    stale_update = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=manager_headers,
        json={
            "version": initial_version,
            "priority": "CRITICAL",
        },
    )
    assert stale_update.status_code == 409
    assert stale_update.get_json()["error"]["code"] == "CONCURRENT_MODIFICATION"

    # Confirm original update remained intact
    current = client.get(f"/api/work-orders/{wo_id}", headers=manager_headers).get_json()[
        "data"
    ]["work_order"]
    assert current["priority"] == "HIGH"
    assert current["version"] == 2


def test_cancelled_work_order_rejects_new_logs(client, manager_headers, sample_asset):
    wo_id = client.post(
        "/api/work-orders",
        headers=manager_headers,
        json={
            "asset_id": sample_asset.id,
            "description": "Cancel log guard test.",
        },
    ).get_json()["data"]["work_order"]["id"]

    cancel_resp = client.patch(
        f"/api/work-orders/{wo_id}",
        headers=manager_headers,
        json={"status": "CANCELLED"},
    )
    assert cancel_resp.status_code == 200

    log_resp = client.post(
        f"/api/work-orders/{wo_id}/logs",
        headers=manager_headers,
        json={"notes": "Should be rejected after cancellation."},
    )
    assert log_resp.status_code == 400
    assert log_resp.get_json()["error"]["code"] == "WORK_ORDER_CLOSED"
