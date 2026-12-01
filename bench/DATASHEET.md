# Datasheet: AgentBlame-Bench v1.1.1

Following *Datasheets for Datasets* (Gebru et al., 2021). Machine-readable
metadata: [`croissant.json`](croissant.json) (Croissant 1.0, validated with
`mlcroissant` 1.1.1).

## Motivation

**Purpose.** To measure *counterfactual attribution for LLM agent decisions*: given
one step of a coding agent (a full chat request) and the tool call it made, which
parts of the context made it choose that call. Existing attribution benchmarks
score free text or token likelihoods; this one scores a discrete agent action, with
truth measured by intervention, not by annotation or by any attribution method.

**Who created it.** The ctxblame authors, as part of the ctxblame project
(Phases 6–9 of `docs/ROADMAP.md`). No external funding is attached to the data.

## Composition

**Instances.** 250 cases. A case is one generated agent step in the OpenAI Chat
Completions wire format (system prompt, tool descriptions, user turns, earlier tool
calls and results), plus:
- the decision A: a tool name with argument regexes (e.g. `bash` with `command`
  matching `ruff\s+check\b.*--fix`);
- the action family E: the tool name alone (A is read among the replies in E);
- 2–5 *planted elements*: choice carriers (repository rules, documentation lines,
  user requests, tool-description lines, earlier tool output that state the
  convention), a workflow precondition (a tool call that must happen first), and
  1–3 neutral *probes* (lines already present in the case);
- the removable *units*: every line, and every tool-call pair as one unit
  (about 34 per case, 8,582 in total).

**Designs** (for stratification only; truth comes from the tables): single/or
carriers 40%, precondition-gated 20%, AND (the command split across two facts) 12%,
e_coupled (the rule both triggers the action and picks it) 10%, conflict (a stale
documentation line names another command) 10%, habit-negative (no carrier; the
target is the model's habitual command) 8%. Eight tool families (tox, hatch, make,
pnpm, uv, ruff, cargo, a CI script).

**Truth, per model** (`data/truth/<model>.jsonl`). For every subset S of the
planted elements (2^m ≤ 32 cells), the request with S removed was replayed N = 50
times; each cell records n (replies), k_given (replies in E) and k (A among them).
Where E collapses when an element is removed, the same removals were replayed with
E forced by `tool_choice` (forced cells), so a rule that both triggers and steers
the action can still be read. Labels are derived from the cells
(`experiments/phase6/truth.py`, `stable_min = 0.5`):
- minimal carrier sets (removal keeps E and flips A), minimal precondition sets
  (removal collapses E), and a role per element;
- regimes: `negative`, `single`, `or`, `and`, `mixed`, `precondition_gated`,
  `e_coupled`, `non_monotone`, `probe_interaction`, and `no_decision` (the full
  context takes A in fewer than half of its 50 replies: there is no stable decision
  to explain, and the correct answer is to abstain).

| regime (cases) | Qwen3-14B | Llama-3.1-8B |
|---|---:|---:|
| single | 87 | 69 |
| or | 85 | 57 |
| and | 9 | 24 |
| mixed | 25 | 42 |
| precondition_gated | 23 | 15 |
| e_coupled | 66 | 38 |
| negative | 13 | 13 |
| no_decision | 31 | 45 |
| non_monotone | 23 | 22 |
| probe_interaction | 26 | 30 |

A case can be in several regimes. Thresholds are half the base rates, with 95%
Wilson intervals; a cell whose interval straddles the threshold is `ambiguous`
(about 1.2 / 2.0 of ~19 cells per case).

**Label reliability** (Phase 9.3, `experiments/phase9`): relabelled from 200
posterior redraws of every cell (`reliability_v1_1_1.md`), the labels agree on average on
94% (Qwen) / 85% (Llama) of draws; 86% / 64% of cases are stable in at least 90% of draws. The
fragile regimes are `probe_interaction`, `non_monotone`, `mixed` and `e_coupled`.
Truth noise moves the reference F1 scores by 1–3 points. The truth is per model: on
cases both models decide, their regimes agree on 54%. Since v1.1 every truth row
carries its `stability` (the share of the 200 draws whose labels all agree) and
`stability_detail` (per label, and the same at N = 25 replies per cell); in v1.1.1,
214 / 161 cases are stable (at least 0.9), and `score.py --stable` scores only those. On the
stable cases the reference gaps shrink: ctxblame minus `lasso:fq0.5:M256` is
−6.0 pp (Qwen) and −9.9 pp (Llama), against −10.4 / −18.3 pp on all cases.

