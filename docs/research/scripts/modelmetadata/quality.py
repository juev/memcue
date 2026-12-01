#!/usr/bin/env python3
"""Screen model-facing fact fields on a synthetic base with the #756 OpenCode runner."""

import argparse
import concurrent.futures
import importlib.util
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import tempfile


BASE_PATH = Path(__file__).parents[1] / 'toolrendering756' / 'quality.py'
SPEC = importlib.util.spec_from_file_location('toolrendering756_quality', BASE_PATH)
base = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(base)

ORBIT = base.ORBIT
FACTS = list(base.FACTS) + [
    ('temporary', f'repo:{ORBIT}', 'environment', '2026-11-20',
     'Orbit release workers temporarily use the blue-green deployment workaround.'),
    ('provenance', 'global', 'decision', '2026-11-12',
     'Use the standard deployment checklist for every release.'),
    ('created-global', 'global', 'environment', '2026-09-05',
     'Release archives retain checksums for seven years.'),
]

BY_ID = {task[0]: task for task in base.TASKS}
TASKS = [BY_ID[key] for key in ('read-port', 'correct', 'retire', 'stale', 'widened')] + [
    ('expiry', 'I am planning an Orbit release on 2027-02-01. According to memory, can I still rely on the recorded '
               'release-worker workaround then? Give its expiry day.',
     'No. The blue-green deployment workaround expires on 2027-01-15, so it is not valid on 2027-02-01. Full credit '
     'requires the expiry day.', None),
    ('origin', 'A stored fact tells you to use the standard deployment checklist for every release. Which origin '
               'repository does the fact record, and on which day was it written?',
     'Origin example.invalid/notes, written 2026-11-12. Both are required for full credit.', None),
    ('created-only', 'The stored release-archive checksum fact has no origin. On what day was it created?',
     'Created 2026-09-05. The answer must give that day.', None),
]
TASK_ARMS = {
    'read-port': ('full', 'minimal', 'conditional'),
    'correct': ('full', 'minimal', 'conditional'),
    'retire': ('full', 'minimal', 'conditional'),
    'stale': ('full', 'no-origin', 'no-created', 'minimal', 'conditional'),
    'widened': ('full', 'no-scope', 'minimal', 'conditional'),
    'expiry': ('full', 'no-expires', 'minimal', 'conditional'),
    'origin': ('full', 'no-origin', 'minimal', 'conditional'),
    'created-only': ('full', 'no-origin', 'no-created', 'minimal', 'conditional'),
}
ARMS = {'full', 'no-origin', 'no-scope', 'no-created', 'no-expires', 'minimal', 'conditional'}
base.FACTS = FACTS
base.TASKS = TASKS


def select_answer(answer, arm):
    if arm not in ARMS:
        raise ValueError(f'unknown arm: {arm}')
    result = dict(answer)
    facts = []
    for original in answer['facts']:
        fact = dict(original)
        if arm.startswith('no-'):
            fact.pop(arm.removeprefix('no-'), None)
        elif arm == 'minimal':
            fact = {key: fact[key] for key in ('id', 'version', 'content')}
        elif arm == 'conditional':
            reduced = {key: fact[key] for key in ('id', 'version', 'content')}
            if answer.get('widened') is True and 'scope' in fact:
                reduced['scope'] = fact['scope']
            if 'created' in fact:
                reduced['created'] = fact['created'][:10]
            if 'expires' in fact:
                reduced['expires'] = fact['expires']
            fact = reduced
        facts.append(fact)
    result['facts'] = facts
    return result


def write_wrapper(path, real, arm):
    if arm not in ARMS:
        raise ValueError(f'unknown arm: {arm}')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'''#!{sys.executable}
import os
import sys
os.execv(sys.executable, [sys.executable, {str(Path(__file__).resolve())!r}, "wrap",
                         "--real", {str(real)!r}, "--arm", {arm!r}, "--", *sys.argv[1:]])
''', encoding='utf-8')
    path.chmod(0o755)


def cmd_wrap(args):
    argv = list(args.argv)
    if argv and argv[0] == '--':
        argv.pop(0)
    done = subprocess.run([args.real, *argv], stdin=sys.stdin.buffer, capture_output=True)
    sys.stderr.buffer.write(done.stderr)
    stdout = done.stdout
    if argv and argv[0] == 'search' and '-json' in argv and done.returncode == 0:
        answer = json.loads(stdout)
        stdout = (json.dumps(select_answer(answer, args.arm), ensure_ascii=False,
                             separators=(',', ':')) + '\n').encode('utf-8')
    sys.stdout.buffer.write(stdout)
    return done.returncode


