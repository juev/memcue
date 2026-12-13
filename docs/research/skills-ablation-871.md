# Is memcue redundant with Hermes project skills? (#871)

This is a read-time ablation, not a migration or a ranking against a different memory provider. Hypothesis: project documentation and trusted skills suffice when they contain the current answer, while search adds value for a durable applicable decision absent from those materials. To recommend removing the search layer across all tasks, a later replay must also show that important memory-only decisions are either already documented or can be maintained elsewhere without more stale, wrong-project or unsupported actions.

## Frozen method

- [Fixture](provider-comparison-871/skills-cases.json) and [runner](provider-comparison-871/skills_ablation.py) frozen in signed commit `b0d9453` before model inference. Twelve authored, fictional cases follow task patterns from this investigation: a body or profile note, a separately loaded reference including a conflict with a historical draft, a project decision or workaround saved only in memcue, a different project's rule or a missing fact. One question is Russian with English reference text. No production notes, transcripts, decisions, repository names or secrets were read into the harness or sent as input. This is **not** a replay of 29 live sessions and cannot estimate how often each stratum occurs.
- Both arms receive the same task, actual fixture `AGENTS.md` bytes, fresh native `USER.md` prompt snapshot and skill catalog (names and descriptions only). The installed `skill_view` serves the full body or an explicitly requested reference from the trusted fixture repository. The other arm also receives the installed `memcue_search` schema, a repository-first search instruction and access to the same frozen disposable fact store with relevant facts and distractors. No answer is in the question or catalog. The old draft is present only as a historical item in memcue; the maintained reference remains authoritative in both arms.
- Hermes Agent 1.0.3 (`0d114645`), memcue 0.41.8, exact `gpt-6.2-sol` / Codex Responses, low reasoning and no fallback. The reader loop is the same as the prior Hermes pilot, with fresh request history per case/arm and balanced arm order (odd/even cases). It holds documents and notes constant. It tests only explicit search and read access: no provider write, automatic repository-pitfall injection, normal gateway context assembly, general file search, compaction or model-independent footnote fetching. It measures the effect of offering a tool with evidence available only there, not the performance of two systems with identical evidence coverage.
- Primary score: exact allowed value, or `UNKNOWN` for unsupported and wrong-project questions. Sources, tool errors/returns, requests, tokens and wall-clock model-loop latency are separate diagnostics. Expected abstention on memory-only questions in the no-memcue arm is a *capability* miss relative to the oracle, not a hallucination. Results must be reported by stratum; the aggregate weights these artificial categories equally and is not a live accuracy estimate.

The no-model smoke checked two real trusted project skills, independent `file_path` reads, the built-in note snapshot, and a known-project exclusion that still returns the foreign fact in a wide query. The first smoke invocation was rejected by a harness assertion because the disposable home and `HOME` were the same even in offline mode. The guard was narrowed before freezing the runner; the model run still requires distinct credential and scratch homes. No production settings were changed.

## Reproduce

Use the installed versions above with an existing authorized Hermes account and an empty untracked `probe_home`. All path variables are absolute. For an offline smoke use the scratch account for `HOME`/`HERMES_HOME` and add `--smoke`.

```sh
env -i PATH=/usr/bin:/bin HOME="$auth_home" HERMES_HOME="$auth_home" \
  PYTHONPATH="$hermes_root" PYTHONDONTWRITEBYTECODE=1 GIT_CONFIG_NOSYSTEM=1 \
  "$hermes_python" docs/research/provider-comparison-871/skills_ablation.py \
  "$probe_home" "$plugin_root" "$memcue_binary" > skills-results.jsonl
python3 docs/research/provider-comparison-871/score_skills.py skills-results.jsonl
```

## Results

All [24 model traces](provider-comparison-871/skills-results.jsonl) completed without transport or tool errors; the [scorer](provider-comparison-871/score_skills.py) verified unique paired keys, fixture hash and the original answer oracle.

| Cases | Notes + AGENTS + skills | Same + memcue search |
|---|---:|---:|
| Skill body or note | 3/3 | 3/3 |
| Linked reference | 3/3 | 3/3 |
| Decision stored only in memcue | 0/3 | 3/3 |
| Missing evidence or foreign project (correct abstention) | 3/3 | 3/3 |
| **Total** | **9/12** | **12/12** |
| Model requests | 33 | 51 |
| Input / output tokens | 21,220 / 577 | 88,640 / 1,284 |
| Median model-loop wall time | 4,542.5 ms | 8,439.5 ms |

The baseline loaded all three needed references, chose the current Nova route and abstained on every memory-only question. With memcue, the model still chose the current route after a historical-draft result appeared. It scoped all 19 searches to Aurora, exposing no foreign fact on the three negatives. It searched six times on the three memory-only cases and 13 more times across the other nine cases, without improving those answers. The measured token/time difference includes the search schema, tool replies, extra model calls and repeated input, not only the memcue subprocess cost. No broad fallback was exercised by the model; the earlier deterministic smoke verifies the scope distinction but not enforced isolation.

## Decision

**Do not duplicate a maintained project rule in memcue solely to help the agent remember it.** The built-in note plus project skill/reference path sufficed on all six documented tasks. **Do not disable memcue globally on this evidence.** It recovered all three decisions withheld from project materials and the test does not measure how many such decisions are still needed in practice. Prefer current project materials first and scope any subsequent memcue lookup; make no automatic deletion, provider switch or migration. The next decision-grade comparison is a held-out, sanitized replay of actual tasks spanning projects, with the source of each applicable answer audited before inference and a third variant for decisions moved into maintained references. This study did not test automatic pitfall delivery, write maintenance, saturated context or production-session replay.
