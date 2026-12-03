# Repeated search: tool-result delivery and model pilot (#855)

This extends the [model-free selector replay](search-novelty-855.md). No production code, settings, or memory data changed.

## Native wire check

The real Hermes Agent 0.23.5 used the memcue provider and sent Chat Completions requests to a scripted loopback endpoint. The actual Claude Code 2.1.301 client sent Anthropic Messages requests to a separate run of that endpoint and executed a fixture launcher over the same memcue CLI (0.41.3 at `933fe1619ced623f61547b8ac4737feeddfcc238`). Both clients ran with disposable homes, synthetic data and a loopback-only credential. The replies were scripted to exercise the hosts, not evidence of model decisions.

| Host | Generation requests | Complete matching tool receipts in successive requests |
|---|---:|---|
| Hermes native tool | 4 | 0, 1, 2, 0 |
| Claude Code shell launcher | 3 | 0, 1, 1 |

- **Hermes:** both whole native results were visible by call 3, linked to distinct tool-call IDs. Call 4 ran the same agent with explicitly empty history and carried neither receipt. This is an observed context replacement, not automatic compaction. Session-wide `seen` would be wrong here.
- **Claude Code:** `SessionStart` and `UserPromptSubmit` fired once; `PostToolUse` fired for both shell calls. A UUID exported by the startup hook reached both fresh launcher invocations. Both subprocesses ran the real search, but the second launcher deliberately emitted only the first 32 bytes. Its receipt was present on the wire but did not contain a full fact. Session identity and tool completion alone cannot establish delivery. This fixture simulates partial output; it does not claim the host truncated it automatically.

Local preflight failures were in the fixture: resolving the Hermes interpreter symlink exited its venv; a JSON-only endpoint did not meet the streaming request; an empty Hermes toolset did not expose the provider tool. The successful checks use the venv interpreter path, handle the actual stream shape, require the tool in the advertised set, and assert complete bodies in linked receipts. Neither wire check calls an inference provider.

### Native lifecycle follow-up

| Test | Complete matching receipts before → after the boundary |
|---|---|
| Hermes manual compaction | 2 → 1 |
| Claude Code restart with `--resume` | 1 → 1 |

Hermes used the shared native manual compaction path with a scripted summarizer and synthetic history long enough to compact. The harness required a committed result and verified the summary and surviving tool-call ID on the next outbound request. The initial assumption that both receipts would disappear was wrong: the first complete receipt remained, while the second did not. This is not evidence about automatic compaction or how a real summarizer would rewrite the fact. The released Claude Code client restarted, emitted a new `SessionStart` and `UserPromptSubmit` for the same UUID, and sent the previous full receipt and the shortened receipt in its very first resumed request. The shortened receipt still did not contain a complete fact. The lifecycle wire tests still use a scripted loopback endpoint; neither is an inference test.

A separate native route check ran Claude Code 2.1.301 against DeepSeek's Anthropic-compatible endpoint with the explicit `deepseek-flash` model, `--bare`, no callable tools and a disposable home. A one-turn smoke returned the exact marker. In a two-invocation test with a different synthetic prompt, a fresh process using `--resume` returned the exact code from the first user turn, with the same session UUID and the same reported model. This checks the route and text retention, not hook or tool-result behavior with DeepSeek. No shared Claude configuration or credentials were modified.

**Consequence:** prefer deriving already-known versions from complete, still-present tool results where the integration can inspect them. Compaction can remove only some receipts, while resuming can retain them. A generation reset is conservative but may repeat facts; a session-wide seen set may hide them. For a CLI host, a propagated key is only a namespace; do not suppress facts until the integration has a conservative result acknowledgment and invalidation policy. Keep stateless fallback.

## Paired model pilot

The frozen [driver](scripts/search_novelty_model_855.py) ran six authored synthetic cases once per arm, in randomized within-case order (seed 855). The provider reported `gpt-4.1-mini-2025-04-14` for every request through the requested `openai/gpt-4.1-mini` route. This model only saw synthetic inputs and a read-only search tool, not either native client's configuration or context. Both arms used the same instructions, relevance floor and limit 2. The candidate selected unseen versions from up to eight eligible native hits. No retry was forced. The frozen oracle required at least one search, a completed answer, and the exact fixture code sequence or `UNKNOWN`, ignoring case and surrounding whitespace. The budget was six requests and five searches per episode, with `max_tokens=192` per request and no application-level retries.

