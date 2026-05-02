"""
agent/triage.py
---------------
Failure Triage Engine — the "so what do I do now?" layer.

After the LLM detects bugs, triage:
1. Groups bugs by failure pattern (null-safety, resource-leak, security, etc.)
2. Builds a priority queue ordered by risk
3. Recommends a concrete next action

This mirrors how SREs and QA teams handle production incidents —
not just "here are the bugs" but "here is what to fix first and why."
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
from agent.core import AnalysisReport


# ------------------------------------------------------------------
# Pattern detection — keyword clusters per failure category
# ------------------------------------------------------------------

_PATTERNS: dict[str, list[str]] = {
    "null_safety":       ["none", "null", "undefined", "nonetype", "attribute error", "does not exist"],
    "resource_leak":     ["file", "open(", "close(", "connection", "socket", "handle", "never closed", "leak"],
    "security":          ["injection", "xss", "csrf", "overflow", "auth", "permission", "expose",
                          "sanitize", "escape", "unvalidated", "secret", "token", "key"],
    "arithmetic":        ["division", "zero", "overflow", "underflow", "modulo", "infinity", "nan"],
    "concurrency":       ["race", "thread", "lock", "deadlock", "mutex", "async", "await", "concurrent"],
    "error_handling":    ["exception", "catch", "try", "unhandled", "propagat", "silent", "swallow"],
    "type_mismatch":     ["type error", "typeerror", "cannot convert", "expected str", "expected int",
                          "incompatible"],
    "logic":             ["incorrect", "wrong", "off-by-one", "boundary", "condition", "loop", "index"],
}

_SEVERITY_RISK: dict[str, int] = {
    "critical": 100,
    "high": 75,
    "medium": 40,
    "low": 10,
}

_ACTION_RULES: list[tuple[str, str]] = [
    ("security",      "IMMEDIATE: Patch security vulnerabilities before any release."),
    ("concurrency",   "URGENT: Reproduce race conditions under load; add synchronization."),
    ("null_safety",   "HIGH: Add null/None guards at all entry points."),
    ("resource_leak", "HIGH: Wrap resources in context managers or try/finally blocks."),
    ("arithmetic",    "MEDIUM: Add boundary checks and input validation."),
    ("error_handling","MEDIUM: Replace silent failures with explicit error propagation."),
    ("type_mismatch", "MEDIUM: Add type annotations and validate at function boundaries."),
    ("logic",         "LOW: Review boundary conditions and add regression tests."),
]


@dataclass
class TriagedBug:
    """A bug with triage metadata attached."""
    original: dict                          # the raw bug dict from parser
    patterns: list[str]                     # matched failure categories
    risk_score: int                         # 0–100 composite risk
    fix_urgency: str                        # immediate | urgent | high | medium | low


@dataclass
class TriageResult:
    critical_count: int
    priority_queue: list[dict]              # bugs sorted highest-risk first
    failure_patterns: dict[str, int]        # pattern → count
    recommended_action: str
    all_triaged: list[TriagedBug] = field(default_factory=list)


class FailureTriageEngine:
    """
    Classifies detected bugs into failure patterns and produces
    an ordered priority queue with a recommended action.
    """

    def triage(self, report: AnalysisReport) -> TriageResult:
        bugs = report.bugs
        if not bugs:
            return TriageResult(
                critical_count=0,
                priority_queue=[],
                failure_patterns={},
                recommended_action="No bugs detected. Focus on expanding test coverage.",
            )

        triaged = [self._triage_bug(b) for b in bugs]
        triaged.sort(key=lambda t: t.risk_score, reverse=True)

        pattern_counts: dict[str, int] = {}
        for t in triaged:
            for p in t.patterns:
                pattern_counts[p] = pattern_counts.get(p, 0) + 1

        recommended = self._recommend(pattern_counts, triaged)

        return TriageResult(
            critical_count=sum(1 for b in bugs if b.get("severity") == "critical"),
            priority_queue=[self._serialize(t) for t in triaged],
            failure_patterns=dict(sorted(pattern_counts.items(), key=lambda x: -x[1])),
            recommended_action=recommended,
            all_triaged=triaged,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _triage_bug(self, bug: dict) -> TriagedBug:
        text = (
            bug.get("description", "") + " " + bug.get("fix", "")
        ).lower()

        matched = [name for name, keywords in _PATTERNS.items()
                   if any(kw in text for kw in keywords)]

        base_risk = _SEVERITY_RISK.get(bug.get("severity", "low"), 10)
        # Security or concurrency patterns amplify risk
        amplifier = 1.25 if ("security" in matched or "concurrency" in matched) else 1.0
        risk = min(100, int(base_risk * amplifier))

        urgency = self._risk_to_urgency(risk)

        return TriagedBug(
            original=bug,
            patterns=matched or ["logic"],   # fallback
            risk_score=risk,
            fix_urgency=urgency,
        )

    @staticmethod
    def _risk_to_urgency(risk: int) -> str:
        if risk >= 100: return "immediate"
        if risk >= 75:  return "urgent"
        if risk >= 40:  return "high"
        if risk >= 20:  return "medium"
        return "low"

    @staticmethod
    def _recommend(pattern_counts: dict[str, int], triaged: list[TriagedBug]) -> str:
        for pattern, action in _ACTION_RULES:
            if pattern in pattern_counts:
                return action
        return "Review flagged items in priority order and add regression tests."

    @staticmethod
    def _serialize(t: TriagedBug) -> dict:
        b = t.original
        return {
            "id": b.get("id"),
            "severity": b.get("severity"),
            "risk_score": t.risk_score,
            "fix_urgency": t.fix_urgency,
            "failure_patterns": t.patterns,
            "description": b.get("description"),
            "fix": b.get("fix"),
            "line": b.get("line"),
        }
