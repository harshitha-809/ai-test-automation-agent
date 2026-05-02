"""
api/app.py — FastAPI app using the full AnalysisPipeline.
Run: uvicorn api.app:app --reload --port 8000
"""
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional
import time

from agent.pipeline import AnalysisPipeline
from utils.logger import AgentLogger

app = FastAPI(
    title="AI Test Automation Agent",
    description="LLM pipeline: bug detection, test generation, failure triage, eval scoring.",
    version="2.0.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

logger = AgentLogger("api")
_report_cache: dict = {}
_pipeline: Optional[AnalysisPipeline] = None


def get_pipeline() -> AnalysisPipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = AnalysisPipeline()
    return _pipeline


class AnalyzeRequest(BaseModel):
    content: str = Field(..., min_length=10)
    language: Optional[str] = None
    focus: Optional[str] = "full"

    class Config:
        json_schema_extra = {
            "example": {
                "content": "def divide(a, b):\n    return a / b",
                "language": "python", "focus": "full",
            }
        }


@app.get("/health", tags=["ops"])
def health():
    return {
        "status": "ok", "timestamp": time.time(),
        "pipeline_stages": ["INGEST", "ANALYZE", "TRIAGE", "EVALUATE", "REPORT"],
        "cache_size": len(_report_cache),
    }


@app.post("/analyze", tags=["agent"])
def analyze(body: AnalyzeRequest):
    """Run the full 5-stage pipeline on code or logs."""
    pipeline = get_pipeline()
    logger.info("POST /analyze", focus=body.focus, language=body.language or "auto")

    result = pipeline.run(content=body.content, language=body.language, focus=body.focus or "full")

    if not result.success:
        ctx = result.context
        raise HTTPException(
            status_code=422,
            detail=f"Pipeline failed at {ctx.failed_at.value}: {ctx.error}",
        )

    output = result.to_dict()
    request_id = output["report"]["request_id"]
    _report_cache[request_id] = output
    return output


@app.get("/report/{request_id}", tags=["agent"])
def get_report(request_id: str):
    report = _report_cache.get(request_id)
    if not report:
        raise HTTPException(status_code=404, detail=f"Report '{request_id}' not found.")
    return report
