"""Capture actual tool-result delivery on loopback. Scripted endpoint, not a model or a rollout."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


BODY = 'Deliveryglyph: verify the violet envelope before sorting the crate.'
QUERY = 'deliveryglyph'
HOSTS = ('hermes', 'claude')


def hermes_client(root, repo, url, binary, core, compact):
    sys.path.insert(0, core)
    shutil.copytree(repo / 'plugins/hermes/memcue', root / 'plugins/memcue')
    (root / 'config.yaml').write_text('memory:\n  provider: memcue\n  memory_enabled: false\n'
                                     '  user_profile_enabled: false\n  memcue:\n    dream: false\n'
                                     f'    binary: {json.dumps(binary)}\n    facts: {json.dumps(os.environ["MEMCUE_FACTS"])}\n')
    from hermes_cli.plugins import get_plugin_manager
    from run_agent import AIAgent
    get_plugin_manager().discover_and_load(force=True)
    agent = AIAgent(provider='custom', api_mode='chat_completions', base_url=url + '/v1', api_key='fixture',
                    model='gpt-4.1-mini', enabled_toolsets=['memory'], max_iterations=5, cwd=str(root),
                    skip_context_files=True, skip_background_review=True, quiet_mode=True)
    try:
        tools = {f['function']['name'] for f in getattr(agent, 'tools') if f.get('type') == 'function'}
        assert 'memcue_search' in tools and tools <= {
            'memory', 'memcue_search', 'memcue_add', 'memcue_retire', 'memcue_correct'}, tools
        result = agent.run_conversation('Run the delivery fixture.')
        assert result.get('final_response') == 'fixture complete', result.keys()
        history = []
        if compact:
            from agent.conversation_compression_manual import CompressRequest, compress_now
            from agent.conversation_compression import finalize_context_engine_compression_notification
            from unittest.mock import patch
            history = [m for m in result['messages'] if m['role'] != 'system']
            for i in range(24):
                padding = f'Fixture turn {i}: ' + ('Synthetic shipping fixture, no real information. ' * 32)
                history.extend([{'role': 'user', 'content': padding}, {'role': 'assistant', 'content': 'Noted.'}])
            assert any(m['role'] == 'tool' and BODY in m['content'] for m in history)
            with patch.object(getattr(agent, 'context_compressor'), '_generate_summary',
                              return_value='Summary: the synthetic shipping fixture was inspected.') as summarize:
                outcome = compress_now(agent, history, CompressRequest())
            assert outcome.committed and summarize.call_count == 1, (outcome.status, outcome.summary, summarize.call_count)
            finalize_context_engine_compression_notification(agent, committed=True)
            history = outcome.after_messages
        replaced = agent.run_conversation('Run with replaced history.', conversation_history=history)
        assert replaced.get('final_response') == 'fixture complete', replaced.keys()
    finally:
        agent.close()


def probe(host, parent, binary, executable, core, resume=False, compact=False):
    with TemporaryDirectory(prefix='wire-855-', dir=parent) as tmp:
        root = Path(tmp)
        repo = Path(__file__).resolve().parents[3]
        env = dict(PATH='/usr/bin:/bin', HOME=tmp, TMPDIR=tmp, HERMES_HOME=tmp,
                   XDG_CONFIG_HOME=tmp + '/config', XDG_STATE_HOME=tmp + '/state', XDG_CACHE_HOME=tmp + '/cache',
                   CLAUDE_CONFIG_DIR=tmp + '/claude', MEMCUE_FACTS=tmp + '/facts.db', MEMCUE_STATE_DIR=tmp + '/memcue',
                   MEMCUE_DREAM_BACKGROUND='0', MEMCUE_AUTO_INSTALL='0', GIT_CONFIG_GLOBAL='/dev/null',
                   GIT_CONFIG_NOSYSTEM='1', CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1')
        result = subprocess.run([binary, 'add', '-kind', 'decision', '-scope', 'global', '--', BODY],
                                cwd=root, env=env, capture_output=True, text=True, check=True, timeout=10)
        fid = result.stdout.split()[0]
        launcher = root / 'search-fixture'
        launcher.write_text(f'#!/usr/bin/python3\nimport subprocess, sys\n'
                            'import os\nfrom pathlib import Path\n'
                            'with Path("launcher-context.txt").open("a") as f:\n'
                            ' f.write(os.environ.get("FIXTURE_SEARCH_CONTEXT", "missing")+"\\n")\n'
                            f'out = subprocess.check_output([{binary!r}, "search", "-json", "--", {QUERY!r}])\n'
                            'sys.stdout.buffer.write(out if sys.argv[1] == "full" else out[:32])\n')
        launcher.chmod(0o700)
        commands = ['./search-fixture full', './search-fixture short']
        # shortcut: only fixed fixture calls against loopback; never forward a native client's request to a model.
        requests = []
        errors = []

        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def reply(self, value):
                payload = json.dumps(value).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_POST(self):
                try:
                    data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                    if self.path.split('?')[0].endswith('/count_tokens'):
                        return self.reply({'input_tokens': 32})
                    if host == 'hermes' and self.path == '/api/show':
                        return self.reply({'model_info': {}})
                    expected = '/v1/chat/completions' if host == 'hermes' else '/v1/messages'
                    assert self.path.split('?')[0] == expected, self.path
                    i = len(requests)
                    requests.append(data)
                    assert i < (4 if host == 'hermes' or resume else 3), 'extra generation request'
                    call = f'toolu_fixture_{i}'
                    if host == 'hermes':
                        msg = {'role': 'assistant', 'content': 'fixture complete' if i >= 2 else None}
                        if i < 2:
                            msg['tool_calls'] = [{'type': 'function', 'id': call, 'function': {
                                'name': 'memcue_search', 'arguments': json.dumps({'query': QUERY if i == 0 else QUERY + ' envelope'})}}]
                        stop = 'stop' if i >= 2 else 'tool_calls'
                        usage = {'prompt_tokens': 32, 'completion_tokens': 10, 'total_tokens': 42}
                        meta = {'id': f'chatcmpl-{i}', 'created': 1, 'model': 'gpt-4.1-mini'}
                        if not data.get('stream'):
                            return self.reply({**meta, 'object': 'chat.completion', 'choices': [
                                {'index': 0, 'message': msg, 'finish_reason': stop}], 'usage': usage})
                        for t in msg.get('tool_calls', []):
                            t['index'] = 0
                        self.send_response(200)
                        self.send_header('Content-Type', 'text/event-stream')
                        self.end_headers()
                        for delta, reason in ((msg, None), ({}, stop)):
                            part = {**meta, 'object': 'chat.completion.chunk', 'usage': usage,
                                    'choices': [{'index': 0, 'delta': delta, 'finish_reason': reason}]}
                            self.wfile.write(f'data: {json.dumps(part)}\n\n'.encode())
                        self.wfile.write(b'data: [DONE]\n\n')
                        return
                    msg = {'id': f'msg_fixture_{i}', 'type': 'message', 'role': 'assistant', 'model': data['model'],
                           'content': [], 'stop_reason': None, 'stop_sequence': None,
                           'usage': {'input_tokens': 32, 'output_tokens': 10}}
                    block = ({'type': 'text', 'text': 'fixture complete'} if i >= 2 else
                             {'type': 'tool_use', 'id': call, 'name': 'Bash', 'input': {'command': commands[i]}})
                    stop = 'end_turn' if i >= 2 else 'tool_use'
                    if not data.get('stream'):
                        return self.reply({**msg, 'content': [block], 'stop_reason': stop})
                    start, delta = (({**block, 'text': ''}, {'type': 'text_delta', 'text': block['text']}) if i >= 2 else
                                    ({**block, 'input': {}}, {'type': 'input_json_delta', 'partial_json': json.dumps(block['input'])}))
                    events = [('message_start', {'message': msg}),
                              ('content_block_start', {'index': 0, 'content_block': start}),
                              ('content_block_delta', {'index': 0, 'delta': delta}), ('content_block_stop', {'index': 0}),
                              ('message_delta', {'delta': {'stop_reason': stop, 'stop_sequence': None},
                                                 'usage': {'output_tokens': 10}}), ('message_stop', {})]
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.end_headers()
                    for event, value in events:
                        line = json.dumps({'type': event, **value})
                        self.wfile.write(f'event: {event}\ndata: {line}\n\n'.encode())
                except (AssertionError, KeyError, ValueError) as exc:
                    errors.append(str(exc))
                    self.send_error(400)

        with ThreadingHTTPServer(('127.0.0.1', 0), Endpoint) as http:
            url = f'http://127.0.0.1:{http.server_port}'
            server = Thread(target=http.serve_forever, daemon=True)
            server.start()
            if host == 'hermes':
                args = [executable, '-I', __file__, '--hermes-client', tmp, str(repo), url, binary, core, str(compact)]
            else:
                # Hook supplies the trusted identity; the result is verified separately in the outbound tool receipt.
                hook = root / 'hook.py'
                hook.write_text('import json,os,sys,uuid\nfrom pathlib import Path\n'
                                'd=json.load(sys.stdin)\n'
                                'if d["hook_event_name"]=="SessionStart" and os.getenv("CLAUDE_ENV_FILE"):\n'
                                ' sid=str(uuid.UUID(d["session_id"]))\n'
                                ' with Path(os.environ["CLAUDE_ENV_FILE"]).open("a") as f:\n'
                                '  f.write("export FIXTURE_SEARCH_CONTEXT="+sid+"\\n")\n'
                                'with Path("hooks.jsonl").open("a") as f:\n'
                                ' f.write(json.dumps({k:d.get(k) for k in ("hook_event_name","session_id","tool_use_id","tool_input")})+"\\n")\n')
                settings = {'hooks': {event: [{'matcher': 'Bash' if 'Tool' in event else '',
                                               'hooks': [{'type': 'command', 'command': '/usr/bin/python3 hook.py'}]}]
                                      for event in ('SessionStart', 'UserPromptSubmit', 'PostToolUse')}}
                env.update(ANTHROPIC_API_KEY='fixture', ANTHROPIC_BASE_URL=url)
                args = [executable, '-p', '--strict-mcp-config', '--model', 'claude-sonnet-4-6',
                        '--permission-mode', 'dontAsk', '--tools', 'Bash', '--allowedTools',
                        ','.join(f'Bash({cmd})' for cmd in commands),
                        '--settings', json.dumps(settings), '--system-prompt', 'Synthetic delivery test.']
            def run(args):
                return subprocess.run(args, env=env, cwd=root, capture_output=True, text=True, timeout=60)
            try:
                proc = run(args + ['Run the delivery fixture.'] if host == 'claude' else args)
                if resume and proc.returncode == 0 and len(requests) == 3:
                    start = json.loads((root / 'hooks.jsonl').read_text().splitlines()[0])
                    proc = run([*args, '--resume', start['session_id'], 'Run the resumed delivery fixture.'])
            finally:
                http.shutdown()
                server.join()
        if proc.returncode or errors or len(requests) != (4 if host == 'hermes' or resume else 3):
            raise RuntimeError((host, proc.returncode, len(requests), errors, proc.stdout[-1500:], proc.stderr[-1500:]))
        assert 'fixture complete' in proc.stdout or host == 'hermes'
        def results(data):
            if host == 'hermes':
                return [(m['tool_call_id'], m['content']) for m in data['messages'] if m['role'] == 'tool']
            return [(b['tool_use_id'], json.dumps(b['content'])) for m in data['messages'] if isinstance(m.get('content'), list)
                    for b in m['content'] if b['type'] == 'tool_result' and not b.get('is_error')]
        actual = [results(d) for d in requests]
        receipts = [[], ['toolu_fixture_0'], ['toolu_fixture_0', 'toolu_fixture_1']]
        if host == 'hermes':
            receipts.append(['toolu_fixture_0'] if compact else [])
            if compact:
                assert 'the synthetic shipping fixture was inspected' in json.dumps(requests[-1]['messages'])
        elif resume:
            receipts.append(receipts[-1])
        assert [[call for call, _ in rows] for rows in actual] == receipts, actual
        complete = [sum(fid in body and BODY in body for _, body in rows) for rows in actual]
        expected = [0, 1, 2, int(compact)] if host == 'hermes' else [0, 1, 1, 1] if resume else [0, 1, 1]
        assert complete == expected, (complete, actual)
        ans = {'requests': len(requests), 'complete_tool_receipts_per_request': complete}
        if host == 'claude':
            events = [json.loads(s) for s in (root / 'hooks.jsonl').read_text().splitlines()]
            names = [e['hook_event_name'] for e in events]
            assert names == ['SessionStart', 'UserPromptSubmit', 'PostToolUse', 'PostToolUse'] + (
                ['SessionStart', 'UserPromptSubmit'] if resume else []), names
            assert len({e['session_id'] for e in events}) == 1 and events[0]['session_id']
            assert [e['tool_use_id'] for e in events[2:4]] == ['toolu_fixture_0', 'toolu_fixture_1'], events
            assert [e['tool_input']['command'] for e in events[2:4]] == commands, events
            propagated = (root / 'launcher-context.txt').read_text().splitlines()
            assert propagated == [events[0]['session_id']] * 2, propagated
            ans['hook_events'] = names
            ans['session_token_propagated_to_both_launchers'] = True
        return ans


if __name__ == '__main__':
    if sys.argv[1:2] == ['--hermes-client']:
        home, repo, url, binary, core, compact = sys.argv[2:]
        hermes_client(Path(home), Path(repo), url, binary, core, compact == 'True')
    else:
        p = argparse.ArgumentParser(description=__doc__)
        p.add_argument('host', choices=HOSTS)
        p.add_argument('binary', type=Path)
        p.add_argument('executable', type=Path)
        p.add_argument('--scratch', required=True, type=Path)
        p.add_argument('--hermes-core', help='Installed Hermes source directory (Hermes only)')
        p.add_argument('--resume', action='store_true', help='Restart Claude with its persisted fixture session')
        p.add_argument('--compact', action='store_true', help='Run the Hermes native manual compaction path')
        a = p.parse_args()
        if a.host == 'hermes' and not a.hermes_core:
            p.error('--hermes-core is required for Hermes')
        if a.resume and a.host != 'claude':
            p.error('--resume is available only for Claude')
        if a.compact and a.host != 'hermes':
            p.error('--compact is available only for Hermes')
        # Preserve the venv interpreter spelling; resolving its symlink can drop its site-packages.
        print(json.dumps(probe(a.host, a.scratch.resolve(strict=True), str(a.binary.resolve(strict=True)),
                               str(a.executable.absolute()), a.hermes_core, a.resume, a.compact)))
