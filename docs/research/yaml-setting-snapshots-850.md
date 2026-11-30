# Active YAML settings are installation state (#850)

The question was whether the capture gate misses standalone declarations of currently selected YAML values. The
hypothesis was that the gate recognized executable paths and dotted defaults, but not inline YAML scalars phrased
as facts about a running installation. The acceptance criterion was to refuse both reported shapes without
refusing a reusable configuration contract, a verified pitfall, or an explicit statement from the user.

On baseline `0e6f1dd0eb9d8a5cb2a9629e985ba2fc4bd09b6b`, the two synthetic snapshots in
`TestAddSeparatesYAMLSettingSnapshotsFromContracts` returned a saved ID; all six controls passed. With the
new rule, those two snapshots are refused with `installation state (config value)` and all eight cases pass:

```sh
go test ./cmd/memcue -run '^TestAddSeparatesYAMLSettingSnapshotsFromContracts$' -count=1 -v
```

The fixture uses a disposable SQLite base. The shared capture validator is used by ordinary add, batch add and
text correction; the provenance and research-shelf exemptions stay unchanged. The new signal is intentionally
limited to complete deployment-snapshot sentences of the reproduced shapes. A mention of YAML or an inline key
by itself is not evidence of volatile state. The check does not enumerate arbitrary config syntax or clean up any
existing facts. No model call, live write, or recall-quality improvement is claimed.
