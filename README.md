# AI Test Automation Agent

> An LLM-powered agent that analyzes code and logs through a **5-stage adaptive pipeline** —
> detecting bugs, generating test cases, triaging failures by risk, and evaluating its own output quality.

**Stack:** Python · FastAPI · Anthropic Claude API · pytest

---

## The Problem

Manual code review misses edge cases. Test suites skip failure paths.
Bug reports have no prioritization. Junior engineers don't know what to fix first.

**This agent automates the full loop:**

```
Submit code  →  Get bugs ranked by risk  →  Get tests for every failure mode  →  Get a quality score
```

No human in the loop. Fully structured JSON output. Works on code or log files.

---

## What Makes This More Than a Script

Most LLM projects are: `input → LLM call → print output`.

This is different in four ways:

### 1. Adaptive Agent Behavior
The agent doesn't just call the LLM once and trust the result.
It **confidence-scores every response** and adapts:

```
LLM response received
        │
        ▼
Confidence scoring (7 failure mode checks)
        │
   ┌────┴────┐
   │         │
score ≥ 0.65  score < 0.40
(accept)     (fallback: re-prompt with stricter instructions)
             │
             ▼
        Second LLM call using fallback prompt
        that explicitly corrects the detected failure
```

### 2. LLM Failure Mode Detection
The agent knows when the LLM is misbehaving and logs why:

| Failure Mode | What It Means | Agent Response |
|---|---|---|
| `empty_response` | LLM returned blank output | Retry immediately |
| `truncated_json` | JSON cut off (max_tokens too low) | Retry; log at ANALYZE stage |
| `no_bugs_no_tests` | Both lists empty — likely refusal | Trigger fallback prompt |
| `trivial_fixes` | Fix fields < 10 words — hallucinated | Trigger fallback prompt |
| `uniform_severity` | All bugs same severity — lazy output | Trigger fallback prompt |
| `duplicate_tests` | Same test name repeated — copy-paste hallucination | Trigger fallback prompt |
| `nonsense_summary` | Summary < 20 chars | Trigger fallback prompt |

### 3. Self-Evaluation
After every analysis, the agent runs **8 deterministic checks on its own output**
and produces a pass rate. You can run this in CI without an API key.

### 4. Failure Triage
Bugs aren't just listed — they're classified into failure patterns,
risk-scored, and returned as a priority queue with a recommended action.

---

## Pipeline Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        INPUT LAYER                              │
│          CLI (main.py)          REST API (FastAPI)              │
└───────────────────────────────┬─────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│  STAGE 1 · INGEST                                               │
│  Validate input · detect type (code vs log) · SHA-256 hash      │
├─────────────────────────────────────────────────────────────────┤
│  STAGE 2 · ANALYZE                                              │
│  PromptBuilder → LLM call (3x retry + backoff)                  │
│  → ResponseParser → Confidence scoring → Fallback if needed     │
│  → EvalScorer (quality / coverage / security / overall)         │
├─────────────────────────────────────────────────────────────────┤
│  STAGE 3 · TRIAGE                                               │
│  8 failure pattern classifiers → risk scores → priority queue   │
├─────────────────────────────────────────────────────────────────┤
│  STAGE 4 · EVALUATE                                             │
│  8 deterministic checks → pass/fail + weighted pass rate        │
├─────────────────────────────────────────────────────────────────┤
│  STAGE 5 · REPORT                                               │
│  Assemble PipelineResult · emit structured NDJSON log           │
└───────────────────────────────┬─────────────────────────────────┘
                                │
               ┌────────────────┼──────────────────┐
               ▼                ▼                  ▼
           Terminal          JSON file         REST API
           output           (--output)         response
```

### File Structure

```
ai_test_agent/
├── agent/
│   ├── core.py           Retry loop · confidence scoring · fallback strategy
│   ├── pipeline.py       5-stage orchestrator
│   ├── prompt_builder.py Standard + fallback prompt templates
│   ├── parser.py         JSON parse + schema validation
│   ├── scorer.py         Deterministic quality scoring
│   ├── triage.py         Failure pattern classification + priority queue
│   └── evaluator.py      8-check self-evaluation harness
├── api/
│   └── app.py            FastAPI REST endpoints
├── utils/
│   ├── llm_client.py     Anthropic API wrapper
│   ├── logger.py         Structured NDJSON logger
│   └── exceptions.py     Typed exception hierarchy
├── tests/                39 unit tests — no API key needed
├── samples/
│   ├── buggy_calculator.py     Sample input (7 intentional bugs)
│   ├── sample_output.json      Complete pipeline output
│   └── demo_walkthrough.md     Before → after trace with log output
└── main.py               CLI entry point
```

---

## Quickstart

```bash
git clone https://github.com/YOUR_USERNAME/ai-test-automation-agent.git
cd ai-test-automation-agent
pip install -r requirements.txt

