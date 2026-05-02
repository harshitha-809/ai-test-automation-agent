"""
agent/pipeline.py
-----------------
Explicit multi-stage pipeline that makes the system architecture visible
in code, not just in a diagram.

Stages
------
1. INGEST     Validate and fingerprint the raw input
2. ANALYZE    LLM call with retry (bug detection + test generation)
3. TRIAGE     Classify failures, assign priority queue
4. EVALUATE   Deterministic scoring against expected patterns
5. REPORT     Assemble structured JSON output + emit logs

Why a pipeline class instead of one big function?
- Each stage is independently testable
- Failures surface at the exact stage they occur
- Adding a new stage (e.g. PATCH generation) means adding one method
- Mirrors real production ML/LLM pipelines (e.g. LangChain, Haystack)
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from agent.core import TestAutomationAgent, AnalysisRequest, AnalysisReport
from agent.triage import FailureTriageEngine, TriageResult
from agent.evaluator import EvaluationHarness, EvalResult
from utils.logger import AgentLogger
from utils.exceptions import AnalysisError, ParseError


class PipelineStage(str, Enum):
    INGEST = "INGEST"
    ANALYZE = "ANALYZE"
    TRIAGE = "TRIAGE"
    EVALUATE = "EVALUATE"
    REPORT = "REPORT"


@dataclass
class PipelineContext:
    """Carries state through all pipeline stages."""
    raw_input: str
    language: Optional[str]
    focus: str

    # Populated as pipeline advances
    input_hash: str = ""
    input_stats: dict = field(default_factory=dict)
    report: Optional[AnalysisReport] = None
    triage: Optional[TriageResult] = None
    evaluation: Optional[EvalResult] = None
    stage_timings: dict = field(default_factory=dict)
    current_stage: PipelineStage = PipelineStage.INGEST
    failed_at: Optional[PipelineStage] = None
    error: Optional[str] = None


@dataclass
class PipelineResult:
    """Final output returned to callers (API, CLI, tests)."""
    success: bool
    context: PipelineContext

    @property
    def report(self) -> Optional[AnalysisReport]:
        return self.context.report

    @property
    def triage(self) -> Optional[TriageResult]:
        return self.context.triage

    @property
    def evaluation(self) -> Optional[EvalResult]:
        return self.context.evaluation

    def to_dict(self) -> dict:
        """Serialize entire pipeline result to a JSON-safe dict."""
        r = self.context.report
        t = self.context.triage
        e = self.context.evaluation
        return {
            "success": self.success,
            "pipeline": {
                "stages_completed": [s.value for s in PipelineStage
                                      if s != self.context.failed_at],
                "failed_at": self.context.failed_at.value if self.context.failed_at else None,
                "error": self.context.error,
                "timings_ms": self.context.stage_timings,
            },
            "input_stats": self.context.input_stats,
            "report": {
                "request_id": r.request_id,
                "summary": r.summary,
                "bugs": r.bugs,
                "test_cases": r.test_cases,
                "suggestions": r.suggestions,
                "scores": r.scores,
                "metadata": r.metadata,
            } if r else None,
            "triage": {
                "critical_count": t.critical_count,
                "priority_queue": t.priority_queue,
                "failure_patterns": t.failure_patterns,
                "recommended_action": t.recommended_action,
            } if t else None,
            "evaluation": {
                "pass_rate": e.pass_rate,
                "passed": e.passed,
                "failed": e.failed,
                "checks": e.checks,
            } if e else None,
        }


class AnalysisPipeline:
    """
    Orchestrates the full Input → Processing → Output pipeline.

    Usage:
        pipeline = AnalysisPipeline()
        result = pipeline.run(content="def foo(): ...", language="python")
        print(result.to_dict())
    """

    def __init__(self):
        self.agent = TestAutomationAgent()
        self.triage_engine = FailureTriageEngine()
        self.evaluator = EvaluationHarness()
        self.logger = AgentLogger("Pipeline")

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def run(
        self,
        content: str,
        language: Optional[str] = None,
        focus: str = "full",
    ) -> PipelineResult:
        ctx = PipelineContext(raw_input=content, language=language, focus=focus)
        self.logger.info("Pipeline started", focus=focus, language=language or "auto")

        stages = [
            (PipelineStage.INGEST,   self._stage_ingest),
            (PipelineStage.ANALYZE,  self._stage_analyze),
            (PipelineStage.TRIAGE,   self._stage_triage),
            (PipelineStage.EVALUATE, self._stage_evaluate),
            (PipelineStage.REPORT,   self._stage_report),
        ]

        for stage, handler in stages:
            ctx.current_stage = stage
            t0 = time.monotonic()
            try:
                handler(ctx)
                elapsed = round((time.monotonic() - t0) * 1000, 1)
                ctx.stage_timings[stage.value] = elapsed
                self.logger.info(f"Stage {stage.value} completed", elapsed_ms=elapsed)
            except Exception as exc:
                ctx.failed_at = stage
                ctx.error = str(exc)
                self.logger.error(f"Pipeline failed at {stage.value}", error=str(exc))
                return PipelineResult(success=False, context=ctx)

        self.logger.info("Pipeline completed successfully")
        return PipelineResult(success=True, context=ctx)

    # ------------------------------------------------------------------
    # Stage handlers
    # ------------------------------------------------------------------

    def _stage_ingest(self, ctx: PipelineContext) -> None:
        """Validate input and compute fingerprint + stats."""
        content = ctx.raw_input.strip()
        if not content:
            raise ValueError("Input content is empty.")
        if len(content) > 50_000:
            raise ValueError("Input exceeds 50,000 character limit.")

        ctx.input_hash = hashlib.sha256(content.encode()).hexdigest()[:12]
        lines = content.splitlines()
        ctx.input_stats = {
            "char_count": len(content),
            "line_count": len(lines),
            "blank_lines": sum(1 for l in lines if not l.strip()),
            "input_hash": ctx.input_hash,
            "detected_type": _detect_input_type(content),
        }

    def _stage_analyze(self, ctx: PipelineContext) -> None:
        """Run LLM analysis via the core agent (includes retry logic)."""
        request = AnalysisRequest(
            content=ctx.raw_input,
            language=ctx.language,
            focus=ctx.focus,
        )
        ctx.report = self.agent.analyze(request)

    def _stage_triage(self, ctx: PipelineContext) -> None:
        """Classify failures and produce an actionable priority queue."""
        ctx.triage = self.triage_engine.triage(ctx.report)

    def _stage_evaluate(self, ctx: PipelineContext) -> None:
        """Run deterministic evaluation checks on the report."""
        ctx.evaluation = self.evaluator.evaluate(ctx.report)

    def _stage_report(self, ctx: PipelineContext) -> None:
        """Final logging of key metrics (report assembly already done above)."""
        r = ctx.report
        e = ctx.evaluation
        t = ctx.triage
        self.logger.info(
            "Report assembled",
            request_id=r.request_id,
            bugs=len(r.bugs),
            tests=len(r.test_cases),
            overall_score=r.scores.get("overall"),
            eval_pass_rate=e.pass_rate if e else None,
            critical_bugs=t.critical_count if t else 0,
        )


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _detect_input_type(content: str) -> str:
    """Heuristically classify the input as 'code' or 'log'."""
    log_signals = ["error", "warn", "info", "debug", "exception", "traceback",
                   "at ", "line ", "caused by", "stacktrace"]
    lower = content.lower()
    log_hits = sum(1 for s in log_signals if s in lower)
    return "log" if log_hits >= 3 else "code"
