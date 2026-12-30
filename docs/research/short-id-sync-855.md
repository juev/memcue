# Short persistent IDs under offline sync (#855)

[Protocol](https://github.com/juev/memcue/issues/855#issuecomment-7303276754). This is a falsification probe, not a new
ID format. It ran three times on fresh, synthetic SQLite stores using the store code and CLI at
`933fe1619ced623f61547b8ac4737feeddfcc238`. No model, network transport, migration, or live base was used. All three
runs produced the same outcomes.

| Case | Observed result |
| --- | --- |
| Native IDs, two offline replicas | Both independent creates survived. Two concurrent corrections of one fact both had version `2` locally but held different text and had different change stamps. Sync retained the losing text as a separate linked fact. The old local version was refused for retirement after convergence. |
| Four-byte keys, different writer prefixes | `07000001` and `08000001` were both accepted; the same-op retry kept its acknowledgment; both contents arrived on both replicas. |
| Four-byte keys, reused writer prefix and counter | Both creates claimed `07000001`. The second was refused. After issuing the second create under a new key, both texts arrived, but the old key now selected the **first** writer's fact. Both creates were version `1`; retirement by the old key and that version was accepted locally on the second replica and retired the first writer's fact there. |
| Copy of a closed native replica database | Opening the copy retained the persisted device identity. A counter tied to that identity and stored in the same snapshot would need protection against reuse. |
| Project-aware search and `id` + `content` projection | Explicit project scope selected the applicable fact and excluded expired, retired and foreign facts. A foreign-only term returned no strict results; default widening returned the foreign fact and a hint. Explicit `all` returned both live lookalikes. |

The key probe substituted only the incoming create ID, not the writer's op ID or clock. The unchanged sync validator
rejects a raw short key, so the probe encodes each candidate into a unique ULID-shaped carrier. The retry with a new
key is harness logic, not native `ReissueID`. The clone probe establishes reuse of device identity; the next-counter
reuse is injected separately. The wrong-target operation was checked in a disposable replica, not sent to the server.

**Decision supported by this probe:** do not adopt prefix + counter without a way to prevent reuse on clone/restore.
Recovering both rows is not sufficient if a key already shown offline can later name a different fact. An immutable
revision handle must distinguish concurrent edits, not merely attach the current integer version to the fact ID.
This probe does not select a replacement ID scheme. Keep the read projection separate: normal applicable results
can carry only ID and text in this fixture, while widening must be handled before projection or explicitly marked.
This does not measure model quality and does not change the existing search or mutation contracts.

## Reproduce

From a research checkout with the two scripts below and unchanged `cmd`, `internal`, `go.mod` and `go.sum` at the
above source ref, build and run with `SCRATCH` set to an existing disposable directory:

```sh
git diff --exit-code 933fe1619ced623f61547b8ac4737feeddfcc238 -- cmd internal go.mod go.sum
go build -o "$SCRATCH/memcue" ./cmd/memcue
python3 -I docs/research/scripts/short_id_sync_855.py "$SCRATCH/memcue" --scratch "$SCRATCH"
```

The [runner](scripts/short_id_sync_855.py) loads the [Go test fixture](scripts/short-id-sync-855_test.go.txt)
through an overlay and adds the CLI projection checks. Their SHA-256 values, respectively:

- `fd3bc7e59c286ad484a0e5760ff33b22e3538b18f50c10ea80cb88a4e3341a17`
- `6039d189501a2885686a7bcd6bbad6a7120094281b072bb94f18983b3bf5738b`
