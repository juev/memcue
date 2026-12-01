"""Read-only transcript replay for #851. Output is aggregate data only."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

MEMORY_TITLE = re.compile(r'memcue|memory provider|memory audit|memory review|памят', re.I)
ENVELOPE = re.compile(r'^\s*(?:\[(?:IMPORTANT|Subagent|System|Process|Cron|Background)\b|Background process\b|Gateway message origin\b)', re.I)
WRITES = ('memcue_add', 'memcue_correct', 'memcue_retire', 'memory')
PRUNED = re.compile(r' — full result: \S*cache/pruned/([A-Za-z0-9_.-]+)')


def load(value):
    try:
        return json.loads(value or '')
    except (ValueError, TypeError):
        return None


def is_human(row):
    return row['role'] == 'user' and (row['platform_message_id'] or (
        row['display_kind'] not in ('hidden', 'process_complete') and not ENVELOPE.match(row['content'] or '')))


def archived_facts(directory, content):
    if not directory or not (match := PRUNED.search(content or '')):
        return None
    name = match[1]
    if not name.endswith(('.json', '.txt')):
        return None
    try:
        with os.fdopen(os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return None
            data = f.read(1_048_577)
    except OSError:
        return None
    decoded = load(data) if len(data) <= 1_048_576 else None
    return decoded.get('facts') if isinstance(decoded, dict) else None


def replay(rows, pruned=None):
    counts = Counter()
    seen = None
    retained, calls = {}, {}
    had_repeat = returns = False
    barrier = None
    by_args = {}
    for group, row in enumerate(rows):
        if MEMORY_TITLE.search(row['title'] or ''):
            continue
        if row.get('reset') or row['_compressed_summary']:
            retained.clear()
            barrier = 'context_boundary'
            continue
        if is_human(row):
            if returns:
                counts['intervals_with_search'] += 1
                counts['intervals_with_repeated_id'] += had_repeat
            seen, retained, calls = set(), {}, {}
            by_args.clear()
            had_repeat = returns = False
            barrier = None
        if seen is None:
            continue
        for call in load(row['tool_calls']) or ():
            func = call.get('function', {})
            if func.get('name') == 'memcue_search' and call.get('id'):
                args = func.get('arguments')
                args = load(args) if isinstance(args, str) else args
                if isinstance(args, dict) and isinstance(args.get('query'), str):
                    calls[call['id']] = (json.dumps(args, sort_keys=True), group)
        if row['role'] != 'tool':
            continue
        if row['tool_name'] in WRITES:
            retained.clear()
            barrier = 'intervening_write'
        if row['tool_name'] != 'memcue_search':
            continue
        counts['search_results'] += 1
        returns = True
        args, call_group = calls.get(row['tool_call_id'], (None, None))
        repeated_args = args is not None and args in by_args
        if args is None:
            counts['results_without_linked_args'] += 1
        elif repeated_args:
            counts['results_with_repeated_args'] += 1
        result = load(row['api_content'] or row['content'])
        facts = result.get('facts') if isinstance(result, dict) else None
        archive = None if isinstance(facts, list) else archived_facts(pruned, row['content'])
        if isinstance(archive, list):
            counts['recovered_archive_results'] += 1
            if repeated_args and isinstance(by_args[args], list):
                prior = {(f.get('id'), f.get('version'), f.get('content')) for f in by_args[args]
                         if isinstance(f, dict) and isinstance(f.get('id'), str)
                         and type(f.get('version')) is int and isinstance(f.get('content'), str)}
                for f in archive:
                    if (isinstance(f, dict) and isinstance(f.get('id'), str)
                            and type(f.get('version')) is int and isinstance(f.get('content'), str)
                            and (f['id'], f['version'], f['content']) in prior):
                        counts['archived_same_args_same_version_body'] += 1
                        counts['archived_duplicate_body_bytes'] += len(f['content'].encode('utf-8'))
        if args is not None:
            by_args[args] = facts if isinstance(facts, list) else archive
        if not isinstance(facts, list):
            counts['unavailable_results'] += 1
            if repeated_args:
                counts['repeated_args_unavailable_results'] += 1
            retained.clear()
            barrier = 'unavailable_result'
            continue
        counts['complete_results'] += 1
        if repeated_args:
            counts['repeated_args_complete_results'] += 1
            counts['repeated_args_complete_deliveries'] += len(facts)
        active = row['active'] == 1 and not row['compacted']
        for fact in facts:
            if not isinstance(fact, dict) or not isinstance(fid := fact.get('id'), str) or not fid:
                counts['unusable_fact_rows'] += 1
                continue
            counts['fact_deliveries'] += 1
            repeated = fid in seen
            if repeated:
                counts['repeated_id'] += 1
                had_repeat = True
            seen.add(fid)
            version, body = fact.get('version'), fact.get('content')
            if type(version) is not int or version < 1 or not isinstance(body, str):
                counts['unknown_version_or_body'] += 1
                retained.pop(fid, None)
                continue
            counts['observable_body_bytes'] += len(body.encode('utf-8'))
            if fid in retained:
                old_version, old_body, old_args, old_group = retained[fid]
                if old_version != version or old_body != body:
                    counts['changed_version_or_body'] += 1
                elif not active:
                    counts['repeat_currently_archived'] += 1
                elif args is None or old_args is None:
                    counts['repeat_without_linked_args'] += 1
                elif args != old_args:
                    counts['repeat_changed_query_or_controls'] += 1
                    counts['changed_query_or_controls_body_bytes'] += len(body.encode('utf-8'))
                    a, b = json.loads(old_args), json.loads(args)
                    if a.pop('query') != b.pop('query'):
                        counts['repeat_changed_query_text'] += 1
                    if a != b:
                        counts['repeat_changed_controls'] += 1
                elif old_group >= call_group:
                    counts['repeat_same_or_earlier_call_batch'] += 1
                else:
                    counts['same_args_same_version_body_retained'] += 1
                    counts['candidate_duplicate_body_bytes'] += len(body.encode('utf-8'))
            elif repeated:
                counts['repeat_without_retained_predecessor'] += 1
                if barrier:
                    counts['repeat_after_' + barrier] += 1
            if active:
                retained[fid] = (version, body, args, call_group)
    if returns:
        counts['intervals_with_search'] += 1
        counts['intervals_with_repeated_id'] += had_repeat
    return counts


def unique_calls(rows):
    """Keep one representation per search receipt; prefer the currently retained row."""
    rank = lambda row: (bool(row['active']) and not row['compacted'], bool(row['compacted']))
    best = {}
    ordered = []
    for row in rows:
        key = row['tool_call_id']
        if row['role'] != 'tool' or row['tool_name'] != 'memcue_search' or not key:
            ordered.append(row)
        elif key not in best:
            best[key] = row
            ordered.append(key)
        elif rank(row) >= rank(best[key]):
            best[key] = row
    return [best[item] if isinstance(item, str) else item for item in ordered]


def measure(path, start, end, pruned=None):
    with sqlite3.connect(Path(path).resolve(strict=True).as_uri() + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        rows = defaultdict(list)
        for row in db.execute('''
            SELECT s.title,m.session_id,m.role,m.display_kind,m.platform_message_id,m.content,m.api_content,
                   m.tool_name,m.tool_calls,m.tool_call_id,m.active,m.compacted,m._compressed_summary
            FROM messages m JOIN sessions s ON s.id=m.session_id
            WHERE s.source IN ('desktop','telegram') AND m.timestamp>=? AND m.timestamp<?
            ORDER BY m.session_id,m.timestamp,m.id''', (start, end)):
            rows[row['session_id']].append(dict(row))
        total, logical = Counter(), Counter()
        for records in rows.values():
            total.update(replay(records, pruned))
            logical.update(replay(unique_calls(records), pruned))
        return {'transcript_rows': total, 'unique_calls': logical}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('database', help='Hermes SQLite transcript (opened read-only)')
    p.add_argument('start', type=datetime.fromisoformat)
    p.add_argument('end', type=datetime.fromisoformat)
    p.add_argument('--pruned', type=Path, help='Optional local archive directory, comparison only; not retained context')
    a = p.parse_args()
    if a.start.tzinfo is None or a.end.tzinfo is None or a.start >= a.end:
        p.error('require ordered timestamps with explicit time zones')
    print(json.dumps(measure(a.database, a.start.timestamp(), a.end.timestamp(), a.pruned), indent=2, sort_keys=True))
