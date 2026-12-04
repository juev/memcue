# Memcue searches across saved sessions, December 2026

The audit found few identical retries. More than half of the user-anchored intervals with a search contained two or more lookups, but 95.5% of comparable sequential searches after a hit returned at least one new fact ID. This is evidence against suppressing repeat results by default. It does not show whether the new facts were useful.

## Coverage and method

Audited on 2026-12-04 from revision `8e77b4bc7bc3cbee06a6946111391ddad1175a7d`. The scan used saved sessions available on two machines: OpenCode SQLite, local Claude Code, Codex, Qwen Code, Pi and compressed DeepSeek Harness journals, and the Hermes state database. The earliest identifiable search was on October 19. Agents and versions were not deployed uniformly over this period. At audit time the installed OpenCode plugin and local CLI were v0.41.5, while the inspected Hermes provider still used v0.41.3.

SQLite was opened read-only. Files and outputs were decoded on the machine that held them; no model received transcripts. Only aggregates were exported. The scan matched calls and results by receipt or tool-call ID, using one result per ID. The OpenCode reader used V2 tool parts in order, then legacy transcripts for sessions without V2 messages. For shell calls, it counted direct commands with a single identifiable search and kept compound commands outside call-level rates. Hermes included interactive sessions, automated work, and sessions with memory-related titles; those title matches are a rough classification, not an exclusion. The companion CLI logs were counted separately because they overlap with transcripts and lack session IDs.

An interval begins at an observable user message or, where available, a compaction boundary. Searches before the first boundary contribute to delivery counts and are excluded from retry rates. Exact retries are the same query after whitespace and case normalization, with the same recorded controls. A comparable sequential pair requires a previous result before the next request, two nonempty results with observable IDs, and the same interval. Two searches in the same recorded batch are not sequential. The scan compares delivery, not model context: a fact returned earlier could already have been compacted, and a later fact could be correct yet off topic.

## What was requested and returned

| Client | Saved sessions | With identifiable search | Searches | With facts | Empty | Error | Result unassigned |
|---|---:|---:|---:|---:|---:|---:|---:|
| Hermes | 1,352 | 504 | 2,624 | 2,556 | 51 | 17 | 0 |
| OpenCode | 322 | 33 | 135 | 64 | 1 | 1 | 69 |
| Claude Code | 74 | 23 | 49 | 49 | 0 | 0 | 0 |
| DeepSeek Harness | 101 | 13 | 36 | 34 | 0 | 2 | 0 |
| Pi | 34 | 5 | 9 | 9 | 0 | 0 | 0 |
| Codex and Qwen Code | 283 | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **2,166** | **578** | **2,853** | **2,712** | **52** | **20** | **69** |

These are identifiable calls in retained data. A zero in the table does not mean that client never used memory. The audit found 69 shell receipts mentioning a search that it could not safely split or attribute. OpenCode recorded 135 calls in Code Mode metadata, but 69 were in multi-tool blocks and their combined outputs were not assigned to individual requests. An independent SQL count of the OpenCode calls agreed. Only 2,784 calls have an outcome in the table: 97.4% returned facts, 1.9% returned none, and 0.7% returned a visible error. Hermes supplied 92% of the calls, so these rates do not describe the clients equally.

Of the 2,851 calls with known arguments, 1,893 omitted the scope and 540 explicitly named a research shelf, alone or with other scopes. The `decision`, `rule`, and `pitfall` filters appeared 896, 879, and 460 times respectively; one request can name several kinds. A fixed keyword pass on the queries found 1,131 references to memory and agent clients, 405 to repositories and workflows, 274 to servers and runtime, 273 to tests and debugging, and 154 to research and documentation. These categories overlap and do not classify every query. Hermes returned 11,096 fact deliveries. Where scope was observable, the most common were repository (5,030), shelf (1,551), host (1,515), global (1,213), and service (1,031). The host count does not distinguish the current host from another host.

The historical Mac CLI log had 11,190 entries, including 2,443 tagged as an automatic recall hook and 8,747 without a caller tag. Empty rates were 11.4% and 10.0% respectively. The p95 recorded search time was 9.1 ms for the hook and 35.5 ms for untagged calls. These are native search timings, not end-to-end wait times or a second set of transcript calls. The old Hermes CLI log added 326 entries through November 18, none carrying a session ID. It was not used for retry counts.

