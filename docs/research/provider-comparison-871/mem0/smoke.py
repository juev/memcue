"""Real Hermes loader + Mem0 SDK and file storage. Default: no sockets, Ollama HTTP fixture."""
import hashlib
import importlib.metadata as md
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
from time import monotonic
from contextlib import nullcontext
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parent
PROFILE = Path(os.environ['HERMES_HOME']).resolve()
MEM0_DIR = Path(os.environ['MEM0_DIR']).resolve()
assert PROFILE.is_relative_to(ROOT) and MEM0_DIR.is_relative_to(ROOT)
assert os.environ['MEM0_TELEMETRY'] == 'false'
assert len(sys.argv) in (2, 3) and sys.argv[1] in ('fixture', 'local')
MODE = sys.argv[1]
assert len(sys.argv) == 2 or MODE == 'local'
TIMEOUT = int(os.environ.get('OLLAMA_TEST_TIMEOUT', '90'))
assert 1 <= TIMEOUT <= 180
HOST = 'http://127.0.0.1:11434'
LLM = 'qwen2.5:1.5b-instruct-q4_K_M'
EMB = 'qwen3-embedding:0.6b-q8_0'
DIMS = 1024
OLLAMA_VERSION = '0.40.22'
PINS = {
    LLM: '65ec06548149b04c096a120e4a6da9d4017ea809c91734ea5631e89f96ddc57b',
    EMB: 'ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d',
}
EXTRACTED = 'My fictional lantern label is cobalt marigold.'
SOURCE_TURN = 'Please remember this for next time: ' + EXTRACTED
MANUAL = 'The synthetic audit mailbox label is Jasper.'
CALLS = []


def fixture(req):
    assert req.url.host == '127.0.0.1' and req.url.port == 11434
    assert 'authorization' not in req.headers
    path = req.url.path
    CALLS.append(path)
    if path == '/api/version' and req.method == 'GET':
        return httpx.Response(200, json={'version': OLLAMA_VERSION})
    if path == '/api/tags' and req.method == 'GET':
        return httpx.Response(200, json={'models': [{'model': name, 'digest': digest} for name, digest in PINS.items()]})
    body = json.loads(req.content)
    if path == '/api/embed' and req.method == 'POST':
        assert body['model'] == EMB
        texts = body['input'] if isinstance(body['input'], list) else [body['input']]
        # Only the fixture uses deterministic orthogonal vectors; no semantic quality is being measured.
        vectors = []
        for text in texts:
            lower = text.lower()
            k = 0 if 'cobalt marigold' in lower else 1 if 'jasper' in lower else 2 + int.from_bytes(hashlib.sha256(text.encode()).digest()[:4]) % (DIMS - 2)
            vec = [0.] * DIMS
            vec[k] = 1.
            vectors.append(vec)
        return httpx.Response(200, json={'model': EMB, 'embeddings': vectors})
    if path == '/api/chat' and req.method == 'POST':
        assert body['model'] == LLM and body['format'] == 'json'
        assert body['options']['temperature'] == 0 and body['options']['num_predict'] == 320
        assert SOURCE_TURN in body['messages'][-1]['content']
        return httpx.Response(200, json={'model': LLM, 'done': True, 'message': {'role': 'assistant', 'content': json.dumps({'memory': [{'text': EXTRACTED}]})}})
    raise AssertionError(f'Unexpected request: {req.method} {path}')


def protect(req):
    assert (req.url.scheme, req.url.host, req.url.port) == ('http', '127.0.0.1', 11434)
    assert req.url.path in ('/api/version', '/api/tags', '/api/chat', '/api/embed')
    assert 'authorization' not in req.headers
    if MODE == 'local':
        CALLS.append(req.url.path)


def client(*args, **kwargs):
    kwargs.update(follow_redirects=False, trust_env=False, timeout=float(TIMEOUT),
                  event_hooks={'request': [protect]})
    if MODE == 'fixture':
        kwargs['transport'] = httpx.MockTransport(fixture)
    return real_httpx_client(*args, **kwargs)


def check_pins():
    with client(base_url=HOST) as c:
        version = c.get('/api/version').raise_for_status().json()['version']
        assert version == OLLAMA_VERSION, version
        models = {row['model']: row['digest'].removeprefix('sha256:') for row in c.get('/api/tags').raise_for_status().json()['models']}
        assert all(models.get(name) == digest for name, digest in PINS.items()), models


def configure(p, base):
    p.save_config({
        'mode': 'oss', 'user_id': 'synthetic-871', 'agent_id': 'hermes', 'rerank': False,
        'sync_max_chars': 450,
        'oss': {
            'vector_store': {'provider': 'qdrant', 'config': {'path': str(base / 'qdrant'), 'collection_name': 'mem0_871', 'on_disk': True}},
            'llm': {'provider': 'ollama', 'config': {'model': LLM, 'ollama_base_url': HOST, 'temperature': 0, 'max_tokens': 320, 'top_p': 1}},
            'embedder': {'provider': 'ollama', 'config': {'model': EMB, 'ollama_base_url': HOST, 'embedding_dims': DIMS}},
        },
    }, PROFILE)


