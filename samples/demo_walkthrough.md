# Demo Walkthrough — Before → After

This document shows exactly what the agent does on a real example.
Use this as your README demo section and for interview explanations.

---

## Input — Buggy Python Code

```python
# File: buggy_calculator.py

def calculate_average(numbers):
    total = 0
    for n in numbers:
        total += n
    return total / len(numbers)      # ← BUG: crashes on empty list

def find_user(users, user_id):
    for user in users:
        if user['id'] == user_id:
            return user              # ← BUG: returns None silently if not found

def read_config(filename):
    f = open(filename)               # ← BUG: file handle never closed
    return f.read()

class UserSession:
    def __init__(self, user_id, token):
        self.token = token

    def __repr__(self):
        return f"UserSession(token={self.token})"   # ← BUG: token exposed in logs

    def is_valid(self):
        return True                  # ← BUG: always True, no validation
```

**Run command:**
```bash
python main.py --file samples/buggy_calculator.py
```

---

## Stage 1 — INGEST

```json
{
  "char_count": 612,
  "line_count": 22,
  "input_hash": "a3f9c12d8b1e",
  "detected_type": "code"
}
```

The agent fingerprints the input and detects it as `code` (not `log`)
by checking for log signal keywords like `ERROR`, `WARN`, `Traceback`.

---

## Stage 2 — ANALYZE (LLM Call)

**Before (raw LLM output — redacted for length):**
```
{"summary": "Python module with resource management and security issues.",
 "bugs": [ ... ], "test_cases": [ ... ], "suggestions": [ ... ]}
```

**Confidence scoring fires immediately after parse:**

| Check | Result |
|---|---|
| Response not empty | ✅ PASS |
| JSON complete (ends with `}`) | ✅ PASS |
| Bugs + tests present | ✅ PASS |
| Fix fields > 10 words | ✅ PASS |
| Severity varies | ✅ PASS (critical, high, medium, low) |
| No duplicate test names | ✅ PASS |
| Summary > 20 chars | ✅ PASS |

**→ Confidence score: 0.95** (above 0.65 threshold — accepted without fallback)

---

## Stage 3 — TRIAGE (Failure Classification)

The triage engine scans every bug's `description` and `fix` text
against 8 keyword clusters to assign failure patterns.

| Bug | Pattern Matched | Risk Score | Urgency |
|---|---|---|---|
| Token in `__repr__` | `security` | 100 | immediate |
| `is_valid()` always True | `security` + `logic` | 94 | immediate |
| File handle never closed | `resource_leak` | 75 | urgent |
| Division by zero | `arithmetic` | 75 | urgent |
| Silent None return | `null_safety` | 40 | high |

**Recommended action generated:**
```
IMMEDIATE: Patch security vulnerabilities before any release.
```

---

## Stage 4 — EVALUATE (8-Check Harness)

The evaluator runs checks on the agent's *own output* —
this is what makes the system self-aware.

```
[PASS] COMPLETENESS  summary_present           Summary is 2 sentences, non-trivial
[PASS] QUALITY       bugs_have_fixes           All 5 bugs have fixes > 15 words
[PASS] CONSISTENCY   severity_distribution     4 distinct severity levels found
[PASS] COVERAGE      test_type_diversity       Types: unit, integration, edge, negative
[PASS] COVERAGE      tests_cover_bugs          6 tests for 5 bugs — adequate
[PASS] STRUCTURE     no_empty_descriptions     All items populated
[PASS] COMPLETENESS  scores_present_and_valid  quality=61, coverage=85, security=44, overall=67
[FAIL] QUALITY       suggestions_actionable    1 suggestion was under 10 words
```

**Pass rate: 87.5% (7/8)    Weighted pass rate: 89.1%**

---

## Stage 5 — REPORT (Final Output)

