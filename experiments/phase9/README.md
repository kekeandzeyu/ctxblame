# Phase 9 — AgentBlame-Bench

Plan and gates: [docs/ROADMAP.md](../../docs/ROADMAP.md#phase-9--agentblame-bench-datasets--benchmarks-route-decided-2026-11-30).
The release itself is [bench/](../../bench/README.md) (9.1–9.2).

## 9.3 Reliability of the truth (offline, $0)

[`results/reliability.md`](results/reliability.md) (`reliability.py --boot 200`).
The truth is read off 50 replays per cell, so it is itself an estimate. Each cell's
counts are redrawn from their Jeffreys posterior and the case is relabelled, 200
times per case; the same again with 25 replies per cell, which approximates a
table run at half the cost. Agreement is the share of draws whose label equals the
released one.

**Labels.**

| | Qwen3-14B | Llama-3.1-8B |
|---|---:|---:|
| everything agrees (regimes, carrier and precondition sets, roles), mean over cases | 94% | 84% |
| cases stable in ≥ 90% of draws | 85% | 64% |
| planted elements keeping their role in ≥ 95% of draws | 92% | 80% |
| the same at N = 25: everything agrees / stable cases | 93% / 83% | 80% / 60% |

- Stable regimes: `single` (98% / 95%), `precondition_gated` (97% / 83%), `or`
  (92% / 90%), `no_decision` (97% / 96%).
- Fragile regimes, where cells sit near the thresholds: `probe_interaction`
  (68% / 53%), `non_monotone` (88% / 52%), `mixed` (82% / 59%), `e_coupled`
  (84% / 64%). Llama has about twice as many ambiguous cells per case in these.
- A per-case label is only as good as its stability: report scores on the stable
  subset next to the full suite (planned for release v1.1, below).

**Scores.** Truth noise moves every reference method's F1 by 1–3 points, the
same at N = 25. ctxblame minus Lasso at 256 replays stays at −10.4 pp
[−10.9, −9.7] (Qwen) and −18.3 pp [−19.2, −16.9] (Llama) over resampled truths:
the 7.1 conclusions do not depend on label noise.

**N = 25 is enough for ranking methods.** Halving the replays per cell costs 1–4
points of label agreement and nothing measurable in the scores. New models (9.4)
can be tabled at N = 25, which halves their cost; keep N = 50 where per-case
labels matter on a noisy model.

**The truth is model-specific.** On the 193 cases both models decide, their
regimes agree on 54%, their carrier sets on 57% and their precondition sets on 80%;
19 cases are `no_decision` on both. The same request makes the two models use the
context differently, so a method has to be scored on the truth of the model it
replays, never on another model's.

### Release v1.1 (2026-12-01)

- A per-case `stability` field (the share of resampled draws whose labels all agree)
  and `stability_detail` (per label, and at N = 25), from
  [`results/stability.json`](results/stability.json) (`reliability.py --stability`, the
  same draws as `reliability.md`, which the rerun reproduces byte for byte).
- `bench/score.py --stable` and a stable-subset F1 column in the leaderboard: 212
  (Qwen) / 160 (Llama) of 250 cases are stable. There, ctxblame minus
  `lasso:fq0.5:M256` is −5.5 pp [−9.5, −2.0] and −10.0 pp [−15.6, −4.8] (all cases:
  −10.4 / −18.3 pp). Much of the adaptive search's deficit sits on fragile cases.
- Moved to v1.2 (with the 9.4 models): the ContextCite re-run of the cases 7.1 lost,
  and the v0.3 engine as a reference method.

## Step 2B prep (2026-12-01, offline, $0)

Scripts for the single GPU session, all tested against fake servers (`tests/test_p94.py`,
`tests/test_phase8.py`). Nothing has run on a GPU yet.

- `run_gpu_batch.sh`: the whole session, resumable. It chains ContextCite for the cases p71
  lost, `run_p73.sh` on both models, the third family (`run_p94.sh`) and the wild steps
  (`phase8/run_p95.sh`). A stage whose milestone exists is skipped. `PLAN=1` prints the stages
  and the estimated GPU hours.
- 9.4, missing ContextCite: `phase7/run_cc_resume.sh` → `baselines.py --resume-cc-from`
  (only the lost cases, into a fresh `p94cc-<model>`; every other raw file is a byte copy),
  then `phase7/merge_cc.py`. The merge keeps every non-cc row of p71 as it was:
  re-estimating would redraw their permutation nulls, which share a random stream with cc.
  It adds the cc rows the original run would have written. Checked on the p71 data:
  estimator drift 0, and the cc rows are identical.
  `phase7/checked.py` reproduces `p71b` from `p71` exactly (both models).
- 9.4, third family: `run_p94.sh`, Mistral-Nemo-Instruct-2407 (12B, Apache 2.0, FP8 online).
  - vLLM 0.34's `tokenizer_mode=auto` picks `mistral_common` for this repository. That
    truncates tool call ids to their last 9 characters and rejects non-alphanumeric ones (our
    `call_1000_1`), so the model is served with `--tokenizer-mode hf` and
    `mistral_nemo_tool_template.jinja`. The template is vLLM's own Mistral template, patched:
    ids are mapped to 9 alphanumeric characters, there is no role-alternation exception, and
    a None content renders as "".
  - On HF tokenizers the `mistral` parser enforces a named `tool_choice` with a guided JSON
    schema (`[{"name": <tool>, "arguments": …}]`, pre-v11 branch), so 6.4 forcing works.
  - `preflight.py` checks all of this on the live server before any table is replayed.
  - The template renders all 250 cases and every single-chunk ablation.

## Commands

```sh
uv run python experiments/phase9/reliability.py --boot 200 --json experiments/phase9/results/reliability.json \
  --stability experiments/phase9/results/stability.json > experiments/phase9/results/reliability.md
uv run python bench/export.py && uv run python bench/leaderboard.py > bench/LEADERBOARD.md   # release v1.1
```

Tests: `tests/test_phase9.py`.
