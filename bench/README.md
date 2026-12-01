# AgentBlame-Bench v1.1

Which parts of an agent's context made it choose a tool call? 250 coding-agent
steps with planted context elements; truth measured by replaying every removal of
the planted elements 50 times on Qwen3-14B and Llama-3.1-8B; reference results for
ctxblame and steelmanned baselines at matched replay budgets.

- [`LEADERBOARD.md`](LEADERBOARD.md): every reference method, per regime.
- [`DATASHEET.md`](DATASHEET.md): what is in the data, how it was made, its limits.
- [`croissant.json`](croissant.json): Croissant 1.0 metadata.

**v1.1** (2026-12-01) adds each case's truth `stability` and scores on the stable
subset. The cases, cells, labels and reference reports are unchanged from v1.0.

## Files

| file | content |
|---|---|
| `data/cases.jsonl` | one case per line: `request` (OpenAI Chat Completions), `decision_A` (tool + argument regexes), `action_family_E` (tool), `units` (id, kind, text, parent pair), `elements` (planted, with kind) |
| `data/truth/<model>.jsonl` | `cells` (removed elements, n, k_given, k), `forced_cells` (E forced by `tool_choice`), `chunks` (element → unit ids), `truth` (carrier and precondition sets, roles, regimes), `target` (A's key), `stability` (v1.1: share of 200 resampled truths whose labels all equal these; `stability_detail` per label and at N = 25) |
| `data/reference/<model>/<method>.jsonl` | one report per case and seed |
| `data/meta.json` | versions, models, sampling settings, thresholds, regime counts |

## Score a method

Write one report per line and score it (standard library only):

```json
{"case": "p6/0-1005/ruff/tooldesc", "seed": 0, "method": "mine",
 "report": {"causes": [{"members": [{"id": "tooldesc:bash.2"}]}],
            "preconditions": [], "replays": 128}}
```

```sh
python bench/score.py --model qwen3-14b mine.jsonl
python bench/score.py --model qwen3-14b --by-regime mine.jsonl
python bench/score.py --model qwen3-14b --compare bench/data/reference/qwen3-14b/ctxblame.jsonl mine.jsonl
python bench/score.py --model qwen3-14b --stable mine.jsonl   # stable cases only (stability >= 0.9)
```

- `causes`: the sets you blame for the choice A; `preconditions`: the ones you say
  only make the agent act at all (E). Members are unit ids from `cases.jsonl`.
- Report nothing (`"causes": []`) when you find no cause, and on cases where the
  model does not take A (`no_decision`).
- If you explain a different decision than A, say so in `report.target` (A's key
  format is in the truth's `target`); the report then counts as blaming nothing.

A label is read off 50 replies per cell, so it is an estimate too. `stability` says
how often it survives resampling (Phase 9.3); 212 (Qwen) and 160 (Llama) of the 250
cases are stable (at least 0.9). Report the stable subset next to the full suite.
The fragile regimes are `probe_interaction`, `non_monotone`, `mixed` and `e_coupled`.

Columns: F1 over planted carriers; preconditions reported as such; a pure
precondition or a table-neutral probe blamed; negatives answered with no planted
cause; abstention on `no_decision`; mean replays.

## Replay a removal

Your method needs the model's replies to the request with some units removed, on
the same model and sampling settings (`data/meta.json`). With `ctxblame==0.2.2`
installed:

```python
from bench.remove import load_cases, without
case = load_cases()["p6/0-1005/ruff/tooldesc"]
body = without(case, ["tooldesc:bash.2", "pair:call_1005_1"])  # still a valid request
```

A tool-call pair is removed with its result and its lines; the request stays valid.

## Rebuild

`python bench/export.py` rebuilds `data/` and `croissant.json` from the committed
experiment results (Phases 6–7); `python bench/leaderboard.py > bench/LEADERBOARD.md`
rebuilds the leaderboard. `tests/test_bench.py` checks that the release agrees with
the experiment code.
