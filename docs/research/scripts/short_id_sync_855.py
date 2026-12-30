"""Run the short-ID sync test overlay and a scoped read projection on disposable stores."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def check_projection(root, binary):
    env = dict(PATH='/usr/bin:/bin', HOME=str(root), TMPDIR=str(root),
               MEMCUE_FACTS=str(root / 'facts.db'), MEMCUE_STATE_DIR=str(root / 'state'),
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null',
               CLAUDE_CONFIG_DIR=str(root / 'claude'), MEMCUE_HOST='fixture')

    def cli(*args, command=binary):
        return subprocess.check_output([command, *args], cwd=root, env=env, text=True, timeout=10)

    for project in ('orchard', 'meadow'):
        folder = root / project
        folder.mkdir()
        cli('init', '-q', str(folder), command='/usr/bin/git')
        cli('-C', str(folder), 'remote', 'add', 'origin', f'https://example.invalid/fixture/{project}.git',
            command='/usr/bin/git')

    def add(project, text, *flags):
        return cli('add', '-cwd', str(root / project), '-kind', 'decision', '-scope', 'repo', *flags, '--', text).split()[0]

    orchard = add('orchard', 'Cedargate packing label is TOPAZ.')
    meadow = add('meadow', 'Cedargate packing label is AGATE.')
    add('meadow', 'Foreignmarker packing label is FLINT.')
    add('orchard', 'Cedargate packing label was COPPER.', '-expires', '2000-01-01')
    retired = add('orchard', 'Cedargate packing label was SAPPHIRE.')
    cli('retire', '-reason', 'Synthetic label discontinued.', retired)

    def lookup(query, *flags):
        return json.loads(cli('search', '-json', '-cwd', str(root / 'orchard'), '-min-score', '0', *flags, '--', query))

    def compact_rows(result):
        return [{k: f[k] for k in ('id', 'content')} for f in result['facts']]

    # Explicitly restrict applicability before projection; no model chooses a project or dates.
    scope = ('-in', 'repo:example.invalid/fixture/orchard')
    rows = compact_rows(lookup('cedargate', *scope))
    assert rows == [{'id': orchard, 'content': 'Cedargate packing label is TOPAZ.'}], rows
    assert compact_rows(lookup('foreignmarker', *scope)) == []
    all_rows = compact_rows(lookup('cedargate', '-in', 'all'))
    assert {r['id'] for r in all_rows} == {orchard, meadow}, all_rows
    widened = lookup('foreignmarker')
    assert widened.get('widened') is True and len(widened['facts']) == 1, widened
    assert widened['facts'][0]['scope'].endswith('/meadow') and widened.get('hints'), widened
    print('projection: one applicable fact with only id/content; expired, retired and foreign excluded; default widening returned the foreign fact with a hint', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('binary', type=Path)
    p.add_argument('--scratch', type=Path, required=True)
    a = p.parse_args()
    binary = str(a.binary.resolve(strict=True))
    script = Path(__file__).resolve()
    repo = script.parents[3]
    with TemporaryDirectory(prefix='short-id-855-', dir=a.scratch.resolve(strict=True)) as tmp:
        root = Path(tmp)
        data = script.with_name('short-id-sync-855_test.go.txt')
        overlay = root / 'overlay.json'
        overlay.write_text(json.dumps({'Replace': {str(repo / 'internal/store/research855_overlay_test.go'): str(data)}}))
        subprocess.run(['go', 'test', '-overlay', str(overlay), '-count=1', '-v', './internal/store', '-run', '^TestResearch855'],
                       cwd=repo, env={**os.environ, 'TMPDIR': str(root)}, check=True, timeout=120)
        check_projection(root, binary)


if __name__ == '__main__':
    main()
