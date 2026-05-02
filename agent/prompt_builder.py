"""
agent/prompt_builder.py
-----------------------
Constructs LLM prompts using a structured template system.

Two prompt variants:
  build()          — standard prompt for normal analysis
  build_fallback() — stricter prompt used when confidence scoring
                     detects a low-quality or hallucinated response.
                     Explicitly addresses known LLM failure modes:
                     truncated JSON, uniform severity, empty fixes, etc.
"""

from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agent.core import AnalysisRequest

_OUTPUT_SCHEMA = """
Return ONLY a valid JSON object. No markdown fences. No explanation. No extra text.
The JSON must be complete — do not truncate it.

{
  "summary": "<2-3 sentence analysis of what was submitted>",
  "bugs": [
    {
      "id": "BUG-001",
      "severity": "critical | high | medium | low",
      "line": "<line number or range>",
      "description": "<clear description of the defect, minimum 20 words>",
      "fix": "<concrete, actionable fix, minimum 15 words>"
    }
  ],
  "test_cases": [
    {
      "id": "TC-001",
      "name": "<unique descriptive test name — no two names may be identical>",
      "type": "unit | integration | edge | negative",
      "input": "<example input>",
      "expected": "<expected output or behaviour>",
      "priority": "high | medium | low"
    }
  ],
  "suggestions": [
    "<improvement suggestion, minimum 10 words each>"
  ]
}
""".strip()

_FOCUS_INSTRUCTIONS = {
    "bugs":  "Focus on identifying bugs. Still generate at least 2 test cases per bug found.",
    "tests": "Focus on comprehensive test generation. Report obvious bugs if found.",
    "full":  "Full analysis: bug detection, test generation, and suggestions.",
}

# Fallback prompt — used when the standard response scores low confidence.
# Explicitly re-states rules that were likely violated.
_FALLBACK_EXTRA = """
IMPORTANT — your previous response was flagged for one or more of these issues:
  - JSON was truncated or incomplete
  - Bug fixes were too short to be actionable (under 15 words)
  - All bugs had the same severity (must vary: critical/high/medium/low)
  - Test case names were duplicated
  - Summary was missing or too short

Fix all of the above in your new response. Rules:
  1. Return complete, valid JSON — never cut it off mid-object.
  2. Every fix field must be a full sentence with a concrete code change.
  3. Assign severity honestly — not all bugs are the same risk level.
  4. Every test case name must be unique and descriptive.
  5. Summary must be 2–3 sentences describing what the code does and its main issues.
"""


class PromptBuilder:
    """Assembles system + user messages for the LLM call."""

    def build(self, request: "AnalysisRequest") -> dict:
        return self._assemble(request, extra_instructions="")

    def build_fallback(self, request: "AnalysisRequest") -> dict:
        """Stricter prompt that corrects known failure modes."""
        return self._assemble(request, extra_instructions=_FALLBACK_EXTRA)

    def _assemble(self, request: "AnalysisRequest", extra_instructions: str) -> dict:
        focus_note = _FOCUS_INSTRUCTIONS.get(request.focus or "full", _FOCUS_INSTRUCTIONS["full"])
        lang_note = (f"The code is written in {request.language}."
                     if request.language else "Auto-detect the programming language.")

        system = (
            "You are a senior software quality engineer and LLM-powered test automation agent.\n"
            f"{lang_note}\n"
            f"{focus_note}\n"
            f"{extra_instructions}\n\n"
            "Output schema (strict):\n"
            f"{_OUTPUT_SCHEMA}"
        )

        user = (
            "Analyze the following code or log output and return the structured JSON report.\n\n"
            "--- INPUT START ---\n"
            f"{request.content.strip()}\n"
            "--- INPUT END ---"
        )

        return {"system": system, "user": user}
