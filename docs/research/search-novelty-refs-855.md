# Short references in model-facing search results (#855)

**Verdict:** `ref + content` alone lost the information needed to distinguish projects and revision dates. The same compact response with selective metadata retained the six expected outcomes while reducing input tokens in this pilot. Neither the binary nor an installed plugin was changed.

## Setup

The [research adapter](scripts/search_novelty_refs_855.py) calls the real Hermes 0.23.5 memcue provider and unchanged v0.41.3 binary (`933fe1619ced623f61547b8ac4737feeddfcc238`). Six synthetic facts live in a disposable SQLite database. Two scopes have fake repository remotes, and two recorded dates are set in the synthetic database for the recency comparison. Each search returns two facts. A single native response fixes the fact set and rank order for all arms per query. The experiment changes only the projection and, for the mutation case, the input schema needed to use the short reference.

- **Native JSON:** exact native Hermes tool result.
- **`ref + content`:** each ordinary result carries only a short reference, such as `f1`, and the unabridged body. The adapter retains query-level hints and a `below_floor` marker if present.
- **Selective metadata:** same as above, plus `scope` if the returned scopes differ, and a UTC `date` if the returned recorded days differ. This is the tested rule, not a recommended production policy for every search shape.

Six synthetic cases, shuffled within case (seed 855), one Anthropic Messages request per arm/case to `deepseek-flash`, temperature zero and thinking disabled. Each final request receives the preselected result as a tool-result block. No actual model tool dispatch is exposed to the provider: the single mutation case grades the exact `correct_fact` target and arguments that the model emitted; the offline adapter checks real writes separately. Reading answers use an exact-label oracle (trim and case normalization only), not a model judge. Each ambiguous stratum asks for opposite facts from the same results so ranking position cannot solve both cases.

## Results

| Result | Native JSON | `ref + content` | Selective metadata |
|---|---:|---:|---:|
| Completed model requests | 6 | 6 | 6 |
| Correct cases | 6/6 | 2/6 | 6/6 |
| Ordinary fact | 1/1 | 1/1 | 1/1 |
| Project-scope cases | 2/2 | 0/2 | 2/2 |
| Recorded-date cases | 2/2 | 0/2 | 2/2 |
| Correct update tool proposal | 1/1 | 1/1 | 1/1 |
| Tool-result UTF-8 bytes | 2,234 | 802 | 1,084 |
| Provider-reported input tokens | 1,922 | 1,232 | 1,334 |

Input tokens include the whole final request, including the tool schema and cached input, not just tool results or billed units. All 18 observations reported input counts. Relative to baseline, `ref + content` saved 64.1% of response bytes and 35.9% of input tokens; selective metadata saved 51.5% and 30.6%, respectively. The minimal arm answered `UNKNOWN` in all four scope/date cases; these were safe abstentions but did not answer the question. The selective arm was correct on the same four. This small sample, with short two-hit answers, does not estimate production savings or establish equivalence with baseline.

## Revision and retirement controls

The resolver translates a short reference to its original `(id, version)` before calling the unchanged native tool. The probe used real provider writes and separate CLI readback: correct the exact target, leave a sibling unchanged, refuse both correction and retirement through the stale reference, assign a different reference to the new version, refuse the old reference after replacing the table and changing its namespace, and retire through the new reference. The retired fact disappeared from ordinary search. An exact attempt to add the same text in the same explicit scope was refused with the stored reason. Query hint and below-floor retention were checked in a separate synthetic projection control.

The fixture assigns distinct namespace prefixes itself. It does not qualify namespace allocation, durable lookup or safe expiry across real process restarts, forks, or multiple CLI adapters. A production adapter must preserve its mapping or issue non-reused references and reject unknown ones. The compact response need not change storage IDs or remove expected-version checks. Retirement feedback for paraphrases was not tested or added.

## Recommendation

Keep full JSON between the binary and adapters. Avoid the unconditional two-field projection for mixed-scope and historical queries. Next, qualify a short-reference adapter with metadata when it changes interpretation; specifically cover a single out-of-scope result after automatic widening, queries split over multiple calls, explicit expired lookups and reference loss across host lifecycle events. This experiment keeps those gates separate from repeated-search suppression and does not revive the globally reverted compact-line format from [#756](tool-rendering-756-quality-2026-11.md).

## Reproduce

Build the evaluated binary as in the [selector replay](search-novelty-855.md#reproduce), then run:

```sh
"$HERMES_PYTHON" -I docs/research/scripts/search_novelty_refs_855.py "$SCRATCH/memcue" \
  --scratch "$SCRATCH" --hermes-core "$HERMES_SOURCE"
```

For the optional model trial, set `DEEPSEEK_API_KEY` in the runner's environment and append `--live "$SCRATCH/short-ref-model.jsonl"`, a new output path. The runner supplies only synthetic inputs to the model. It prints readback controls even without inference.
