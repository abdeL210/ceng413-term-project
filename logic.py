"""Core derived status logic for CENG413 Requirements, Sprints & Tests Tracker.

Rules (from Term Project specification):
1. Test Case / Test Run status from its step results:
   - Any step failed -> "failed"
   - All steps passed (and at least one step exists) -> "passed"
   - Otherwise (empty or contains pending/unrun steps) -> "pending"

2. Requirement status from its linked test cases' latest run statuses:
   - No linked test cases -> "waiting_for_tests"
   - Any linked test failed -> "failed"
   - All linked tests passed -> "verified"
   - Some linked tests have not run yet (pending/not_run) -> "waiting_for_tests"
"""

from typing import Iterable

VALID_STEP_RESULTS = {"passed", "failed", "pending"}
VALID_PRIORITIES = {"Critical", "High", "Medium", "Low"}
VALID_SPRINT_STATES = {"planned", "active", "completed"}
VALID_ROLES = {"pm", "ba", "qa"}


def derive_test_status(step_results: Iterable[str]) -> str:
    """Compute a test run's overall status from individual step results."""
    results = [str(r).strip().lower() for r in step_results]
    if not results:
        return "pending"
    if any(r == "failed" for r in results):
        return "failed"
    if all(r == "passed" for r in results):
        return "passed"
    return "pending"


def derive_requirement_status(test_statuses: Iterable[str]) -> str:
    """Compute a requirement's derived status from its linked test cases' latest statuses."""
    statuses = [str(s).strip().lower() for s in test_statuses]
    if not statuses:
        return "waiting_for_tests"
    if any(s == "failed" for s in statuses):
        return "failed"
    if all(s == "passed" for s in statuses):
        return "verified"
    return "waiting_for_tests"


def summarize_board(requirement_statuses: Iterable[str]) -> dict:
    """Summarize counts and pass rate for a sprint board."""
    statuses = list(requirement_statuses)
    total = len(statuses)
    verified = sum(1 for s in statuses if s == "verified")
    failed = sum(1 for s in statuses if s == "failed")
    waiting = sum(1 for s in statuses if s == "waiting_for_tests")
    pass_rate = round((verified / total) * 100, 1) if total > 0 else 0.0
    return {
        "total": total,
        "verified": verified,
        "failed": failed,
        "waiting_for_tests": waiting,
        "pass_rate": pass_rate,
    }
