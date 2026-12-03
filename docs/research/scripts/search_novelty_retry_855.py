"""#855 diagnostic: force the same searches before a real model's final response."""
import argparse
import json
from pathlib import Path
import random
import runpy
from tempfile import TemporaryDirectory


CASES = [
    ('useful_tail', 'What is the spare actuator label for beaconroute cobaltgate? Reply with only the label.', 'INDIGO', (
        'Beaconroute ambergate cobaltgate: apply the shared check.',
        'Beaconroute cobaltgate: cafeteria hours for that site are discussed in the welcome handbook.',
        'Beaconroute cobaltgate: the spare actuator label is INDIGO and is logged on the pad by the right door.'),
     ('beaconroute cobaltgate', 'beaconroute cobaltgate')),
    ('retain_previous', 'What is the standard glassray packing code? Reply with only the code.', 'HEATHER', (
        'Glassray standard packing code: HEATHER.', 'Orchard weather reports use an ivory notice.'),
     ('glassray', 'glassray')),
]


def compare(broker, binary, root, live, output):
    for name, question, expected, facts, queries in CASES:
        order = ['baseline', 'backfill']
        random.Random(855 + len(name)).shuffle(order)
        pair = {}
        for arm in order:
            sequence = iter(queries)
            turn = 0

            def request(body):
                nonlocal turn
                turn += 1
                if turn == 3:
                    return (broker['api']({**body, 'tool_choice': 'none'}) if live else
                            {'model': 'scripted', 'choices': [{'finish_reason': 'stop', 'message': {'content': expected}}]})
                return {'model': 'scripted', 'choices': [{'finish_reason': 'tool_calls', 'message': {
                    'tool_calls': [{'type': 'function', 'id': f'fixture{turn}', 'function': {
                        'name': 'search_memory', 'arguments': json.dumps({'query': next(sequence)})}}]}}]}

            r = broker['episode'](binary, root / f'{name}-{arm}', (name, question, expected, facts), arm, request)
            pair[arm] = r
            if output is not None:
                output.write(json.dumps(r) + '\n')
                output.flush()
        baseline, backfill = (pair[k]['searches'] for k in ('baseline', 'backfill'))
        assert len(baseline) == len(backfill) == 2, pair
        assert baseline[0]['result'] == backfill[0]['result'] and baseline[0]['labels'] == backfill[0]['labels']
        assert baseline[1]['labels'] == baseline[0]['labels'], baseline
        tail = backfill[1]
        if name == 'useful_tail':
            assert 3 not in baseline[0]['labels'] and tail['labels'] == [3], pair
        else:
            assert tail['result'] == {'status': 'exhausted', 'facts': []}, pair
        print(json.dumps({arm: {'case': name, 'answers': p['answer'], 'status': p['status'],
                               'correct': p['correct'] if live else None, 'labels': [x['labels'] for x in p['searches']],
                               'usage': p['usage'][-1], 'models': [m for m in p['models'] if m != 'scripted']}
                          for arm, p in pair.items()}), flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('binary', type=Path)
    p.add_argument('--scratch', required=True, type=Path)
    p.add_argument('--live', type=Path, help='Opt in to the four final inference calls and save full JSONL')
    a = p.parse_args()
    broker = runpy.run_path(str(Path(__file__).with_name('search_novelty_model_855.py')))
    binary = str(a.binary.resolve(strict=True))
    with TemporaryDirectory(prefix='retry-855-', dir=a.scratch.resolve(strict=True)) as tmp:
        root = Path(tmp)
        (root / 'offline').mkdir()
        compare(broker, binary, root / 'offline', False, None)
        if a.live:
            (root / 'live').mkdir()
            with a.live.open('x', encoding='utf-8') as output:
                compare(broker, binary, root / 'live', True, output)
