"""
tests/test_parser.py
--------------------
Unit tests for ResponseParser — no LLM calls, no API key required.
"""

import json
import pytest
from agent.parser import ResponseParser
from utils.exceptions import ParseError


@pytest.fixture
def parser():
    return ResponseParser()


def _make_raw(overrides: dict = None) -> str:
    base = {
        "summary": "Test summary.",
        "bugs": [
            {
                "id": "BUG-001",
                "severity": "high",
                "line": "12",
                "description": "Division by zero when input list is empty.",
                "fix": "Add a guard clause: if not numbers: return 0",
            }
        ],
        "test_cases": [
            {
                "id": "TC-001",
                "name": "Empty list returns zero",
                "type": "edge",
                "input": "[]",
                "expected": "0",
                "priority": "high",
            }
        ],
        "suggestions": ["Add type hints.", "Use a linter."],
    }
    if overrides:
        base.update(overrides)
    return json.dumps(base)


class TestStripMarkdown:
    def test_strips_json_fence(self, parser):
        raw = "```json\n{\"summary\":\"s\",\"bugs\":[],\"test_cases\":[],\"suggestions\":[]}\n```"
        result = parser.parse(raw)
        assert result["summary"] == "s"

    def test_strips_plain_fence(self, parser):
        raw = "```\n{\"summary\":\"s\",\"bugs\":[],\"test_cases\":[],\"suggestions\":[]}\n```"
        result = parser.parse(raw)
        assert result["summary"] == "s"

    def test_no_fence(self, parser):
        raw = _make_raw()
        result = parser.parse(raw)
        assert "bugs" in result


class TestValidation:
    def test_missing_key_raises(self, parser):
        bad = json.dumps({"summary": "x", "bugs": []})  # missing test_cases, suggestions
        with pytest.raises(ParseError, match="missing required keys"):
            parser.parse(bad)

    def test_bugs_not_list_raises(self, parser):
        bad = json.dumps({"summary": "x", "bugs": "not a list", "test_cases": [], "suggestions": []})
        with pytest.raises(ParseError, match="must be a list"):
            parser.parse(bad)

    def test_invalid_json_raises(self, parser):
        with pytest.raises(ParseError, match="Invalid JSON"):
            parser.parse("this is not json {{{")


class TestNormalization:
    def test_severity_lowercased(self, parser):
        raw = _make_raw({"bugs": [{"severity": "HIGH", "description": "desc", "fix": "fix here please"}]})
        result = parser.parse(raw)
        assert result["bugs"][0]["severity"] == "high"

    def test_unknown_severity_defaults_to_low(self, parser):
        raw = _make_raw({"bugs": [{"severity": "extreme", "description": "desc", "fix": "fix here please"}]})
        result = parser.parse(raw)
        assert result["bugs"][0]["severity"] == "low"

    def test_auto_id_assigned_when_missing(self, parser):
        raw = _make_raw({"bugs": [{"severity": "low", "description": "x", "fix": "y fix here"}]})
        result = parser.parse(raw)
        assert result["bugs"][0]["id"].startswith("BUG-")

    def test_unknown_test_type_defaults_to_unit(self, parser):
        raw = _make_raw({
            "test_cases": [{
                "type": "fictional",
                "name": "test",
                "input": "x",
                "expected": "y",
                "priority": "low",
            }]
        })
        result = parser.parse(raw)
        assert result["test_cases"][0]["type"] == "unit"

    def test_empty_suggestions_filtered(self, parser):
        raw = _make_raw({"suggestions": ["good tip", "", "   ", "another tip"]})
        result = parser.parse(raw)
        assert "" not in result["suggestions"]
        assert len(result["suggestions"]) == 2

    def test_none_suggestions_skipped(self, parser):
        raw = _make_raw({"suggestions": ["good tip", "", "   ", None, "another tip"]})
        result = parser.parse(raw)
        assert result["suggestions"] == ["good tip", "another tip"]
