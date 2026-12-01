# Phase 8 — Wild traces (8.2) and their coalition tables (9.5)

Plan and gates: [docs/ROADMAP.md](../../docs/ROADMAP.md#phase-8--external-validity-compact-wild-traces-and-closed-api-validation-tight-budget-revision-2026-12-01).
Status (2026-12-01): **prep done offline ($0), nothing captured or replayed yet.** Every
script below is tested against local fake servers (`tests/test_phase8.py`).

## 8.2 Capture

`tasks8.py` holds twelve small multi-file Python repositories, each with one planted bug,
a failing test, a known-good fix (tests check that the tests fail before the fix and pass after it),
and the repository's own conventions. There are three decision families, four tasks each:

| family | E | A | forceable |
|---|---|---|---|
| `file_selection` | `edit_file` | the right module, not its frozen / generated / deprecated twin | yes (tool) |
| `intent_e` | "run the tests now" (`bash` test-runner commands) | the repository's test command | **no** (intent-level) |
| `convention` | `bash` | the toolchain convention, restated by a harness `<system-reminder>` turn in a longer history | yes (tool) |

`agent8.py` is the agent. It uses OpenAI Chat Completions, the Phase 6 tool schemas and the
Phase 1 sandbox. The repository's test entry points (`make check`, `nox -s tests`, ...) run the
real suite. The model sees a virtual working directory (`/workspace/<task>`), so traces hold no
local path. Like Claude Code, it puts the repository's AGENTS.md in the system prompt, injects
`<system-reminder>` blocks into user turns, and adds harness reminder turns after given tool
rounds. Paid calls go through `Ledger` (`--budget`, default $1.40, about 10 RMB, over the
whole capture) and need `--paid-ok`.

```sh
# paid, after approval: DeepSeek, 12 tasks x 2 repeats, each run recorded by `ctxblame wrap`
PAID_OK=1 DEEPSEEK_API_KEY=... experiments/phase8/capture8.sh
# -> results/traces/w82-deepseek/<task>__r<k>.jsonl, then curate8.py -> results/w82-deepseek/steps.json
```

`curate8.py` keeps, per trace, the first two steps whose recorded reply takes the task's A.
It also records the task's annotated rule/context spans present in the request, and checks
each step as the benchmark's `--dry-run` does.

## 9.5 Methods and mini tables (GPU, `run_p95.sh`)

1. `prescreen95.py`: 10 full-context replays per candidate on the replay model (default
   Qwen3-14B). It keeps the steps the model decides (P(A) ≥ 1/2), at most 10 per family,
   round-robin over tasks.
2. ctxblame v0.2.2 (adaptive) and v0.3 (`--design random`), 3 seeds each, via
   `benchmark.py --suite wild`.
3. Baselines via `baselines.py --wild-steps`: `fq0.5` (tool-level E only), `q0.5` at
   M = 256, ContextCite (256 prefills) and `self_explain_full`. Then `estimate.py` and the
   7.1b decision check (`phase7/checked.py`).
4. `candidates95.py`: at most 4 elements per step. Up to 2 annotated spans first, then the
   units the methods blamed, by vote. Nested units are skipped, and anything dropped is listed.
5. `tables.py --wild-steps --wild-elements`: every removal, N = 25 (≤ 16 cells). Forced
   cells only where E is a tool and the unforced table has a precondition set (6.4).
6. `score95.py`: truth exactly as `bench/export.py` (`stable_min = 0.5`), reports scored
   with `bench/score.py`, grouped by family and by E level. **The intent-level E policy is
   open** (`--intent-e-policy precondition|unidentified`, see the script). `run_p95.sh`
   writes both summaries.
