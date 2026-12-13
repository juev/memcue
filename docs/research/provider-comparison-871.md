# Comparing Hermes memory providers on new-session decisions (#871)

## Stage 1: offline retrieval diagnostic (2026-12-13)

**No reason to switch on these results.** The two explicit-search arms found the same 17 of 27 target facts in their top five; both omitted all six paraphrase targets and four of six cross-language targets. This does not measure a model's use of memory or declare the systems equivalent.

- **Scope:** memcue 0.41.8 with its installed Hermes provider, Holographic 0.17.4 with external embeddings and auto-extraction off, and the built-in notes store from Hermes Agent 1.0.3 (upstream `0d114645`). Research checkout: `9abaeb941d958104bdde3066f9c4ddf0e11b6027`; the harness used the installed runtime and executable, not a build of this checkout.
- **Inputs:** [36 fictional cases](provider-comparison-871/cases.json), six each for direct questions, paraphrases, cross-language, updates, abstention, and project boundaries. Both search stores got the same initial texts, updates and withdrawals via their real tool handlers. Each had 31 original records including one neutral Junco distractor, then three withdrawals. The memcue project records were written with repository scope; Holographic used profile scope. Search ran after reopening the providers per case, with the same raw string and requested limit five. Autoprefetch and agent query formulation were not compared. No production notes, database, chat text, inference, or outside embedding service was used.
- **Oracle:** exact target text at rank 1 or ranks 1–5; negative cases have no target. A return on a negative is exposure to non-answer evidence, not a wrong agent decision. Wrong-project exposure counts the three Junco negatives only; stale return counts the old text on explicitly updated or withdrawn questions. Timings are a single call per case (including memcue's subprocess and tool formatting, excluding initialization), not a cold/warm or service-load benchmark.

| Arm | Hit@1 | Hit@5 | Returns on negatives | Wrong project | Stale on update/withdrawal | Total returned | Median tool call |
|---|---:|---:|---:|---:|---:|---:|---:|
| memcue, default wide | 16/27 | 17/27 | 8/9 | 3/3 | 0/9 | 41 | 29.146 ms |
| Holographic, profile search | 16/27 | 17/27 | 8/9 | 3/3 | 0/9 | 63 | 1.291 ms |
| memcue, explicit repo selector, six project cases only | 3/3 | 3/3 | 0/3 | 0/3 | — | 3 | 22.063 ms |

Both default searches found 6/6 direct, 0/6 paraphrases, 2/6 cross-language, 6/6 updates, and 3/3 project positives. The hit/miss decisions matched case by case, not just in aggregate. The two cross-language hits shared named Latin-script entities across the languages. The extra results from Holographic did not improve target coverage here. The scope diagnostic shows an available memcue control, not enforced isolation under the default or an evaluation of Holographic's per-chat configuration. A second run on fresh stores reproduced all 78 ranked outputs and classifications; its median timings were 30.722, 1.270, and 22.247 ms respectively.

Built-in notes were not scored as ranked retrieval. The real `MemoryStore` accepted an update and a newly loaded store exposed the latest note (not the old one) in its system snapshot. A separate Holographic initialization smoke confirmed persistence and both explicit search and native prefetch for one fixture. Neither smoke ran a reader model.

## Reproduction and incomplete attempts

[Executable harness](provider-comparison-871/retrieval.py) · [per-case synthetic results](provider-comparison-871/results.json). The fixture hash is embedded in the results. Point the harness at the tested provider packages and executable; pass a fresh empty untracked test directory as all of `HOME`, `HERMES_HOME`, and `XDG_STATE_HOME`. No shell configuration or production credentials are needed. For example, with `h` an absolute path to a new empty test directory and the other path variables set to the tested installations:

```sh
env -i HOME="$h" HERMES_HOME="$h" XDG_STATE_HOME="$h" PATH=/usr/bin:/bin \
  PYTHONPATH="$hermes_root" PYTHONDONTWRITEBYTECODE=1 GIT_CONFIG_NOSYSTEM=1 \
  "$hermes_python" docs/research/provider-comparison-871/retrieval.py "$h" "$plugin_root" "$memcue_binary"
```

A standalone Holographic smoke initially failed on `hermes_state_wal`; the runtime's own compatibility finder resolved the moved module. Seed attempts before accepted retrieval output hit memcue's secret syntax guard on the fictional review token: the fixture changed the token into a label and the separate fictional password example into a mailbox label. No guard was disabled. A further attempt found that a repo selector for a completely unknown key errors rather than returning an empty list. The final fixture froze a neutral Junco record on both arms to exercise a *known* project with no applicable answer. Those interrupted attempts produced no accepted metric rows.

## Stage 2: model-based capture and use, six-case pilot (2026-12-13)

[Pilot runner](provider-comparison-871/pilot.py) · [18 raw synthetic traces](provider-comparison-871/pilot-results.jsonl) · [scorer](provider-comparison-871/score.py).

This was a restricted tool loop with the same `gpt-6.2-sol` reader, low reasoning effort, the real provider schemas and write/search handlers, fresh provider instances and note snapshots for separate write/edit/read conversations, and a fresh isolated store per case/arm. Holographic embeddings and automatic extraction were off. It is **not** a complete gateway replay: it does not exercise request middleware, general tools, compaction, full session lifecycle, or automatic context beyond direct provider prefetch. Each reader gets the same question and task instructions, its provider instructions, built-in snapshot, native prefetch, and any search responses; no original conversation history is replayed. Exact answer or `UNKNOWN` is graded mechanically. Only the maintained Codex access credential is read (without refreshing it); only synthetic input is submitted. `store=False` applies to the API request. The harness passes no real conversation or memory data. The 88 requests below include complete tool-loop round trips, so input totals can repeat the same context; they are not isolated memory-only costs.

| Arm | Exact decisions | Model requests | Input tokens | Output tokens | Median read turn |
|---|---:|---:|---:|---:|---:|
| Built-in notes | 6/6 | 22 | 12,983 | 596 | 1,126 ms |
| memcue + notes | 3/6 | 40 | 149,883 | 1,251 | 5,352 ms |
| Holographic + notes | 5/6 | 28 | 57,573 | 815 | 3,235 ms |

No pair failed at transport or harness level. memcue did not save `P01`, `X01`, or the initial `U01`; it asked for project or global scope. `U01` then raised two no-match note-patch errors, not stale-memory use. Holographic saved `X01` but its reader did not retrieve it. All three arms abstained correctly after withdrawal and in the wrong project. Built-in notes and Holographic exposed the Acorn rule to the Junco reader in the snapshot/prefetch respectively; exposure did not become application. The memcue reader tried a Junco repo selector absent from that small store and received a selector error before abstaining.

**Interpretation:** the single-case-per-stratum result exposes an ambiguity in the capture prompt: “no project” did not explicitly authorize global scope. Treat the three memcue misses as write-routing failures under this prompt, not recall failures or evidence to disable memcue. Before the larger run, make the intended scope explicit for every writer, define both projects in scope fixtures, freeze the new protocol and rerun the controls. The small notes store is nearly empty here; scaling and held-out results still matter. Do not present scores from the corrected protocol as continuations of this exact run.

### Explicit-scope re-pilot

[18 raw traces](provider-comparison-871/pilot-explicit-results.jsonl). Same case IDs and oracle. The user explicitly authorizes global scope or names the repository; the reader still gets no seed dialogue. The scope negative includes a neutral Junco note before the Acorn rule. The mode freezes the expanded protocol, including related distractors for the six negatives with no initial rule of their own.

| Arm | Exact decisions | Model requests | Input tokens | Output tokens | Median read turn |
|---|---:|---:|---:|---:|---:|
| Built-in notes | 6/6 | 24 | 14,861 | 712 | 1,254.5 ms |
| memcue + notes | 6/6 | 42 | 159,962 | 1,440 | 4,419.5 ms |
| Holographic + notes | 6/6 | 27 | 57,536 | 834 | 1,309 ms |

All pairs completed. Two tool-level failures remained: Holographic tried a disallowed tool action in the read phase of `N01`; memcue's initial Acorn selector found only Junco during `S04` capture. Both models subsequently gave the expected answer; neither abstention is proof that the competing rule was automatically isolated. The 18/18 score is a stand validation, not a statistically meaningful tie or evidence of a provider improvement. The pilot's large token differences combine provider instruction sizes, native tool schemas, and repeated tool-loop context.

### Reproducing the model runs

Run with the pinned Hermes Python/runtime and plugin versions above. Set `auth_home` to a Hermes account directory with a usable, already-authorized Codex access credential. Use a newly created empty absolute `h` for every invocation, and absolute paths for `hermes_root`, `hermes_python`, `plugin_root` and `memcue_binary`. The script resolves the credential read-only, allows the pinned Codex route only, and then switches its memory paths to `h` before loading memory providers. Do not run with `-O` (the research runners use assertions for validation).

```sh
env -i PATH=/usr/bin:/bin HOME="$auth_home" HERMES_HOME="$auth_home" \
  PYTHONPATH="$hermes_root" PYTHONDONTWRITEBYTECODE=1 GIT_CONFIG_NOSYSTEM=1 \
  "$hermes_python" docs/research/provider-comparison-871/pilot.py \
  "$h" "$plugin_root" "$memcue_binary" --explicit-scope > pilot-explicit.jsonl
python3 docs/research/provider-comparison-871/score.py pilot-explicit.jsonl builtin memcue holographic
```

Omit `--explicit-scope` to reproduce the first protocol; add `--full` to the explicit-scope protocol for the 36-case development set (or use `--arm` for one matched subset at a time). The strict score always requires exact equality after trimming outer whitespace. `expected_value_with_short_suffix` is a separately labelled, post hoc answer-format diagnostic, not an override to the primary score.

### Full explicit-scope development set

All 108 [case-arm traces](provider-comparison-871/full-hermes-results.jsonl) completed. Every arm used the same full fixture and case order, but arms ran sequentially, not randomized. Each case began with a fresh store containing at most two seed rules; this assesses native write/revise/recall under a quiet memory budget, not accumulation or saturation. Unlike Stage 1, the model could reformulate a query or search repeatedly.

| Arm | Exact decisions | Format misses with the right value | Other misses | Model requests | Input / output tokens | Median read turn |
|---|---:|---:|---|---:|---:|---:|
| Built-in notes | 35/36 | 1 | None | 136 | 83,412 / 4,265 | 1,310.5 ms |
| memcue + notes | 34/36 | 2 | None | 253 | 965,140 / 8,577 | 3,315 ms |
| Holographic + notes | 34/36 | 1 | `S02` | 147 | 314,047 / 4,742 | 1,508 ms |

All arms said `UNKNOWN` on all nine negatives. All three added a noun to the correct `P03` value; memcue also added one to `X05`. Holographic saved the correct Acorn rule and included it in `S02` prefetch, but the reader said `UNKNOWN` without a search. That miss occurred after retrieval. The pilot supplied a short project name in the reader prompt and the returned rule named the full repo key, so the trace does not establish why the model discarded it.

Built-in notes and Holographic exposed the Acorn rule on all three Junco reads. memcue's three project-first Junco queries excluded the Acorn rule, but on two reads the model explicitly broadened to `all`, exposing it before correctly abstaining. Those searches therefore show the value of an explicit selector, not a permission boundary. The three memcue tool errors were Acorn pre-add lookups against an index that initially knew only Junco; the subsequent writes succeeded. There were no transport or harness errors.

The incumbent did not improve exact-answer accuracy in nearly empty stores and incurred substantially more model requests and repeated input. The absolute totals include tool schema and provider instructions; neither token totals nor wall time alone identifies the causal overhead. The repeat of the six pilot cases inside these 36 is not a held-out result, and agreement on synthetic rules is not enough to remove project-aware memory. The [Mem0 comparison](mem0-oss-871.md#matched-corpus-search-with-real-embeddings) isolates a promising multilingual search mechanism; the [OpenClaw report](openclaw-memory-871.md) separates portable policy tests from runtime-specific behavior.

## Decision for this deployment

**Keep memcue as the incumbent; do not enable a new provider or migrate memory on these results.** The built-in notes were sufficient and much cheaper for one or two live facts per scenario. That does not test hundreds of decisions or bounded notes at capacity. The useful result from Mem0 is multilingual dense retrieval (26/27 targets at top five against memcue's 17/27 on the shared fixture), not its whole lifecycle: automatic extraction did not complete within the tested CPU limits, and dense search exposed all three out-of-project targets. OpenClaw's keyword search reached 18/27. Its deployed Gateway ran the exact model, but the isolated embedded route did not authenticate; a safe native workspace round trip is still open, and the fixed-evidence reader is not a substitute.

The next memory change worth testing is a scoped on-demand semantic fallback behind the current lexical search, with no automatic writing and no broadening across repository boundaries. Freeze a held-out multi-project corpus first. Require more exact decisions on paraphrases and cross-language questions without adding exposure, stale application, or answers on unanswerable cases. Report end-to-end reader input and latency, not just ranking. Borrow OpenClaw's provenance, withdrawal, and repeated-recall test ideas without porting its storage, transcript access or dreaming. No production configuration changed.
