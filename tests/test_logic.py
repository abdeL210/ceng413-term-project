"""Unit tests for core derived status rules (CENG413 Term Project)."""

import pytest
from logic import derive_requirement_status, derive_test_status, summarize_board


def test_derive_test_status_all_passed():
    assert derive_test_status(["passed", "passed", "passed"]) == "passed"


def test_derive_test_status_any_failed_wins():
    assert derive_test_status(["passed", "failed", "passed"]) == "failed"
    assert derive_test_status(["pending", "failed"]) == "failed"


def test_derive_test_status_pending_or_empty():
    assert derive_test_status(["passed", "pending"]) == "pending"
    assert derive_test_status([]) == "pending"


def test_derive_requirement_status_verified():
    assert derive_requirement_status(["passed", "passed"]) == "verified"


def test_derive_requirement_status_any_failed():
    assert derive_requirement_status(["passed", "failed"]) == "failed"
    assert derive_requirement_status(["not_run", "failed"]) == "failed"


def test_derive_requirement_status_waiting_for_tests():
    assert derive_requirement_status([]) == "waiting_for_tests"
    assert derive_requirement_status(["passed", "not_run"]) == "waiting_for_tests"
    assert derive_requirement_status(["pending"]) == "waiting_for_tests"


def test_summarize_board():
    summary = summarize_board(["verified", "verified", "failed", "waiting_for_tests"])
    assert summary == {
        "total": 4,
        "verified": 2,
        "failed": 1,
        "waiting_for_tests": 1,
        "pass_rate": 50.0,
    }


def test_summarize_board_empty():
    summary = summarize_board([])
    assert summary["total"] == 0
    assert summary["pass_rate"] == 0.0
