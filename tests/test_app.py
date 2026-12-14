"""Integration tests covering the full traceability workflow, RBAC, and health probes."""

import pytest
from app import create_app
from db import Database


@pytest.fixture()
def client(tmp_path):
    db_file = str(tmp_path / "test_tracker.db")
    db = Database(database_url="", sqlite_path=db_file)
    app = create_app(db=db)
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_health_endpoints(client):
    r1 = client.get("/healthz")
    assert r1.status_code == 200
    assert r1.get_json()["status"] == "ok"

    r2 = client.get("/readyz")
    assert r2.status_code == 200
    assert r2.get_json()["status"] == "ready"


def test_full_demo_workflow_and_live_board(client):
    # 1. Create Project
    proj = client.post("/api/projects", json={"name": "Demo App", "description": "Live demo"}).get_json()
    pid = proj["id"]

    # 2. Create Epic
    epic = client.post("/api/epics", json={"project_id": pid, "title": "Auth", "priority": "High"}).get_json()

    # 3. Create Requirement
    req = client.post(
        "/api/requirements",
        json={
            "project_id": pid,
            "epic_id": epic["id"],
            "title": "User Login",
            "acceptance_criteria": "Valid users sign in",
            "priority": "Critical",
        },
    ).get_json()
    assert req["derived_status"] == "waiting_for_tests"

    # 4. Create Test Case with 2 ordered steps
    tc = client.post(
        "/api/test-cases",
        json={
            "requirement_id": req["id"],
            "title": "Check login flow",
            "steps": [
                {"action": "Open login page", "expected_result": "Form loads"},
                {"action": "Submit credentials", "expected_result": "Dashboard opens"},
            ],
        },
    ).get_json()
    assert len(tc["steps"]) == 2

    # 5. Create Sprint and assign Requirement
    sprint = client.post("/api/sprints", json={"project_id": pid, "name": "Sprint 1", "state": "active"}).get_json()
    client.post(f"/api/sprints/{sprint['id']}/requirements", json={"requirement_id": req["id"]})

    # Initially waiting_for_tests on board
    board = client.get(f"/api/sprints/{sprint['id']}/board").get_json()
    assert board["summary"]["waiting_for_tests"] == 1
    assert board["summary"]["verified"] == 0
    assert board["summary"]["failed"] == 0

    # 6. Run Test and PASS all steps -> board updates to Verified
    s1_id, s2_id = tc["steps"][0]["id"], tc["steps"][1]["id"]
    run_pass = client.post(
        f"/api/test-cases/{tc['id']}/runs",
        json={
            "sprint_id": sprint["id"],
            "steps": [
                {"test_step_id": s1_id, "result": "passed"},
                {"test_step_id": s2_id, "result": "passed"},
            ],
        },
    ).get_json()
    assert run_pass["run"]["status"] == "passed"
    assert run_pass["requirement_derived_status"] == "verified"

    board_after_pass = client.get(f"/api/sprints/{sprint['id']}/board").get_json()
    assert board_after_pass["summary"]["verified"] == 1

    # 7. Run Test again and FAIL one step -> board updates immediately to Failed
    run_fail = client.post(
        f"/api/test-cases/{tc['id']}/runs",
        json={
            "sprint_id": sprint["id"],
            "notes": "Regression found",
            "steps": [
                {"test_step_id": s1_id, "result": "passed"},
                {"test_step_id": s2_id, "result": "failed", "evidence_note": "500 Internal Server Error"},
            ],
        },
    ).get_json()
    assert run_fail["run"]["status"] == "failed"
    assert run_fail["requirement_derived_status"] == "failed"

    board_after_fail = client.get(f"/api/sprints/{sprint['id']}/board").get_json()
    assert board_after_fail["summary"]["failed"] == 1
    assert board_after_fail["summary"]["verified"] == 0

    # 8. Verify execution history captured both runs
    history = client.get(f"/api/test-cases/{tc['id']}/runs").get_json()
    assert len(history) == 2


def test_copy_test_case_preserves_steps(client):
    proj = client.post("/api/projects", json={"name": "Clone Test"}).get_json()
    epic = client.post("/api/epics", json={"project_id": proj["id"], "title": "Core"}).get_json()
    req = client.post("/api/requirements", json={"project_id": proj["id"], "epic_id": epic["id"], "title": "Req 1"}).get_json()
    tc = client.post(
        "/api/test-cases",
        json={"requirement_id": req["id"], "title": "Original", "steps": [{"action": "Step A", "expected_result": "OK"}]},
    ).get_json()

    copied = client.post(f"/api/test-cases/{tc['id']}/copy").get_json()
    assert "(Copy)" in copied["title"]
    assert len(copied["steps"]) == 1
    assert copied["steps"][0]["action"] == "Step A"


def test_qa_cannot_delete_requirement_returns_403(client):
    proj = client.post("/api/projects", json={"name": "RBAC Project"}).get_json()
    epic = client.post("/api/epics", json={"project_id": proj["id"], "title": "Security"}).get_json()
    req = client.post("/api/requirements", json={"project_id": proj["id"], "epic_id": epic["id"], "title": "Protected Req"}).get_json()

    res_qa = client.delete(f"/api/requirements/{req['id']}", headers={"X-User-Role": "qa"})
    assert res_qa.status_code == 403

    res_pm = client.delete(f"/api/requirements/{req['id']}", headers={"X-User-Role": "pm"})
    assert res_pm.status_code == 200
