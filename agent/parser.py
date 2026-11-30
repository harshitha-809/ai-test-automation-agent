"""
agent/parser.py
---------------
Parses and validates raw LLM output into a clean Python dict.

Why a dedicated parser module?
- LLMs occasionally wrap JSON in markdown fences → we strip them
- Field validation catches schema drift early
- Normalization (e.g. severity casing) prevents downstream surprises
"""

import json
import re
from utils.exceptions import ParseError


_VALID_SEVERITIES = {"critical", "high", "medium", "low"}
_VALID_TEST_TYPES = {"unit", "integration", "edge", "negative"}
_VALID_PRIORITIES = {"high", "medium", "low"}

_REQUIRED_TOP_KEYS = {"summary", "bugs", "test_cases", "suggestions"}


class ResponseParser:
    """
    Converts raw LLM text into a validated, normalized dict.

    Raises ParseError if the response cannot be salvaged into
    the expected schema.
    """

    def parse(self, raw: str) -> dict:
        """Main entry point. Returns a clean dict or raises ParseError."""
        stripped = self._strip_markdown(raw)
        data = self._json_load(stripped)
        self._validate(data)
        return self._normalize(data)

    # ------------------------------------------------------------------
    # Step 1 – strip markdown fences if present
    # ------------------------------------------------------------------

    @staticmethod
    def _strip_markdown(text: str) -> str:
        """Remove ```json ... ``` or ``` ... ``` wrappers."""
        text = text.strip()
        fenced = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        fenced = re.sub(r"\s*```$", "", fenced)
        return fenced.strip()

    # ------------------------------------------------------------------
    # Step 2 – JSON decode
    # ------------------------------------------------------------------

    @staticmethod
    def _json_load(text: str) -> dict:
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise ParseError(f"Invalid JSON from LLM: {exc}") from exc

    # ------------------------------------------------------------------
    # Step 3 – schema validation
    # ------------------------------------------------------------------

    @staticmethod
    def _validate(data: dict) -> None:
        missing = _REQUIRED_TOP_KEYS - data.keys()
        if missing:
            raise ParseError(f"LLM response missing required keys: {missing}")

        if not isinstance(data["bugs"], list):
            raise ParseError("'bugs' must be a list")
        if not isinstance(data["test_cases"], list):
            raise ParseError("'test_cases' must be a list")
        if not isinstance(data["suggestions"], list):
            raise ParseError("'suggestions' must be a list")

    # ------------------------------------------------------------------
    # Step 4 – normalize field values
    # ------------------------------------------------------------------

    def _normalize(self, data: dict) -> dict:
        data["bugs"] = [self._normalize_bug(b, i) for i, b in enumerate(data["bugs"])]
        data["test_cases"] = [self._normalize_tc(t, i) for i, t in enumerate(data["test_cases"])]
        stripped_suggestions = [
            str(s).strip()
            for s in data["suggestions"]
            if s is not None
        ]
        data["suggestions"] = [s for s in stripped_suggestions if s]
        return data

    def _normalize_bug(self, bug: dict, index: int) -> dict:
        severity = str(bug.get("severity", "low")).lower()
        if severity not in _VALID_SEVERITIES:
            severity = "low"
        return {
            "id": bug.get("id") or f"BUG-{index + 1:03d}",
            "severity": severity,
            "line": str(bug.get("line", "unknown")),
            "description": str(bug.get("description", "")).strip(),
            "fix": str(bug.get("fix", "")).strip(),
        }

    def _normalize_tc(self, tc: dict, index: int) -> dict:
        test_type = str(tc.get("type", "unit")).lower()
        if test_type not in _VALID_TEST_TYPES:
            test_type = "unit"
        priority = str(tc.get("priority", "medium")).lower()
        if priority not in _VALID_PRIORITIES:
            priority = "medium"
        return {
            "id": tc.get("id") or f"TC-{index + 1:03d}",
            "name": str(tc.get("name", "")).strip(),
            "type": test_type,
            "input": str(tc.get("input", "")).strip(),
            "expected": str(tc.get("expected", "")).strip(),
            "priority": priority,
        }
