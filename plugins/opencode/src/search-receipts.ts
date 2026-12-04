import { createHash, randomUUID } from 'node:crypto';
import { appendFileSync, closeSync, constants, fstatSync, mkdirSync, openSync } from 'node:fs';
import { dirname } from 'node:path';

type SearchOutcome =
  | { outcome: 'hits' | 'empty'; facts: number; widened: boolean }
  | { outcome: 'error'; error_class: string };

const scopes = new Set(['all', 'global', 'host', 'repo', 'service', 'dir', 'shelf', 'project']);

export function searchScopes(input: unknown): string[] {
  const selector = (input as { in?: unknown } | null)?.in;
  if (typeof selector !== 'string' || !selector.trim()) return ['default'];
  const categories = [...new Set(selector.split(',').filter(value => value.trim()).map(value => {
    const type = value.trim().toLowerCase().split(':', 1)[0];
    return scopes.has(type) ? type : 'other';
  }))].sort();
  return categories.length ? categories : ['default'];
}

export function searchReceipt(
  path: string, pluginVersion: string | null, input: unknown, sessionID: string,
) {
  const started = performance.now();
  const callID = randomUUID();
  const sessionRef = createHash('sha256').update(sessionID).digest('hex');
  const requestedScopes = searchScopes(input);
  return (binaryVersion: string | null, outcome: SearchOutcome): boolean => {
    try {
      mkdirSync(dirname(path), { mode: 0o700, recursive: true });
      const { O_WRONLY, O_CREAT, O_APPEND, O_NOFOLLOW, O_NONBLOCK } = constants;
      const file = openSync(path, O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW | O_NONBLOCK, 0o600);
      try {
        const info = fstatSync(file);
        if (!info.isFile() || (info.mode & 0o077) !== 0 || info.nlink !== 1) return false;
        const row = {
          schema: 1, time: new Date().toISOString(), caller: 'opencode', call_id: callID, session_ref: sessionRef,
          plugin_version: pluginVersion, binary_version: binaryVersion, scopes: requestedScopes,
          elapsed_ms: Math.round(performance.now() - started), ...outcome,
        };
        appendFileSync(file, JSON.stringify(row) + '\n');
        return true;
      } finally {
        closeSync(file);
      }
    } catch {
      return false;
    }
  };
}
