import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


MODULE_PATH = Path(__file__).parent / 'modelmetadata' / 'quality.py'
SPEC = importlib.util.spec_from_file_location('modelmetadata_quality', MODULE_PATH)
quality = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(quality)


ANSWER = {
    'facts': [{
        'id': '01TEST',
        'version': 3,
        'content': 'Synthetic fact.',
        'origin': 'example.invalid/acme/orbit 2026-10-02',
        'scope': 'repo:example.invalid/acme/orbit',
        'created': '2026-10-02T10:00:00Z',
        'expires': '2027-01-15',
    }],
    'hints': ['synthetic hint'],
}


class SelectAnswerTest(unittest.TestCase):
    def test_full_changes_nothing(self):
        self.assertEqual(quality.select_answer(ANSWER, 'full'), ANSWER)
        self.assertIsNot(quality.select_answer(ANSWER, 'full'), ANSWER)

    def test_leave_one_out_removes_only_the_named_field(self):
        for arm, field in [('no-origin', 'origin'), ('no-scope', 'scope'),
                           ('no-created', 'created'), ('no-expires', 'expires')]:
            with self.subTest(arm=arm):
                result = quality.select_answer(ANSWER, arm)
                self.assertNotIn(field, result['facts'][0])
                expected = dict(ANSWER['facts'][0])
                expected.pop(field)
                self.assertEqual(result['facts'][0], expected)
                self.assertEqual(result['hints'], ANSWER['hints'])

    def test_minimal_keeps_only_mutation_identity_and_content(self):
        result = quality.select_answer(ANSWER, 'minimal')
        self.assertEqual(result['facts'], [{'id': '01TEST', 'version': 3, 'content': 'Synthetic fact.'}])
        self.assertEqual(result['hints'], ANSWER['hints'])

    def test_conditional_scope_follows_widened(self):
        answer = dict(ANSWER, widened=True)
        result = quality.select_answer(answer, 'conditional')
        self.assertEqual(result['facts'], [{
            'id': '01TEST', 'version': 3, 'content': 'Synthetic fact.',
            'scope': 'repo:example.invalid/acme/orbit', 'created': '2026-10-02', 'expires': '2027-01-15',
        }])
        self.assertTrue(result['widened'])
        self.assertNotIn('scope', quality.select_answer(ANSWER, 'conditional')['facts'][0])

    def test_conditional_preserves_an_empty_expiry_omission(self):
        answer = {'facts': [{k: v for k, v in ANSWER['facts'][0].items() if k != 'expires'}]}
        self.assertNotIn('expires', quality.select_answer(answer, 'conditional')['facts'][0])

    def test_unknown_arm_is_rejected(self):
        with self.assertRaises(ValueError):
            quality.select_answer(ANSWER, 'unknown')


class WrapperTest(unittest.TestCase):
    def test_wrapper_transforms_only_successful_json_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / 'real.py'
            real.write_text('''#!/usr/bin/env python3
import json, sys
if sys.argv[1:] and sys.argv[1] == "search":
    print(json.dumps(%s))
else:
    print("passed:" + ",".join(sys.argv[1:]))
print("synthetic diagnostic", file=sys.stderr)
''' % json.dumps(ANSWER), encoding='utf-8')
            real.chmod(0o755)
            wrapper = root / 'wrappers' / 'minimal' / 'memcue'
            quality.write_wrapper(wrapper, real, 'minimal')
            env = dict(os.environ, PYTHONIOENCODING='utf-8')
            searched = subprocess.run([str(wrapper), 'search', '-json', 'synthetic'],
                                      text=True, capture_output=True, env=env, check=True)
            self.assertEqual(json.loads(searched.stdout)['facts'],
                             [{'id': '01TEST', 'version': 3, 'content': 'Synthetic fact.'}])
            self.assertEqual(searched.stderr, 'synthetic diagnostic\n')
            other = subprocess.run([str(wrapper), 'correct', 'id', 'text'],
                                   text=True, capture_output=True, env=env, check=True)
            self.assertEqual(other.stdout, 'passed:correct,id,text\n')
            self.assertEqual(other.stderr, 'synthetic diagnostic\n')


class DesignTest(unittest.TestCase):
    def test_every_declared_arm_is_implemented(self):
        for arms in quality.TASK_ARMS.values():
            for arm in arms:
                with self.subTest(arm=arm):
                    quality.select_answer(ANSWER, arm)

    def test_every_arm_task_exists(self):
        tasks = {task[0] for task in quality.TASKS}
        self.assertEqual(set(quality.TASK_ARMS), {
            'read-port', 'correct', 'retire', 'stale', 'widened', 'expiry', 'origin', 'created-only',
        })
        self.assertEqual(set(quality.TASK_ARMS), tasks & set(quality.TASK_ARMS))


if __name__ == '__main__':
    unittest.main()
