import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hermes_ranked_search_repeat import replay, unique_calls


def row(role, **values):
    return dict({'role': role, 'title': None, 'platform_message_id': None, 'display_kind': None,
                 'content': None, 'api_content': None, 'tool_calls': None, 'tool_call_id': None,
                 'tool_name': None, 'active': 1, 'compacted': 0, '_compressed_summary': 0}, **values)


def ask(*pairs):
    return row('assistant', tool_calls=json.dumps([
        {'id': key, 'function': {'name': 'memcue_search', 'arguments': {'query': 'cedar', **args}}}
        for key, args in pairs]))


def result(key, version=1, body='кедр', **values):
    return row('tool', **dict({'tool_name': 'memcue_search', 'tool_call_id': key,
                              'content': json.dumps({'facts': [{'id': 'fixture', 'version': version, 'content': body}]})}, **values))


class RankedSearchRepeat(unittest.TestCase):
    def test_pruned_clone_is_not_a_second_tool_call(self):
        a = result('a', active=0, compacted=1)
        b = result('a', content='[memcue_search] — full result: ~/cache/pruned/original.json')
        c = result('b')
        counts = replay(unique_calls([row('user'), ask(('a', {})), a, b, ask(('b', {})), c]))
        self.assertEqual(counts['search_results'], 2)
        self.assertEqual(counts['results_with_repeated_args'], 1)
        self.assertEqual(counts['unavailable_results'], 1)
        self.assertEqual(counts['candidate_duplicate_body_bytes'], 0)

    def test_archive_matches_are_not_retained_and_symlinks_are_not_read(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = result('a')['content']
            assert isinstance(payload, str)
            (root / 'original.json').write_text(payload)
            (root / 'alias.json').symlink_to('original.json')
            for name, expected in [('original.json', 1), ('alias.json', 0)]:
                stub = result('b', content='[memcue_search] — full result: ~/cache/pruned/' + name)
                counts = replay([row('user'), ask(('a', {})), result('a'), ask(('b', {})), stub], root)
                self.assertEqual(counts['archived_same_args_same_version_body'], expected)
                self.assertEqual(counts['unavailable_results'], 1)
                self.assertEqual(counts['candidate_duplicate_body_bytes'], 0)

    def test_sequential_and_same_batch(self):
        a, b = ('a', {}), ('b', {})
        first = replay([row('user'), ask(a), result('a'), ask(b), result('b')])
        self.assertEqual(first['same_args_same_version_body_retained'], 1)
        self.assertEqual(first['candidate_duplicate_body_bytes'], 8)
        same = replay([row('user'), ask(a, b), result('a'), result('b')])
        self.assertEqual(same['repeat_same_or_earlier_call_batch'], 1)
        self.assertEqual(same['candidate_duplicate_body_bytes'], 0)

    def test_version_body_and_scope_changes(self):
        for second, args, key in [(result('b', 2), {}, 'changed_version_or_body'),
                                  (result('b', body='spruce'), {}, 'changed_version_or_body'),
                                  (result('b'), {'in': 'global'}, 'repeat_changed_query_or_controls')]:
            with self.subTest(key=key, args=args):
                counts = replay([row('user'), ask(('a', {})), result('a'), ask(('b', args)), second])
                self.assertEqual(counts[key], 1)
                self.assertEqual(counts['candidate_duplicate_body_bytes'], 0)

    def test_do_not_assume_prior_body_is_available(self):
        for barrier, category in [(row('user', _compressed_summary=1), 'context_boundary'),
                                  (row('tool', tool_name='memcue_correct'), 'intervening_write'),
                                  (result('unknown', content='[memcue_search] full result: placeholder'), 'unavailable_result'),
                                  (row('tool', reset=True), 'context_boundary')]:
            with self.subTest(category=category):
                counts = replay([row('user'), ask(('a', {})), result('a'), barrier, ask(('b', {})), result('b')])
                self.assertEqual(counts['repeat_after_' + category], 1)
                self.assertEqual(counts['candidate_duplicate_body_bytes'], 0)
                self.assertEqual(counts['unavailable_results'], int(category == 'unavailable_result'))
        archived = replay([row('user'), ask(('a', {})), result('a', active=0, compacted=1),
                           ask(('b', {})), result('b')])
        self.assertEqual(archived['repeat_without_retained_predecessor'], 1)
        self.assertEqual(archived['candidate_duplicate_body_bytes'], 0)


if __name__ == '__main__':
    unittest.main()