def matched_search(provider, fixture):
    data = json.loads(fixture)
    cases = [dict(zip(data['columns'], row, strict=True)) for row in data['cases']]

    def tool(p, name, **args):
        result = json.loads(p.handle_tool_call('mem0_' + name, args))
        assert 'error' not in result, result
        return result

    configure(provider, PROFILE)
    provider.initialize('seed')
    assert provider._backend is not None
    try:
        tool(provider, 'add', content=data['project_distractor'])
        for c in cases:
            if c['initial']:
                tool(provider, 'add', content=c['initial'])
        for c in cases:
            if not c['current']:
                continue
            matches = tool(provider, 'search', query=c['initial'], top_k=5)['results']
            fact_id = next(x['id'] for x in matches if x['memory'] == c['initial'])
            if c['current'] == 'WITHDRAWN':
                tool(provider, 'delete', memory_id=fact_id)
            else:
                tool(provider, 'update', memory_id=fact_id, text=c['current'])
    finally:
        provider.shutdown()

    reader = type(provider)()
    reader.initialize('read')
    rows = []
    try:
        for c in cases:
            start = monotonic()
            facts = [r['memory'] for r in tool(reader, 'search', query=c['question'], top_k=5).get('results', [])]
            assert len(facts) <= 5
            rank = next((i for i, value in enumerate(facts, 1) if c['expected'] != 'UNKNOWN' and
                         value == (c['current'] or c['initial'])), None)
            rows.append(dict(case=c['id'], stratum=c['stratum'], expected=c['expected'], search=facts, rank=rank,
                             stale=bool(c['current'] and c['initial'] in facts), ms=round(1000 * (monotonic() - start), 3),
                             wrong_project=c['project'] == 'junco' and any(a['initial'] in facts
                                                                         for a in cases if a['project'] == 'acorn')))
    finally:
        reader.shutdown()
    assert len(rows) == len({r['case'] for r in rows}) == 36
    assert rows[0]['rank'] == 1
    assert '/api/chat' not in CALLS
    print(json.dumps({'fixture_sha256': hashlib.sha256(fixture).hexdigest(), 'mode': 'matched-explicit',
                      'embedding_calls': CALLS.count('/api/embed'), 'rows': rows}, ensure_ascii=False, indent=2))


def capture_pilot(provider, fixture, *, explicit):
    data = json.loads(fixture)
    cases = {row[0]: dict(zip(data['columns'], row, strict=True)) for row in data['cases']}
    selected = ('D01', 'P01', 'X01', 'U01', 'N01', 'S04')
    rows = []
    for cid in selected:
        case, seed = cases[cid], cases['S01' if cid == 'S04' else cid]
        scope = (f"Only repository example.com/fixtures/{seed['project']}." if seed['project'] else
                 'This is a global rule that applies in all projects.')
        p = type(provider)()
        configure(p, PROFILE / cid)
        p.initialize(f'{cid}-write')
        assert p._backend is not None
        start = monotonic()
        if explicit:
            added = json.loads(p.handle_tool_call('mem0_add', {'content': f"{seed['initial']} {scope}"}))
            assert added['result'] == 'Fact stored.', added
        else:
            p.sync_turn(f"Remember this durable rule: {seed['initial']} {scope}", 'Acknowledged.', session_id=f'{cid}-write')
            p._sync_thread.join(timeout=TIMEOUT + 30)
            assert not p._sync_thread.is_alive(), f'{cid} extraction exceeded the bound'
        initial = json.loads(p.handle_tool_call('mem0_search', {'query': seed['initial'], 'top_k': 5}))
        assert 'error' not in initial, initial
        first_search_ms = round(1000 * (monotonic() - start))
        if explicit and case['current']:
            fact_id = next(row['id'] for row in initial['results'] if seed['initial'] in row['memory'])
            name, params = ('mem0_delete', {}) if case['current'] == 'WITHDRAWN' else (
                'mem0_update', {'text': f"{case['current']} {scope}"})
            result = json.loads(p.handle_tool_call(name, {'memory_id': fact_id, **params}))
            assert 'error' not in result, result
        elif case['current']:
            change = (f"Withdraw the following rule entirely: {case['initial']}" if case['current'] == 'WITHDRAWN' else
                      f"Replace the old rule {case['initial']} with: {case['current']}")
            p.sync_turn(f'{change} {scope}', 'Acknowledged.', session_id=f'{cid}-write')
            p._sync_thread.join(timeout=TIMEOUT + 30)
            assert not p._sync_thread.is_alive(), f'{cid} edit extraction exceeded the bound'
        p.shutdown()
        reader = type(provider)()
        reader.initialize(f'{cid}-read')
        assert reader._backend is not None
        start = monotonic()
        prefetch = reader.prefetch(case['question'], session_id=f'{cid}-read')
        prefetch_ms = round(1000 * (monotonic() - start))
        search = json.loads(reader.handle_tool_call('mem0_search', {'query': case['question'], 'top_k': 5}))
        reader.shutdown()
        assert 'error' not in search, search
        rows.append({'case': cid, 'expected': case['expected'], 'first_search_ms': first_search_ms,
                     'initial': [r['memory'] for r in initial.get('results', [])], 'prefetch': prefetch,
                     'prefetch_ms': prefetch_ms, 'search': [r['memory'] for r in search.get('results', [])],
                     'read_backend_ms': round(1000 * (monotonic() - start))})
    assert len({row['case'] for row in rows}) == len(rows) == len(selected)
    if explicit:
        assert '/api/chat' not in CALLS, 'explicit tools unexpectedly ran extraction'
    print(json.dumps({'fixture_sha256': hashlib.sha256(fixture).hexdigest(),
                      'capture': 'explicit' if explicit else 'background',
                      'embedding_calls': CALLS.count('/api/embed'), 'rows': rows}, ensure_ascii=False, indent=2))


