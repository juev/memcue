# Mem0 OSS as a Hermes memory arm (#871)

This report separates transport/storage verification, real extraction/retrieval, and model decisions. Results are not pooled with the [Hermes pilot](provider-comparison-871.md) unless the write and read protocols match.

## Versioned setup

The Hermes catalog at [`0d114645`](https://github.com/NousResearch/hermes-agent/blob/0d1146454c1f98757ec420f14ab480c29dc8367e/plugin-catalog/mem0.yaml) lists **community** plugin `mem0` version **1.3.0**, pinned to [the Mem0-maintained plugin at `43849c6`](https://github.com/mem0ai/mem0/tree/43849c6e9d4d773b83a8144b6373aedc67241a5d/integrations/hermes-plugin-mem0). The SDK is [`mem0ai==2.2.0`](https://pypi.org/project/mem0ai/2.2.0/), with `qdrant-client==1.20.1` and `ollama==0.6.1` ([complete dependency pin](provider-comparison-871/mem0/requirements.txt)). This setup uses file-backed Qdrant and local SDK history, not Mem0 Cloud or a Qdrant service. The probe turns SDK telemetry off and allows only specified Ollama HTTP paths on loopback. The reader's Hermes Codex OAuth/Responses credential is neither needed nor exported for these runs: the SDK's stock OpenAI extraction path is Chat Completions, a distinct integration.

| Component | Real-inference configuration |
|---|---|
| Inference server | [Ollama `v0.40.22`](https://github.com/ollama/ollama/releases/tag/v0.40.22), loopback, cloud features off, context 8192 |
| Extractor | `qwen2.5:1.5b-instruct-q4_K_M`, temperature 0, output limit 320, top-p 1 |
| Embedder | `qwen3-embedding:0.6b-q8_0`, 1,024 dimensions |
| Scope | one synthetic user/agent, new vector store per case, no native repository partition asserted |
| Sync and search | background sync capped at 450 characters per role, rerank off; optional NLP/BM25 extras not installed |

The [probe](provider-comparison-871/mem0/smoke.py) checks exact server and model manifest digests in local-model mode; the runner reads a pinned release archive and verifies its published SHA-256 before unpacking it. Its [installer](provider-comparison-871/mem0/install.sh) and [runner](provider-comparison-871/mem0/run.sh) take a disposable Python environment and pinned Hermes source tree. Both configuration and evidence are synthetic; no production notes, conversation history, installed plugins, or credentials are carried into CI.

## Verified with HTTP fixtures (no inference)

Two isolated runs, one after a clean dependency reinstall, returned byte-identical [evidence](provider-comparison-871/mem0/evidence.json). The real Hermes loader, Mem0 provider, SDK, and local stores accepted an explicit write, captured a background turn, reopened the vector store in a fresh provider instance, found both facts, and produced a native prefetch hit. The local SQLite history passed integrity checking. The intercepted calls included one JSON chat and six embeddings. Their responses were deterministic transport fixtures, **not** model outputs or recall measurements.

## Real extraction and retrieval

Two hosted CPU runs at the 90-second bound ([first](https://github.com/juev/memcue/actions/runs/49096131329), [repeat](https://github.com/juev/memcue/actions/runs/49096330128)) verified the pinned server/models and reached explicit write/read, but automatic extraction timed out. In a [separate run with the same model pins](https://github.com/juev/memcue/actions/runs/49096617444), the short direct chat warmup completed (three tokens, 1.607 s model load), but the real Mem0 extraction still exceeded a 180-second HTTP bound. On every attempt, the subsequent search returned only the manually written control. There is no successful automatic capture or diagnosis of the timeout's root cause. These are observed failures of this CPU configuration, not evidence of an inherent Mem0 latency or quality limit.

The background six-case pilot was gated on successful automatic capture, so it never ran. The independent explicit-write pilot bypasses extraction via `mem0_add`/`mem0_update`/`mem0_delete` and uses real embeddings. It reopens the provider, then records native prefetch and explicit search of the same questions. Time to first observation includes write and first search, not the instant a write became visible. A reader consuming fixed search outputs cannot test iterative model-generated queries without a live backend. Never interpret an empty prefetch as proof of a missing fact when explicit search succeeds.

### Explicit tools and real embeddings: measured separately

[Hosted run 49097121646](https://github.com/juev/memcue/actions/runs/49097121646) passed and produced [six rows](provider-comparison-871/mem0/explicit-results.json) with the verified fixture hash, 25 real embedding calls and no extraction calls. Each case used one synthetic seed rule or a foreign-project distractor, not the full shared 28-fact corpus from the lexical diagnostic. The reader provider was reopened on the same file-backed store.

- Both prefetch and explicit search returned each of the four expected facts, including the paraphrase `P01` and cross-language `X01`. `U01` showed the current value only. `N01` returned nothing after explicit deletion. `S04` still exposed the Acorn rule in Junco; the project restriction traveled as text, not as an enforced filter.
- On that runner, medians were 227.5 ms for write plus first search, 68.5 ms for new-session prefetch, and 135.5 ms for prefetch plus explicit search and close. These are combined backend timings for this setup, not latency of a complete model turn or a matched comparison against the lexical workers.
- With only the [fixed search evidence](provider-comparison-871/evidence_reader.py), `gpt-6.2-sol` gave [6/6 exact answers](provider-comparison-871/mem0/reader-results.jsonl), including `UNKNOWN` for both negative cases. The six requests used 612 input and 39 output tokens; median reader time was 1,880 ms. The data favors testing multilingual semantic retrieval as a separate mechanism, not switching on a six-case result with different indexing and seeded-note density. It does not establish automatic capture, project isolation, or live agent performance.

### Matched corpus: search with real embeddings

[Hosted run 49097479054](https://github.com/juev/memcue/actions/runs/49097479054) used the same 31 initial texts, six explicit corrections, three withdrawals and 36 raw questions as [Stage 1](provider-comparison-871.md). It reopened the provider and issued one top-five query per case, without scope hints or reranking. [Raw results](provider-comparison-871/mem0/matched-search-results.json) contain 36 unique cases with the verified fixture hash and 82 observed Ollama embedding requests for writes, edits, lookups and search combined. No extraction call ran. Mem0 does not provide the repository selector tested separately for memcue; the same profile held all 28 surviving texts.

| Measure | Mem0 dense | memcue default | Holographic (no embeddings) | OpenClaw keyword |
|---|---:|---:|---:|---:|
| Target first | 24/27 | 16/27 | 16/27 | 15/27 |
| Target in top five | **26/27** | 17/27 | 17/27 | 18/27 |
| Paraphrase target in top five | **6/6** | 0/6 | 0/6 | 1/6 |
| Cross-language target in top five | **5/6** | 2/6 | 2/6 | 2/6 |
| Any result on negative questions | 9/9 | 8/9 | 8/9 | 9/9 |
| Other project's rule on scope negatives | 3/3 | 3/3 | 3/3 | 3/3 |
| Stale text on update/withdrawal questions | 0/9 | 0/9 | 0/9 | 0/9 |

Mem0 filled all 180 result slots; only `X04` missed the top five. Median Mem0 tool time was 40.142 ms including the local embedding request, not directly comparable to different hosts or to CLI startup time. With a small authored corpus and a dense engine that fills every slot, higher hit rate is not evidence of better scope, abstention, or low context overhead. This is evidence for a scoped semantic-retrieval experiment, not for adopting Mem0's whole memory lifecycle.

The common `gpt-6.2-sol` [fixed-evidence reader](provider-comparison-871/evidence_reader.py) gave [6/6 exact decisions from these matched search results](provider-comparison-871/mem0/matched-reader-results.jsonl), versus OpenClaw 5/6 and the two other search tools 4/6 in the earlier [fixed-reader run](openclaw-memory-871.md#fixed-evidence-reader-diagnostic). It abstained even when Mem0 filled all five slots on both selected negatives. The six Mem0 requests used 890 input and 39 output tokens with 2,458.5 ms median request time. This was one reader draw per question, no native model tools, no seed dialogue, and no test of automatic capture; the corpus advantage should be confirmed on held-out material before recommending a change.
