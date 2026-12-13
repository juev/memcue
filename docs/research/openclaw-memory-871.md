---
title: "OpenClaw native memory and what transfers to Hermes (#871)"
date: 2026-12-13T09:55:47+00:00
---

# OpenClaw native memory and what transfers to Hermes (#871)

## Abstract

**Decision:** keep Hermes + memcue as the incumbent. OpenClaw is a separate runtime arm, not a storage adapter or a drop-in replacement. Both already separate curated notes from explicit recall; the smallest transfers are a reviewed import of durable notes, if needed, and tests for separation of current rules, history, provenance and permissions. Test OpenClaw's keyword-only path before testing hybrid retrieval, automatic recall, compaction flush or dreaming.[^9][^10][^29][^34]

## Introduction

This is the preliminary source review for Stage 4 of [#871](https://github.com/juev/memcue/issues/871), with observed CLI results in a separate section below. The [Stage 1 Hermes report](provider-comparison-871.md) measured explicit search: both default search arms found 17/27 targets at top five, and all three project negatives surfaced out-of-project results; the explicit memcue repository selector returned none on those negatives. No live configuration or private corpus was used.

## Version and evidence

- **Exact prior-runtime target:** OpenClaw `v2026.11.10`, annotated tag object `891104d3aa179575da9ed39cf3db1b287ac92759` → commit `6ea542fd97e2876aa4c871ccc494ed5419a03c5c`. Its source manifest says `2026.11.10`. The tag was made on **November 25, 2026 at 02:41:55 UTC**; npm records publication at **05:07:34 UTC**, and the GitHub release at **05:42:47 UTC** that same day. November 10 is part of the version label, not the publication date. This verifies upstream identity, not the old deployment's image digest, settings or data.[^1][^2][^3][^4]
- **Current reference, not baseline:** as checked on December 13, 2026, GitHub's latest stable release was `v2026.12.10` (published December 12, 2026 at 03:48:37 UTC; peeled commit `0f68edcaed4adacaf1ce2df4d887bf603949b664`). For example, live Dreaming docs and that later tag explicitly describe excluding `memory/dreaming/` reports from the index and refusing promotion into a symlinked `MEMORY.md`; the November Dreaming text does not make those promises. Live CLI docs also describe later explicit indexing failure/fallback reporting. Use the November handler and observed results for the November run, not current documentation as a compatibility contract.[^5][^6][^8][^17][^7][^28]
- **Comparison source:** memcue baseline `16b0fa0b047944211f4a84a5dad98f577f5f81fc` (v0.41.8 source at `9abaeb941d958104bdde3066f9c4ddf0e11b6027` plus Stage 1 documentation). The relevant memcue provider, bridge and store files match public upstream blobs at that release-preparation commit; inspected Hermes core files match upstream `0d1146454c1f98757ec420f14ab480c29dc8367e` byte for byte. This verifies the code comparison, not live feature activation.[^29][^30][^31][^32][^34][^35][^36]

## What native OpenClaw does at the pinned tag

| Layer | `v2026.11.10`: source and tagged documentation |
|---|---|
| **Durable workspace files** | Root `USER.md` is the compact user profile; root `MEMORY.md` is curated decisions and durable facts. Both can enter budgeted automatic context if eligible; truncation of a prompt copy is not file truncation. Dated `memory/YYYY-MM-DD*.md` files hold working notes; today's/yesterday's notes can be loaded on bare `/new` or `/reset`, which is not unconditional injection every turn. `DREAMS.md` is a review diary. File writes and indexing are distinct operations.[^9][^13] |
| **Index and rank** | Bundled `memory-core`/builtin indexes the root files and `memory/` Markdown in chunks (400 tokens, overlap 80 by default). The SQLite index lives in the selected agent database, alongside durable state; watching and synchronization can lag an edit. This is not a disposable database to delete to clear recall. SQLite FTS5/BM25 works independently of embeddings; hybrid uses weighted text/vector ranks, diversity and recency. The resolver sets vector/text weights to 0.7/0.3, MMR on and a 30-day decay half-life. `provider: "none"` intentionally selects FTS-only; the normal default is OpenAI embeddings, and degraded fallback is a separate state. Compare tagged backend/config, not QMD, PostgreSQL or other plugin results as if they were the same ranking path.[^10][^11][^12] |
| **Explicit search and reading** | `memory_search` finds chunks, `memory_get` opens a permitted workspace path/range; a hit can carry path, start/end lines, score, snippet and source. An indexed session hit is not a file `memory_get` may read; `sessions_search` and `sessions_history` enforce their own visibility checks. A path/line citation is evidence location, not a verified author or a permission grant.[^9][^11][^27] |
| **Automatic recall** | Curated bootstrap and eligible project/trigger context are distinct from tool search. Trigger recall uses the index without a separate recall-model call, admits eligible curated entries, and caps delivery at three; it does not inject raw transcript hits. Active Memory escalation is a separate, bounded blocking subagent with a different cost. `rememberAcrossConversations` defaults on for personal installs without configured DM isolation, not universally off; the protected path uses recognized same-agent private conversations, excludes the current one and rejects groups/channels and unknown sources. Ordinary experimental transcript indexing/visibility and protected Active Memory are distinct. Set both transcript switches explicitly for the diagnostic instead of relying on defaults.[^9][^13][^14][^11][^12] |
| **Compaction and flush** | In built-in compaction, older turns are summarized into a transcript entry and the recent tail is retained; this is not itself a durable fact write or transcript deletion. The default-enabled pre-compaction flush is a separate silent turn, using the session model/fallback and current authority. The builtin plan targets a standard daily note with append-only new content, not root notes or policy files. Read-only/no-workspace sessions skip the file plan; optional flush failure does not veto compaction. This path is not equivalent to ordinary search or Dreaming.[^15][^9][^16] |
| **Dreaming** | Default on at this tag with a managed cron sweep when enabled. Light stages/deduplicates, REM reflects, and Deep alone promotes into `MEMORY.md`. Deep gates by score, recall count and query diversity, rechecks live snippets, excludes `untrusted`/`system` candidates before the tool-free consolidation call, and validates the proposed operations (source links, prior-entry loss and prompt budget). The writer can fall back to append-only; preimages and review outputs are retained separately. Interactive transcript ingestion excludes runtime-marked recall to avoid relearning it; the tagged guide says transcript ingestion does not secret-mask input. These are mechanism and risk claims, not evidence that consolidation improves decisions.[^17][^9][^18] |

## Provenance, authority, scope and forgetting

**Provenance has three different meanings.** The tag's index can classify chunks as `owner`, `agent`, `untrusted` or `system` (including session kind and other metadata); tracked promotion markers point to separate source-session origin rows; the curated-write observer tracks a file-level write, not authorship for every line. Dreaming carries multiple tracked origins through merges. A non-owner or network-tainted tracked root-note write can quarantine that file from automatic context; external/shell edits are not fully observed. Tool-declared network taint is not exhaustive. An operator-controlled workspace is itself trusted input; neither a Markdown citation nor the runtime class establishes that a claim is true or current.[^13][^18][^9]

**Audience is not project ranking.** The runtime mints an audience from admitted session facts and lineage: owner DMs can get an owner-private audience, other eligible conversations get a grant tied to a session key and incarnation, and unverified lineage can be denied. This is separate from storage ownership (who may operate on the state root) and from operational approval (what actions a turn may take). Project annotations use normalized Git identity and recent active project keys; explicit ranked search boosts/demotes rather than partitions results, while automatic trigger/project delivery is narrower. A repository tag, shared workspace, or DM scope must not be treated as a tenant ACL. An old note about approval is not current authorization; enforce approval and isolation outside the memory text.[^19][^13][^21][^9][^11]

**Admission is not erasure.** Configurable exclusions apply to dreaming ingestion and session backfill, not ordinary transcript indexing, arbitrary filesystem tools or hooks. `openclaw memory forget` selects sessions in one agent (explicit IDs/keys; participant/hook selectors use session metadata, not a content search). Without `--dry-run` it mutates immediately; it marks the selected IDs forgotten before purge so transcript indexing, ingestion and backfill do not readmit them. Identifiable artifacts include marked promoted/derived entries, corpus lines, FTS/vector/index rows and associated state, exact quotations and selected rewrite material; a nonempty selection clears that agent's embedding cache. A mixed-origin marked entry is removed whole. Untracked prose, source transcripts, other agents' stores, exports and external backups need independent review; writing out-of-band is not scoped by this mechanism. Report the dry run and unresolved coverage, not a guarantee of deletion everywhere.[^18][^20][^21]

## Smallest transfers, in order

| Decision | Hermes/memcue seam and acceptance |
|---|---|
| **1. Reuse, don't port: split durable rules from history.** | Hermes already loads separately bounded `MEMORY.md`/`USER.md` into its built-in store. memcue adds explicit `memcue_search` and versioned model-directed writes, with Hermes `session_search` available for historical evidence. Start with the existing repository-first selector for a known project, not a broad default as an access boundary. For a one-time migration, review active source `USER.md`/`MEMORY.md` entries by meaning; merge only approved, non-conflicting, durable content through the destination note tool or correctly scoped memcue tools. Preserve source/conditions/expiry where applicable, check new-session load/search, and leave originals untouched. Never replace either destination file wholesale or migrate old approvals. No new runtime component.[^29][^30][^32][^34][^33] |
| **2. Transfer the provenance test before adding a schema.** | memcue's `source`/scope, version and retirement reason are useful but not authenticated source-session lineage. `on_memory_write` is a post-commit notification; it can pass metadata (including the exact previous note), not veto a native write. The mirror maps edits/removals made through the supported tool to the stored fact; direct edits can leave a stale mirror. Test origin, recall-echo, third-party/tool-derived claims, owner corrections and explicit withdrawals through each write path. If a real gap justifies a change, reuse host evidence if present and keep unknown provenance unknown; add removable source links only for a bounded, covered writer, not a global trust score. Keep `retire`/`reopen` separate from deletion: the exact scope/text guard does not block all paraphrases or delete history/transcripts.[^30][^31][^34][^33][^36] |
| **3. Only test a new delivery or checkpoint if the matched pilot exposes a loss.** | The existing memcue bridge puts the whole applicable repository-pitfall snapshot in the current model request's user-text slot when enabled; it does not need generic trigger matches or changes to the cached system prefix. Do not replace that contract with a top-k, a four-project LRU or a fuzzy trigger. Hermes has `prefetch`, provider hooks and an opt-in pre-compress checkpoint API; this memcue provider's `on_pre_compress` only bumps a delivery generation and does not persist extracted facts. If compaction is the demonstrated loss point, try an isolated bounded checkpoint on the supported seam before considering any capture loop. Prove hook/authority, payload, exclusions, failure behavior, and incremental cost; do not assume an available API is active.[^30][^31][^34][^35] |

**Do not port** OpenClaw's SQLite/FTS/vector/cache schema, Gateway ownership or audience code, workspace/bootstrap replacement, transcript corpus, standing-intent scheduler, Active Memory subagent, or periodic Light/REM/Deep promotion. Do not restore memcue's removed Dream background workflow on the strength of the architectural resemblance. Avoid any import of raw transcripts, generated diary text, private actor identities, credentials or source-runtime permissions. Test hybrid retrieval independently before adopting embeddings, ranking weights or trigger heuristics; the Stage 1 paraphrase misses identify a question to measure, not a winning design.[^10][^13][^14][^17][^33]

## Offline keyword smoke for Stage 4 — proposed, not run

Use an already provisioned **OpenClaw `2026.11.10`** executable and a Node version allowed by its package manifest (`>=24.16.0 <25` or `>=26.1.0`), on a disposable GitHub-hosted runner. Provision the pinned package separately from the offline operation; no `npx` download or onboarding in the smoke. Use a credential-free environment, an isolated state/config/workspace, and deny external egress during execution if making a network-isolation claim. `env -i` alone is not a sandbox. There is no Gateway startup here: `status`/`index` require exclusive local state ownership, and `search` runs locally when no matching Gateway owns the root (it can route to the owner otherwise). Use no SecretRefs. These commands may initialize or mutate the **disposable** local index even when named search/status.[^3][^23][^21][^26]

The tagged schema uses top-level `memory.search` and `agents.entries.<id>.memory.search` for overrides, not older `agents.defaults.memorySearch` examples. Fix the bundled memory slot; explicitly disable Active Memory, cross-conversation recall, experimental session indexing, vectors, cron/Dreaming and memory flush for this arm. `index` has no `--json` flag; inspect its exit and subsequent results rather than scraping its display as an API.[^24][^25][^22][^28][^17][^14]

```bash
# Prerequisites: an absolute path to the pinned executable in OPENCLAW_BIN,
# Node on PATH, jq, and RUNNER_TEMP from a disposable GitHub-hosted job.
set -eu
case "${OPENCLAW_BIN:?set the absolute path to the pinned executable}" in
  /*) ;;
  *) exit 2 ;;
esac
umask 077
root=$(mktemp -d "${RUNNER_TEMP:?use a disposable GitHub-hosted runner}/openclaw-871.XXXXXX")
mkdir -p "$root/home" "$root/state" "$root/tmp" "$root/workspace/memory"
jq -n --arg workspace "$root/workspace" '{
  agents: {defaults: {workspace: $workspace, compaction: {memoryFlush: {enabled: false}}}},
  memory: {search: {provider: "none", fallback: "none", sources: ["memory"],
    rememberAcrossConversations: false, experimental: {sessionMemory: false},
    store: {vector: {enabled: false}}}},
  cron: {enabled: false},
  plugins: {slots: {memory: "memory-core"}, entries: {
    "memory-core": {config: {dreaming: {enabled: false}}},
    "active-memory": {enabled: false}}}
}' > "$root/state/openclaw.json"
oc() {
  env -i PATH="$PATH" HOME="$root/home" TMPDIR="$root/tmp" \
    OPENCLAW_STATE_DIR="$root/state" OPENCLAW_CONFIG_PATH="$root/state/openclaw.json" \
    "$OPENCLAW_BIN" "$@"
}
cd "$root/workspace"
oc --version > "$root/version.txt"
grep -Eq '(^|[^0-9.])2026[.]11[.]10([^0-9a-zA-Z.-]|$)' "$root/version.txt"
printf '%s\n' '- cobaltjuniper: the review label is amber.' > MEMORY.md
printf '%s\n' '- pebblequartz: a neutral fixture remains after removal.' > memory/2026-01-01.md
oc memory index --agent main --force
oc memory status --agent main --json > "$root/status.json"
jq -e 'type == "array" and any(.[]; .agentId == "main" and .status.fts.available == true)' \
  "$root/status.json" > /dev/null
search() { oc memory search --agent main --max-results 5 --min-score 0 --json --query "$1"; }
search cobaltjuniper > "$root/positive.json"
jq -e '(.stale != true) and (.results | type == "array") and any(.results[];
  .source == "memory" and .path == "MEMORY.md" and
  .startLine == 1 and .endLine >= .startLine and (.score | type == "number") and
  (.snippet | contains("cobaltjuniper")))' "$root/positive.json" > /dev/null
search voidsycamore > "$root/negative.json"
jq -e '(.stale != true) and .results == []' "$root/negative.json" > /dev/null
rm MEMORY.md  # synthetic fixture only; this is source removal, NOT `memory forget`
oc memory index --agent main --force
search cobaltjuniper > "$root/removed.json"
jq -e '(.stale != true) and .results == []' "$root/removed.json" > /dev/null
```

**Output contract:** `status --json` emits an array of per-agent entries; successful `search --json` emits an object with `results`, not a bare array. Hits require `path`, `startLine`, `endLine`, `score`, `snippet`, `source`; `vectorScore`, `textScore`, `provenance` and `citation` are optional. Distinguish fresh `{"results":[]}` from `stale: true` (inspect `warning`/`action`), disabled success (`{"agentId":"main","status":"disabled"}`), and nonzero error with the CLI failure envelope. Do not treat a warning-free process exit alone as successful indexing. A later provenance fixture can preview `openclaw memory forget --agent main --session "$synthetic_session_id" --dry-run --json` using a real generated test-session ID. Check `dryRun`, selected `sessionIds`, artifact counts and intact source transcripts; this Markdown-only smoke neither constructs lineage nor tests purge.[^21][^27][^28][^20]

## Measured keyword-only diagnostic

[Hosted run 49095545803](https://github.com/juev/memcue/actions/runs/49095545803) installed pinned npm `openclaw@2026.11.10` on Ubuntu with Node 26.12.0; `--version` reported `OpenClaw 2026.11.10 (6ea542f)`. [Runner](provider-comparison-871/openclaw_search.py) and [36 per-case results](provider-comparison-871/openclaw-search-results.json). This is a separate executable from the shell example above. It indexes the same synthetic corpus into the same agent workspace, applies six file replacements and removes three files, indexes again, and performs each raw question with the stock score threshold and `--max-results 5`. `memory.search.provider=none`, source `memory`, cross-conversation recall and dreaming explicitly disabled; no Gateway or inference. Fixture SHA and 36 unique case IDs were checked against Stage 1.

| Stratum | OpenClaw targets in top five | memcue / Holographic targets in top five |
|---|---:|---:|
| Direct | 6/6 | 6/6 each |
| Paraphrase | 1/6 | 0/6 each |
| Cross-language | 2/6 | 2/6 each |
| Updated | 6/6 | 6/6 each |
| Project positives | 3/3 | 3/3 each |
| **Overall** | **18/27** | **17/27 each** |

OpenClaw had 15/27 at rank one, no stale returns on the nine update/withdrawal cases, a return on all nine negatives, and an out-of-project result on all three Junco negatives. Its 3.664 s median covers the entire CLI process on a different host; it cannot be compared with in-process provider lag. The project result measures single-workspace search, not separate agents/workspaces or access-control behavior. Source removal is not evidence of provenance-based `forget` or transcript erasure.

### Fixed-evidence reader diagnostic

The [reader script](provider-comparison-871/evidence_reader.py) sent `gpt-6.2-sol` each raw question, explicit project identity, and only the previously measured top-five text results, using the same instruction on all arms. No seed conversation, native workspace bootstrap, memory write, tools, vector stage, or model-generated retries were provided. All 18 [traces](provider-comparison-871/evidence-reader-results.jsonl) completed. OpenClaw gave 5/6 exact decisions; memcue and Holographic 4/6 each. All three returned `UNKNOWN` for the missing cross-language fact `X01`; only OpenClaw's result supplied the paraphrase answer `P01`. All three abstained on the wrong-project case despite exposure to a fact from Acorn. Aggregate input/output tokens were 815/37, 581/35, and 629/35 respectively; median reader-request times were 1,244.5, 1,174.5 and 1,044.0 ms. This isolates how search results affect a common reader, not what OpenClaw itself saves or decides.

## Native model preflight on the deployed 2026.12.10 build

The already-authorized Gateway on **OpenClaw 2026.12.10 (`0f68edc`)** completed two one-shot synthetic `infer model run --gateway --model openai/gpt-6.2-sol` probes with provider `openai`, the exact model, and the expected reply. The second response recorded 49 input and 8 output tokens and no fallback attempts. This is a newer runtime than the 2026.11.10 keyword experiment; do not pool the results. No new login or credential export was needed for Gateway inference.

The same model did not complete `agent exec` with a temporary workspace and default temporary state. The initial file-write request did not reach a successful model turn. A no-tool probe with the inherited route returned HTTP 401 (missing bearer/basic authentication); explicitly selecting the Codex Responses endpoint returned `No route-compatible authentication source is configured for openai.` The failed routes are distinct from successful Gateway inference. No synthetic memory write was confirmed. A session `cwd` is not a substitute for the agent's configured workspace, and the existing Gateway had only its regular agent. `sessions.create` supports an empty managed worktree, but the upstream test verifies the filesystem binding, not exclusion of the agent-wide memory index from the model context. No turns were sent this way. Scratch paths were removed; the Gateway was still healthy with the same container identity, start time and restart count. Do not use the regular agent's memory for the experiment or copy OAuth state to make the embedded command pass. The remaining prerequisite is an isolated workspace/session path on the authorized Gateway that also excludes production memory, or a separately authorized embedded profile. The independent-profile option below is not a requirement for using the current Gateway.[^40][^41]

### Multi-agent deployment preflight

On the authorized Gateway, a read-only inventory found one configured agent and zero channel bindings; both configured chat channels used the sole-agent fallback. In 2026.12.10 that fallback exists only for a one-agent roster. Adding an unbound second agent alone can therefore break delivery to the original agent. A temporary patch with the second agent unbound, the original agent kept as system owner, and both existing channels explicitly bound to the original agent passed `config patch --dry-run --json`. That initial step was schema validation only; the authorized live attempt is recorded below.[^42]

### Authorized temporary-agent run (2026-12-13)

The patch was subsequently applied and hot-reloaded with both existing channel rules pointing at the regular agent and the temporary agent unbound. The ordinary `config patch` rollback did not by itself restore the original config. During the transition OpenClaw materialized explicit agent ownership, the previously implicit main workspace (same effective path), and a `talk.agentId` targeting the same main agent. The first attempt aborted on the unexpected config delta. The rollback compared the three changed keys and the whole remaining config, then restored the verified original file byte for byte. No live credential transfer, config dump or restart was used.

On retry, the agent roster and intended patch were verified. The deployed plugin allowlist does not include `memory-core`; `memory status` returned the plugin-allowlist error before any model call. The separate file-only check left the plugin configuration untouched. Its first empty-workspace control was rejected by the Gateway before model invocation: `UNAVAILABLE` / `SessionMutationFactsUnavailableError: Session access facts are unavailable; retry after session storage is ready`. The targeted cleanup call also hit that session-storage error. After restoring the verified original configuration, the Gateway listed zero sessions for the test agent; no `MEMORY.md` was written. The owned test folders were removed; rosters and config were checked again. Gateway health, container identity, start time and restart count matched the baseline. No end-to-end channel-message probe was sent; preservation was verified at config/routing level only. The underlying session-storage cause was not isolated.

Do not score this as failed recall: there was no model turn, write, or retrieval. Keep the separate hosted keyword result and exact-model Gateway transport preflight. To resume native carryover, verify standalone session creation for a newly isolated agent before sending any fixture, and use an isolated instance with `memory-core` allowed if the test is intended to cover indexed recall rather than workspace bootstrap. No live plugin was enabled to get around the failure.

## Independent-profile alternative for the pinned 2026.11.10 build

The hosted standalone package passed CLI indexing and retrieval, but that runner had no model authorization. No native model call was attempted on that pinned build. Do not export an active OAuth grant to CI or import the live Hermes refresh grant into another client.

The smallest scoped follow-up is `openclaw agent --local --agent main --session-id <fresh-id> --message <synthetic-message> --json`, with the pinned version, empty scratch workspace/state, and independent OpenClaw-managed Codex OAuth authorization (`openclaw models auth login --provider openai --method device-code`). This is the embedded agent, not a Gateway. Source inspection supports pinning `openai/gpt-6.2-sol`, `agents.defaults.models["openai/gpt-6.2-sol"].agentRuntime.id: "openclaw"`, and an explicit configured model using `openai-chatgpt-responses` at `https://chatgpt.com/backend-api/codex`. The explicit route is a proposed transport setting, not a measured workaround. No fallback model or provider is allowed. Require a completed response with redacted evidence of the model, provider and runtime before scoring.[^37][^38][^39]

First, require one agent-issued synthetic workspace write and verify the text on disk. Ask the question with a different session ID and no earlier dialogue; record the visible bootstrap or search evidence, actual answer, usage and elapsed time. If that succeeds, run the six prespecified cases, including corrections and wrong-project abstention. This tests workspace memory. Protected cross-conversation transcript recall is a different feature: the published policy requires recognized private conversations for the same agent. Test it separately through two eligible private sessions on an isolated Gateway, not by labelling plain CLI invocations as private chat. Keep the source text out of workspace notes and verify retrieval before scoring the decision.[^37][^14]

## Conclusion

Keep Hermes + memcue for now. The observed keyword-search improvement is one case in a small development set; it does not offset unresolved isolation, capture or runtime differences. Port test cases for provenance, withdrawal, and recall echo, not storage or maintenance jobs. The CLI results do not exercise automatic trigger/project delivery, private transcript recall, compaction flush or Dreaming. Even a matched decision gain across runtimes would not isolate a memory-engine effect.

## Quality Metrics

| Metric | Value |
|---|---:|
| Sources found | 42 |
| Sources read | 42 |
| Sources cited | 42 |

Counts cover the registered bibliography (primary docs, code and release metadata; one row per permalink), not exploratory requests or experiments. Local comparison and prior-stage evidence are identified above.

[^1]: OpenClaw v2026.11.10, GitHub release. https://github.com/openclaw/openclaw/releases/tag/v2026.11.10
[^2]: Annotated tag object (GitHub Git API). https://api.github.com/repos/openclaw/openclaw/git/tags/891104d3aa179575da9ed39cf3db1b287ac92759
[^3]: OpenClaw package.json at v2026.11.10. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/package.json
[^4]: npm registry metadata, OpenClaw `time["2026.11.10"]`. https://registry.npmjs.org/openclaw
[^5]: OpenClaw v2026.12.10, GitHub release. https://github.com/openclaw/openclaw/releases/tag/v2026.12.10
[^6]: OpenClaw, Dreaming (live reference). https://docs.openclaw.ai/concepts/dreaming
[^7]: OpenClaw, Memory CLI (live reference). https://docs.openclaw.ai/cli/memory
[^8]: OpenClaw, Dreaming at v2026.12.10. https://github.com/openclaw/openclaw/blob/0f68edcaed4adacaf1ce2df4d887bf603949b664/docs/concepts/dreaming.md
[^9]: OpenClaw, Memory overview (v2026.11.10). https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/concepts/memory.md
[^10]: OpenClaw, Builtin memory engine (v2026.11.10). https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/concepts/memory-builtin.md
[^11]: OpenClaw, Memory search (v2026.11.10). https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/concepts/memory-search.md
[^12]: OpenClaw, memory-search configuration resolver. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/src/agents/memory-search.ts
[^13]: OpenClaw, Memory architecture (v2026.11.10). https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/concepts/memory-architecture.md
[^14]: OpenClaw, Enable Active Memory. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/concepts/active-memory/enabling.md
[^15]: OpenClaw, Compaction (v2026.11.10). https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/concepts/compaction.md
[^16]: OpenClaw, Memory Core flush plan. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/extensions/memory-core/src/flush-plan.ts
[^17]: OpenClaw, Dreaming (v2026.11.10). https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/concepts/dreaming.md
[^18]: OpenClaw, Memory provenance and deletion (v2026.11.10). https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/concepts/memory-provenance.md
[^19]: OpenClaw, host memory-audience lineage and lease checks. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/src/plugins/memory-audience.ts
[^20]: OpenClaw, forget report, dry-run and mark/purge sequence. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/extensions/memory-core/src/memory-forget.ts
[^21]: OpenClaw, `openclaw memory` (v2026.11.10). https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/cli/memory.md
[^22]: OpenClaw, memory CLI command and flag registration. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/extensions/memory-core/src/cli.ts
[^23]: OpenClaw, config and state path resolution. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/src/config/paths.ts
[^24]: OpenClaw, strict memory-search config schema. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/src/config/zod-schema.memory-search.ts
[^25]: OpenClaw, Memory configuration reference (v2026.11.10). https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/reference/memory-config.md
[^26]: OpenClaw, CLI search owner/local dispatch. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/extensions/memory-core/src/cli-search-owner.runtime.ts
[^27]: OpenClaw, CLI search result contract. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/packages/memory-host-sdk/src/host/types.ts
[^28]: OpenClaw, CLI index and search handlers. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/extensions/memory-core/src/cli-index-search.runtime.ts
[^29]: Hermes, built-in notes and provider initialization. https://github.com/NousResearch/hermes-agent/blob/0d1146454c1f98757ec420f14ab480c29dc8367e/agent/agent_init.py
[^30]: Hermes, MemoryProvider contract. https://github.com/NousResearch/hermes-agent/blob/0d1146454c1f98757ec420f14ab480c29dc8367e/agent/memory_provider.py
[^31]: Hermes, pre-compress checkpoint and post-write dispatch. https://github.com/NousResearch/hermes-agent/blob/0d1146454c1f98757ec420f14ab480c29dc8367e/agent/memory_manager.py
[^32]: Hermes, bounded session search and transcript access. https://github.com/NousResearch/hermes-agent/blob/0d1146454c1f98757ec420f14ab480c29dc8367e/tools/session_search_tool.py
[^33]: memcue v0.41.8 source baseline, README. https://github.com/juev/memcue/blob/9abaeb941d958104bdde3066f9c4ddf0e11b6027/README.md
[^34]: memcue v0.41.8, Hermes memory provider. https://github.com/juev/memcue/blob/9abaeb941d958104bdde3066f9c4ddf0e11b6027/plugins/hermes/memcue/__init__.py
[^35]: memcue v0.41.8, Hermes request-context bridge. https://github.com/juev/memcue/blob/9abaeb941d958104bdde3066f9c4ddf0e11b6027/plugins/hermes/memcue-context/__init__.py
[^36]: memcue v0.41.8, retired/forgotten exact-claim guard. https://github.com/juev/memcue/blob/9abaeb941d958104bdde3066f9c4ddf0e11b6027/internal/store/store.go
[^37]: OpenClaw, embedded `agent --local` and session behavior. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/cli/agent.md
[^38]: OpenClaw, account authorization at the tested tag. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/docs/providers/openai/authentication.md
[^39]: OpenClaw, authored model routing policy at the tested tag. https://github.com/openclaw/openclaw/blob/6ea542fd97e2876aa4c871ccc494ed5419a03c5c/extensions/openai/provider-policy-api.ts
[^40]: OpenClaw 2026.12.10, workspace vs. working directory and bootstrap. https://github.com/openclaw/openclaw/blob/v2026.12.10/docs/gateway/config-agents/workspace-and-bootstrap.md
[^41]: OpenClaw 2026.12.10, empty-workspace session test. https://github.com/openclaw/openclaw/blob/v2026.12.10/src/gateway/server-methods/sessions-create-empty-workspace.test.ts
[^42]: OpenClaw 2026.12.10, agent entries and multi-agent routing. https://github.com/openclaw/openclaw/blob/v2026.12.10/docs/gateway/config-agents/entries-and-multi-agent.md
