# AI Use Log — CENG413 Term Project

In accordance with CENG413 course guidelines, this log documents how AI tools were used during development, what was reviewed or changed manually, and mistakes caught during implementation.

| Date | Tool | Task | Manual Review / Changes Made | Mistake Caught & Fixed |
|---|---|---|---|---|
| 2026-12-14 | Gemini | Project architecture, VibeHub setup guidance, and initial Flask + PostgreSQL scaffold | Verified VibeHub Step 1–5 configuration (Fullstack layout, linked PostgreSQL component, public hostname, Login proxy & AI Gateway disabled). | Clarified confusion between the instructor's Go demo project and the actual graded Term Project (Requirements, Sprints & Tests Tracker). |
| 2026-12-14 | Gemini | Implementing derived status rules (`logic.py`), REST API (`app.py`), and database adapter (`db.py`) | Reviewed SQL schema and parameter translation (`?` vs `%s`) so the same queries run on both VibeHub PostgreSQL and local SQLite tests. | Caught edge case where a requirement with one failed test and one unrun test could be misclassified if "waiting" were checked before "failed"; ensured `failed` takes strict precedence. |
| 2026-12-14 | Gemini | Frontend dashboard UI (`templates/index.html`, `static/app.js`, `static/style.css`) | Tested full demo flow (project -> epic -> requirement -> test case -> sprint -> fail step -> live board update) and verified role switcher RBAC (`403` for QA deleting requirements). | Removed external CDN dependencies so the app stays self-contained and avoids unnecessary third-party assets or Node dependency CVEs. |
| 2026-12-14 | Gemini | `Dockerfile`, `pytest` suite, and GitHub Actions CI security pipeline | Checked pinned versions (`python:3.13.18-slim-trixie`, `Flask==3.1.3`, `gunicorn==27.0.1`, `psycopg[binary]==3.3.10`) and non-root user `10001`. | Avoided installing `curl` in the container by using Python's built-in `urllib.request` in `HEALTHCHECK`, reducing OS package surface area for Trivy/VibeHub scans. |

## Security & Secret Hygiene Confirmation
- No real passwords, GitHub tokens, or VibeHub tokens were pasted into AI prompts or committed to Git.
- Database credentials and `SECRET_KEY` are injected purely through runtime environment variables.