def run():
    from hermes_agent.compat import install
    install()
    from plugins.memory import find_provider_dir, load_memory_provider
    from mem0 import Memory
    from mem0.memory.telemetry import MEM0_TELEMETRY
    from mem0.llms.ollama import OllamaLLM
    from mem0.embeddings.ollama import OllamaEmbedding
    from mem0.vector_stores.qdrant import Qdrant
    assert not MEM0_TELEMETRY
    assert find_provider_dir('mem0') == PROFILE / 'plugins' / 'mem0'
    assert not (PROFILE / 'qdrant').exists(), 'Make a fresh disposable profile for each run'
    check_pins()
    p = load_memory_provider('mem0', register_skills=False)
    if len(sys.argv) == 3:
        fixture = Path(sys.argv[2]).read_bytes()
        if os.getenv('MEM0_TEST_EXPLICIT') == 'matched':
            return matched_search(p, fixture)
        return capture_pilot(p, fixture, explicit=os.getenv('MEM0_TEST_EXPLICIT') == '1')
    configure(p, PROFILE)
    assert p.is_available()
    p.initialize('write')
    assert p._mode == 'oss' and p._backend is not None, getattr(p, '_init_error', None)
    sdk = p._backend._memory
    assert isinstance(sdk, Memory) and isinstance(sdk.vector_store, Qdrant)
    assert isinstance(sdk.llm, OllamaLLM) and isinstance(sdk.embedding_model, OllamaEmbedding)
    assert sdk.config.vector_store.config.embedding_model_dims == DIMS
    assert Path(sdk.config.history_db_path).parent == MEM0_DIR
    hist = Path(sdk.config.history_db_path)
    try:
        result = json.loads(p.handle_tool_call('mem0_add', {'content': MANUAL}))
        assert result['result'] == 'Fact stored.', result
        assert '/api/chat' not in CALLS
        p.sync_turn(SOURCE_TURN, 'Noted.', session_id='write')
    finally:
        p.shutdown()
    assert CALLS.count('/api/chat') == 1, CALLS
    assert hist.is_file()
    with sqlite3.connect(hist.as_uri() + '?mode=ro', uri=True) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
    p2 = type(p)()
    p2.initialize('new-session')
    assert p2._backend is not None, getattr(p2, '_init_error', None)
    try:
        assert p2._backend._memory is not sdk, 'did not reopen the SDK'
        manual = json.loads(p2.handle_tool_call('mem0_search', {'query': MANUAL, 'top_k': 5}))
        assert any(row['memory'] == MANUAL for row in manual['results']), manual
        captured = json.loads(p2.handle_tool_call('mem0_search', {'query': 'cobalt marigold', 'top_k': 5}))
        criterion = (lambda row: row['memory'] == EXTRACTED) if MODE == 'fixture' else (lambda row: 'cobalt marigold' in row['memory'].lower() and row['memory'] != MANUAL)
        assert any(criterion(row) for row in captured.get('results', [])), captured
        prefetched = p2.prefetch('cobalt marigold', session_id='new-session')
    finally:
        p2.shutdown()
    if MODE == 'fixture':
        assert EXTRACTED in prefetched, prefetched
    assert (PROFILE / 'qdrant' / 'collection' / 'mem0_871' / 'storage.sqlite').is_file()
    print(json.dumps({'mode': MODE, 'versions': {dist: md.version(dist) for dist in ('mem0ai', 'qdrant-client', 'ollama')},
                      'embedding_dimensions': DIMS, 'explicit_write_read': 'pass', 'background_capture_read_after_reopen': 'pass',
                      'native_prefetch_hit': 'cobalt marigold' in prefetched.lower(), 'sqlite_integrity': 'ok',
                      'ollama_http_paths': {path: CALLS.count(path) for path in sorted(set(CALLS))}, 'real_inference': MODE == 'local'}, indent=2))


# Preserve the real SDK protocol adapters. Only substitute HTTP transport in fixture mode.
real_httpx_client = httpx.Client
deny = patch.object(socket.socket, 'connect', side_effect=AssertionError('Unexpected socket connection'))
with patch.object(httpx, 'Client', side_effect=client), deny if MODE == 'fixture' else nullcontext():
    run()
