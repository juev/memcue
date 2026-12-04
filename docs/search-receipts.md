# Local search receipts

OpenCode and Hermes can record an outcome for each `memcue_search` invocation. A Code Mode batch can contain several
searches: each invocation receives its own record. In Hermes, a second CLI lookup below the score floor contributes
to the final tool response and does not create another record.

Enable `searchReceipts` in the [OpenCode plugin options](../plugins/opencode/README.md#configuration) or
`memory.memcue.search_receipts` in [Hermes](../plugins/hermes/README.md). Logging is off by default. It runs in the
plugin process and does not use or change the CLI's separate `MEMCUE_SEARCH_LOG`.

The JSON Lines file `search-receipts.jsonl` contains `schema` (currently `1`), completion `time`, `caller`, a unique
`call_id`, `session_ref` (SHA-256 of the session identifier), `plugin_version`, `binary_version`, `scopes`, and
`elapsed_ms`. `scopes` records the categories selected by the caller, such as `default`, `repo` or `shelf`, without
the requested names. The same `session_ref` groups calls within a session. `call_id` identifies the invocation in
this log; it is not the host's transcript ID.

| `outcome` | Additional fields |
|---|---|
| `hits` or `empty` | `facts` counts the returned facts, including zero; OpenCode reports `widened`, and Hermes reports `below_floor` |
| `error` | `error_class`, such as `timeout`, `not_started`, `invalid_response`, or `command_failed` |
| `unstructured` | Hermes received a legacy text result with no reliable count |

Elapsed time covers the plugin invocation, including internal lookups and any first-use binary probe. The file
contains no query text, paths, fact IDs, fact bodies, or raw error messages. Logging is best effort; a file that
cannot be written does not change the response. The log is independent of the fact store and is not synced or sent to
the model. Delete or rotate it locally when the measurement is over.
