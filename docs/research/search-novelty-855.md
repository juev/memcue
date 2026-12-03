# Repeated searches: find additional relevant facts (#855)

**Decision for the next experiment:** keep the existing relevance threshold and select unseen versions before applying the output limit. Dropping repeats from an already truncated answer reduced the output but found no additional useful facts. Do not enable context-based suppression by default yet: the replay supplies reliable boundaries and delivery acknowledgments instead of proving that the hosts supply them.

## Method

The unchanged CLI is memcue 0.41.3 built at `933fe1619ced623f61547b8ac4737feeddfcc238` (Go 1.27.3, Linux amd64). Each run creates a SQLite-file base and, separately, a text-history base with its SQLite search index. Each starts empty, takes 19 authored synthetic facts and runs the same 29 calls. Two fresh runs matched apart from timings. No production fact base, saved sessions, network search or inference was used. This follows [#851](hermes-ranked-search-repeat-851.md), which measured repeated output in a Hermes transcript, not the benefits of backfill.

| Arm | Selection |
|---|---|
| Baseline | Native top 2 |
| Drop-only | Native top 2, then omit acknowledged `id@version` pairs |
| Backfill | Read up to 8 native hits with the same scopes and score floor, skip acknowledged versions, then take 2 |

The driver checks that the narrow answer is a prefix of the wider one, with the same widening and hints, for every call. A dedicated cap-4 sequence tests an incomplete candidate window. A hit that only appears with `-min-score 0` is a negative control: it must not appear in backfill. Each arm has independent seen state and only adds output it acknowledges. Model-visible delivery, branch, compaction and an explicit reread are **inputs to the replay**, not events observed in a running agent. Two same-batch lookups execute in separate CLI processes against the same base, and the replay only acknowledges them after both complete. They can return the same fact; the next lookup can skip it. This is not a test of concurrent writes to a shared cache.

The distractor labels concern this fixture only. The first harness attempt expected a useful hit to outrank the cafeteria-hours decoy. The actual order was `B, decoy, D, C`; the final replay keeps the corpus and labels unchanged and asserts that order at the top-N boundary. Lexical relevance and usefulness are not interchangeable.

## Results

Counts are **per format**, not pooled across two copies of the same scenarios. The byte counts cover delivered UTF-8 fact bodies, not envelopes, prompts, or tokens. A repeat counts only when that version had already been acknowledged in the same simulated context before the call; neither same-batch overlap nor stateless rereads contribute to that count.

| Metric | Baseline | Drop-only | Backfill |
|---|---:|---:|---:|
| Calls | 29 | 29 | 29 |
| Delivered bodies | 36 | 19 | 25 |
| Repeated delivered bodies | 18 | 1 | 1 |
| Delivered body bytes | 1,865 | 928 | 1,347 |
| Unique useful versions delivered | 12 | 12 | 18 |
| Distracting deliveries | 2 | 1 | 1 |
| Calls with no native match | 2 | 2 | 2 |
| Exhausted eligible results | — | — | 5 |
| No unseen match in top 2; tail unknown | — | 9 | — |
| Window filled before enough unseen hits could be found | — | — | 1 |

- **Paraphrase:** after `A, B`, the baseline delivered `B, decoy`. Drop-only delivered `decoy`. Backfill delivered `decoy, D` and found `C` on the next call. The other four useful versions gained were the remaining entries in the purposely dense window fixture. This six-version gain is a mechanics result, not an estimate of real-world search quality.
- **Scope and freshness:** an exhausted local search did not widen; explicit `-in all` and ordinary widening from an actually empty local match set worked. A correction to version 2 was returned in the same context, an explicit reread could return it again, and retirement left no match. An unacknowledged reply did not hide the retry. A fresh context or branch could see earlier facts, and a call with no context key remained stateless.
- **Cost:** backfill sent 27.8% fewer fact-body bytes than baseline in this deliberately repeat-heavy replay, but more than drop-only because it delivered additional facts. On the second run, 20 warmed, alternated process timings per read width gave medians of 10.65 vs 10.21 ms (SQLite) and 10.82 vs 10.51 ms (text) for `-n 2` vs `-n 8`. The six-match fixture and process noise do not establish a speedup, production cost, or latency bound.

## Integration boundary

Use the same selection in the shared search engine if it graduates. Keep the best original eligible match as the score-floor anchor even when already seen. Distinguish no match, exhausted, and window-limited. Keep ordinary CLI search and automatic pitfall snapshots unchanged. The current `-session` parameter records telemetry, not delivery.

| Surface | Signal already present in source | Remaining check before enabling suppression |
|---|---|---|
| Hermes | [Provider context-generation and switch callbacks](../../plugins/hermes/memcue/__init__.py) | Verify complete prior tool output in the model-bound context, not just the callback or transcript. |
| Pi, OpenCode, DeepSeek Harness | [Pi session ID and compaction](../../plugins/pi/src/extension.ts), [OpenCode session/compaction hooks](../../plugins/opencode/src/index.ts), [DSH session and compaction events](../../plugins/deepseek-harness/src/index.mjs) | Identify the user-turn boundary, confirm complete result delivery and test output replacement in each host. |
| Claude Code, Codex, Qwen Code, Kimi Code | [Claude session bridge](../../plugins/claude-code/hooks/register.js), [Codex hooks](../../plugins/codex/hooks/hooks.json), [Qwen hooks](../../plugins/qwen-code/hooks/hooks.json), [Kimi lifecycle hooks](../../plugins/kimi-code/README.md) | Verify propagation of a trusted context token into fresh launcher processes and delivery acknowledgment, including hooks-disabled and truncated output paths. The hook having a session ID does not prove either. |

Start within one user turn/context generation, keyed by integration, fact base and context. Do not make the model track an exclusion list. When context identity or delivery is uncertain, prefer a repeat to a hidden fact. If fresh launcher processes need shared local state, it should be disposable metadata, not part of fact history or cross-machine sync. Host-specific observation, tokenizer/model costs, PostgreSQL and server replicas were not exercised. Text history and SQLite exercise different storage paths, not different rankers.

Before changing defaults, run a paired model tool-loop on a separate labelled set: capture exact model-bound results, retry count and final task correctness, including genuinely empty, exhausted, misleading-but-nonempty results and context replacement. Test at least one native tool and one hook/launcher using real boundary and delivery signals. Require no loss in the freshness, context reset and explicit reread controls. Treat increased novel delivery with no measured improvement in useful final answers as inconclusive.

## Reproduce

From a checkout of the evaluated revision, build the binary into an existing scratch directory; run the driver from this report's checkout:

```sh
(cd "$BASE_CHECKOUT" && go build -trimpath -o "$SCRATCH/memcue" ./cmd/memcue)
python3 -I docs/research/scripts/search_novelty_855.py "$SCRATCH/memcue" --scratch "$SCRATCH"
```

The driver prints per-call synthetic labels and counters. The temporary bases and fake project workdirs are removed on exit.
