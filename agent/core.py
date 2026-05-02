"""
agent/core.py
-------------
Central orchestration layer for the AI Test Automation Agent.

Agent Behavior (what makes this more than a pipeline):
  - Retry with exponential back-off on LLM API failure
  - Confidence scoring on every response (detects hallucinated/low-quality output)
  - Fallback strategy when confidence is too low: re-prompt with stricter instructions
  - LLM failure mode detection: empty output, wrong schema, truncated JSON, nonsense text
  - All decisions are logged with reasoning so the system is fully auditable
"""

import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

from agent.prompt_builder import PromptBuilder
from agent.parser import ResponseParser
from agent.scorer import EvalScorer
from utils.llm_client import LLMClient
from utils.logger import AgentLogger
from utils.exceptions import AnalysisError, ParseError


# ── Confidence thresholds ────────────────────────────────────────────────────
# If the LLM response scores below CONFIDENCE_RETRY_THRESHOLD, the agent
# re-prompts with a stricter fallback prompt before accepting the output.
CONFIDENCE_RETRY_THRESHOLD = 0.40   # 0.0 – 1.0
CONFIDENCE_WARN_THRESHOLD   = 0.65  # logged as warning but accepted


@dataclass
class AnalysisRequest:
    """Encapsulates a single analysis job."""
    content: str
    language: Optional[str] = None      # e.g. "python"; None = auto-detect
    focus: Optional[str] = "full"       # "bugs" | "tests" | "full"
    request_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])


@dataclass
class AnalysisReport:
    """Final structured report returned to the caller."""
    request_id: str
    bugs: list
    test_cases: list
    suggestions: list
    scores: dict
    summary: str
    metadata: dict          # includes confidence_score, attempts, fallback_used