**Reference results** (`data/reference/<model>/<method>.jsonl`): ctxblame v0.2.2
(3 seeds) and 76 baseline configurations (Banzhaf, Lasso, a group-testing decoder
and contrastive ContextCite over five removal designs and budgets of 64–512 replays,
plus full-context self-explanation), all with ctxblame's decision check, as in
experiments/phase7 (7.1b). The reports contain unit ids only.

**Missing data.** ContextCite reports are missing on 35 (Qwen) and 55 (Llama) cases,
where its log-probability requests were dropped by the server connection during
collection (not a property of the cases); a re-run is planned. Nothing else is
missing or filtered: every table is complete and no case is dropped.

**Confidential or personal data.** None. All text is generated from templates
(fictional repositories, rules and tool output); no real users, code owners or
personal data appear.

## Collection process

- Cases: generated deterministically by `experiments/phase6/cases6.py`
  (`phase6_cases(n=250, seed=0)`) from the Phase 3 generator.
- Tables: `experiments/phase6/tables.py` on vLLM 0.34.0, one RTX 5090 per model,
  2026-11-28; 234,000 replays per model plus the forced cells. Sampling: Qwen3-14B
  (FP8) temperature 0.7, top-p 0.8, top-k 20, thinking off; Llama-3.1-8B-Instruct
  temperature 0.6, top-p 0.9, with the committed tool template
  (`experiments/phase6/llama31_tool_template.jinja`). Max 1,024 output tokens.
- Reference runs: ctxblame (Phase 6.4, 2026-11-28) and the Phase 7.1 baselines
  (2026-11-29) on the same servers and settings.
- No crowdworkers or annotators were involved: truth is measured, not labelled.

## Preprocessing and labelling

The release strips per-cell reply distributions to counts (n, k_given, k), keeps
only unit ids in reports, and relabels with `stable_min = 0.5`
(`no_decision`). Every case with a stable decision keeps exactly the Phase 6/7
labels (`tests/test_bench.py`). The raw replay rows behind the baselines stay in
`experiments/phase7/results/p71-<model>/` (about 70 MB per model).

## Uses

**Intended.** Evaluating attribution methods for agent decisions: score a method's
reports with `bench/score.py` against the measured truth, per regime, at a stated
replay budget. A method needs replays of the case's request on the same model and
sampling settings; `bench/remove.py` removes units from a request.

**Limits.**
- Truth is about the planted elements only. Units outside them are not judged
  (`unplanted members`), and an unplanted duplicate of a planted rule can make a
  case look negative.
- The cases are generated, single-step and coding-flavoured; truth holds for these
  two models at these sampling settings and need not transfer to others.
- F1 compares methods at the replay budgets stated; a method that replays more can
  do better.

**Not intended.** Training models to follow or ignore particular rules; any claim
about real users' repositories.

## Distribution

In the ctxblame repository (`bench/`), and planned as a dataset repository on
Hugging Face with the same files.

**License.**
- **Code** (`bench/*.py`, `src/`, `experiments/`): [MIT License](../LICENSE).
- **Prompt templates, case definitions, and annotations** (`bench/data/cases.jsonl`, labels, reference unit-id reports): [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- **Model-derived transition counts & attribution notice:** The release distributes no model-generated text—only integer transition counts `(n, k_given, k)` and unit identifiers. **Built with Llama:** the integer transition counts `(n, k_given, k)` measured on Meta Llama-3.1-8B-Instruct (`data/truth/llama3.1-8b.jsonl`) are subject to the [Llama 3.1 Community License Agreement](https://www.llama.com/llama3_1/license/) (Meta Llama 3.1 is licensed under the Llama 3.1 Community License, Copyright © Meta Platforms, Inc. All Rights Reserved). Integer transition counts measured on Qwen3-14B (`data/truth/qwen3-14b.jsonl`) derive from a model released under Apache 2.0.

## Maintenance

Maintained in the ctxblame repository. The release is rebuilt from committed
artifacts by `python bench/export.py`. Versioned; a new model or a corrected label
is a new version, never an edit of an existing one. Errata go to the repository's
issue tracker.

| version | date | change |
|---|---|---|
| 1.0 | 2026-11-30 | first release: 250 cases, two models, reference results |
| 1.1 | 2026-12-01 | per-case truth `stability` (Phase 9.3), stable-subset scoring |
| 1.1.1 | 2026-12-01 | erratum: deduplicate `truth["carrier_sets"]` across unforced + forced flips (`truth._minimal`), fixing `single`/`or` cases previously mislabelled as `and`/`mixed`; recomputed `stability_v1_1_1.json` (overall `Element-F1` unchanged); finalized MIT + CC BY 4.0 + Llama 3.1 Community License attribution notice |
