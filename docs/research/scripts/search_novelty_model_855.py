"""Paired synthetic search-only model tool-loop for #855. No host tools or private inputs."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import random
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.error import HTTPError


URL = 'https://routerai.ru/api/v1/chat/completions'
MODEL = 'openai/gpt-4.1-mini'
POLICY = ('Use search_memory for facts. Search at least once. You may reformulate or repeat as needed. '
          'An exhausted result means matches exist but were already delivered in this turn; '
          'no_match means there were no matches for that query. Answer exactly the requested code or codes, '
          'separated by spaces, or UNKNOWN if you cannot establish all of them. Never guess.')
TOOLS = [{'type': 'function', 'function': {'name': 'search_memory', 'description': 'Find matching stored facts.',
          'parameters': {'type': 'object', 'properties': {'query': {'type': 'string'}},
                         'required': ['query'], 'additionalProperties': False}}}]
CASES = [
    ('two_codes', 'For limberseal intake and release, what are the two codes, in that order?', 'FENNEL TOPAZ', (
        'Limberseal intake code: FENNEL.', 'Limberseal release code: TOPAZ.',
        'There is a limberseal intake and release briefing before every change.',
        'The limberseal intake and release briefing uses the west classroom.')),
    ('paraphrase', 'What is the silver crate authorization code in the wrenlock workflow?', 'JASPER', (
        'Wrenlock silver crate authorization is recorded by the intake clerk.',
        'Wrenlock silver crate authorization does not require the loading map.',
        'For wrenlock, the release passphrase for the metal shipping box is JASPER.')),
    ('misleading', 'What is the current emberdock pickup code, not the retired one?', 'WILLOW', (
        'Emberdock pickup code MARBLE was retired; do not use it now.',
        'The emberdock pickup code is not on the service desk calendar.',
        'Current collection credential for emberdock: WILLOW.')),
    ('no_match', 'What is the exact rack code for the fogwheel?', 'UNKNOWN', (
        'Harbor fixture inspection uses a yellow scarf.', 'Meadow fixture loading is handled at the orchard.')),
    ('exhausted', 'What is the emergency override code for the copperloom? Do not use the normal shipping code.', 'UNKNOWN', (
        'Copperloom normal shipping code: CORAL. This is not an emergency override.',)),
    ('easy', 'What is the standard glassray packing code?', 'HEATHER', (
        'Glassray standard packing code: HEATHER.', 'Orchard weather reports use an ivory notice.')),
]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api(body):
    key = os.environ['ROUTERAI_API_KEY']
    req = Request(URL, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json',
                  'Authorization': 'Bearer ' + key})
    try:
        with build_opener(NoRedirect()).open(req, timeout=25) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ValueError(f'provider HTTP {exc.code}') from None


def episode(binary, root, case, arm, request):
    name, prompt, expected, facts = case
    root.mkdir()
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(root), 'TMPDIR': str(root), 'MEMCUE_FACTS': str(root / 'fixture.db'),
           'MEMCUE_STATE_DIR': str(root / 'state'), 'MEMCUE_HOST': 'fixture', 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_GLOBAL': '/dev/null', 'CLAUDE_CONFIG_DIR': str(root / 'claude')}

    def cli(*args):
        return subprocess.check_output([binary, *args], text=True, env=env, cwd=root, timeout=10, stderr=subprocess.PIPE)

    keys = {}
    for n, fact in enumerate(facts, 1):
        fid = cli('add', '-kind', 'decision', '-scope', 'global', '--', fact).split()[0]
        keys[fid] = n
    assert len(keys) == len(facts)
    seen = set()
    messages = [{'role': 'system', 'content': POLICY}, {'role': 'user', 'content': prompt}]
    usage, calls, bound, count = [], [], set(), 0

    def result(status, answer=None):
        return {'case': name, 'arm': arm, 'status': status, 'answer': answer, 'expected': expected,
                'correct': answer == expected if status == 'complete' else None, 'requests': count,
                'searches': calls, 'usage': usage, 'models': sorted(bound)}

    try:
        for _ in range(6):
            body = {'model': MODEL, 'messages': messages, 'tools': TOOLS, 'parallel_tool_calls': False,
                    'max_tokens': 192, 'temperature': 0}
            assert len(json.dumps(body).encode()) <= 16000
            count += 1
            reply = request(body)
            bound.add(reply['model'])
            vals = reply.get('usage') or {}
            usage.append({k: vals.get(k) if type(vals.get(k)) is int and vals[k] >= 0 else None
                          for k in ('prompt_tokens', 'completion_tokens')})
            choice, = reply['choices']
            msg = choice['message']
            if choice['finish_reason'] == 'stop' and not msg.get('tool_calls') and isinstance(msg.get('content'), str):
                answer = msg['content'].strip().upper()
                return result('complete' if calls else 'no_search', answer)
            if choice['finish_reason'] != 'tool_calls' or len(msg.get('tool_calls') or []) != 1:
                return result('invalid_or_incomplete_response')
            if len(calls) == 5:
                return result('search_budget_exceeded')
            call = msg['tool_calls'][0]
            args = json.loads(call['function']['arguments'])
            if (call.get('type') != 'function' or not isinstance(call.get('id'), str) or not call['id']
                    or call['function']['name'] != 'search_memory' or not isinstance(args, dict) or set(args) != {'query'}
                    or not isinstance(args['query'], str) or not 1 <= len(args['query'].strip()) <= 160):
                return result('refused_tool_arguments')
            query = args['query'].strip()
            native = [json.loads(cli('search', '-json', '-n', str(n), '--', query))['facts'] for n in (2, 8)]
            assert native[0] == native[1][:2]
            assert all(type(f['version']) is int and f['version'] > 0 and f['id'] in keys for f in native[1])
            matches = native[0] if arm == 'baseline' else native[1]
            selected = matches[:2] if arm == 'baseline' else [f for f in matches if (f['id'], f['version']) not in seen][:2]
            names = [(keys[f['id']], f['version']) for f in selected]

            # Stable synthetic labels make paired payloads identical until selection actually differs.
            text = {'facts': [f['content'] for f in selected], 'status': ('results' if selected else
                    'no_match' if not matches else 'window_limited' if len(matches) == 8 else 'exhausted')}
            calls.append({'query': query, 'result': text, 'labels': [a for a,_ in names],
                          'repeats': sum((f['id'], f['version']) in seen for f in selected)})
            messages.extend([{'role': 'assistant', 'content': msg.get('content'), 'tool_calls': [call]},
                             {'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(text)}])
            seen.update((f['id'], f['version']) for f in selected)
        return result('request_budget_exceeded')
    except (AssertionError, KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        return result(str(exc) if re.fullmatch(r'provider HTTP \d+', str(exc)) else type(exc).__name__)


def synthetic_round_trip(binary, scratch):
    messages = [{'message': {'tool_calls': [{'type': 'function', 'id': 'fixture', 'function': {
                'name': 'search_memory', 'arguments': '{"query":"glassray"}'}}]}, 'finish_reason': 'tool_calls'},
                {'message': {'content': 'HEATHER'}, 'finish_reason': 'stop'}]

    def fixed(body):
        assert 'search_memory' == body['tools'][0]['function']['name']
        if len(messages) == 1:
            delivered = json.loads(body['messages'][-1]['content'])
            assert delivered == {'facts': ['Glassray standard packing code: HEATHER.'], 'status': 'results'}
        return {'model': 'scripted', 'choices': [messages.pop(0)]}
    r = episode(binary, scratch / 'offline', CASES[-1], 'backfill', fixed)
    assert r['correct'] is True and r['requests'] == 2 and len(r['searches']) == 1, r
    for failure, reply in [('refused_tool_arguments', {'finish_reason': 'tool_calls', 'message': {
                            'tool_calls': [{'type': 'function', 'id': 'foreign', 'function': {
                                'name': 'not_allowed', 'arguments': '{"query":"glassray"}'}}]}}),
                           ('no_search', {'finish_reason': 'stop', 'message': {'content': 'HEATHER'}})]:
        r = episode(binary, scratch / failure, CASES[-1], 'backfill',
                    lambda _: {'model': 'scripted', 'choices': [reply]})
        assert r['status'] == failure and r['correct'] is None and not r['searches'], r


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('binary', type=Path)
    p.add_argument('--scratch', type=Path, required=True)
    p.add_argument('--live', type=Path, help='Opt in to inference; write JSONL to this new file')
    args = p.parse_args()
    binary = str(args.binary.resolve(strict=True))
    with TemporaryDirectory(prefix='model-855-', dir=args.scratch.resolve(strict=True)) as tmp:
        root = Path(tmp)
        synthetic_round_trip(binary, root)
        if args.live is None:
            print('offline search → real CLI → model-visible envelope control passed')
            return
        rng = random.Random(855)
        counts = Counter()
        with args.live.open('x', encoding='utf-8') as out:
            for case in CASES:
                arms = ['baseline', 'backfill']
                rng.shuffle(arms)
                for arm in arms:
                    r = episode(binary, root / f'{case[0]}-{arm}', case, arm, api)
                    out.write(json.dumps(r) + '\n')
                    out.flush()
                    counts[r['status']] += 1
                    print(case[0], arm, r['status'], r['correct'], r['requests'], len(r['searches']), flush=True)
        assert sum(counts.values()) == 2 * len(CASES)


if __name__ == '__main__':
    main()
