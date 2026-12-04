# Hermes sync and Mac recall, December 2026

The shared base delivered useful Hermes facts. The audit also reproduced two sources of noise: ordinary search can admit a fact scoped to a different host, and the Mac's local repository-pitfall snapshot still carries guidance for older releases. Neither finding calls for removing Hermes facts as a group.

## Setup

Audit date: 2026-12-04. Source revision: `56326bc3183344339e57ac83c874f7d97eccfac9`. The Mac CLI and Hermes's configured provider binary were v0.41.3; the binary on the server host was v0.41.2.

The audit used read-only SQLite inspection and native CLI calls on disposable copies. It compared a local base and a shared replica used by different clients on one Mac. Two Linux replicas matched the server. The Mac replica was 65 changes behind, with no pending writes and no running helper. The local base and the shared replica therefore differed in both content and freshness.

## Where Hermes facts appeared

Of 4,832 current, unexpired facts on the server, 352 had their latest content write stamped by the current Hermes replica. This identifies the last writer of the text. A migrated fact or a fact later edited by another client may have a different stamp from its original author.

| Scope of those 352 facts | Count |
|---|---:|
| Research shelf | 165 |
| Repository | 70 |
| Host | 65 |
| Service | 38 |
| Global | 14 |

`session-card -pitfalls-json` returned only repository-scoped pitfalls. It returned an empty list for a directory outside Git. By contrast, ordinary search also admits facts by matching `origin`: a row explicitly scoped to another host can pass via a project origin or `_global`. This happened on the Mac copies without the widened-search marker. A synthetic base with two such server facts and one repository pitfall reproduced both origin paths; `-in host` excluded the server facts, and the automatic snapshot contained only the repository pitfall. See [`internal/recall/search.go`](../../internal/recall/search.go), [`internal/store/store.go`](../../internal/store/store.go) and [`cmd/memcue/session.go`](../../cmd/memcue/session.go).

| `memcue` repository snapshot | Facts | UTF-8 bytes of fact bodies |
|---|---:|---:|
| Mac local | 84 | 45,639 |
| Mac server replica | 41 | 19,173 |
| Mac server replica without current Hermes content writes | 39 | 18,182 |

The server also had 41 matching pitfalls, two last written by Hermes. In another repository, the Mac replica's snapshot went from 56 to 43 without the Hermes cohort. This is snapshot size, not measured cost or advice quality. Two old pitfalls in the Mac local snapshot no longer reproduced on v0.41.3: both orderings of `all,shelf` included the synthetic shelf fact, and `correct ID -- TEXT` saved the synthetic correction without the leading separator.

## Search comparison

Run the same `search -n 5 -json -cwd …` calls on both copies of the original Mac replica snapshot. The second copy marks all versions of IDs with the current Hermes content stamp as retired, then lets the native CLI rebuild the index. Hold the executable, cwd and other flags fixed. The sample contains 30 manual probes across four repositories, including intentionally weak or irrelevant queries, and five distinct recent default searches from the local log for those repositories. A useful cohort should provide applicable facts without increasing irrelevant top hits. A changed rank alone does not establish either.

| Measure | Manual probes (30) | Log replay (5) |
|---|---:|---:|
| Queries with at least one Hermes result | 4 | 0 |
| Changed ordered result list after removal | 9 | 0 |
| Changed first result after removal | 4 | 0 |
| Queries answered by only one arm | 0 | 0 |

Three of the four Hermes first results matched the repository scope. For example, the memory regression query retrieved the project's standing regression rule. The scope query ranked an unrelated global troubleshooting fact first. The ordinary probes retrieved four off-host results from the full replica, six after removing the Hermes cohort, and six from the independent local copy. Removing the cohort changes corpus-wide term statistics as well as availability, so ranks can move on queries that did not return a Hermes fact. A separate join of 32 search-log entries from November 27 through December 1 to the same replica cohort found no stamped matches; it cannot establish historical provenance or cover unlogged searches.

The test measured retrieval and snapshot delivery. It did not grade model answers, replay private transcripts, or identify legacy Git authors from their content. The small log replay does not give a population error rate. Keep Hermes sync; the evidence supports examining host-scope precedence and rechecking obsolete automatic pitfalls independently. No production service, setting or fact was changed.

## Mac replica recovery

Starting the helper with `memcue connect up` reused the approved identity. The helper reported `Running` and online. A separate SQLite read confirmed all 65 changes arrived and the outbox stayed empty. The reason for the earlier helper stop remains unverified.

## Host-scope repair

The user approved excluding other hosts from the default, including automatic widening. An explicit scope still selects the requested facts. Hermes starts across repositories because its chats span projects; the adapter now asks for that breadth while retaining the default host restriction. A provider paired with an older released binary keeps its old selector.

The synthetic CLI regression failed on the original search in the first pass, the widening pass and outside Git. The Hermes test also received an off-host fact by default. An initial fixture used an uppercase scope prefix that the write CLI rejects; the corrected fixture used the supported `host:` spelling. The tests then exercised their intended search paths. The current-host and foreign-host filters also passed the SQLite/PostgreSQL parity test against disposable PostgreSQL 18.

The paired replay used the 30 manual probes above, the installed v0.41.3 and a source build from the fix on `56326bc`. Both binaries read the same local snapshots, including the recovered replica. The acceptance criteria were zero off-host hits by default and identical ordered IDs with explicit `-in all` and `-in host:NAME`, where `NAME` is the remote host used in the audit.

| Default search | Baseline off-host results | Candidate off-host results | Changed result lists | Changed first results |
|---|---:|---:|---:|---:|
| Mac replica | 4 | 0 | 4 | 1 |
| Mac local | 6 | 0 | 5 | 3 |

Both binaries returned at least one fact for every default probe. Each explicit selector returned identical results for all 30 queries on each base. No models ran; these checks establish scope and retrieval behavior, not changes in answer quality.

The first full test run caught a changed phrase in the DSH search description that its shelf contract test expects. Restoring that phrase passed the targeted test. The first lint run used local golangci-lint 2.15.0 and reported unchecked receives in unchanged tailnet tests; the retry used the CI pin, 2.14.0.

The retry passed `make test`, `make test-memory-regression` and `make lint`; the research-tagged Go build also passed. All 92 Hermes provider tests ran in the memory suite. The normal suite still has optional integration skips, including PostgreSQL-dependent tests; the relevant PostgreSQL search parity test ran separately.

## Retiring two obsolete local pitfalls

The installed v0.41.3 repeated both disposable-base checks. `all` alone excluded the shelf fixture; `shelf`, `all,shelf` and `shelf,all` each returned it. The correction fixture saved the exact text after `--`. Both local pitfalls were still active at version 3 before retirement. Read-back confirmed a retired version 4 for each with version 3 still in history. The automatic `memcue` snapshot went from 84 facts to 82; the shared replica had no pending writes for these facts.
