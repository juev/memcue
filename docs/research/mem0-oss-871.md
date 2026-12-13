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

The [first hosted CPU run](https://github.com/juev/memcue/actions/runs/49096131329) verified the pinned server/models and reached explicit write/read, but the first LLM extraction exceeded the 90-second HTTP bound. The subsequent search only returned the manually written control; automatic capture failed this gate. No quality score or timing for successful inference is available from this attempt. The separately recorded diagnostic permits a short warmup and a 180-second HTTP bound without changing either model. Do not pool it with the original cold run.

The planned six-case extraction run sends the same explicitly scoped synthetic rule or edit to the native `sync_turn` hook with a fixed acknowledgment. This isolates Mem0's background writer rather than the Hermes agent's optional `mem0_add`/`mem0_update`/`mem0_delete` choices. It waits for the worker within a fixed bound, verifies first explicit search, closes and reopens the provider, and records native prefetch plus explicit search with the same raw question. Time to the first observed result includes the first search after sync; it is not the instant the write became durable. A reader consuming those outputs cannot test iterative model-generated queries without a live backend. Never interpret an empty prefetch as proof of a missing fact when explicit search succeeds.