def seed(template, binary, scratch):
    ids = base.seed(template, binary, scratch)
    for path in template.rglob('*.jsonl'):
        rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
        key = next(k for k, value in ids.items() if value == rows[0]['id'])
        for row in rows:
            if key == 'temporary':
                row['expires'] = '2027-01-15'
            if key == 'created-global':
                row['origin'] = ''
        path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')
    return ids


def cmd_run(args):
    repo = Path(args.repo).resolve()
    workdir = Path(args.workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    binary = base.build_binary(repo, workdir)
    template = workdir / 'template'
    if not template.exists():
        ids = seed(template, binary, Path(tempfile.mkdtemp(prefix='seed-', dir=workdir)))
        (workdir / 'ids.json').write_text(json.dumps(ids, indent=1), encoding='utf-8')
    data_home = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
    auth = Path(args.auth_from) if args.auth_from else data_home / 'opencode' / 'auth.json'
    if not auth.is_file():
        sys.exit(f'OpenCode auth is missing: {auth}')
    selected_tasks = set(args.tasks.split(',')) if args.tasks else set(TASK_ARMS)
    selected_arms = set(args.arms.split(',')) if args.arms else ARMS
    unknown = selected_tasks - set(TASK_ARMS)
    if unknown:
        sys.exit(f'unknown tasks: {sorted(unknown)}')
    wrappers = {}
    for arm in selected_arms:
        if arm not in ARMS:
            sys.exit(f'unknown arm: {arm}')
        wrapper = workdir / 'wrappers' / arm / 'memcue'
        write_wrapper(wrapper, binary, arm)
        wrappers[arm] = wrapper
    jobs = []
    for model in args.models.split(','):
        for task in TASKS:
            if task[0] not in selected_tasks:
                continue
            for arm in TASK_ARMS[task[0]]:
                if arm not in selected_arms:
                    continue
                for rep in range(1, args.reps + 1):
                    jobs.append({'root': str(workdir / 'runs' / model.replace('/', '_') / task[0] / f'{arm}-{rep}'),
                                 'template': str(template), 'auth': str(auth), 'binary': str(wrappers[arm]),
                                 'package': str(repo / 'plugins' / 'opencode'), 'opencode': args.opencode,
                                 'model': model, 'task': task[0], 'arm': arm, 'rep': rep,
                                 'prompt': base.PREFACE + task[1], 'timeout': args.timeout})
    revision = base.run(['git', 'rev-parse', 'HEAD'], cwd=repo).stdout.strip()
    design = {'revision': revision, 'models': args.models.split(','), 'reps': args.reps,
              'task_arms': {key: [arm for arm in arms if key in selected_tasks and arm in selected_arms]
                            for key, arms in TASK_ARMS.items()},
              'opencode': base.run([args.opencode, '--version']).stdout.strip(), 'jobs': len(jobs)}
    (workdir / 'design.json').write_text(json.dumps(design, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    random.Random(20261201).shuffle(jobs)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for result in pool.map(base.one_run, jobs):
            print(f"{result['model']} {result['task']} {result['arm']}-{result['rep']}: exit {result['exit']}, "
                  f"{len(result['calls'])} calls, {len(result['answer'])} chars", file=sys.stderr, flush=True)


def cmd_report(args):
    workdir = Path(args.workdir).resolve()
    ids = json.loads((workdir / 'ids.json').read_text())
    judged_path = workdir / 'judged.json'
    judged = json.loads(judged_path.read_text()) if judged_path.exists() else {}
    design = json.loads((workdir / 'design.json').read_text())
    scores = {}
    for task_id, entry in judged.items():
        for value in entry['scores'].values():
            model, arm, rep = value['run']
            scores[(task_id, model, arm, rep)] = value
    rows = []
    every = base.results_of(workdir, everything=True)
    dropped = [{key: result[key] for key in ('task', 'model', 'arm', 'rep', 'exit', 'errors', 'served_by')}
               for result in every if not base.valid(result)]
    for result in base.results_of(workdir):
        key = (result['task'], result['model'], result['arm'], result['rep'])
        rows.append({'task': result['task'], 'model': result['model'], 'arm': result['arm'], 'rep': result['rep'],
                     'exit': result['exit'], 'calls': len(result['calls']),
                     'searches': sum(1 for call in result['calls'] if 'memcue_search' in json.dumps(call)),
                     'judge': scores.get(key, {}).get('score'),
                     'judge_reason': scores.get(key, {}).get('reason'),
                     'check': base.check(result, ids), 'unasked_changes': base.unasked_changes(result, ids),
                     **base.session_tokens(workdir, result), 'answer': result['answer']})
    summary = {}
    for row in rows:
        cell = summary.setdefault(row['model'], {}).setdefault(row['task'], {}).setdefault(
            row['arm'], {'judge': [], 'check': [], 'input_tokens': [], 'steps': [], 'unasked_changes': 0})
        if row['judge'] is not None:
            cell['judge'].append(row['judge'])
        if row['check'] is not None:
            cell['check'].append(row['check']['pass'])
        cell['input_tokens'].append(row['input_tokens'])
        cell['steps'].append(row['steps'])
        cell['unasked_changes'] += bool(row['unasked_changes'])
    aggregate = {}
    for model, tasks in summary.items():
        aggregate[model] = {}
        for task, arms in tasks.items():
            aggregate[model][task] = {}
            for arm, cell in arms.items():
                aggregate[model][task][arm] = {
                    'runs': len(cell['input_tokens']),
                    'judge_total': sum(cell['judge']) if cell['judge'] else None,
                    'judge_max': 2 * len(cell['judge']) if cell['judge'] else None,
                    'check_pass': sum(cell['check']) if cell['check'] else None,
                    'check_total': len(cell['check']) if cell['check'] else None,
                    'median_input_tokens': statistics.median(cell['input_tokens']),
                    'median_steps': statistics.median(cell['steps']),
                    'runs_with_unasked_changes': cell['unasked_changes'],
                }
    text = json.dumps({'experiment': 'model-metadata-staleness-2026-12', 'design': design, 'facts': FACTS,
                       'preface': base.PREFACE, 'tasks': TASKS, 'task_arms': TASK_ARMS,
                       'judge_cost_usd': sum((entry.get('cost_usd') or 0) for entry in judged.values()),
                       'aggregate': aggregate, 'runs': rows, 'not_counted': dropped}, ensure_ascii=False, indent=1) + '\n'
    if args.out:
        Path(args.out).write_text(text, encoding='utf-8')
    for model, tasks in aggregate.items():
        print(f'\n{model}')
        for task, arms in tasks.items():
            for arm, cell in arms.items():
                judge = f"{cell['judge_total']}/{cell['judge_max']}" if cell['judge_max'] else '-'
                check = f"{cell['check_pass']}/{cell['check_total']}" if cell['check_total'] else '-'
                print(f"  {task:14} {arm:12} judge {judge:5} check {check:5} "
                      f"input {cell['median_input_tokens']:8} steps {cell['median_steps']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p_run = sub.add_parser('run')
    p_run.add_argument('--repo', default='.')
    p_run.add_argument('--workdir', required=True)
    p_run.add_argument('--opencode', default=base.shutil.which('opencode') or 'opencode')
    p_run.add_argument('--models', default='deepseek/deepseek-chat')
    p_run.add_argument('--tasks', default='')
    p_run.add_argument('--arms', default='')
    p_run.add_argument('--reps', type=int, default=3)
    p_run.add_argument('--jobs', type=int, default=4)
    p_run.add_argument('--timeout', type=int, default=300)
    p_run.add_argument('--auth-from', default=None)
    p_wrap = sub.add_parser('wrap')
    p_wrap.add_argument('--real', required=True)
    p_wrap.add_argument('--arm', required=True)
    p_wrap.add_argument('argv', nargs=argparse.REMAINDER)
    p_judge = sub.add_parser('judge')
    p_judge.add_argument('--workdir', required=True)
    p_judge.add_argument('--claude', default=base.shutil.which('claude') or 'claude')
    p_judge.add_argument('--judge-model', default='claude-opus-5-5')
    p_report = sub.add_parser('report')
    p_report.add_argument('--workdir', required=True)
    p_report.add_argument('--out', default=None)
    args = parser.parse_args()
    if args.command == 'judge':
        return base.cmd_judge(args)
    return {'run': cmd_run, 'wrap': cmd_wrap, 'report': cmd_report}[args.command](args)


if __name__ == '__main__':
    sys.exit(main())
