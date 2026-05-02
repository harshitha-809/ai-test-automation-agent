"""
main.py
-------
CLI entry point for the AI Test Automation Agent.

Runs the full 5-stage pipeline:
  INGEST → ANALYZE → TRIAGE → EVALUATE → REPORT

Usage
-----
  python main.py --file samples/buggy_calculator.py
  python main.py --code "def divide(a, b): return a / b"
  python main.py --file app.py --focus bugs --output report.json
  python main.py --file app.py --json          # raw JSON output only
"""

import argparse
import json
import sys

from agent.pipeline import AnalysisPipeline
from utils.logger import AgentLogger

logger = AgentLogger("cli")

SEVERITY_ICON = {"critical": "⛔", "high": "🔴", "medium": "⚠️ ", "low": "🟢"}
URGENCY_COLOR  = {"immediate": "⛔", "urgent": "🔴", "high": "🟠", "medium": "⚠️ ", "low": "🟢"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ai-test-agent",
        description="AI-powered bug detection, test generation, failure triage & evaluation.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py --file samples/buggy_calculator.py
  python main.py --code "def foo(x): return x/0"
  python main.py --file app.py --focus bugs --output report.json
  python main.py --file app.py --json
        """,
    )
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", "-f", metavar="PATH",
                        help="Source file or log file to analyze.")
    source.add_argument("--code", "-c", metavar="CODE",
                        help="Inline code string to analyze.")

    p.add_argument("--language", "-l", metavar="LANG", default=None,
                   help="Language hint: python, javascript, java, etc.")
    p.add_argument("--focus", choices=["full", "bugs", "tests"], default="full",
                   help="Analysis mode (default: full).")
    p.add_argument("--output", "-o", metavar="FILE", default=None,
                   help="Write full JSON report to this file.")
    p.add_argument("--json", action="store_true",
                   help="Print raw JSON to stdout (for piping / CI integration).")
    return p


def run(args: argparse.Namespace) -> int:
    if args.file:
        try:
            with open(args.file, "r", encoding="utf-8") as fh:
                content = fh.read()
        except FileNotFoundError:
            print(f"[error] File not found: {args.file}", file=sys.stderr)
            return 1
    else:
        content = args.code

    pipeline = AnalysisPipeline()

    if not args.json:
        print(f"\n{'='*62}")
        print(f"  AI TEST AUTOMATION AGENT")
        print(f"{'='*62}")
        print(f"  focus={args.focus}  |  language={args.language or 'auto-detect'}")
        print(f"  Pipeline: INGEST -> ANALYZE -> TRIAGE -> EVALUATE -> REPORT")
        print(f"{'─'*62}\n")

    result = pipeline.run(content=content, language=args.language, focus=args.focus)

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0 if result.success else 1

    if not result.success:
        ctx = result.context
        print(f"[x] Pipeline failed at stage: {ctx.failed_at.value}", file=sys.stderr)
        print(f"    Error: {ctx.error}", file=sys.stderr)
        return 1

    _print_report(result)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            json.dump(result.to_dict(), fh, indent=2)
        print(f"\n  Report saved -> {args.output}\n")

    return 0


def _print_report(result) -> None:
    SEP = "─" * 62
    report = result.report
    triage = result.triage
    evaluation = result.evaluation
    ctx = result.context

    timings = ctx.stage_timings
    print(f"  Input: {ctx.input_stats.get('line_count')} lines, "
          f"{ctx.input_stats.get('char_count')} chars, "
          f"type={ctx.input_stats.get('detected_type')}")
    print(f"  Pipeline: {sum(timings.values()):.0f}ms total\n")

    s = report.scores
    score_bar = _score_bar(s.get("overall", 0))
    print(f"  OVERALL SCORE: {s.get('overall')}/100  {score_bar}")
    print(f"  quality={s.get('quality')}  coverage={s.get('coverage')}  security={s.get('security')}\n")

    print(SEP)
    print("  SUMMARY")
    print(SEP)
    print(f"  {report.summary}\n")

    if triage:
        print(SEP)
        print(f"  FAILURE TRIAGE  (critical={triage.critical_count})")
        print(SEP)
        print(f"  Action: {triage.recommended_action}")
        print(f"  Patterns: " + ", ".join(f"{k}({v})" for k, v in list(triage.failure_patterns.items())[:4]))
        print(f"\n  Priority queue (top 3):")
        for bug in triage.priority_queue[:3]:
            icon = URGENCY_COLOR.get(bug["fix_urgency"], "•")
            print(f"    {icon} [{bug['id']}] risk={bug['risk_score']} "
                  f"urgency={bug['fix_urgency']}  {bug['description'][:60]}...")
        print()

    print(SEP)
    print(f"  BUGS DETECTED ({len(report.bugs)})")
    print(SEP)
    if not report.bugs:
        print("  No bugs detected.\n")
    for bug in report.bugs:
        icon = SEVERITY_ICON.get(bug["severity"], "•")
        print(f"  {icon} [{bug['id']}] {bug['severity'].upper()}  line {bug['line']}")
        print(f"     {bug['description']}")
        print(f"     FIX: {bug['fix']}\n")

    print(SEP)
    print(f"  TEST CASES GENERATED ({len(report.test_cases)})")
    print(SEP)
    type_icons = {"unit": "[UNIT]", "integration": "[INTG]", "edge": "[EDGE]", "negative": "[NEG]"}
    for tc in report.test_cases:
        label = type_icons.get(tc["type"], "[TEST]")
        print(f"  {label} [{tc['id']}] [{tc['priority'].upper()}]  {tc['name']}")
        print(f"     Input    : {tc['input']}")
        print(f"     Expected : {tc['expected']}\n")

    if evaluation:
        print(SEP)
        print(f"  EVALUATION  pass={evaluation.pass_rate*100:.0f}%  "
              f"weighted={evaluation.weighted_pass_rate*100:.0f}%  "
              f"({evaluation.passed}/{evaluation.passed + evaluation.failed} checks)")
        print(SEP)
        for check in evaluation.checks:
            icon = "PASS" if check["passed"] else "FAIL"
            print(f"  [{icon}] [{check['category']}] {check['name']}: {check['detail']}")
        print()

    if report.suggestions:
        print(SEP)
        print("  SUGGESTIONS")
        print(SEP)
        for i, s in enumerate(report.suggestions, 1):
            print(f"  {i}. {s}")
        print()


def _score_bar(score: int, width: int = 20) -> str:
    filled = int((score / 100) * width)
    return "[" + "#" * filled + "." * (width - filled) + "]"


if __name__ == "__main__":
    args = build_parser().parse_args()
    sys.exit(run(args))
