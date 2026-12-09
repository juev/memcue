# Hermes: bind search and writes to the live chat workspace (#866)

## Question

A Hermes chat can be bound to a repository with the composer's folder picker (`session.cwd.set`) or moved with the
sidebar's project control (`session.workspace.move`). Does the memcue provider use that selected workspace for
`memcue_search` and `memcue_add`, and does an unbound chat avoid inheriting the repository it just left?

## Baseline and trace

Tested baseline `7806164` (v0.41.7) in a clean worktree. Hermes was the installed v0.23.6; the candidate binary
reports `v0.41.7-dirty`. No model call was made.

The provider captured its project once in `initialize()` (`_project_dir(_session_cwd(kwargs["cwd"]))`) and refreshed
it only in `prefetch()` at turn entry; `memcue_search` and `memcue_add` then used that cached `_workspace`. Hermes
skips prefetch on trivial prompts, and a workspace change after the provider was built therefore remained invisible
to the search and write adapter.

The RPC path does not write the runtime ContextVar itself:

- `session.cwd.set` (`tui_gateway/methods_session.py:983`) and `session.workspace.move` (`:1000`) call
  `_set_session_cwd` (`tui_gateway/session_workdir.py:1006`), which updates the session record, marks the workspace
  explicit/pinned, and calls `_register_session_cwd` (`:498`). That sets `agent.session_cwd` and the terminal task
  override; it does not call `agent.runtime_cwd.set_session_cwd`.
- The ContextVar is bound at turn admission by `gateway.session_policy.policy_scope` (`gateway/session_policy.py:1308`,
  `set_session_cwd(policy.cwd)`) and cleared with the session context (`gateway/session_context.py:188`). The next
  turn therefore reads the new workspace; a move made while a turn is already running does not rewrite that turn's
  admitted workspace.

`memcue-context` already resolves `agent.runtime_cwd.resolve_agent_cwd()` on every provider request
(`plugins/hermes/memcue-context/__init__.py:74,97`), so the pitfall snapshot followed the turn workspace without a
change. The provider's search/write adapter did not.

## Experiment

Deterministic and model-free. All inherited `MEMCUE_*` variables were removed for every run; `HERMES_HOME` and
`XDG_STATE_HOME` pointed into a scratch directory outside Git. Repositories were disposable synthetic Git trees with
`https://example.invalid/team/...` remotes; the linked case used a real `git worktree add`. The base was fresh per
test. The candidate binary was built from this tree with `make build`; the older installed binary was used only to
show that suite failures were a binary-version mismatch, not this change.

Two regressions were added before the production edit:

- `plugins/hermes/memcue/tests/test_provider.py::ProviderTest.test_live_session_workspace_drives_add_and_search` —
  stubs the released runtime module's `scoped_session_cwd`, initializes the provider in repository A, then declares B
  and checks that `memcue_add` stores B, a switch back writes A, an unbound directory refuses bare `scope=repo`, and
  `scope=repo:KEY` stores the explicit key.
- `plugins/hermes/test_request_context.py::RequestContext.test_native_workspace_selection_binds_pitfalls_search_and_write`
  — uses the released Hermes loader and middleware, a real main checkout plus linked worktree, and the actual
  provider adapter. It checks the pitfall snapshot in the linked worktree, its invalidation in an unbound chat, its
  return in the checkout, a linked-worktree write under the shared repository key, the refusal of bare `scope=repo`
  when unbound, and the explicit-key recovery.

Commands (candidate binary `bin/memcue` from `make build`):

```sh
# Set HERMES_PYTHON to the installed interpreter and HERMES_DIST to its distribution directory.
env -u MEMCUE_FACTS -u MEMCUE_USAGE_LOG -u MEMCUE_SERVER -u MEMCUE_TAILSCALE_CONTROL_URL \
    -u MEMCUE_TAILSCALE_STATE_DIR -u MEMCUE_DREAM_EVERY \
    MEMCUE_BIN="$PWD/bin/memcue" "$HERMES_PYTHON" -I \
    plugins/hermes/memcue/tests/test_provider.py

env -u MEMCUE_FACTS -u MEMCUE_USAGE_LOG -u MEMCUE_SERVER -u MEMCUE_TAILSCALE_CONTROL_URL \
    -u MEMCUE_TAILSCALE_STATE_DIR -u MEMCUE_DREAM_EVERY \
    MEMCUE_BIN="$PWD/bin/memcue" MEMCUE_HERMES_DISTRIBUTION="$HERMES_DIST" \
    "$HERMES_PYTHON" -I plugins/hermes/test_request_context.py

MEMCUE_HERMES_DISTRIBUTION="$HERMES_DIST" make test-memory-regression HERMES_PYTHON="$HERMES_PYTHON"
```

## Results

| Run | Baseline `7806164` | Candidate |
| --- | --- | --- |
| New provider regression | FAIL: B fact not stored (`Blue heron nests in repository B.` not found) | PASS |
| New released-loader regression | FAIL: linked-worktree write refused, `memcue: add: -scope repo needs a project` | PASS |
| Provider suite (`test_provider.py`) | 94 old tests OK; new test 1 FAIL | 95 tests OK |
| Request-context suite (`test_request_context.py`) | 2 old tests OK; new test FAIL | 3 tests OK |
| Memory regression (`make test-memory-regression`) | — | request 3 OK, focused Go 1 OK, provider 95 OK, cross-harness 18 OK, no skips printed |

The installed 0.41.6 binary made the old provider suite fail (4 failures, 2 errors) on both baseline and candidate;
the candidate build removed that mismatch. The changed assertions did not depend on those failures.

## Decision

Resolve the project from the declared turn workspace on every search and write; keep the initialized/prefetched
project only as the fallback when this Hermes declares no workspace. The declared workspace wins even outside Git,
which is how an unbound chat becomes "no project" instead of inheriting the previous repository. Search now passes
the empty cwd in that case instead of the process-directory `"."`; `-cwd` remains a tie-break, not a filter, so this
does not change search policy.

Explicit repository writes from an unbound chat already worked: `scope=repo:KEY` (or `memcue add -cwd DIR -scope
repo`) stores under the named verified key. The failure path is left alone — no retry, no silent global write.

## Limits

- A move that happens while a turn is running is honest only for the next turn: the RPC updates the session and the
  live agent, but the already-admitted ContextVar is not rewritten. Reading terminal task cwd instead would make a
  shell `cd` or a per-command `workdir` look like a chat move, which this change deliberately does not do.
- The first CI run failed the linked-worktree write on Hermes 0.17.0: its wheel has no `scoped_session_cwd`.
  A trial using `resolve_context_cwd` fixed the linked-worktree fixture but failed two existing precedence controls:
  it substituted `TERMINAL_CWD` for an initialized session's explicit workspace when no turn override was set.
  On that release the adapter uses `_session_cwd_override` to read just the admitted workspace. Only an absent
  override or a runtime without either accessor falls back to the provider's existing workspace. The fixture tests
  the runtime accessors, not a live Desktop RPC.
- The new request test exercises `chat_completions`; the pre-existing released-transport test continues to cover
  Responses, Anthropic and Bedrock shapes unchanged. No model compliance or answer quality was measured.
