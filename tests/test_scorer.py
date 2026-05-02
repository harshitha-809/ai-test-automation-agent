"""
tests/test_scorer.py
--------------------
Unit tests for EvalScorer — fully deterministic, no LLM calls.
"""

import pytest
from agent.scorer import EvalScorer


@pytest.fixture
def scorer():
    return EvalScorer()


def _bug(severity="low", description="a bug description here", fix="a clear fix suggestion here"):
    return {"severity": severity, "description": description, "fix": fix}


def _tc(type_="unit", priority="medium"):
    return {
        "id": "TC-001", "name": "test", "type": type_,
        "input": "x", "expected": "y", "priority": priority,
    }


class TestQualityScore:
    def test_no_bugs_is_perfect(self, scorer):
        assert scorer._score_quality([]) == 100

    def test_critical_bug_deducts_most(self, scorer):
        score_with_critical = scorer._score_quality([_bug("critical")])
        score_with_low = scorer._score_quality([_bug("low")])
        assert score_with_critical < score_with_low

    def test_score_clamped_to_zero(self, scorer):
        many_critical = [_bug("critical")] * 20
        assert scorer._score_quality(many_critical) == 0

    def test_score_never_exceeds_100(self, scorer):
        assert scorer._score_quality([]) <= 100


class TestCoverageScore:
    def test_no_tests_is_zero(self, scorer):
        assert scorer._score_coverage([], []) == 0

    def test_more_tests_higher_score(self, scorer):
        few = [_tc() for _ in range(2)]
        many = [_tc() for _ in range(8)]
        assert scorer._score_coverage(many, []) > scorer._score_coverage(few, [])

    def test_all_four_types_bonus(self, scorer):
        diverse = [_tc("unit"), _tc("integration"), _tc("edge"), _tc("negative")]
        only_unit = [_tc("unit")] * 4
        assert scorer._score_coverage(diverse, []) > scorer._score_coverage(only_unit, [])

    def test_score_clamped_0_100(self, scorer):
        many = [_tc("unit", "high") for _ in range(20)]
        score = scorer._score_coverage(many, [])
        assert 0 <= score <= 100


class TestSecurityScore:
    def test_no_bugs_perfect_security(self, scorer):
        assert scorer._score_security([]) == 100

    def test_injection_bug_lowers_score(self, scorer):
        sec_bug = _bug("high", "SQL injection vulnerability", "Sanitize all user input")
        score = scorer._score_security([sec_bug])
        assert score < 100

    def test_score_clamped_0_100(self, scorer):
        bad = [_bug("critical", "injection xss csrf overflow auth", "escape everything")] * 10
        assert 0 <= scorer._score_security(bad) <= 100


class TestComposite:
    def test_overall_within_bounds(self, scorer):
        parsed = {
            "bugs": [_bug("medium")],
            "test_cases": [_tc("unit"), _tc("edge"), _tc("integration"), _tc("negative")],
            "suggestions": ["use type hints"],
        }
        scores = scorer.evaluate(parsed)
        assert 0 <= scores["overall"] <= 100

    def test_breakdown_included(self, scorer):
        parsed = {"bugs": [_bug("high")], "test_cases": [_tc()], "suggestions": []}
        scores = scorer.evaluate(parsed)
        assert "breakdown" in scores
        assert scores["breakdown"]["bug_count"] == 1
        assert scores["breakdown"]["test_count"] == 1