## Repeat searches and failures

- **A second search was common.** 609 of 1,194 anchored intervals with any search (51.0%) contained multiple calls, including parallel lookups.
- **Identical retries were rare.** Two of 2,519 anchored calls with known arguments repeated a query and its controls in the same interval. One of those immediately returned the identical ID set. This count excludes hidden retries inside a provider.
- **Sequential searches usually added IDs.** Only 47 of 1,036 comparable pairs (4.5%) returned no new ID relative to the preceding result. In 9 of 12 sequential pairs after an empty result, the next call returned facts. These pairs do not capture every reason for a second search.
- **Repeated fact deliveries still cost space.** 936 of 10,702 deliveries in anchored intervals (8.7%) repeated an ID already seen there. In 582 cases both the version and body were observably unchanged. Neither count is a count of suppressible results or input-token savings.
- **Most visible errors were historical timeouts.** Of 20 errors, 12 were timeouts, four were invalid scope or kind controls, three were other invalid arguments, and one was unclassified. All 12 timeouts were in Hermes from November 2 through 9. In 10 Hermes answers, 18 facts were explicitly marked `below_floor`; such answers count as hits, not empty.

As a positive control, rerunning the narrower [#851 receipt audit](hermes-ranked-search-repeat-851.md) on its saved seven-day window reproduced 199 rows, 193 logical calls and zero identical-argument retries. The wider scan likewise found 2,750 Hermes result rows but only 2,624 logical calls; it recovered 31 archived outputs. Receipt rows and requests should not be used interchangeably.

## Recommendations

1. Keep the existing default ranking and do not turn on novelty filtering or suppress repeated fact IDs. Most sequential requests add facts, and the audit did not establish that repeated bodies remain visible to the model. The narrower [#851 study](hermes-ranked-search-repeat-851.md) and the [later comparison](model-fact-exchange-2026-12.md) document these limits.
2. Measure the installed release consistently. Bring the Hermes provider and CLI onto the same v0.41.5 behavior before attributing historical host results to the [host-scope fix](hermes-sync-recall-audit-2026-12.md). Record the binary and provider versions with each measurement and verify default search versus explicit host search on each client.
3. Give each tool call its own observable outcome, including calls inside Code Mode batches. Start with local counters for receipt ID, caller, version, selector, hit count, error class, and elapsed time. Link internal retries to their original logical call. When measuring repeated results, use locally derived signatures instead of exporting query or fact bodies.
4. Evaluate quality separately on a small, stratified, locally reviewed sample: the first result, whether it applies, why the agent searched again, and whether the second result resolves the gap. Include default and explicit host scope, shelf lookups, empty answers and timeouts. Revisit ranking or response size only if this sample shows an actionable failure.

The audit made no changes to search behavior or the live bases. Deleted transcripts, other machines, and events not persisted by their clients are outside coverage.

## Follow-up: measure each invocation (#860)

The existing OpenCode transcript stores individual subcall inputs but may retain only the batch's combined output. The acceptance check sends three concurrent synthetic searches: one returns a fact, one returns nothing, and one fails. It expects exactly three records with distinct IDs, and checks that none of the input, fact, selector-name or raw error markers are present. On v0.41.5 the option is rejected and no records are written. A Hermes fixture runs four CLI lookups across three provider invocations, including a second lookup below the score floor, and checks that the file holds three outcomes. On v0.41.5 it is absent. Both fixtures also exercise the off-by-default setting or a failed log path.

The first Hermes fixture run supplied numeric `0` to bypass the below-floor lookup, but the existing provider still probes in that case. The baseline uses the already supported string `"0"` to isolate the logging test; production search controls stay unchanged. The first OpenCode check exposed a TypeScript parameter property unsupported by Node's strip-only mode; the implementation uses a normal class field.

The first full local test run also hit the macOS Unix-socket pathname limit in an unchanged tailnet fixture. The retry passed with a shorter temporary root. The memory regression suite, lint, and npm package rehearsal passed separately.

The [receipt format](../search-receipts.md) records each tool outcome directly. It does not reconstruct past results or infer which facts a model used.
