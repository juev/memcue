"""Model-free #855 replay. Reads an explicit memcue binary; only opens newly created synthetic bases."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter


ARMS = ('baseline', 'drop_only', 'backfill')
LIMIT = 2
WINDOW = 8


def replay(binary, root, backend):
    root.mkdir()
    local, foreign = root / 'local', root / 'foreign'
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(root), 'TMPDIR': str(root),
           'XDG_CONFIG_HOME': str(root / 'config'), 'XDG_STATE_HOME': str(root / 'xdg'),
           'XDG_CACHE_HOME': str(root / 'cache'), 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_GLOBAL': '/dev/null', 'CLAUDE_CONFIG_DIR': str(root / 'claude'),
           'MEMCUE_FACTS': str(root / ('fixture.db' if backend == 'sqlite' else 'history')),
           'MEMCUE_STATE_DIR': str(root / 'state'), 'MEMCUE_HOST': 'synthetic-host'}
    for repo in (local, foreign):
        repo.mkdir()
        subprocess.run(['git', 'init', '-q', str(repo)], env=env, check=True, timeout=10)
        subprocess.run(['git', '-C', str(repo), 'remote', 'add', 'origin',
                        f'https://example.com/fixture/{repo.name}.git'], env=env, check=True, timeout=10)

    def cli(*args):
        return subprocess.run([binary, *args], cwd=local, env=env, check=True, timeout=10,
                              capture_output=True, text=True).stdout

    identities = {}

    def add(label, text, repo=local, scope='global'):
        fid = cli('add', '-cwd', str(repo), '-kind', 'decision', '-scope', scope, '--', text).split()[0]
        assert fid not in identities, (label, fid)
        identities[fid] = label
        return fid

    add('A', 'Beaconroute ambergate: apply the primary check.')
    add('B', 'Beaconroute ambergate cobaltgate: apply the shared check.')
    add('C', 'Beaconroute cobaltgate: check the quarantine manifest for the archived rotor before opening its crate.')
    add('D', 'Beaconroute cobaltgate: inspect the indigo receipt for the external gearbox before opening its crate.')
    add('decoy', 'Beaconroute cobaltgate: cafeteria hours for that site are discussed in the welcome handbook.')
    add('strong', 'Marblecore irisgate zephyrpad: use the on-duty inspector.')
    add('weak', 'Marblecore: the unrelated outreach brochure discusses gardening, dancing, ceramics, art and music.')
    add('local', 'Scopegate localmarker: read the orchard notebook.', scope='repo')
    add('foreign', 'Scopegate foreignmarker: read the pasture notebook.', foreign, 'repo')
    changed = add('version', 'Revisionglyph: use the copper badge.')
    add('receipt', 'Receiptglyph: log the violet envelope.')
    add('parallel', 'Parallelglyph: inspect the cedar parcel.')
    add('stateless', 'Plainsearchglyph: keep the red ribbon.')
    for i in range(6):
        add(f'window-{i}', f'Windowglyph: inspect fixture unit {chr(97+i)} before opening it.')

    def key(fact):
        return fact['id'], fact['version']

    def labels(facts):
        return [f'{identities[fid]}@{v}' for fid, v in map(key, facts)]

    def search(query, cap, flags):
        obj = json.loads(cli('search', '-json', '-n', str(cap), '-session', 'fixture-session', *flags, '--', query))
        facts = obj['facts']
        assert type(facts) is list and len(facts) <= cap, obj
        assert len({key(f) for f in facts}) == len(facts), obj
        assert all(f['id'] in identities and type(f['version']) is int and f['version'] > 0
                   and isinstance(f['content'], str) for f in facts), obj
        return obj

    seen = {arm: defaultdict(set) for arm in ARMS}
    counts = {arm: Counter() for arm in ARMS}
    useful = {arm: set() for arm in ARMS}
    trace = []
    noise = {'decoy', 'weak'}

    def lookup(name, query, flags=(), context: str | None = 'turn-1', deliver=True, reread=False, cap=WINDOW, batch=1):
        def fetch():
            return search(query, LIMIT, flags), search(query, cap, flags)

        if batch == 1:
            replies = [fetch()]
        else:
            with ThreadPoolExecutor(max_workers=batch) as pool:
                replies = list(pool.map(lambda _: fetch(), range(batch)))
        acknowledged = {arm: set() for arm in ARMS}
        for call, (top, wide) in enumerate(replies):
            assert top['facts'] == wide['facts'][:LIMIT], (name, labels(top['facts']), labels(wide['facts']))
            assert top.get('widened') == wide.get('widened') and top.get('hints') == wide.get('hints'), name
            native = top['facts']
            row = {'step': name, 'batch_index': call, 'wide': labels(wide['facts']),
                   'widened': wide.get('widened', False), 'acknowledged': deliver}
            for arm in ARMS:
                previous = seen[arm][context]
                candidates = wide['facts'] if arm == 'backfill' else native
                facts = native if arm == 'baseline' or reread or context is None else [
                    f for f in candidates if key(f) not in previous][:LIMIT]
                if not native:
                    state = 'no_match'
                elif arm == 'backfill' and len(facts) < LIMIT and len(candidates) == cap and not reread and context is not None:
                    state = 'window_limited'
                elif not facts:
                    state = 'exhausted' if arm == 'backfill' else 'no_unseen_in_top_n'
                else:
                    state = 'results'
                row[arm] = {'facts': labels(facts), 'state': state}
                metrics = counts[arm]
                metrics['calls'] += 1
                metrics[state] += 1
                if not deliver:
                    continue
                for fact in facts:
                    fid, version = key(fact)
                    acknowledged[arm].add((fid, version))
                    size = len(fact['content'].encode('utf-8'))
                    metrics['bodies'] += 1
                    metrics['body_bytes'] += size
                    metrics['distracting_bodies'] += identities[fid] in noise
                    if context is not None and (fid, version) in previous:
                        metrics['repeat_bodies'] += 1
                        metrics['repeat_body_bytes'] += size
                    if identities[fid] not in noise:
                        useful[arm].add((fid, version))
            trace.append(row)
        # Both parallel searches take their snapshot before either result is acknowledged.
        if context is not None:
            for arm in ARMS:
                seen[arm][context].update(acknowledged[arm])
        return trace[-1]

    def expect(row, arm, *facts, state='results'):
        actual = row[arm]
        assert (set(actual['facts']), actual['state']) == (set(facts), state), row

    amber, cobalt = 'beaconroute ambergate', 'beaconroute cobaltgate'
    all_words = ('-all-words',)
    first = lookup('first', amber, all_words)
    for arm in ARMS:
        expect(first, arm, 'A@1', 'B@1')
    exact = lookup('exact retry', amber, all_words)
    expect(exact, 'backfill', state='exhausted')
    para = lookup('paraphrase', cobalt, all_words)
    expect(para, 'baseline', 'B@1', 'decoy@1')
    expect(para, 'drop_only', 'decoy@1')
    expect(para, 'backfill', 'decoy@1', 'D@1')
    expect(lookup('same paraphrase again', cobalt, all_words), 'backfill', 'C@1')
    strong = 'marblecore irisgate zephyrpad'
    assert set(labels(search(strong, WINDOW, ('-min-score', '0'))['facts'])) == {'strong@1', 'weak@1'}
    expect(lookup('strong match', strong), 'backfill', 'strong@1')
    expect(lookup('weak tail rejected', strong), 'backfill', state='exhausted')
    seed = lookup('default scope', 'scopegate')
    expect(seed, 'backfill', 'local@1')
    exhausted = lookup('do not widen on suppression', 'scopegate')
    expect(exhausted, 'backfill', state='exhausted')
    assert not exhausted['widened'], exhausted
    expect(lookup('explicit all scopes', 'scopegate', ('-in', 'all')), 'backfill', 'foreign@1')
    widened = lookup('normal widening', 'foreignmarker', context='turn-2')
    assert widened['widened'], widened
    expect(widened, 'backfill', 'foreign@1')
    expect(lookup('no match', 'neverindexedword'), 'backfill', state='no_match')
    expect(lookup('before correction', 'revisionglyph'), 'backfill', 'version@1')
    corrected = 'Revisionglyph: use the silver badge.'
    cli('correct', '-expected-version', '1', changed, '--', corrected)
    expect(lookup('after correction', 'revisionglyph'), 'backfill', 'version@2')
    assert search('revisionglyph', LIMIT, ())['facts'][0]['content'] == corrected
    expect(lookup('deliberate reread', 'revisionglyph', reread=True), 'backfill', 'version@2')
    cli('retire', '-expected-version', '2', '-reason', 'Synthetic case complete.', changed)
    expect(lookup('after retirement', 'revisionglyph'), 'backfill', state='no_match')
    expect(lookup('lost result', 'receiptglyph', deliver=False), 'backfill', 'receipt@1')
    expect(lookup('retry after loss', 'receiptglyph'), 'backfill', 'receipt@1')
    expect(lookup('same batch snapshot', 'parallelglyph', batch=2), 'backfill', 'parallel@1')
    assert trace[-2]['backfill'] == trace[-1]['backfill']
    expect(lookup('after batch delivery', 'parallelglyph'), 'backfill', state='exhausted')
    expect(lookup('new generation', strong, context='turn-1-generation-2'), 'backfill', 'strong@1')
    expect(lookup('other branch', strong, context='branch-2'), 'backfill', 'strong@1')
    for _ in range(2):
        expect(lookup('no context token', 'plainsearchglyph', context=None), 'backfill', 'stateless@1')
    lookup('window first page', 'windowglyph', cap=4)
    lookup('window second page', 'windowglyph', cap=4)
    expect(lookup('bounded window is not exhaustion', 'windowglyph', cap=4), 'backfill', state='window_limited')
    tail = lookup('wider window', 'windowglyph')
    assert len(tail['wide']) == 6 and len(tail['backfill']['facts']) == 2, tail
    expect(lookup('known complete window', 'windowglyph'), 'backfill', state='exhausted')

    # Alternate order after warming both widths; this times subprocess + SQLite + stdout, not an in-engine candidate.
    samples = {n: [] for n in (LIMIT, WINDOW)}
    for i in range(20):
        for n in ((LIMIT, WINDOW) if i % 2 == 0 else (WINDOW, LIMIT)):
            start = perf_counter()
            search('windowglyph', n, ())
            samples[n].append((perf_counter() - start) * 1000)
    for arm in ARMS:
        counts[arm]['unique_useful_versions'] = len(useful[arm])
        assert sum(counts[arm][status] for status in ('results', 'no_match', 'exhausted', 'window_limited',
                                                      'no_unseen_in_top_n')) == len(trace)
    return {'version': cli('version').strip(), 'facts_seeded': len(identities), 'steps': trace, 'counts': counts,
            'timing_ms': {n: {'samples': len(values), 'median': round(median(values), 3)} for n, values in samples.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    parser.add_argument('--scratch', type=Path, required=True, help='Existing directory for temporary synthetic bases')
    args = parser.parse_args()
    binary = args.binary.resolve(strict=True)
    with TemporaryDirectory(prefix='search-novelty-', dir=args.scratch.resolve(strict=True)) as tmp:
        result = {backend: replay(binary, Path(tmp) / backend, backend) for backend in ('sqlite', 'text')}
    assert result['sqlite']['counts'] == result['text']['counts'], 'local formats differ in aggregate replay counts'
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
