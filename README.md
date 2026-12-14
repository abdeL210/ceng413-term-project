# TraceFlow — Requirements, Sprints & Tests Tracker (CENG413 Term Project)

A stateless web application built for **CENG413** and deployed on **VibeHub** that tracks end-to-end software quality traceability:

`Project & Epics -> Functional Requirements -> Test Cases & Ordered Steps -> Sprints -> Test Execution -> Live Derived Status Board`

## Features Implemented

1. **Projects & Epics (FR-01 to FR-04):** Create, edit, and archive projects and prioritized epics (`Critical`, `High`, `Medium`, `Low`).
2. **Functional Requirements (FR-05 to FR-08):** Create, edit, delete, and filter requirements by epic, derived status, or search text, with acceptance criteria and linked test case overview.
3. **Test Cases & Ordered Steps (FR-09 to FR-13):** Link test cases to requirements, add/reorder/delete ordered test steps, and copy/clone an existing test case along with all of its steps.
4. **Sprints (FR-14 to FR-17):** Create sprints, transition states (`Planned`, `Active`, `Completed`), and assign/remove requirements in a sprint.
5. **Test Execution & Live Sprint Board (FR-18 to FR-24):** Run tests step by step (`Passed`, `Failed`, `Pending`) with optional evidence notes, automatically compute derived statuses, view live sprint board columns & pass rate, and inspect full test run history.
6. **Role-Based Permission Check (Bonus):** Role switcher (`Manager / PM`, `Business Analyst`, `QA Analyst`). Attempting to delete a requirement as `QA Analyst` returns `HTTP 403 Forbidden`.

## Core Derived Status Rules (`logic.py`)

| Condition | Derived Result |
|---|---|
| Any step of a test failed | Test = **Failed** |
| All steps of a test passed | Test = **Passed** |
| Any linked test of a requirement failed | Requirement = **Failed** |
| All linked tests of a requirement passed | Requirement = **Verified** |
| No linked tests, or some tests have not run yet | Requirement = **Waiting for Tests** |

## Architecture & Engineering Practices

- **Stateless Web Service:** All application state is persisted in VibeHub's linked PostgreSQL database via the `DATABASE_URL` environment variable (with automatic SQLite fallback for local development and automated testing).
- **Container Hardening:** Uses pinned `python:3.13.18-slim-trixie`, runs as non-root user `10001`, exposes port `8080`, and defines a Docker `HEALTHCHECK` against `/healthz`.
- **Health Endpoints:** `/healthz` (liveness) and `/readyz` (readiness verifying live database connectivity).
- **CI/CD & Security:** GitHub Actions workflow (`.github/workflows/ci.yml`) runs `pytest`, `pip-audit`, Docker image build, and Trivy vulnerability scanning on every push.

## Running Locally

### Option 1: Python (uses local SQLite automatically)
```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
python app.py
```
Open <http://localhost:8080>.

### Option 2: Docker
```bash
docker build -t ceng413-tracker:v1.0 .
docker run --rm -p 8080:8080 ceng413-tracker:v1.0
```
Check health:
```bash
curl http://localhost:8080/healthz
curl http://localhost:8080/readyz
```

## Deploying on VibeHub

1. Push this repository to GitHub (`main` branch).
2. In VibeHub, configure the Fullstack service with root `/` and `Dockerfile` (listening port auto-detected from `EXPOSE 8080`).
3. Add and link a **PostgreSQL** component so VibeHub injects `DATABASE_URL`.
4. Trigger **Start release**, verify `0` High/Critical findings under **Packages**, and publish on **Market / VibeApps**.
