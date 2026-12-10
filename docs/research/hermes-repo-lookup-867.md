# Hermes: read a known repository's rules before a broad lookup (#867)

## Question

A Hermes chat can search every repository by default. When the task concerns one known repository, do the delivered
instructions and the `memcue_search` schema tell the model to read that repository's rules, decisions and permissions
with `in=repo:KEY` first, to read global policy separately, and to treat a historic or broad match as context rather
than permission for the current action? What happens when the key is unknown or empty?

## Baseline and trace

Tested baseline `a8b8dc3` (v0.41.7 plus the live-workspace fix). No model call was made.

`_SEARCH_POLICY` in `plugins/hermes/memcue/__init__.py` is shared by the system note (`system_prompt_block`) and the
`memcue_search` schema (`SEARCH_SCHEMA["description"]`). At baseline it asked for a lookup when prior context could
change the answer, named a specific host, service or repository, and said to check current state directly. It did
not name `in=repo:KEY`, did not separate a repository read from a global-policy read, and did not say that a historic,
broad or one-off match is not current authorization. The `in` property described the selectors but gave no
repository-first rule.

The underlying search behavior already matched the intended policy: the default is broad across repositories
(excluding other hosts and shelves); `in=repo:KEY` matches the repository's scope or origin, not necessarily a fact
that applies to the current task. Search accepts a stored key's suffix; writes require the full verified key.
`in=global` reads only global facts; an unknown key is an error naming the stored keys; and `repo:`
with no key is refused as an unknown place. This issue changes instructions, not the lexical engine, selectors,
shelf semantics or broad defaults.

## Experiment

Deterministic and model-free. All inherited `MEMCUE_*` variables were removed (`env -i`); `HERMES_HOME` and
`XDG_STATE_HOME` were created inside the test's scratch directory, outside Git. The SQLite fixture used two synthetic
repository scopes, `example.com/target/app` and `example.com/other/lib`. The base held four
target-repository facts, six facts of the other repository including a one-off signing exception, and one global
release policy. The candidate provider ran an existing binary built during the workspace investigation
(`v0.41.7-1-g59139d2-dirty`), which carries the same Go search code. Only selected test methods ran locally.

Three tests were added before the production edit:

- `ProviderTest.test_repository_policy_guides_a_narrow_lookup_and_current_authorization` — checks both model-facing
  surfaces for the repo-first lookup, the separate global read, widening only when useful, the unknown/empty-key
  fallback, the current-authorization rule, and that the existing conditional-search text remains.
- `ProviderTest.test_two_project_lookup_is_narrow_first_with_a_broad_control` — real two-repository fixture: broad
  default returns 11 facts (4 target + 6 other + 1 global), `in=repo:KEY` returns exactly the 4 target facts, the
  key suffix returns the same 4, and `in=global` returns only the global policy.
- `ProviderTest.test_unknown_or_empty_repository_key_is_an_error_and_names_the_recovery` — an unknown key returns
  `no stored repository key ends with ...; known keys: ...` naming the stored key, `repo:` returns `unknown place`,
  neither returns `facts`, and the default broad search still finds the target fact. A fresh base with no stored
  repository keys returns `{"facts": []}` for an explicit repository read, so an empty answer is real and must not
  be read as a policy answer.

Commands (candidate binary reused; no `make build`):

```sh
# Set SCRATCH to an isolated directory and MEMCUE_BIN to an existing compatible binary.
env -i PATH="$PATH" HOME="$SCRATCH" TMPDIR="$SCRATCH" LANG=C.UTF-8 MEMCUE_BIN="$MEMCUE_BIN" \
    python3 -I plugins/hermes/memcue/tests/test_provider.py \
      ProviderTest.test_repository_policy_guides_a_narrow_lookup_and_current_authorization \
      ProviderTest.test_two_project_lookup_is_narrow_first_with_a_broad_control \
      ProviderTest.test_unknown_or_empty_repository_key_is_an_error_and_names_the_recovery \
      ProviderTest.test_search_guidance_is_conditional_in_the_note_and_the_tool \
      ProviderTest.test_the_note_and_the_schema_let_the_model_search_during_work \
      ProviderTest.test_english_first_delivered_instructions_and_tool_schemas \
      ProviderTest.test_search_documents_the_shelf \
      ProviderTest.test_search_passes_the_controls \
      ProviderTest.test_search_reads_other_repositories_but_requires_opt_in_for_other_hosts
```

## Results

| Run | Baseline `a8b8dc3` | Candidate (working tree) |
| --- | --- | --- |
| New shared-policy test | FAIL: `in=repo:KEY first` absent from the note and from the tool description (2 subtest failures) | PASS |
| Two-project narrow/broad fixture | PASS (control: existing search behavior) | PASS |
| Unknown/empty-key fixture | PASS (control: existing search behavior) | PASS |
| Adjacent guidance and selector tests (conditional search, during-work lookup, English-first, shelf, controls, other repositories) | PASS | PASS |
| Nine selected provider tests | 3 run for the new work: 2 subtest failures; adjacent tests PASS | 9 tests OK |

The fixture confirms that the broad answer contains the unrelated project's one-off exception while the explicit
repository read does not, and that the global policy is absent from the repository read. The instructions now tell
the model which of those facts is policy for the repository, which is global, and which is only a match.

## Decision

Use `in=repo:KEY` first for project rules, decisions and permissions, read global policy separately, and widen
only when useful. Verify the repository or use a returned key on an unknown or empty lookup. Verify current
authorization before writes, merges, releases or deletions: historic facts, broad matches and one-off instructions
do not authorize them. No ranking, default, selector, shelf or other harness behavior changed.

## Limits

- No model was called and no live Hermes session was exercised. The tests establish the instruction text and the
  deterministic search contract, not model compliance or answer quality.
- The binary was reused; the plugin change is Python-only.
- The full provider suite and the repository CI must run on GitHub Actions; this report records only the targeted
  local methods.
