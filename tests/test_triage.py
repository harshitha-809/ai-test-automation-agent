"""
tests/test_triage.py
--------------------
Unit tests for FailureTriageEngine and EvaluationHarness.
No LLM calls, no API key required.
"""

import pytest
from dataclasses import dataclass, field
from agent.triage import FailureTriageEngine
from agent.evaluator import EvaluationHarness
from agent.core import AnalysisReport


def _make_report(bugs=None, test_cases=None, suggestions=None, scores=None, summary="A test summary that is long enough."):
    return AnalysisReport(
        request_id="test-001",
        bugs=bugs or [],
        test_cases=test_cases or [],
        suggestions=suggestions or ["Add type hints to improve readability."],
        scores=scores or {"quality": 80, "coverage": 75, "security": 90, "overall": 82},
        summary=summary,
        metadata={},
    )


def _bug(severity="medium", description="a bug description here", fix="a concrete fix suggestion"):
    return {"id": "BUG-001", "severity": severity, "description": description,
            "fix": fix, "line": "10"}


def _tc(type_="unit", priority="medium"):
    return {"id": "TC-001", "name": "test name here", "type": type_,
            "input": "some input", "expected": "some output", "priority": priority}


# ─────────────────────────────────────────────────────────────────────────────
# FailureTriageEngine
# ─────────────────────────────────────────────────────────────────────────────

class TestFailureTriage:
    @pytest.fixture
    def engine(self):
        return FailureTriageEngine()

    def test_empty_bugs_no_critical(self, engine):
        result = engine.triage(_make_report(bugs=[]))
        assert result.critical_count == 0
        assert result.priority_queue == []

    def test_critical_count_correct(self, engine):
        bugs = [
            _bug("critical", "SQL injection in query", "Sanitize user input"),
            _bug("critical", "auth bypass vulnerability", "Fix permission check"),
            _bug("high", "null pointer", "add null check"),
        ]
        result = engine.triage(_make_report(bugs=bugs))
        assert result.critical_count == 2

    def test_priority_queue_sorted_by_risk(self, engine):
        bugs = [
            _bug("low", "minor style issue", "rename variable"),
            _bug("critical", "injection vulnerability found", "sanitize all inputs"),
        ]
        result = engine.triage(_make_report(bugs=bugs))
        # Critical/security bug should be first
        assert result.priority_queue[0]["risk_score"] >= result.priority_queue[-1]["risk_score"]

    def test_security_pattern_detected(self, engine):
        bugs = [_bug("high", "SQL injection in login form", "Use parameterized queries to sanitize")]
        result = engine.triage(_make_report(bugs=bugs))
        assert "security" in result.failure_patterns

    def test_resource_leak_pattern(self, engine):
        bugs = [_bug("medium", "file handle never closed — resource leak", "Use context manager")]
        result = engine.triage(_make_report(bugs=bugs))
        assert "resource_leak" in result.failure_patterns

    def test_recommended_action_not_empty(self, engine):
        bugs = [_bug("high", "some bug found here", "fix it this way")]
        result = engine.triage(_make_report(bugs=bugs))
        assert len(result.recommended_action) > 10

    def test_security_amplifies_risk(self, engine):
        sec_bug = _bug("high", "XSS injection in output rendering", "Escape all output with html.escape()")
        plain_bug = _bug("high", "loop iterates too many times off by one", "fix loop boundary condition")
        r_sec = engine.triage(_make_report(bugs=[sec_bug]))
        r_plain = engine.triage(_make_report(bugs=[plain_bug]))
        assert r_sec.priority_queue[0]["risk_score"] >= r_plain.priority_queue[0]["risk_score"]


# ─────────────────────────────────────────────────────────────────────────────
# EvaluationHarness
# ─────────────────────────────────────────────────────────────────────────────

class TestEvaluationHarness:
    @pytest.fixture
    def harness(self):
        return EvaluationHarness()

    def test_pass_rate_between_0_and_1(self, harness):
        report = _make_report(
            bugs=[_bug("medium")],
            test_cases=[_tc("unit"), _tc("edge"), _tc("negative")],
        )
        result = harness.evaluate(report)
        assert 0.0 <= result.pass_rate <= 1.0

    def test_all_checks_present(self, harness):
        result = harness.evaluate(_make_report())
        check_names = {c["name"] for c in result.checks}
        assert "summary_present" in check_names
        assert "bugs_have_fixes" in check_names
        assert "scores_present_and_valid" in check_names

    def test_short_summary_fails_check(self, harness):
        report = _make_report(summary="Short.")
        result = harness.evaluate(report)
        summary_check = next(c for c in result.checks if c["name"] == "summary_present")
        assert not summary_check["passed"]

    def test_good_report_high_pass_rate(self, harness):
        bugs = [
            {"id": "BUG-001", "severity": "high", "description": "Division by zero on empty input list",
             "fix": "Add guard: if not numbers: return 0.0", "line": "5"},
            {"id": "BUG-002", "severity": "medium", "description": "File handle never closed — resource leak",
             "fix": "Use context manager: with open(f) as fh", "line": "12"},
        ]
        tests = [_tc("unit"), _tc("edge"), _tc("negative"), _tc("integration")]
        report = _make_report(bugs=bugs, test_cases=tests)
        result = harness.evaluate(report)
        assert result.pass_rate >= 0.6

    def test_missing_scores_fail_check(self, harness):
        report = _make_report(scores={"quality": 80})   # missing coverage, security, overall
        result = harness.evaluate(report)
        score_check = next(c for c in result.checks if c["name"] == "scores_present_and_valid")
        assert not score_check["passed"]

    def test_passed_plus_failed_equals_total(self, harness):
        result = harness.evaluate(_make_report())
        assert result.passed + result.failed == len(result.checks)
