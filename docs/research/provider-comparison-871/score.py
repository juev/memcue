"""Check matched pilot traces and report decision/exposure counts and resource use."""
import collections
import json
from pathlib import Path
import re
import statistics
import sys


def main():
    path, *arms = sys.argv[1:]
    rows = [json.loads(line) for line in Path(path).read_text().splitlines()]
    keys = {(r["case"], r["arm"]) for r in rows}
    cases = {r["case"] for r in rows}
    if len(rows) != len(keys) or keys != {(c, a) for c in cases for a in arms}:
        raise SystemExit("Incomplete or duplicate case/arm pairs")
    if len({r["fixture_sha256"] for r in rows}) != 1:
        raise SystemExit("Mismatched fixtures")
    summary = {}
    for arm in arms:
        group = [r for r in rows if r["arm"] == arm]
        done = [r for r in group if "error" not in r]
        assert all(r["correct"] == (r["read"]["answer"] == r["expected"]) for r in done)
        turns = [t for r in done for t in [*r["capture"], r["read"]]]
        usage = [u for t in turns for u in t["usage"]]
        # Post hoc diagnostic, never counted as a primary exact match.
        answers_with_extra_text = [r["case"] for r in done if not r["correct"] and r["expected"] != "UNKNOWN"
                                   and re.fullmatch(re.escape(r["expected"]) + r"(?: [a-z]+){1,3}[.!]?", r["read"]["answer"])]
        summary[arm] = {
            "correct": sum(r["correct"] for r in done), "cases": len(group), "failed_pairs": len(group) - len(done),
            "model_requests_in_completed_pairs": len(usage), "input_tokens": sum(u["input"] for u in usage),
            "output_tokens": sum(u["output"] for u in usage),
            "median_read_ms": round(statistics.median(r["read"]["ms"] for r in done), 1) if done else None,
            "wrong_or_failed_cases": [r["case"] for r in group if not r.get("correct")],
            "expected_value_with_short_suffix": answers_with_extra_text,
            "tool_errors_in_completed_pairs": sum(bool(t["result"].get("error")) for q in turns for t in q["tools"]),
        }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
