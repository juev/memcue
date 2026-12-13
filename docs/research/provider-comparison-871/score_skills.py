"""Recompute the frozen project-skill ablation metrics from tool traces."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics
import sys


def summarize(fixture, traces):
    data = json.loads(fixture)
    cases = {row[0]: dict(zip(data['columns'], row, strict=True)) for row in data['cases']}
    arms = ('skills', 'skills+memcue')
    digest = hashlib.sha256(fixture).hexdigest()
    assert traces[0] == dict(event='smoke', skills_and_separate_references=2, fixture_sha256=digest)
    rows = traces[1:]
    assert len(rows) == len({(r['case'], r['arm']) for r in rows}) == 24
    assert {(r['case'], r['arm']) for r in rows} == {(c, a) for c in cases for a in arms}
    summary = {}
    for arm in arms:
        group = [r for r in rows if r['arm'] == arm]
        assert all(r['fixture_sha256'] == digest and 'error' not in r for r in group)
        for r in group:
            assert r['stratum'] == cases[r['case']]['stratum'] and r['expected'] == cases[r['case']]['expected']
            assert r['correct'] == (r['answer'] == r['expected'])
        tools = [t for r in group for t in r['tools']]
        assert arm != 'skills' or all(t['name'] == 'skill_view' for t in tools)
        strata = {}
        for stratum in dict.fromkeys(r['stratum'] for r in group):
            sub = [r for r in group if r['stratum'] == stratum]
            strata[stratum] = [sum(r['correct'] for r in sub), len(sub)]
        usage = [u for r in group for u in r['usage']]
        summary[arm] = dict(correct=sum(r['correct'] for r in group), strata=strata, requests=len(usage),
                            input_tokens=sum(u['input'] for u in usage), output_tokens=sum(u['output'] for u in usage),
                            median_ms=statistics.median(r['ms'] for r in group),
                            tools=dict(Counter(t['name'] for t in tools)),
                            reference_reads=sum(t['name'] == 'skill_view' and bool(t['args'].get('file_path')) for t in tools),
                            tool_errors=sum('error' in t['result'] for t in tools),
                            misses=[r['case'] for r in group if not r['correct']])
    return summary


if __name__ == '__main__':
    fixture = Path(__file__).with_name('skills-cases.json').read_bytes()
    traces = [json.loads(row) for row in Path(sys.argv[1]).read_text().splitlines()]
    print(json.dumps(summarize(fixture, traces), indent=2))