| Metric | Baseline | Backfill |
|---|---:|---:|
| Completed episodes | 6 | 6 |
| Correct (frozen exact-format oracle) | 2 | 2 |
| Model requests | 12 | 13 |
| Searches | 6 | 7 |
| Repeated fact bodies | 0 | 0 |
| Provider-reported input tokens (no missing observations) | 1,841 | 2,079 |
| Provider-reported output tokens (no missing observations) | 245 | 248 |

Both arms got the two negative controls right under the exact-format oracle. Both gave the correct codes for the two-code and easy cases in prose instead of the required format. Both missed the paraphrase target. Descriptively, only backfill gave the correct current code (also in prose), but it was also the only arm to issue a second query in that case. A model-free rerun of **those same two queries** through both selectors returned the same ordered lists on both arms: `[background, retired]`, then `[current]`. This apparent gain demonstrates the benefit of the second query in that episode, **not** a benefit attributable to backfill. Neither arm produced a repeated body or triggered the exhausted response during inference. The fixed replay, not this pilot, exercised those paths.

**Natural-loop verdict:** inconclusive for answer quality and token savings. No observed inference call exercised the proposed difference in selection.

## Controlled repeat diagnostic

In a separate two-case [diagnostic](scripts/search_novelty_retry_855.py), both arms receive the same two scripted searches and the same first result. Only the final answer is generated by the same real model (four inference calls). This tests whether the model can use a new eligible fact or retain the old one on exhaustion, not whether it would search twice on its own.

| Case | Baseline second result → answer | Backfill second result → answer |
|---|---|---|
| Required code below top 2 | Repeats both earlier results → `UNKNOWN` | Delivers the previously unseen code → `INDIGO` (correct) |
| Required code already visible | Repeats the earlier code → `HEATHER` (correct) | `exhausted` → `HEATHER` (correct, read from the prior result) |

The final requests used 267 vs 259 and 214 vs 206 provider-reported input tokens, respectively. One positive example and one retention control establish a possible benefit, not a population estimate. Keep this candidate for testing, but do not change defaults based on two controlled cases. Remaining gates include answer quality on natural retries, automatic compaction, and a delivery acknowledgment mechanism that works on a shipping launcher. PostgreSQL, server replicas and additional agents are not qualified.

## Reproduce the native wire check

Build the evaluated CLI as for the [selector replay](search-novelty-855.md#reproduce), then run:

```sh
python3 -I docs/research/scripts/search_novelty_wire_855.py hermes "$SCRATCH/memcue" "$HERMES_PYTHON" \
  --hermes-core "$HERMES_SOURCE" --scratch "$SCRATCH"
python3 -I docs/research/scripts/search_novelty_wire_855.py claude "$SCRATCH/memcue" "$CLAUDE_EXECUTABLE" \
  --scratch "$SCRATCH"
# Add --compact to the Hermes command for manual compaction,
# or --resume to the Claude command for a native restart and resume.
```

Use the native Claude executable, not a login wrapper. The shell launcher is a fixture; the shipping Claude plugin and other transports were not altered or qualified by this run.

## Reproduce the model pilot

```sh
python3 -I docs/research/scripts/search_novelty_model_855.py "$SCRATCH/memcue" --scratch "$SCRATCH"
# Optional inference; only on the synthetic cases, with RouterAI authentication already configured.
python3 -I docs/research/scripts/search_novelty_model_855.py "$SCRATCH/memcue" \
  --scratch "$SCRATCH" --live "$SCRATCH/pilot.jsonl"
python3 -I docs/research/scripts/search_novelty_retry_855.py "$SCRATCH/memcue" --scratch "$SCRATCH"
python3 -I docs/research/scripts/search_novelty_retry_855.py "$SCRATCH/memcue" \
  --scratch "$SCRATCH" --live "$SCRATCH/retry.jsonl"
```

Commands without `--live` use scripted endpoint callbacks to test the broker and the selected result sets without inference. Commands with `--live` ask the model anew; its responses need not be identical to the documented runs.
