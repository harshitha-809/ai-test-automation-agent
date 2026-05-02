
AI TEST AUTOMATION AGENT — SYSTEM ARCHITECTURE
===============================================

INPUT LAYER
───────────
  ┌─────────────────────────────────────────────┐
  │  CLI (main.py)          REST API (FastAPI)  │
  │  --file / --code        POST /analyze       │
  └───────────────────────┬─────────────────────┘
                          │
                          ▼
PIPELINE ORCHESTRATOR (agent/pipeline.py)
──────────────────────────────────────────
  Manages stage transitions, timing, and error boundaries.
  Each stage failure is caught and surfaces the exact failure point.

  ┌─────────────────────────────────────────────────────────────┐
  │                                                             │
  │  STAGE 1: INGEST                                            │
  │  ─────────────────                                          │
  │  • Validate input (empty check, size limit)                 │
  │  • Compute SHA-256 fingerprint (12 chars)                   │
  │  • Detect input type: "code" vs "log"                       │
  │  • Collect stats: char_count, line_count, blank_lines       │
  │                          │                                  │
  │                          ▼                                  │
  │  STAGE 2: ANALYZE                                           │
  │  ─────────────────                                          │
  │  ┌─────────────────────────────────────────────┐           │
  │  │  PromptBuilder  →  System + User messages   │           │
  │  │  LLMClient      →  Anthropic Claude API     │           │
  │  │  RetryLoop      →  3 attempts, exp backoff  │           │
  │  │  ResponseParser →  JSON parse + validate    │           │
  │  │  EvalScorer     →  Deterministic scoring    │           │
  │  └─────────────────────────────────────────────┘           │
  │                          │                                  │
  │                          ▼                                  │
  │  STAGE 3: TRIAGE                                            │
  │  ─────────────────                                          │
  │  • Pattern matching across 8 failure categories:           │
  │    null_safety · resource_leak · security · arithmetic     │
  │    concurrency · error_handling · type_mismatch · logic    │
  │  • Risk score = severity_weight × pattern_amplifier        │
  │  • Priority queue (highest risk first)                      │
  │  • Recommended action based on top pattern                  │
  │                          │                                  │
  │                          ▼                                  │
  │  STAGE 4: EVALUATE                                          │
  │  ─────────────────                                          │
  │  8 deterministic checks across 5 categories:               │
  │  ┌──────────────┬─────────────────────────────────┐        │
  │  │ COMPLETENESS │ summary_present                 │        │
  │  │              │ scores_present_and_valid        │        │
  │  ├──────────────┼─────────────────────────────────┤        │
  │  │ QUALITY      │ bugs_have_fixes                 │        │
  │  │              │ suggestions_actionable           │        │
  │  ├──────────────┼─────────────────────────────────┤        │
  │  │ CONSISTENCY  │ severity_distribution           │        │
  │  ├──────────────┼─────────────────────────────────┤        │
  │  │ COVERAGE     │ test_type_diversity             │        │
  │  │              │ tests_cover_bugs                │        │
  │  ├──────────────┼─────────────────────────────────┤        │
  │  │ STRUCTURE    │ no_empty_descriptions           │        │
  │  └──────────────┴─────────────────────────────────┘        │
  │  → pass_rate (0–1)  + weighted_pass_rate                    │
  │                          │                                  │
  │                          ▼                                  │
  │  STAGE 5: REPORT                                            │
  │  ─────────────────                                          │
  │  • Assemble final PipelineResult                            │
  │  • Emit structured JSON log line                            │
  │  • Return to caller (CLI or API)                            │
  │                                                             │
  └─────────────────────────────────────────────────────────────┘

OUTPUT LAYER
────────────
  ┌────────────────────────────────────────────────────────────┐
  │                     PipelineResult                         │
  │  ┌──────────┐  ┌─────────┐  ┌───────────┐  ┌──────────┐  │
  │  │  report  │  │ triage  │  │evaluation │  │metadata  │  │
  │  │  bugs[]  │  │priority │  │pass_rate  │  │timings   │  │
  │  │  tests[] │  │queue[]  │  │checks[]   │  │model     │  │
  │  │  scores  │  │patterns │  │weighted   │  │hash      │  │
  │  └──────────┘  └─────────┘  └───────────┘  └──────────┘  │
  └────────────────────────────────────────────────────────────┘
                          │
          ┌───────────────┼───────────────┐
          ▼               ▼               ▼
     Terminal          JSON file      REST API
     (formatted)     (--output)      response


FILE STRUCTURE
──────────────
  ai_test_agent/
  ├── agent/
  │   ├── core.py           LLM orchestration + retry loop
  │   ├── pipeline.py       5-stage pipeline orchestrator
  │   ├── prompt_builder.py Prompt engineering (system + user)
  │   ├── parser.py         LLM output parsing + validation
  │   ├── scorer.py         Deterministic quality scoring
  │   ├── triage.py         Failure classification + priority queue
  │   └── evaluator.py      Eval harness (8 checks, weighted pass rate)
  ├── api/
  │   └── app.py            FastAPI REST endpoints
  ├── utils/
  │   ├── llm_client.py     Anthropic API wrapper
  │   ├── logger.py         Structured JSON logger (NDJSON)
  │   └── exceptions.py     Typed exception hierarchy
  ├── tests/
  │   ├── test_parser.py    14 unit tests
  │   ├── test_scorer.py    12 unit tests
  │   └── test_triage.py    13 unit tests
  ├── samples/
  │   ├── buggy_calculator.py  Sample buggy input
  │   └── sample_output.json   Sample full pipeline output
  └── main.py               CLI entry point


DATA FLOW (single request)
──────────────────────────
  raw_text
    → [INGEST]  fingerprint + stats
    → [ANALYZE] prompt → LLM → parse → score
    → [TRIAGE]  pattern match → risk score → queue
    → [EVALUATE] 8 checks → pass/fail → pass_rate
    → [REPORT]  PipelineResult { report, triage, evaluation, metadata }