```
══════════════════════════════════════════════════════════════
  AI TEST AUTOMATION AGENT
══════════════════════════════════════════════════════════════
  Pipeline: INGEST -> ANALYZE -> TRIAGE -> EVALUATE -> REPORT
  Input: 22 lines, 612 chars, type=code
  Pipeline: 3840ms total

  OVERALL SCORE: 67/100  [#############.......]
  quality=61  coverage=85  security=44

  FAILURE TRIAGE  (critical=0, security issues=2)
  Action: IMMEDIATE: Patch security vulnerabilities before any release.
  Patterns: security(2), arithmetic(1), resource_leak(1), null_safety(1)

  Priority queue (top 3):
    ⛔ [BUG-004] risk=100  urgency=immediate  UserSession exposes token in __repr__
    ⛔ [BUG-005] risk=94   urgency=immediate  is_valid() always returns True
    🔴 [BUG-003] risk=75   urgency=urgent     File handle never closed

  BUGS DETECTED (5)
  ──────────────────────────────────────────────────────────────
  ⛔ [BUG-004] CRITICAL  line 18
     UserSession.__repr__ exposes the auth token in plain text — appears in all logs and tracebacks.
     FIX: Mask the token: return f"UserSession(user_id={self.user_id}, token=***)"

  🔴 [BUG-001] HIGH  line 6
     ZeroDivisionError raised when numbers is an empty list.
     FIX: Add guard clause at the top: if not numbers: return 0.0

  🔴 [BUG-003] HIGH  line 13
     File handle opened with open() but never closed — resource leak on all code paths.
     FIX: Use context manager: with open(filename, 'r') as f: return f.read()

  ⚠️  [BUG-002] MEDIUM  line 11
     find_user returns None implicitly when no user matches — callers may not handle this.
     FIX: Add explicit return None and document it in the docstring.

  🟢 [BUG-005] LOW  line 22
     is_valid() always returns True — no actual token validation performed.
     FIX: Implement real validation: check token format, expiry, and revocation.

  TEST CASES GENERATED (6)
  ──────────────────────────────────────────────────────────────
  [EDGE] [TC-001] [HIGH]  calculate_average with empty list returns 0.0
     Input    : calculate_average([])
     Expected : 0.0, no ZeroDivisionError raised

  [UNIT] [TC-002] [MEDIUM]  calculate_average with normal input
     Input    : calculate_average([10, 20, 30])
     Expected : 20.0

  [NEGATIVE] [TC-003] [MEDIUM]  find_user returns None for missing user
     Input    : find_user([{'id': 1}], 99)
     Expected : None (explicit, not implicit)

  [UNIT] [TC-004] [HIGH]  UserSession token hidden in repr output
     Input    : repr(UserSession('u1', 'secret-abc'))
     Expected : Output does not contain 'secret-abc'

  [INTEGRATION] [TC-005] [HIGH]  is_valid rejects expired token
     Input    : UserSession with token expired 24h ago
     Expected : is_valid() returns False

  [UNIT] [TC-006] [HIGH]  read_config closes file handle after read
     Input    : read_config('test.cfg') called 1000 times
     Expected : No ResourceWarning; file descriptor count stays flat

  EVALUATION  pass=87%  weighted=89%  (7/8 checks)
  [PASS] summary_present · [PASS] bugs_have_fixes · [PASS] severity_distribution
  [PASS] test_type_diversity · [PASS] tests_cover_bugs · [PASS] scores_present_and_valid
  [FAIL] suggestions_actionable: 1 suggestion too short

  SUGGESTIONS
  ──────────────────────────────────────────────────────────────
  1. Add type hints to all function signatures (e.g. def calculate_average(numbers: list[float]) -> float).
  2. Use a secrets manager instead of storing tokens in object attributes.
  3. Set up bandit (security linter) as a pre-commit hook to catch token exposure issues automatically.
```

---

## What Happens When the LLM Fails

### Scenario A — API timeout (retry kicks in)

```json
{"timestamp":"2024-01-15T10:23:41Z","level":"WARNING","logger":"TestAgent",
 "message":"LLM call failed","attempt":1,"error":"Connection timeout","retry_in_s":1.5}
{"timestamp":"2024-01-15T10:23:43Z","level":"WARNING","logger":"TestAgent",
 "message":"LLM call failed","attempt":2,"error":"Connection timeout","retry_in_s":3.0}
{"timestamp":"2024-01-15T10:23:46Z","level":"INFO","logger":"TestAgent",
 "message":"LLM call succeeded","attempt":3}
```

### Scenario B — Low confidence (fallback prompt triggers)

```json
{"timestamp":"2024-01-15T10:24:01Z","level":"INFO","logger":"TestAgent",
 "message":"Confidence scored","confidence":0.35,
 "failure_modes":["uniform_severity","trivial_fixes"]}

{"timestamp":"2024-01-15T10:24:01Z","level":"WARNING","logger":"TestAgent",
 "message":"Confidence below threshold — triggering fallback prompt",
 "confidence":0.35,"threshold":0.40}

{"timestamp":"2024-01-15T10:24:05Z","level":"INFO","logger":"TestAgent",
 "message":"Fallback improved confidence","before":0.35,"after":0.78}
```

### Scenario C — Truncated JSON (parse fails, error surfaces at ANALYZE stage)

```json
{"timestamp":"2024-01-15T10:24:10Z","level":"ERROR","logger":"TestAgent",
 "message":"Parse failed","error":"Invalid JSON: Unterminated string at line 47"}

{"timestamp":"2024-01-15T10:24:10Z","level":"ERROR","logger":"Pipeline",
 "message":"Pipeline failed at ANALYZE","error":"Invalid JSON: Unterminated string at line 47"}
```

Response to caller:
```json
{
  "success": false,
  "pipeline": {
    "failed_at": "ANALYZE",
    "error": "Invalid JSON: Unterminated string at line 47"
  }
}
```

---

## Metadata in Every Report

Every report carries a `metadata` block showing what the agent did internally:

```json
"metadata": {
  "elapsed_seconds": 3.84,
  "focus": "full",
  "language": "python",
  "model": "claude-3-5-haiku-20241022",
  "attempts": 1,
  "confidence_score": 0.95,
  "fallback_used": false,
  "llm_failure_modes_detected": []
}
```

When things go wrong:
```json
"metadata": {
  "attempts": 3,
  "confidence_score": 0.78,
  "fallback_used": true,
  "llm_failure_modes_detected": ["uniform_severity", "trivial_fixes"]
}
```
