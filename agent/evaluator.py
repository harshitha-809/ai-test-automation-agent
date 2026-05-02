"""
agent/evaluator.py
------------------
Evaluation Harness — the feature that sets this project apart.

Most LLM projects just display outputs. This module asks:
"Is the output actually correct and complete?"

It runs a suite of deterministic checks against the report,
produces a pass/fail result per check, and computes an overall
pass rate — giving a measurable quality signal on the agent itself.

This mirrors how production ML systems are evaluated:
you don't ship a model without an eval suite.

Check categories
----------------
- COMPLETENESS  Does the output have all required fields?
- CONSISTENCY   Are severity / priority values internally consistent?
- COVERAGE      Does test generation cover the detected bugs?
- QUALITY       Are fixes and descriptions substantive (not empty/trivial)?
- STRUCTURE     Is the output schema well-formed?
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable
from agent.core import AnalysisReport


@dataclass
class CheckResult:
    name: str
    category: str
    passed: bool
    detail: str
    weight: float = 1.0          # higher = more important to overall pass rate


@dataclass
class EvalResult:
    pass_rate: float             # 0.0 – 1.0
    passed: int
    failed: int
    checks: list[dict]
    weighted_pass_rate: float    # accounts for check weights


# ---------------------------------------------------------------------------
# Individual check functions
# Each takes an AnalysisReport and returns a CheckResult.
# ---------------------------------------------------------------------------

def _check_summary_present(r: AnalysisReport) -> CheckResult:
    ok = bool(r.summary and len(r.summary.strip()) > 20)
    return CheckResult("summary_present", "COMPLETENESS", ok,
                       "Summary exists and is non-trivial." if ok else "Summary is missing or too short.")


def _check_bugs_have_fixes(r: AnalysisReport) -> CheckResult:
    if not r.bugs:
        return CheckResult("bugs_have_fixes", "QUALITY", True, "No bugs to check.")
    incomplete = [b["id"] for b in r.bugs if len(b.get("fix", "")) < 15]
    ok = not incomplete
    return CheckResult("bugs_have_fixes", "QUALITY", ok,
                       "All bugs have substantive fixes." if ok
                       else f"Bugs with incomplete fixes: {incomplete}", weight=2.0)


def _check_severity_distribution(r: AnalysisReport) -> CheckResult:
    """At least two distinct severity levels if > 2 bugs detected."""
    if len(r.bugs) <= 2:
        return CheckResult("severity_distribution", "CONSISTENCY", True,
                           "Too few bugs to check severity spread.")
    severities = {b["severity"] for b in r.bugs}
    ok = len(severities) >= 2
    return CheckResult("severity_distribution", "CONSISTENCY", ok,
                       f"Severity spread: {severities}." if ok
                       else "All bugs have the same severity — likely over-uniform output.")


def _check_test_types_diverse(r: AnalysisReport) -> CheckResult:
    """Expect at least 2 different test types when ≥ 3 test cases generated."""
    if len(r.test_cases) < 3:
        return CheckResult("test_type_diversity", "COVERAGE", True,
                           "Too few tests to check diversity.")
    types = {t["type"] for t in r.test_cases}
    ok = len(types) >= 2
    return CheckResult("test_type_diversity", "COVERAGE", ok,
                       f"Types present: {types}." if ok
                       else "All test cases are the same type — insufficient coverage.", weight=1.5)


def _check_tests_cover_bugs(r: AnalysisReport) -> CheckResult:
    """Expect at least as many test cases as bugs (rough coverage proxy)."""
    n_bugs = len(r.bugs)
    n_tests = len(r.test_cases)
    if n_bugs == 0:
        return CheckResult("tests_cover_bugs", "COVERAGE", True, "No bugs to cover.")
    ok = n_tests >= n_bugs
    return CheckResult("tests_cover_bugs", "COVERAGE", ok,
                       f"{n_tests} tests for {n_bugs} bugs — adequate." if ok
                       else f"Only {n_tests} tests for {n_bugs} bugs — under-covered.", weight=2.0)


def _check_no_empty_descriptions(r: AnalysisReport) -> CheckResult:
    empty_bugs = [b["id"] for b in r.bugs if not b.get("description", "").strip()]
    empty_tests = [t["id"] for t in r.test_cases if not t.get("name", "").strip()]
    ok = not empty_bugs and not empty_tests
    return CheckResult("no_empty_descriptions", "STRUCTURE", ok,
                       "All items have non-empty descriptions." if ok
                       else f"Empty descriptions — bugs: {empty_bugs}, tests: {empty_tests}")


def _check_scores_present(r: AnalysisReport) -> CheckResult:
    required_keys = {"quality", "coverage", "security", "overall"}
    present = required_keys.issubset(r.scores.keys())
    in_range = all(0 <= r.scores.get(k, -1) <= 100 for k in required_keys)
    ok = present and in_range
    return CheckResult("scores_present_and_valid", "COMPLETENESS", ok,
                       "All score dimensions present and in 0–100 range." if ok
                       else f"Score issue — present={present}, in_range={in_range}", weight=1.5)


def _check_suggestions_actionable(r: AnalysisReport) -> CheckResult:
    if not r.suggestions:
        return CheckResult("suggestions_actionable", "QUALITY", False,
                           "No suggestions provided.", weight=0.5)
    short = [s for s in r.suggestions if len(s) < 15]
    ok = not short
    return CheckResult("suggestions_actionable", "QUALITY", ok,
                       f"{len(r.suggestions)} actionable suggestions." if ok
                       else f"Some suggestions are too vague: {short}", weight=0.5)


# Registry — add new checks here; nothing else needs changing
_CHECKS: list[Callable[[AnalysisReport], CheckResult]] = [
    _check_summary_present,
    _check_bugs_have_fixes,
    _check_severity_distribution,
    _check_test_types_diverse,
    _check_tests_cover_bugs,
    _check_no_empty_descriptions,
    _check_scores_present,
    _check_suggestions_actionable,
]


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------

class EvaluationHarness:
    """
    Runs the full check suite against an AnalysisReport and
    returns pass/fail results with a weighted pass rate.
    """

    def evaluate(self, report: AnalysisReport) -> EvalResult:
        results = [check(report) for check in _CHECKS]

        passed = sum(1 for c in results if c.passed)
        failed = len(results) - passed

        total_weight = sum(c.weight for c in results)
        weighted_passed = sum(c.weight for c in results if c.passed)

        pass_rate = round(passed / len(results), 3) if results else 0.0
        weighted_pass_rate = round(weighted_passed / total_weight, 3) if total_weight else 0.0

        return EvalResult(
            pass_rate=pass_rate,
            passed=passed,
            failed=failed,
            weighted_pass_rate=weighted_pass_rate,
            checks=[
                {
                    "name": c.name,
                    "category": c.category,
                    "passed": c.passed,
                    "detail": c.detail,
                    "weight": c.weight,
                }
                for c in results
            ],
        )