export ANTHROPIC_API_KEY=sk-ant-...

# Run on the included sample
python main.py --file samples/buggy_calculator.py

# JSON output (CI-friendly)
python main.py --file samples/buggy_calculator.py --json | jq '.triage.recommended_action'

# Save full report
python main.py --file samples/buggy_calculator.py --output report.json

# REST API
uvicorn api.app:app --reload --port 8000
# → http://localhost:8000/docs
```

---

## Sample Run

Input: `samples/buggy_calculator.py` (22 lines, 5 intentional bugs)

```
══════════════════════════════════════════════════════════════
  AI TEST AUTOMATION AGENT
══════════════════════════════════════════════════════════════
  Pipeline: INGEST -> ANALYZE -> TRIAGE -> EVALUATE -> REPORT
  Input: 22 lines, 612 chars, type=code
  Pipeline: 3840ms total (LLM: 3820ms)

  OVERALL SCORE: 67/100  [#############.......]
  quality=61  coverage=85  security=44

  FAILURE TRIAGE  (critical=0, security issues=2)
  Action: IMMEDIATE: Patch security vulnerabilities before any release.
  Patterns: security(2), arithmetic(1), resource_leak(1), null_safety(1)

  BUGS DETECTED (5)
  ──────────────────────────────────────────────────────────────
  ⛔ [BUG-004] CRITICAL  line 18
     UserSession.__repr__ exposes the auth token in plain text.
     FIX: Mask the token: return f"UserSession(user_id={self.user_id}, token=***)"

  🔴 [BUG-001] HIGH  line 6
     ZeroDivisionError when numbers is empty.
     FIX: if not numbers: return 0.0

  🔴 [BUG-003] HIGH  line 13
     File handle never closed — resource leak.
     FIX: with open(filename, 'r') as f: return f.read()
  ...

  TEST CASES GENERATED (6)
  ──────────────────────────────────────────────────────────────
  [EDGE] [TC-001] [HIGH]   calculate_average with empty list returns 0.0
  [UNIT] [TC-004] [HIGH]   UserSession token hidden in repr output
  [INTG] [TC-005] [HIGH]   is_valid rejects expired token
  ...

  EVALUATION  pass=87%  weighted=89%  (7/8 checks)
  [PASS] summary_present  [PASS] bugs_have_fixes  [PASS] severity_distribution
  [PASS] test_type_diversity  [PASS] tests_cover_bugs  [PASS] scores_present_and_valid
  [FAIL] suggestions_actionable: 1 suggestion too short
```

See [`samples/demo_walkthrough.md`](samples/demo_walkthrough.md) for the full before → after trace
including retry logs, confidence scoring breakdown, and failure scenarios.

---

## Running Tests

```bash
pytest tests/ -v
```

All 39 tests run without an API key — fully deterministic.

```
tests/test_parser.py    14 passed
tests/test_scorer.py    12 passed
tests/test_triage.py    13 passed
```

---

## REST API

```bash
curl -X POST http://localhost:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{"content": "def avg(nums): return sum(nums)/len(nums)", "language": "python"}'
```

Response includes `report`, `triage`, `evaluation`, and `pipeline` (stage timings).

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Liveness + pipeline component status |
| `/analyze` | POST | Full 5-stage pipeline |
| `/report/{id}` | GET | Retrieve cached report |

---

## Known LLM Limitations & How the System Handles Them

| Limitation | Mitigation in This Project |
|---|---|
| Hallucinated fixes | Confidence check: fixes < 10 words → fallback prompt |
| Uniform severity output | Detected as `uniform_severity` failure mode → fallback |
| Truncated JSON (token limit) | Detected as `truncated_json` → retry; raise at ANALYZE stage |
| Empty/refused output | Detected as `empty_response` → immediately retried |
| Duplicate test names | Detected as `duplicate_tests` → fallback prompt |
| Self-serving quality scores | Not used — scoring is 100% deterministic code, not LLM |
| Non-determinism across runs | Confidence + eval checks provide a quality floor |

The system **never blindly trusts** LLM output. Every response goes through
confidence scoring before being returned, and the metadata block always shows
`confidence_score`, `attempts`, `fallback_used`, and `llm_failure_modes_detected`.

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | **Required** |
| `LLM_MODEL` | `claude-3-5-haiku-20241022` | Model to use |
| `LLM_MAX_TOKENS` | `2048` | Max response tokens |
| `LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` |
| `LOG_FILE` | _(none)_ | Optional path to write NDJSON logs |

---

## Resume Line

> Built an LLM-powered test automation agent with a 5-stage adaptive pipeline (ingest → analyze → triage → evaluate → report); implements confidence scoring, 7 LLM failure mode detectors, automatic fallback re-prompting, failure pattern triage with risk-scored priority queues, and a deterministic 8-check evaluation harness — deployed via FastAPI with structured NDJSON logging and exponential retry.

---

## License

MIT
