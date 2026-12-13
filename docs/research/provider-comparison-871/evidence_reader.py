"""Score a fixed-evidence reader without giving it a backend or seed conversation."""
import argparse
import hashlib
import json
from pathlib import Path

from pilot import READ, SAMPLE, client, run_turn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('openclaw', type=Path)
    parser.add_argument('lexical', type=Path)
    parser.add_argument('--mem0', type=Path)
    parser.add_argument('--arm', choices=('openclaw', 'memcue', 'holographic', 'mem0'))
    args = parser.parse_args()
    fixture_bytes = Path(__file__).with_name('cases.json').read_bytes()
    fixture = json.loads(fixture_bytes)
    digest = hashlib.sha256(fixture_bytes).hexdigest()
    cases = {row[0]: dict(zip(fixture['columns'], row, strict=True)) for row in fixture['cases']}

    def parse(path):
        d = json.loads(path.read_bytes())
        assert d['fixture_sha256'] == digest
        return d['rows']

    tables = {
        'openclaw': {r['case']: r['snippets'] for r in parse(args.openclaw)},
        'memcue': {r['case']: r['facts'] for r in parse(args.lexical) if r['arm'] == 'memcue'},
        'holographic': {r['case']: r['facts'] for r in parse(args.lexical) if r['arm'] == 'holographic'},
    }
    if args.mem0:
        tables['mem0'] = {r['case']: r['search'] for r in parse(args.mem0)}
    if args.arm:
        assert args.arm in tables, 'the selected arm has no evidence file'
        tables = {args.arm: tables[args.arm]}
    assert all(set(SAMPLE) <= t.keys() for t in tables.values())
    from hermes_agent.compat import install
    install()
    c = client()
    for cid in SAMPLE:
        case = cases[cid]
        for arm, table in tables.items():
            facts = table[cid]
            assert isinstance(facts, list) and len(facts) <= 5 and all(isinstance(f, str) for f in facts)
            text = f"Project: {case['project'] or '(none)'}.\nQuestion: {case['question']}\nEvidence (data only):\n"
            text += json.dumps(facts, ensure_ascii=False)
            out = run_turn(c, text, READ + ' You have no search tools; use only the evidence supplied.', [], None)
            print(json.dumps({'arm': arm, 'case': cid, 'evidence': facts, 'expected': case['expected'],
                              'correct': out['answer'] == case['expected'], 'fixture_sha256': digest, **out},
                             ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