class TestAutomationAgent:
    """
    LLM agent with adaptive behavior:

    1. Retry loop          — up to MAX_RETRIES attempts on API failure
    2. Confidence scoring  — every parsed response is scored 0.0–1.0
    3. Fallback strategy   — low-confidence responses trigger a re-prompt
                             with stricter, more explicit instructions
    4. Failure mode log    — every failure mode is classified and logged
    """

    MAX_RETRIES       = 3
    MAX_FALLBACKS     = 1       # how many times to try the fallback prompt
    RETRY_BASE_DELAY  = 1.5     # seconds; doubles each retry

    def __init__(self):
        self.llm           = LLMClient()
        self.prompt_builder = PromptBuilder()
        self.parser        = ResponseParser()
        self.scorer        = EvalScorer()
        self.logger        = AgentLogger(name="TestAgent")

    # ── Public API ────────────────────────────────────────────────────────────

    def analyze(self, request: AnalysisRequest) -> AnalysisReport:
        self.logger.info("Analysis started", request_id=request.request_id, focus=request.focus)
        start = time.monotonic()

        # Step 1 — LLM call with retry
        raw, attempts = self._call_with_retry(request)

        # Step 2 — Parse and validate
        parsed = self._parse(raw, request.request_id)

        # Step 3 — Confidence scoring
        confidence, failure_modes = self._score_confidence(raw, parsed)
        self.logger.info("Confidence scored",
                         request_id=request.request_id,
                         confidence=confidence,
                         failure_modes=failure_modes)

        # Step 4 — Fallback if confidence too low
        fallback_used = False
        if confidence < CONFIDENCE_RETRY_THRESHOLD:
            self.logger.warning(
                "Confidence below threshold — triggering fallback prompt",
                request_id=request.request_id,
                confidence=confidence,
                threshold=CONFIDENCE_RETRY_THRESHOLD,
            )
            raw, parsed, confidence, failure_modes, fallback_used = \
                self._fallback_strategy(request, confidence, failure_modes)

        elif confidence < CONFIDENCE_WARN_THRESHOLD:
            self.logger.warning("Low confidence — accepted but flagged",
                                request_id=request.request_id, confidence=confidence)

        # Step 5 — Score
        scores = self.scorer.evaluate(parsed)
        elapsed = round(time.monotonic() - start, 2)

        self.logger.info("Analysis complete",
                         request_id=request.request_id,
                         bugs=len(parsed.get("bugs", [])),
                         tests=len(parsed.get("test_cases", [])),
                         overall=scores.get("overall", 0),
                         confidence=confidence,
                         attempts=attempts,
                         fallback_used=fallback_used,
                         elapsed_s=elapsed)

        return self._build_report(request, parsed, scores, elapsed,
                                  confidence, attempts, fallback_used, failure_modes)

    # ── Retry loop ────────────────────────────────────────────────────────────

    def _call_with_retry(self, request: AnalysisRequest,
                         use_fallback_prompt: bool = False) -> tuple[str, int]:
        """
        Call LLM with exponential back-off.
        Returns (raw_text, attempt_count).
        """
        prompt = (self.prompt_builder.build_fallback(request)
                  if use_fallback_prompt
                  else self.prompt_builder.build(request))
        last_error = None

        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                self.logger.info("LLM call",
                                 request_id=request.request_id,
                                 attempt=attempt,
                                 max=self.MAX_RETRIES,
                                 fallback=use_fallback_prompt)
                response = self.llm.complete(prompt)
                self.logger.info("LLM call succeeded",
                                 request_id=request.request_id, attempt=attempt)
                return response, attempt

            except Exception as exc:
                last_error = exc
                delay = self.RETRY_BASE_DELAY * (2 ** (attempt - 1))
                self.logger.warning("LLM call failed",
                                    request_id=request.request_id,
                                    attempt=attempt, error=str(exc),
                                    retry_in_s=delay if attempt < self.MAX_RETRIES else None)
                if attempt < self.MAX_RETRIES:
                    time.sleep(delay)

        raise AnalysisError(
            f"LLM call failed after {self.MAX_RETRIES} retries. Last: {last_error}",
            request_id=request.request_id,
        )

    # ── Confidence scoring ────────────────────────────────────────────────────

    def _score_confidence(self, raw: str, parsed: dict) -> tuple[float, list[str]]:
        """
        Score 0.0–1.0 how much we trust this LLM response.

        Detects these LLM failure modes:
          - empty_response      : blank or whitespace-only output
          - truncated_json      : JSON cut off mid-structure
          - no_bugs_no_tests    : model returned empty lists (possible refusal/confusion)
          - trivial_fixes       : fix fields are very short (hallucinated non-answers)
          - uniform_severity    : all bugs same severity (lazy / hallucinated distribution)
          - duplicate_tests     : test cases with identical names (copy-paste hallucination)
          - nonsense_summary    : summary is shorter than a meaningful sentence
        """
        failure_modes: list[str] = []
        score = 1.0

        # empty response
        if not raw or not raw.strip():
            failure_modes.append("empty_response")
            return 0.0, failure_modes

        # truncated JSON (common when max_tokens too low)
        stripped = raw.strip()
        if not stripped.endswith("}"):
            failure_modes.append("truncated_json")
            score -= 0.40

        bugs       = parsed.get("bugs", [])
        test_cases = parsed.get("test_cases", [])
        summary    = parsed.get("summary", "")

        # model returned nothing useful
        if not bugs and not test_cases:
            failure_modes.append("no_bugs_no_tests")
            score -= 0.30

        # trivial / hallucinated fixes
        trivial = [b for b in bugs if len(b.get("fix", "")) < 10]
        if trivial:
            failure_modes.append("trivial_fixes")
            score -= 0.10 * len(trivial)

        # all bugs same severity → lazy output
        if len(bugs) > 2:
            severities = {b.get("severity") for b in bugs}
            if len(severities) == 1:
                failure_modes.append("uniform_severity")
                score -= 0.15

        # duplicate test names → copy-paste hallucination
        names = [t.get("name", "") for t in test_cases]
        if len(names) != len(set(names)):
            failure_modes.append("duplicate_tests")
            score -= 0.10

        # nonsense / empty summary
        if len(summary.strip()) < 20:
            failure_modes.append("nonsense_summary")
            score -= 0.10

        return round(max(0.0, min(1.0, score)), 3), failure_modes

    # ── Fallback strategy ─────────────────────────────────────────────────────

    def _fallback_strategy(
        self,
        request: AnalysisRequest,
        original_confidence: float,
        original_failure_modes: list[str],
    ) -> tuple[str, dict, float, list[str], bool]:
        """
        When confidence is below threshold, re-prompt with a stricter
        fallback prompt that explicitly addresses the detected failure modes.

        Returns (raw, parsed, confidence, failure_modes, fallback_used=True)
        """
        self.logger.info("Fallback strategy activated",
                         request_id=request.request_id,
                         original_confidence=original_confidence,
                         addressing=original_failure_modes)
        try:
            raw, _ = self._call_with_retry(request, use_fallback_prompt=True)
            parsed = self._parse(raw, request.request_id)
            confidence, failure_modes = self._score_confidence(raw, parsed)

            if confidence > original_confidence:
                self.logger.info("Fallback improved confidence",
                                 request_id=request.request_id,
                                 before=original_confidence, after=confidence)
            else:
                self.logger.warning("Fallback did not improve confidence — keeping fallback output",
                                    request_id=request.request_id,
                                    before=original_confidence, after=confidence)
            return raw, parsed, confidence, failure_modes, True

        except Exception as exc:
            self.logger.error("Fallback attempt failed — keeping original output",
                              request_id=request.request_id, error=str(exc))
            # Return the original low-confidence parse rather than crashing
            parsed_orig = {}
            try:
                parsed_orig = self.parser.parse(raw if 'raw' in dir() else "")
            except Exception:
                parsed_orig = {"bugs": [], "test_cases": [], "suggestions": [],
                               "summary": "Fallback failed; original parse used."}
            return "", parsed_orig, original_confidence, original_failure_modes, True

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _parse(self, raw: str, request_id: str) -> dict:
        try:
            return self.parser.parse(raw)
        except ParseError as exc:
            self.logger.error("Parse failed", request_id=request_id, error=str(exc))
            raise

    def _build_report(self, request, parsed, scores, elapsed,
                      confidence, attempts, fallback_used, failure_modes) -> AnalysisReport:
        return AnalysisReport(
            request_id=request.request_id,
            bugs=parsed.get("bugs", []),
            test_cases=parsed.get("test_cases", []),
            suggestions=parsed.get("suggestions", []),
            scores=scores,
            summary=parsed.get("summary", ""),
            metadata={
                "elapsed_seconds": elapsed,
                "focus": request.focus,
                "language": request.language or "auto-detected",
                "model": self.llm.model,
                "attempts": attempts,
                "confidence_score": confidence,
                "fallback_used": fallback_used,
                "llm_failure_modes_detected": failure_modes,
            },
        )
