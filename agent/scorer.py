"""
agent/scorer.py
---------------
Deterministic evaluation / scoring layer.

Rather than asking the LLM to self-score (unreliable), we compute
scores from the structured parsed output using rule-based heuristics.
This makes the eval system auditable, testable, and reproducible.

Dimensions
----------
- quality   : bug severity distribution and fix completeness
- coverage  : variety and count of generated test cases
- security  : presence of security-class bugs
- overall   : weighted composite
"""

from __future__ import annotations


# Severity weights used in quality scoring
_SEVERITY_PENALTY = {"critical": 25, "high": 15, "medium": 8, "low": 3}

# Test type diversity bonus
_TYPE_DIVERSITY_BONUS = 10          # awarded if all 4 types present
_PRIORITY_BONUS = {"high": 3, "medium": 1, "low": 0}

# Security-related keywords that lift the security score ceiling
_SECURITY_KEYWORDS = {
    "injection", "xss", "csrf", "overflow", "auth", "permission",
    "exposure", "leak", "encrypt", "sanitize", "escape", "traverse",
}

# Composite weights (must sum to 1.0)
_WEIGHTS = {"quality": 0.40, "coverage": 0.35, "security": 0.25}


class EvalScorer:
    """
    Computes numeric scores (0–100) for each quality dimension.

    All methods are pure functions of the parsed data — no LLM calls,
    no randomness — so results are deterministic and unit-testable.
    """

    def evaluate(self, parsed: dict) -> dict:
        bugs = parsed.get("bugs", [])
        test_cases = parsed.get("test_cases", [])

        quality = self._score_quality(bugs)
        coverage = self._score_coverage(test_cases, bugs)
        security = self._score_security(bugs)
        overall = self._composite(quality, coverage, security)

        return {
            "quality": quality,
            "coverage": coverage,
            "security": security,
            "overall": overall,
            "breakdown": {
                "bug_count": len(bugs),
                "test_count": len(test_cases),
                "has_critical": any(b["severity"] == "critical" for b in bugs),
                "test_types_found": list({t["type"] for t in test_cases}),
            },
        }

    # ------------------------------------------------------------------
    # Dimension scorers
    # ------------------------------------------------------------------

    def _score_quality(self, bugs: list[dict]) -> int:
        """
        Starts at 100 and deducts points per bug severity.
        Rewards complete fix descriptions.
        """
        score = 100
        for bug in bugs:
            score -= _SEVERITY_PENALTY.get(bug["severity"], 3)
            # Incomplete fix descriptions cost extra
            if len(bug.get("fix", "")) < 20:
                score -= 5

        # Bonus: all bugs have both description + fix
        well_documented = all(
            len(b.get("description", "")) > 15 and len(b.get("fix", "")) > 15
            for b in bugs
        ) if bugs else True
        if well_documented and bugs:
            score += 5

        return max(0, min(100, score))

    def _score_coverage(self, test_cases: list[dict], bugs: list[dict]) -> int:
        """
        Rewards test quantity, type diversity, and priority distribution.
        """
        if not test_cases:
            return 0

        count = len(test_cases)
        # Base: up to 60 pts from count (plateaus at 10+ tests)
        base = min(60, count * 7)

        # Diversity: up to 20 pts for type spread
        unique_types = {t["type"] for t in test_cases}
        diversity = (len(unique_types) / 4) * 20
        if len(unique_types) == 4:
            diversity += _TYPE_DIVERSITY_BONUS  # full house bonus

        # Priority weighting: up to 15 pts
        priority_pts = min(15, sum(_PRIORITY_BONUS[t["priority"]] for t in test_cases))

        # Bug-to-test ratio: rewarded if we have at least 1 test per bug
        bug_coverage_bonus = 5 if (not bugs or count >= len(bugs)) else 0

        return max(0, min(100, int(base + diversity + priority_pts + bug_coverage_bonus)))

    def _score_security(self, bugs: list[dict]) -> int:
        """
        100 if no bugs; deducts heavily for security-class findings,
        but rewards the agent for identifying them vs missing them.
        """
        if not bugs:
            return 100

        all_text = " ".join(
            (b.get("description", "") + " " + b.get("fix", "")).lower()
            for b in bugs
        )
        security_hits = sum(1 for kw in _SECURITY_KEYWORDS if kw in all_text)
        critical_security = any(
            b["severity"] == "critical" and
            any(kw in (b.get("description", "") + b.get("fix", "")).lower() for kw in _SECURITY_KEYWORDS)
            for b in bugs
        )

        # Security issues found → penalty (they exist in code), but the agent
        # is rewarded for surfacing them with fixes vs. staying silent
        penalty = security_hits * 12
        identification_bonus = min(20, security_hits * 7)   # agent found + documented them
        critical_penalty = 20 if critical_security else 0

        score = 100 - penalty - critical_penalty + identification_bonus
        return max(0, min(100, score))

    # ------------------------------------------------------------------
    # Composite
    # ------------------------------------------------------------------

    @staticmethod
    def _composite(quality: int, coverage: int, security: int) -> int:
        raw = (
            quality * _WEIGHTS["quality"]
            + coverage * _WEIGHTS["coverage"]
            + security * _WEIGHTS["security"]
        )
        return max(0, min(100, round(raw)))
