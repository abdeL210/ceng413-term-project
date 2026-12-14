"""CENG413 Term Project: Requirements, Sprints & Tests Tracker.

Stateless Flask web application backed by PostgreSQL (VibeHub DATABASE_URL)
with automatic SQLite fallback for local development and unit tests.
"""

import os
import secrets
import time
from flask import Flask, jsonify, render_template, request, session

from db import Database, utc_now
from logic import (
    VALID_PRIORITIES,
    VALID_ROLES,
    VALID_SPRINT_STATES,
    VALID_STEP_RESULTS,
    derive_requirement_status,
    derive_test_status,
    summarize_board,
)


def create_app(db: Database | None = None) -> Flask:
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    database = db or Database()

    # Initialize schema on startup with brief retry for cold DB starts
    for attempt in range(5):
        try:
            database.init_db()
            break
        except Exception:
            if attempt == 4:
                raise
            time.sleep(1)

    app.config["DB"] = database

    # ---------- Helpers ----------

    def current_role() -> str:
        header_role = request.headers.get("X-User-Role", "").strip().lower()
        if header_role in VALID_ROLES:
            return header_role
        sess_role = session.get("role", "pm")
        return sess_role if sess_role in VALID_ROLES else "pm"

    def enrich_test_case(conn, tc: dict) -> dict:
        steps = database.fetchall(
            conn,
            "SELECT * FROM test_steps WHERE test_case_id = ? ORDER BY step_order ASC, id ASC",
            (tc["id"],),
        )
        latest_run = database.fetchone(
            conn,
            "SELECT * FROM test_runs WHERE test_case_id = ? ORDER BY id DESC LIMIT 1",
            (tc["id"],),
        )
        tc["steps"] = steps
        tc["latest_run"] = latest_run
        tc["latest_status"] = latest_run["status"] if latest_run else "not_run"
        return tc

    def enrich_requirement(conn, req: dict) -> dict:
        tcs = database.fetchall(
            conn,
            "SELECT * FROM test_cases WHERE requirement_id = ? ORDER BY id ASC",
            (req["id"],),
        )
        enriched_tcs = [enrich_test_case(conn, tc) for tc in tcs]
        req["test_cases"] = enriched_tcs
        req["derived_status"] = derive_requirement_status(
            [tc["latest_status"] for tc in enriched_tcs]
        )
        return req

    # ---------- Health & UI ----------

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok"}), 200

    @app.get("/readyz")
    @app.get("/health")
    def readyz():
        if database.ping():
            return jsonify({"status": "ready", "database": database.engine_name}), 200
        return jsonify({"status": "unavailable", "database": database.engine_name}), 503

    @app.get("/")
    def index():
        return render_template("index.html", db_engine=database.engine_name)

    # ---------- Session / Role Switcher (RBAC) ----------

    @app.get("/api/session")
    def get_session():
        return jsonify({"role": current_role(), "database": database.engine_name})

    @app.post("/api/session")
    def set_session():
        data = request.get_json(silent=True) or {}
        role = str(data.get("role", "")).strip().lower()
        if role not in VALID_ROLES:
            return jsonify({"error": "Invalid role. Choose pm, ba, or qa."}), 400
        session["role"] = role
        return jsonify({"role": role})

    # ---------- Projects (FR-01 to FR-03) ----------

    @app.get("/api/projects")
    def list_projects():
        include_archived = request.args.get("include_archived", "0") == "1"
        with database.connect() as conn:
            if include_archived:
                rows = database.fetchall(conn, "SELECT * FROM projects ORDER BY id DESC")
            else:
                rows = database.fetchall(
                    conn, "SELECT * FROM projects WHERE archived = 0 ORDER BY id DESC"
                )
        return jsonify(rows)

    @app.post("/api/projects")
    def create_project():
        data = request.get_json(silent=True) or {}
        name = str(data.get("name", "")).strip()
        description = str(data.get("description", "")).strip()
        if not name:
            return jsonify({"error": "Project name is required."}), 400
        with database.connect() as conn:
            pid = database.insert_returning_id(
                conn,
                "INSERT INTO projects (name, description, archived, created_at) VALUES (?, ?, 0, ?)",
                (name, description, utc_now()),
            )
            proj = database.fetchone(conn, "SELECT * FROM projects WHERE id = ?", (pid,))
        return jsonify(proj), 201

    @app.put("/api/projects/<int:project_id>")
    def update_project(project_id: int):
        data = request.get_json(silent=True) or {}
        name = str(data.get("name", "")).strip()
        description = str(data.get("description", "")).strip()
        if not name:
            return jsonify({"error": "Project name is required."}), 400
        with database.connect() as conn:
            existing = database.fetchone(conn, "SELECT * FROM projects WHERE id = ?", (project_id,))
            if not existing:
                return jsonify({"error": "Project not found."}), 404
            database.execute(
                conn,
                "UPDATE projects SET name = ?, description = ? WHERE id = ?",
                (name, description, project_id),
            )
            proj = database.fetchone(conn, "SELECT * FROM projects WHERE id = ?", (project_id,))
        return jsonify(proj)

    @app.post("/api/projects/<int:project_id>/archive")
    def archive_project(project_id: int):
        if current_role() == "qa":
            return jsonify({"error": "QA analysts cannot archive projects."}), 403
        data = request.get_json(silent=True) or {}
        archived = 1 if data.get("archived", True) else 0
        with database.connect() as conn:
            existing = database.fetchone(conn, "SELECT * FROM projects WHERE id = ?", (project_id,))
            if not existing:
                return jsonify({"error": "Project not found."}), 404
            database.execute(
                conn, "UPDATE projects SET archived = ? WHERE id = ?", (archived, project_id)
            )
            proj = database.fetchone(conn, "SELECT * FROM projects WHERE id = ?", (project_id,))
        return jsonify(proj)

    @app.get("/api/projects/<int:project_id>/overview")
    def project_overview(project_id: int):
        with database.connect() as conn:
            project = database.fetchone(conn, "SELECT * FROM projects WHERE id = ?", (project_id,))
            if not project:
                return jsonify({"error": "Project not found."}), 404

            epics = database.fetchall(
                conn,
                "SELECT * FROM epics WHERE project_id = ? ORDER BY archived ASC, id ASC",
                (project_id,),
            )
            reqs = database.fetchall(
                conn,
                """
                SELECT r.*, e.title AS epic_title
                FROM requirements r
                JOIN epics e ON e.id = r.epic_id
                WHERE r.project_id = ? AND r.archived = 0
                ORDER BY r.id ASC
                """,
                (project_id,),
            )
            enriched_reqs = [enrich_requirement(conn, r) for r in reqs]

            sprints = database.fetchall(
                conn,
                "SELECT * FROM sprints WHERE project_id = ? ORDER BY id DESC",
                (project_id,),
            )
            for sp in sprints:
                links = database.fetchall(
                    conn,
                    "SELECT requirement_id FROM sprint_requirements WHERE sprint_id = ?",
                    (sp["id"],),
                )
                sp["requirement_ids"] = [row["requirement_id"] for row in links]

            history = database.fetchall(
                conn,
                """
                SELECT tr.*, tc.title AS test_case_title, r.code AS req_code, r.title AS req_title
                FROM test_runs tr
                JOIN test_cases tc ON tc.id = tr.test_case_id
                JOIN requirements r ON r.id = tc.requirement_id
                WHERE r.project_id = ?
                ORDER BY tr.id DESC
                LIMIT 50
                """,
                (project_id,),
            )
            for run in history:
                run["steps"] = database.fetchall(
                    conn,
                    "SELECT * FROM test_run_steps WHERE test_run_id = ? ORDER BY step_order ASC",
                    (run["id"],),
                )

        return jsonify(
            {
                "project": project,
                "epics": epics,
                "requirements": enriched_reqs,
                "sprints": sprints,
                "history": history,
            }
        )

    # ---------- Epics (FR-04) ----------

    @app.post("/api/epics")
    def create_epic():
        data = request.get_json(silent=True) or {}
        project_id = data.get("project_id")
        title = str(data.get("title", "")).strip()
        description = str(data.get("description", "")).strip()
        priority = str(data.get("priority", "Medium")).strip()
        if not project_id or not title:
            return jsonify({"error": "project_id and title are required."}), 400
        if priority not in VALID_PRIORITIES:
            return jsonify({"error": f"Priority must be one of {sorted(VALID_PRIORITIES)}."}), 400
        with database.connect() as conn:
            eid = database.insert_returning_id(
                conn,
                "INSERT INTO epics (project_id, title, description, priority, archived, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                (int(project_id), title, description, priority, utc_now()),
            )
            epic = database.fetchone(conn, "SELECT * FROM epics WHERE id = ?", (eid,))
        return jsonify(epic), 201

    @app.put("/api/epics/<int:epic_id>")
    def update_epic(epic_id: int):
        data = request.get_json(silent=True) or {}
        title = str(data.get("title", "")).strip()
        description = str(data.get("description", "")).strip()
        priority = str(data.get("priority", "Medium")).strip()
        if not title or priority not in VALID_PRIORITIES:
            return jsonify({"error": "Valid title and priority are required."}), 400
        with database.connect() as conn:
            existing = database.fetchone(conn, "SELECT * FROM epics WHERE id = ?", (epic_id,))
            if not existing:
                return jsonify({"error": "Epic not found."}), 404
            database.execute(
                conn,
                "UPDATE epics SET title = ?, description = ?, priority = ? WHERE id = ?",
                (title, description, priority, epic_id),
            )
            epic = database.fetchone(conn, "SELECT * FROM epics WHERE id = ?", (epic_id,))
        return jsonify(epic)

    @app.post("/api/epics/<int:epic_id>/archive")
    def archive_epic(epic_id: int):
        data = request.get_json(silent=True) or {}
        archived = 1 if data.get("archived", True) else 0
        with database.connect() as conn:
            existing = database.fetchone(conn, "SELECT * FROM epics WHERE id = ?", (epic_id,))
            if not existing:
                return jsonify({"error": "Epic not found."}), 404
            database.execute(
                conn, "UPDATE epics SET archived = ? WHERE id = ?", (archived, epic_id)
            )
            epic = database.fetchone(conn, "SELECT * FROM epics WHERE id = ?", (epic_id,))
        return jsonify(epic)

    # ---------- Requirements (FR-05 to FR-08) ----------

    @app.get("/api/projects/<int:project_id>/requirements")
    def list_requirements(project_id: int):
        epic_id = request.args.get("epic_id", "").strip()
        status_filter = request.args.get("status", "").strip().lower()
        q = request.args.get("q", "").strip().lower()

        with database.connect() as conn:
            sql = """
                SELECT r.*, e.title AS epic_title
                FROM requirements r
                JOIN epics e ON e.id = r.epic_id
                WHERE r.project_id = ? AND r.archived = 0
            """
            params = [project_id]
            if epic_id:
                sql += " AND r.epic_id = ?"
                params.append(int(epic_id))
            sql += " ORDER BY r.id ASC"
            reqs = [enrich_requirement(conn, r) for r in database.fetchall(conn, sql, tuple(params))]

        if status_filter:
            reqs = [r for r in reqs if r["derived_status"] == status_filter]
        if q:
            reqs = [
                r
                for r in reqs
                if q in r["title"].lower()
                or q in r["description"].lower()
                or q in r["code"].lower()
                or q in r["acceptance_criteria"].lower()
            ]
        return jsonify(reqs)

    @app.post("/api/requirements")
    def create_requirement():
        data = request.get_json(silent=True) or {}
        project_id = data.get("project_id")
        epic_id = data.get("epic_id")
        title = str(data.get("title", "")).strip()
        description = str(data.get("description", "")).strip()
        acceptance_criteria = str(data.get("acceptance_criteria", "")).strip()
        priority = str(data.get("priority", "Medium")).strip()

        if not project_id or not epic_id or not title:
            return jsonify({"error": "project_id, epic_id, and title are required."}), 400
        if priority not in VALID_PRIORITIES:
            return jsonify({"error": "Invalid priority."}), 400

        with database.connect() as conn:
            count_row = database.fetchone(
                conn, "SELECT COUNT(*) AS cnt FROM requirements WHERE project_id = ?", (int(project_id),)
            )
            next_num = int(count_row["cnt"]) + 1
            code = str(data.get("code", "")).strip() or f"REQ-{next_num:02d}"
            rid = database.insert_returning_id(
                conn,
                """
                INSERT INTO requirements
                    (project_id, epic_id, code, title, description, acceptance_criteria, priority, archived, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (int(project_id), int(epic_id), code, title, description, acceptance_criteria, priority, utc_now()),
            )
            req = database.fetchone(
                conn,
                """
                SELECT r.*, e.title AS epic_title
                FROM requirements r
                JOIN epics e ON e.id = r.epic_id
                WHERE r.id = ?
                """,
                (rid,),
            )
            req = enrich_requirement(conn, req)
        return jsonify(req), 201

    @app.put("/api/requirements/<int:req_id>")
    def update_requirement(req_id: int):
        data = request.get_json(silent=True) or {}
        title = str(data.get("title", "")).strip()
        description = str(data.get("description", "")).strip()
        acceptance_criteria = str(data.get("acceptance_criteria", "")).strip()
        priority = str(data.get("priority", "Medium")).strip()
        epic_id = data.get("epic_id")

        if not title or priority not in VALID_PRIORITIES:
            return jsonify({"error": "Valid title and priority are required."}), 400

        with database.connect() as conn:
            existing = database.fetchone(conn, "SELECT * FROM requirements WHERE id = ?", (req_id,))
            if not existing:
                return jsonify({"error": "Requirement not found."}), 404
            target_epic_id = int(epic_id) if epic_id else existing["epic_id"]
            database.execute(
                conn,
                """
                UPDATE requirements
                SET epic_id = ?, title = ?, description = ?, acceptance_criteria = ?, priority = ?
                WHERE id = ?
                """,
                (target_epic_id, title, description, acceptance_criteria, priority, req_id),
            )
            req = database.fetchone(
                conn,
                """
                SELECT r.*, e.title AS epic_title
                FROM requirements r
                JOIN epics e ON e.id = r.epic_id
                WHERE r.id = ?
                """,
                (req_id,),
            )
            req = enrich_requirement(conn, req)
        return jsonify(req)

    @app.delete("/api/requirements/<int:req_id>")
    def delete_requirement(req_id: int):
        # Optional RBAC rule from Term Project spec: QA analyst cannot delete a requirement -> 403
        if current_role() == "qa":
            return jsonify({"error": "Forbidden: QA analysts cannot delete requirements."}), 403
        with database.connect() as conn:
            existing = database.fetchone(conn, "SELECT * FROM requirements WHERE id = ?", (req_id,))
            if not existing:
                return jsonify({"error": "Requirement not found."}), 404
            database.execute(conn, "DELETE FROM requirements WHERE id = ?", (req_id,))
        return jsonify({"deleted": req_id})

    # ---------- Test Cases & Ordered Steps (FR-09 to FR-13) ----------

    @app.post("/api/test-cases")
    def create_test_case():
        data = request.get_json(silent=True) or {}
        requirement_id = data.get("requirement_id")
        title = str(data.get("title", "")).strip()
        description = str(data.get("description", "")).strip()
        steps = data.get("steps", [])

        if not requirement_id or not title:
            return jsonify({"error": "requirement_id and title are required."}), 400

        with database.connect() as conn:
            tc_id = database.insert_returning_id(
                conn,
                "INSERT INTO test_cases (requirement_id, title, description, created_at) VALUES (?, ?, ?, ?)",
                (int(requirement_id), title, description, utc_now()),
            )
            for idx, st in enumerate(steps, start=1):
                action = str(st.get("action", "")).strip()
                expected = str(st.get("expected_result", "")).strip()
                if action:
                    database.execute(
                        conn,
                        "INSERT INTO test_steps (test_case_id, step_order, action, expected_result) VALUES (?, ?, ?, ?)",
                        (tc_id, idx, action, expected),
                    )
            tc = database.fetchone(conn, "SELECT * FROM test_cases WHERE id = ?", (tc_id,))
            tc = enrich_test_case(conn, tc)
        return jsonify(tc), 201

    @app.put("/api/test-cases/<int:tc_id>")
    def update_test_case(tc_id: int):
        data = request.get_json(silent=True) or {}
        title = str(data.get("title", "")).strip()
        description = str(data.get("description", "")).strip()
        if not title:
            return jsonify({"error": "Title is required."}), 400
        with database.connect() as conn:
            existing = database.fetchone(conn, "SELECT * FROM test_cases WHERE id = ?", (tc_id,))
            if not existing:
                return jsonify({"error": "Test case not found."}), 404
            database.execute(
                conn,
                "UPDATE test_cases SET title = ?, description = ? WHERE id = ?",
                (title, description, tc_id),
            )
            tc = database.fetchone(conn, "SELECT * FROM test_cases WHERE id = ?", (tc_id,))
            tc = enrich_test_case(conn, tc)
        return jsonify(tc)

    @app.delete("/api/test-cases/<int:tc_id>")
    def delete_test_case(tc_id: int):
        with database.connect() as conn:
            existing = database.fetchone(conn, "SELECT * FROM test_cases WHERE id = ?", (tc_id,))
            if not existing:
                return jsonify({"error": "Test case not found."}), 404
            database.execute(conn, "DELETE FROM test_cases WHERE id = ?", (tc_id,))
        return jsonify({"deleted": tc_id})

    @app.post("/api/test-cases/<int:tc_id>/copy")
    def copy_test_case(tc_id: int):
        """FR-13: Copy an existing test case along with all of its ordered steps."""
        with database.connect() as conn:
            original = database.fetchone(conn, "SELECT * FROM test_cases WHERE id = ?", (tc_id,))
            if not original:
                return jsonify({"error": "Test case not found."}), 404
            steps = database.fetchall(
                conn,
                "SELECT * FROM test_steps WHERE test_case_id = ? ORDER BY step_order ASC, id ASC",
                (tc_id,),
            )
            new_id = database.insert_returning_id(
                conn,
                "INSERT INTO test_cases (requirement_id, title, description, created_at) VALUES (?, ?, ?, ?)",
                (original["requirement_id"], f"{original['title']} (Copy)", original["description"], utc_now()),
            )
            for idx, st in enumerate(steps, start=1):
                database.execute(
                    conn,
                    "INSERT INTO test_steps (test_case_id, step_order, action, expected_result) VALUES (?, ?, ?, ?)",
                    (new_id, idx, st["action"], st["expected_result"]),
                )
            cloned = database.fetchone(conn, "SELECT * FROM test_cases WHERE id = ?", (new_id,))
            cloned = enrich_test_case(conn, cloned)
        return jsonify(cloned), 201

    @app.post("/api/test-cases/<int:tc_id>/steps")
    def add_test_step(tc_id: int):
        data = request.get_json(silent=True) or {}
        action = str(data.get("action", "")).strip()
        expected = str(data.get("expected_result", "")).strip()
        if not action:
            return jsonify({"error": "Step action is required."}), 400
        with database.connect() as conn:
            tc = database.fetchone(conn, "SELECT * FROM test_cases WHERE id = ?", (tc_id,))
            if not tc:
                return jsonify({"error": "Test case not found."}), 404
            row = database.fetchone(
                conn, "SELECT COALESCE(MAX(step_order), 0) AS max_order FROM test_steps WHERE test_case_id = ?", (tc_id,)
            )
            next_order = int(row["max_order"]) + 1
            sid = database.insert_returning_id(
                conn,
                "INSERT INTO test_steps (test_case_id, step_order, action, expected_result) VALUES (?, ?, ?, ?)",
                (tc_id, next_order, action, expected),
            )
            step = database.fetchone(conn, "SELECT * FROM test_steps WHERE id = ?", (sid,))
        return jsonify(step), 201

    @app.delete("/api/steps/<int:step_id>")
    def delete_test_step(step_id: int):
        with database.connect() as conn:
            step = database.fetchone(conn, "SELECT * FROM test_steps WHERE id = ?", (step_id,))
            if not step:
                return jsonify({"error": "Step not found."}), 404
            tc_id = step["test_case_id"]
            database.execute(conn, "DELETE FROM test_steps WHERE id = ?", (step_id,))
            remaining = database.fetchall(
                conn, "SELECT id FROM test_steps WHERE test_case_id = ? ORDER BY step_order ASC, id ASC", (tc_id,)
            )
            for idx, r in enumerate(remaining, start=1):
                database.execute(conn, "UPDATE test_steps SET step_order = ? WHERE id = ?", (idx, r["id"]))
        return jsonify({"deleted": step_id})

    @app.post("/api/steps/<int:step_id>/move")
    def move_test_step(step_id: int):
        data = request.get_json(silent=True) or {}
        direction = str(data.get("direction", "")).strip().lower()
        if direction not in {"up", "down"}:
            return jsonify({"error": "Direction must be up or down."}), 400
        with database.connect() as conn:
            step = database.fetchone(conn, "SELECT * FROM test_steps WHERE id = ?", (step_id,))
            if not step:
                return jsonify({"error": "Step not found."}), 404
            steps = database.fetchall(
                conn,
                "SELECT id, step_order FROM test_steps WHERE test_case_id = ? ORDER BY step_order ASC, id ASC",
                (step["test_case_id"],),
            )
            idx = next((i for i, s in enumerate(steps) if s["id"] == step_id), None)
            swap_idx = idx - 1 if direction == "up" else idx + 1
            if idx is not None and 0 <= swap_idx < len(steps):
                steps[idx], steps[swap_idx] = steps[swap_idx], steps[idx]
                for order, s in enumerate(steps, start=1):
                    database.execute(conn, "UPDATE test_steps SET step_order = ? WHERE id = ?", (order, s["id"]))
        return jsonify({"ok": True})

    # ---------- Sprints (FR-14 to FR-17) ----------

    @app.post("/api/sprints")
    def create_sprint():
        data = request.get_json(silent=True) or {}
        project_id = data.get("project_id")
        name = str(data.get("name", "")).strip()
        goal = str(data.get("goal", "")).strip()
        start_date = str(data.get("start_date", "")).strip()
        end_date = str(data.get("end_date", "")).strip()
        state = str(data.get("state", "active")).strip().lower()
        if not project_id or not name:
            return jsonify({"error": "project_id and name are required."}), 400
        if state not in VALID_SPRINT_STATES:
            return jsonify({"error": "Invalid sprint state."}), 400
        with database.connect() as conn:
            sid = database.insert_returning_id(
                conn,
                """
                INSERT INTO sprints (project_id, name, goal, start_date, end_date, state, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (int(project_id), name, goal, start_date, end_date, state, utc_now()),
            )
            sprint = database.fetchone(conn, "SELECT * FROM sprints WHERE id = ?", (sid,))
            sprint["requirement_ids"] = []
        return jsonify(sprint), 201

    @app.put("/api/sprints/<int:sprint_id>")
    def update_sprint(sprint_id: int):
        data = request.get_json(silent=True) or {}
        with database.connect() as conn:
            existing = database.fetchone(conn, "SELECT * FROM sprints WHERE id = ?", (sprint_id,))
            if not existing:
                return jsonify({"error": "Sprint not found."}), 404
            name = str(data.get("name", existing["name"])).strip()
            goal = str(data.get("goal", existing["goal"])).strip()
            start_date = str(data.get("start_date", existing["start_date"])).strip()
            end_date = str(data.get("end_date", existing["end_date"])).strip()
            state = str(data.get("state", existing["state"])).strip().lower()
            if not name or state not in VALID_SPRINT_STATES:
                return jsonify({"error": "Valid name and sprint state required."}), 400
            database.execute(
                conn,
                "UPDATE sprints SET name = ?, goal = ?, start_date = ?, end_date = ?, state = ? WHERE id = ?",
                (name, goal, start_date, end_date, state, sprint_id),
            )
            sprint = database.fetchone(conn, "SELECT * FROM sprints WHERE id = ?", (sprint_id,))
        return jsonify(sprint)

    @app.post("/api/sprints/<int:sprint_id>/requirements")
    def add_requirement_to_sprint(sprint_id: int):
        data = request.get_json(silent=True) or {}
        req_id = data.get("requirement_id")
        if not req_id:
            return jsonify({"error": "requirement_id is required."}), 400
        with database.connect() as conn:
            existing = database.fetchone(
                conn,
                "SELECT 1 AS ok FROM sprint_requirements WHERE sprint_id = ? AND requirement_id = ?",
                (sprint_id, int(req_id)),
            )
            if not existing:
                database.execute(
                    conn,
                    "INSERT INTO sprint_requirements (sprint_id, requirement_id) VALUES (?, ?)",
                    (sprint_id, int(req_id)),
                )
        return jsonify({"sprint_id": sprint_id, "requirement_id": int(req_id)}), 201

    @app.delete("/api/sprints/<int:sprint_id>/requirements/<int:req_id>")
    def remove_requirement_from_sprint(sprint_id: int, req_id: int):
        with database.connect() as conn:
            database.execute(
                conn,
                "DELETE FROM sprint_requirements WHERE sprint_id = ? AND requirement_id = ?",
                (sprint_id, req_id),
            )
        return jsonify({"removed": req_id})

    # ---------- Execution, Derived Status & Live Sprint Board (FR-18 to FR-24) ----------

    @app.post("/api/test-cases/<int:tc_id>/runs")
    def execute_test_case(tc_id: int):
        """Record step-by-step results for a test case and compute derived statuses."""
        data = request.get_json(silent=True) or {}
        step_inputs = data.get("steps", [])
        notes = str(data.get("notes", "")).strip()
        sprint_id = data.get("sprint_id")

        with database.connect() as conn:
            tc = database.fetchone(conn, "SELECT * FROM test_cases WHERE id = ?", (tc_id,))
            if not tc:
                return jsonify({"error": "Test case not found."}), 404

            defined_steps = database.fetchall(
                conn,
                "SELECT * FROM test_steps WHERE test_case_id = ? ORDER BY step_order ASC, id ASC",
                (tc_id,),
            )
            if not defined_steps:
                return jsonify({"error": "Add at least one test step before running this test."}), 400

            result_map = {}
            for item in step_inputs:
                sid = int(item.get("test_step_id"))
                res = str(item.get("result", "pending")).strip().lower()
                if res not in VALID_STEP_RESULTS:
                    return jsonify({"error": f"Invalid step result: {res}"}), 400
                result_map[sid] = (res, str(item.get("evidence_note", "")).strip())

            ordered_results = []
            resolved_steps = []
            for st in defined_steps:
                res, ev = result_map.get(st["id"], ("pending", ""))
                ordered_results.append(res)
                resolved_steps.append((st, res, ev))

            derived_status = derive_test_status(ordered_results)
            run_id = database.insert_returning_id(
                conn,
                """
                INSERT INTO test_runs (test_case_id, sprint_id, executed_by, status, notes, executed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (tc_id, int(sprint_id) if sprint_id else None, current_role(), derived_status, notes, utc_now()),
            )
            for st, res, ev in resolved_steps:
                database.execute(
                    conn,
                    """
                    INSERT INTO test_run_steps
                        (test_run_id, test_step_id, step_order, action, expected_result, result, evidence_note)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (run_id, st["id"], st["step_order"], st["action"], st["expected_result"], res, ev),
                )

            req = database.fetchone(conn, "SELECT * FROM requirements WHERE id = ?", (tc["requirement_id"],))
            req = enrich_requirement(conn, req)
            run = database.fetchone(conn, "SELECT * FROM test_runs WHERE id = ?", (run_id,))
            run["steps"] = database.fetchall(
                conn, "SELECT * FROM test_run_steps WHERE test_run_id = ? ORDER BY step_order ASC", (run_id,)
            )

        return jsonify(
            {
                "run": run,
                "requirement_id": req["id"],
                "requirement_derived_status": req["derived_status"],
            }
        ), 201

    @app.get("/api/test-cases/<int:tc_id>/runs")
    def list_test_case_runs(tc_id: int):
        with database.connect() as conn:
            runs = database.fetchall(
                conn, "SELECT * FROM test_runs WHERE test_case_id = ? ORDER BY id DESC", (tc_id,)
            )
            for run in runs:
                run["steps"] = database.fetchall(
                    conn, "SELECT * FROM test_run_steps WHERE test_run_id = ? ORDER BY step_order ASC", (run["id"],)
                )
        return jsonify(runs)

    @app.get("/api/sprints/<int:sprint_id>/board")
    def sprint_board(sprint_id: int):
        with database.connect() as conn:
            sprint = database.fetchone(conn, "SELECT * FROM sprints WHERE id = ?", (sprint_id,))
            if not sprint:
                return jsonify({"error": "Sprint not found."}), 404
            reqs = database.fetchall(
                conn,
                """
                SELECT r.*, e.title AS epic_title
                FROM sprint_requirements sr
                JOIN requirements r ON r.id = sr.requirement_id
                JOIN epics e ON e.id = r.epic_id
                WHERE sr.sprint_id = ? AND r.archived = 0
                ORDER BY r.id ASC
                """,
                (sprint_id,),
            )
            enriched = [enrich_requirement(conn, r) for r in reqs]

        columns = {"waiting_for_tests": [], "verified": [], "failed": []}
        for r in enriched:
            columns[r["derived_status"]].append(r)

        return jsonify(
            {
                "sprint": sprint,
                "summary": summarize_board([r["derived_status"] for r in enriched]),
                "columns": columns,
            }
        )

    # ---------- One-Click Demo Sample Seeder ----------

    @app.post("/api/seed")
    def seed_sample_data():
        with database.connect() as conn:
            now = utc_now()
            pid = database.insert_returning_id(
                conn,
                "INSERT INTO projects (name, description, archived, created_at) VALUES (?, ?, 0, ?)",
                ("Okan Campus Portal", "Sample project demonstrating full traceability from Epic to live Sprint Board.", now),
            )
            e1 = database.insert_returning_id(
                conn,
                "INSERT INTO epics (project_id, title, description, priority, archived, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                (pid, "Student Authentication", "Login, session timeout, and password reset.", "High", now),
            )
            e2 = database.insert_returning_id(
                conn,
                "INSERT INTO epics (project_id, title, description, priority, archived, created_at) VALUES (?, ?, ?, ?, 0, ?)",
                (pid, "Course Registration", "Adding and dropping courses with quota validation.", "Critical", now),
            )
            r1 = database.insert_returning_id(
                conn,
                """
                INSERT INTO requirements
                    (project_id, epic_id, code, title, description, acceptance_criteria, priority, archived, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (pid, e1, "REQ-01", "Student Login with University Email",
                 "Students sign in using their @stu.okan.edu.tr address.",
                 "Valid credentials open dashboard; invalid password shows HTTP 401 message.", "High", now),
            )
            r2 = database.insert_returning_id(
                conn,
                """
                INSERT INTO requirements
                    (project_id, epic_id, code, title, description, acceptance_criteria, priority, archived, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (pid, e2, "REQ-02", "Prevent Over-Capacity Course Enrollment",
                 "System rejects enrollment when class capacity is reached.",
                 "Returns warning banner and keeps enrollment count <= capacity.", "Critical", now),
            )
            r3 = database.insert_returning_id(
                conn,
                """
                INSERT INTO requirements
                    (project_id, epic_id, code, title, description, acceptance_criteria, priority, archived, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (pid, e2, "REQ-03", "Export Weekly Schedule as PDF",
                 "Students can export their active course timetable.",
                 "Downloads a valid PDF with course codes, rooms, and hours.", "Medium", now),
            )

            tc1 = database.insert_returning_id(
                conn,
                "INSERT INTO test_cases (requirement_id, title, description, created_at) VALUES (?, ?, ?, ?)",
                (r1, "Verify valid student login", "Check login redirect and session creation.", now),
            )
            s1 = database.insert_returning_id(
                conn,
                "INSERT INTO test_steps (test_case_id, step_order, action, expected_result) VALUES (?, ?, ?, ?)",
                (tc1, 1, "Open /login and enter valid student email & password", "Credentials accepted"),
            )
            s2 = database.insert_returning_id(
                conn,
                "INSERT INTO test_steps (test_case_id, step_order, action, expected_result) VALUES (?, ?, ?, ?)",
                (tc1, 2, "Click Sign In button", "Dashboard loads with student name visible"),
            )

            tc2 = database.insert_returning_id(
                conn,
                "INSERT INTO test_cases (requirement_id, title, description, created_at) VALUES (?, ?, ?, ?)",
                (r2, "Block enrollment when section is full", "Ensure quota limit is enforced.", now),
            )
            database.execute(
                conn,
                "INSERT INTO test_steps (test_case_id, step_order, action, expected_result) VALUES (?, ?, ?, ?)",
                (tc2, 1, "Fill section CENG413 to max capacity (40/40)", "Section displays Full badge"),
            )
            database.execute(
                conn,
                "INSERT INTO test_steps (test_case_id, step_order, action, expected_result) VALUES (?, ?, ?, ?)",
                (tc2, 2, "Attempt to enroll 41st student", "Enrollment rejected with capacity error"),
            )

            sp1 = database.insert_returning_id(
                conn,
                "INSERT INTO sprints (project_id, name, goal, start_date, end_date, state, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (pid, "Sprint 1 - Core MVP", "Deliver login and course registration checks.", "2026-12-01", "2026-12-15", "active", now),
            )
            for rid in (r1, r2, r3):
                database.execute(
                    conn,
                    "INSERT INTO sprint_requirements (sprint_id, requirement_id) VALUES (?, ?)",
                    (sp1, rid),
                )

            run1 = database.insert_returning_id(
                conn,
                "INSERT INTO test_runs (test_case_id, sprint_id, executed_by, status, notes, executed_at) VALUES (?, ?, ?, ?, ?, ?)",
                (tc1, sp1, "qa", "passed", "Verified on staging environment.", now),
            )
            database.execute(
                conn,
                "INSERT INTO test_run_steps (test_run_id, test_step_id, step_order, action, expected_result, result, evidence_note) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run1, s1, 1, "Open /login and enter valid student email & password", "Credentials accepted", "passed", "HTTP 200"),
            )
            database.execute(
                conn,
                "INSERT INTO test_run_steps (test_run_id, test_step_id, step_order, action, expected_result, result, evidence_note) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run1, s2, 2, "Click Sign In button", "Dashboard loads with student name visible", "passed", "Dashboard rendered"),
            )

            proj = database.fetchone(conn, "SELECT * FROM projects WHERE id = ?", (pid,))
        return jsonify(proj), 201

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    app.run(host="0.0.0.0", port=port)
