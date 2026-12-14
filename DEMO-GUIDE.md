# Tomorrow's Live Demo Script & Code Q&A Cheat Sheet

*(Keep this open on a second window or read it once before presenting—it covers the exact demo from `TermProject.pptx` Slide 9 and how to explain any file if the professor picks one.)*

## 1. The 2-Minute Live Demo Flow
Open your live VibeHub URL: `https://ceng413-220218452.okan-uni.atptech.services`

1. **Create a Project:** Click **+ New Project**, name it `Demo Store`, and click **Create Project**.
2. **Add an Epic & Requirement:**
   - Go to **Epics & Requirements** tab -> click **+ Epic** -> Title: `Checkout`, Priority: `High`.
   - Click **+ Requirement** -> Title: `Apply Discount Code`, Acceptance Criteria: `10% off total when code SAVE10 is entered`. Notice its badge immediately says **Waiting for Tests**.
3. **Write a Test Case with Ordered Steps:**
   - Click **+ Add Test Case** on that requirement -> Title: `Verify SAVE10 coupon`, Initial Steps:
     - `Add item to cart | Cart shows $100`
     - `Enter SAVE10 and apply | Total drops to $90`
4. **Put It in a Sprint:**
   - Go to **Sprints** tab -> click **+ New Sprint** -> Name: `Sprint 1`, State: `Active`.
   - Check the box next to `REQ-01 Apply Discount Code` to assign it to Sprint 1, then click **Open Board**.
   - Point out that `REQ-01` is currently in the **Waiting for Tests** column.
5. **Run the Test & Pass It First (Optional) or Fail One Step:**
   - Click **Run Test** directly on the card.
   - Mark Step 1 as **Passed**, Step 2 as **Failed** (with note `Total stayed $100`), and click **Save Test Run**.
   - **Boom — Live Board Change:** `REQ-01` immediately moves into the **Failed** column and the Pass Rate updates to `0%`.
6. **Show Bonus / Extra Credit (30 seconds):**
   - Switch **Role** (top right) to **QA Analyst**, go to **Epics & Requirements**, click **Delete** on `REQ-01` -> show the red error toast (`Forbidden: QA analysts cannot delete requirements` — HTTP 403).
   - Click **Execution History** tab to show the timestamped run and step-level evidence.
   - Point to the top-right badge showing `DB: postgresql` (proving it's stateless and stored in VibeHub's linked PostgreSQL).

## 2. File-by-File Explanation (If the Professor Picks a File)

- **`logic.py`**: Contains the pure business logic with zero database or web code so it is easy to unit-test. `derive_test_status()` returns `failed` if any step failed, `passed` if all steps passed, else `pending`. `derive_requirement_status()` returns `failed` if any linked test failed, `verified` if all passed, else `waiting_for_tests`.
- **`db.py`**: Handles database connections. It reads `DATABASE_URL` from environment variables to connect to VibeHub's PostgreSQL via `psycopg`. If `DATABASE_URL` is not set (like during local dev or `pytest`), it falls back to SQLite. It also runs `CREATE TABLE IF NOT EXISTS` on startup for all 9 relational tables.
- **`app.py`**: The Flask web server and REST API. Exposes `/healthz` (liveness) and `/readyz` (readiness with a `SELECT 1` DB check), serves the UI at `/`, implements CRUD for projects/epics/requirements/test cases/steps/sprints, enforces the QA `403` delete block, and computes derived statuses whenever a test run is saved.
- **`Dockerfile`**: Uses a pinned base image (`python:3.13.18-slim-trixie`), installs `requirements.txt` first for Docker layer caching, creates a non-root user (`UID 10001`), exposes port `8080`, runs a Python stdlib `HEALTHCHECK` on `/healthz`, and starts Gunicorn on `PORT` with a 20-second graceful shutdown.
- **`tests/test_logic.py` & `tests/test_app.py`**: Automated `pytest` suite testing every derived status rule, the full end-to-end sprint demo flow, test case cloning, RBAC `403` protection, and health endpoints.
- **`.github/workflows/ci.yml`**: Runs on every GitHub push: installs dependencies, executes `pytest`, scans Python packages with `pip-audit`, builds the Docker image, and scans the image for High/Critical CVEs with Trivy.
