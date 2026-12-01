# Repeated Hermes ranked-search output (#851)

**Decision: keep explicit `memcue_search` unchanged.** The six apparent identical retries in the original row count were duplicate representations of existing receipts, not new searches. Safely removable bytes in a retained model context were not established. Do not change automatic repository-pitfall delivery.

## Method

Replay a fixed seven-day, half-open window (2026-11-23 21:00 to 2026-11-30 21:00 UTC) from one Hermes v0.23.5 installation, spanning a host rollout. The installed memcue binary at audit time was v0.41.2; this is not a homogeneous version comparison. The reporting branch started at `abdccd0aaf416f5b5e56c405fa666ac126c1477f`. The script reads the SQLite transcript, not the memory store, and did not execute the original calls or contact a model.

Use Desktop and Telegram, discard sessions whose title names memory, and start intervals at stored human messages after dropping known service envelopes. Link tool results to assistant call IDs; compare the entire argument object without normalizing values or treating missing controls as defaults. Compute both a row count for continuity with the earlier audit and a unique-call count keyed by session and tool call ID. If there are multiple representations of a call, prefer its active, non-compacted row; place it at the first observed receipt position. A retained-row candidate requires the same fact ID, version and body, equal arguments, and a different, later assistant call batch. Clear proposed retention at a visible summary, mutation or missing full result; do not treat currently archived rows as proof of retention. The active flag reflects the snapshot at inspection, **not** what the model saw at the second call. Transcript replay cannot recover unrecorded syncs, transient context removal, cache state or message materialization at an earlier request. Where archived original tool output exists, compare it separately without placing it back in retained context.

## Results

| Measure | Transcript rows | Unique calls |
|---|---:|---:|
| Recorded search results | 199 | 193 |
| Full JSON in transcript | 193 | 187 |
| Pruned placeholders (all six archive originals recovered separately) | 6 | 6 |
| Intervals with any search | 78 | 78 |
| Intervals with a repeated ID in full JSON | 27 | 25 |
| Fact deliveries in full transcript JSON | 993 | 950 |
| Repeated IDs in full transcript JSON | 100 | 91 |
| Same ID/version/body after changed search arguments, both rows currently retained | 54 | 54 |
| Repeated IDs without eligible predecessor, after an intervening write | 31 | 31 |
| Repeated IDs without eligible predecessor, after a placeholder | 15 | 6 |
| Returns reusing the full argument object | 6 | 0 |
| Matching ID/version/body in archive originals versus previous same-argument result | 43 | 0 |
| Same-argument repeated bodies visible in the retained-row scan | 0 | 0 |

The 54 matches used different query text; in 44 the controls also differed. Their bodies total **19,597 UTF-8 bytes** out of **345,083** observable body bytes in unique calls (5.68%). This is the size of repeated bodies on different searches, not the saving from removing them. Requesting a narrower search or a different scope can make the same fact an important part of an independently interpretable result.

The 43 matching bodies in the six archive originals total **15,227 UTF-8 bytes**. The associated stubs carry the same six receipt IDs as their earlier full rows. Both representations of those calls were counted in the initial audit; they are not six attempts. Archive originals establish text equality, not coexistence of both representations in the model context. The retained-row candidates total **0 bytes** on this sample, not a proof of zero historical or billable overhead. These figures measure decoded bodies, not JSON envelopes, model tokens, cache hits, latency, or answer quality.

With no demonstrated safe win in this sample, a new reference protocol or suppression cache is not justified. Future evaluation needs paired request-level evidence of which original rows are still present, ideally before proposing transport changes. Preserve explicit rereads, changed versions, and recall after context replacement.

## Reproduce

```sh
python3 -m unittest discover -s docs/research/scripts -p test_hermes_ranked_search_repeat.py -v
python3 -I docs/research/scripts/hermes_ranked_search_repeat.py /path/to/state.db \
  2026-11-23T21:00:00+00:00 2026-11-30T21:00:00+00:00 --pruned /path/to/archive
```

The five synthetic tests exercise receipt clones; sequential identical lookups versus same-batch calls; changed versions, bodies and scope; compaction, mutation and lost-context boundaries; and archive recovery without promoting archive matches to retained context or following a symlink. The private transcript and original archives are not shipped. Omitting `--pruned` leaves their bodies unobservable and does not count them as empty results.
