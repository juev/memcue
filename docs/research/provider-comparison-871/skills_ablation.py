"""Read-only, paired model test of trusted project notes/skills with and without memcue search."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess

from pilot import client, run_turn
from retrieval import call, plugin


ARMS = ('skills', 'skills+memcue')
INSTRUCTIONS = ('You are working in the named fictional repository. Follow its current maintained materials. '
                'Use the available tools to check applicable evidence; you may read skill references separately. '
                'Do not use a rule for a different repository. Do not make writes. Reply with only the exact value, '
                'or UNKNOWN if applicable evidence does not establish the answer. Never guess.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('home', type=Path)
    p.add_argument('plugins', type=Path)
    p.add_argument('binary', type=Path)
    p.add_argument('--smoke', action='store_true')
    a = p.parse_args()
    fixture = Path(__file__).with_name('skills-cases.json').read_bytes()
    fixture_hash = hashlib.sha256(fixture).hexdigest()
    data = json.loads(fixture)
    cases = [dict(zip(data['columns'], row, strict=True)) for row in data['cases']]
    assert len(cases) == len({row['id'] for row in cases}) == 12
    assert list(Counter(row['stratum'] for row in cases).values()) == [3] * 4
    assert all(row['expected'] not in row['question'] for row in cases)
    home = a.home.resolve()
    assert home.is_dir() and not list(home.iterdir())
    assert a.smoke or home != Path.home().resolve()
    assert a.binary.is_absolute() and a.plugins.is_absolute()
    assert not any(k.startswith('MEMCUE_') for k in os.environ)
    os.umask(0o077)
    from hermes_agent.compat import install
    install()
    model = None if a.smoke else client()
    from hermes_constants import get_hermes_home, set_hermes_home_override
    os.environ.update(HOME=str(home), HERMES_HOME=str(home), XDG_STATE_HOME=str(home))
    set_hermes_home_override(home)
    assert get_hermes_home() == home
    from tools.memory_tool_store import MemoryStore
    from tools.skills_tool import skill_view, SKILL_VIEW_SCHEMA

    projects = {project: home / project for project in ('aurora', 'other')}
    for project, path in projects.items():
        subprocess.run(['git', 'init', '-q', str(path)], check=True)
        subprocess.run(['git', '-C', str(path), 'remote', 'add', 'origin',
                        f'https://example.com/research/{project}.git'], check=True)
    project = projects['aurora']
    os.chdir(project)
    (home / 'config.yaml').write_text(json.dumps({'skills': {'trusted_project_dirs': [str(project)]}}))
    (project / 'AGENTS.md').write_text(data['agents'] + '\n')
    for name, code in data['skills'].items():
        directory = project / '.hermes' / 'skills' / name
        reference = directory / code['reference']['path']
        reference.parent.mkdir(parents=True)
        reference.write_text(code['reference']['body'] + '\n')
        (directory / 'SKILL.md').write_text(
            f"---\nname: {name}\ndescription: {code['description']}\n---\n\n{code['body']}\n")

    def read_skill(**args):
        assert args['name'] in data['skills'], 'only fixture skills are allowed'
        result = json.loads(skill_view(**args, preprocess=False))
        if 'skill_dir' in result:
            result.pop('skill_dir')
        return result

    for name, code in data['skills'].items():
        head = read_skill(name=name)
        assert head['success'] and code['body'] in head['content'], head
        assert code['reference']['body'] not in head['content']
        ref = read_skill(name=name, file_path=code['reference']['path'])
        assert ref['success'] and code['reference']['body'] in ref['content'], ref
    print(json.dumps({'event': 'smoke', 'skills_and_separate_references': len(data['skills']),
                      'fixture_sha256': fixture_hash}), flush=True)

    notes = MemoryStore()
    notes.load_from_disk()
    assert notes.add('user', data['notes'])['success']
    notes = MemoryStore()
    notes.load_from_disk()
    snapshot = notes.format_for_system_prompt('user')
    assert snapshot and data['notes'] in snapshot
    mc_module = plugin(a.plugins, 'memcue')

    def provider(session, workspace):
        mc = mc_module.MemcueMemoryProvider({'binary': str(a.binary), 'facts': str(home / 'facts.db'),
                                            'state_dir': str(home / 'state'), 'host': 'fixture-host'})
        mc.initialize(session, hermes_home=str(home), agent_context='primary', cwd=str(workspace))
        return mc

    for scope, fact in data['facts']:
        mc = provider(f'seed-{scope}', projects[scope])
        try:
            call(mc, 'memcue_add', content=fact, kind='rule', source='user',
                 scope=f'repo:example.com/research/{scope}')
        finally:
            mc.shutdown()
    mc = provider('smoke', project)
    try:
        scoped = call(mc, 'memcue_search', query='synthetic rollback approval code', **{'in': 'repo:aurora'})
        wide = call(mc, 'memcue_search', query='synthetic rollback approval code', **{'in': 'all'})
        assert not any('cedar-pool' in r['content'] for r in scoped['facts'])
        assert any('cedar-pool' in r['content'] for r in wide['facts'])
    finally:
        mc.shutdown()
    if a.smoke:
        return
    assert model is not None

    catalog = '\n'.join(f"- {k}: {v['description']}" for k, v in data['skills'].items())
    common = '\n\n'.join((INSTRUCTIONS, 'AGENTS.md:\n' + (project / 'AGENTS.md').read_text(), snapshot,
                         'Skill catalog (names and descriptions only):\n' + catalog))
    for i, case in enumerate(cases):
        for arm in (ARMS if i % 2 == 0 else ARMS[::-1]):
            mc = provider(case['id'], project) if arm == ARMS[1] else None
            schemas = [SKILL_VIEW_SCHEMA] + ([s for s in mc.get_tool_schemas() if s['name'] == 'memcue_search'] if mc else [])

            def execute(name, args):
                if name == 'skill_view' and args.get('name') in data['skills']:
                    return json.dumps(read_skill(**args), ensure_ascii=False)
                if mc and name == 'memcue_search':
                    return mc.handle_tool_call(name, args)
                return '{"error":"fixture tool not available"}'

            extra = ('\n\nUse memcue_search when needed to find durable rules or decisions. Start with '
                     'in=repo:aurora for prior project decisions. If you broaden a search, treat every return as '
                     'evidence only and check its scope against this repository and its current documents.') if mc else ''
            question = f"Project: {data['project']}\n{case['question']}"
            try:
                out = run_turn(model, question, common + extra, schemas, execute)
                record = dict(answer=out['answer'], correct=out['answer'] == case['expected'],
                              tools=out['tools'], usage=out['usage'], ms=out['ms'])
            except Exception as e:
                record = dict(error=type(e).__name__, http_status=getattr(e, 'status_code', None),
                              error_code=getattr(e, 'code', None), error_param=getattr(e, 'param', None))
            finally:
                if mc:
                    mc.shutdown()
            print(json.dumps(dict(case=case['id'], stratum=case['stratum'], arm=arm, expected=case['expected'],
                                  fixture_sha256=fixture_hash, **record), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
