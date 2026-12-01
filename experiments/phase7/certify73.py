"""Phase 7.3, offline: certify the random design's top units on held-out rows ($0, real replays).

The 7.3 plan certified the ranked candidates with ctxblame's search, confirmation and
audit. ``sim73.py`` shows that this caps F1 at the search's level whatever the budget: a
minimal set must flip below half the baseline in a sequential test and again in the
audit, so carriers with moderate effects are lost. This script tests the alternative:
certify each top-ranked unit on design rows the ranking never saw.

Within a random design, each unit's removal is randomized independently of the others
and of the model's sampling. So on held-out rows, "not A" (or "not E") is independent of
the unit's removal indicator unless removing the unit changes its average rate (its
Banzhaf value). A one-sided Fisher exact test on that 2x2 table is therefore exact for the
null "removing u does not raise the rate on average". Holm over the k tested
candidates (of both questions, as the engine) controls the family-wise error of the
reported units, conditional on the ranking rows (sample splitting). The certification is
the engine's own (``ctxblame.design.split_certify``), so these numbers are what
``ctxblame why --design random`` reports on the same replays.

Real replays: the 7.1 raw rows (``p71-<model>/seed0/raw``), 512 per design, of which the
7.1 baselines at M <= 256 used the first 256. A budget M here spends M rows plus the
10-row decision check (7.1b):

  split:fq+q   M/4 forced rows rank and M/4 certify the choice; M/4 unforced rows rank
               and M/4 certify preconditions
  split:fq3+q1 3M/8 forced rows rank and 3M/8 certify the choice; M/8 unforced rows rank
               and M/8 certify preconditions
  split:fq     M/2 forced rows rank, M/2 certify the choice; no preconditions

    uv run python experiments/phase7/certify73.py > experiments/phase7/results/p73-certify.md
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "bench"))
sys.path.insert(0, str(HERE))

import score as bscore  # noqa: E402
from negatives import decision_ok  # noqa: E402

from ctxblame.design import partition_bundles, split_certify  # noqa: E402

P7 = HERE / "results"
MODELS = ("qwen3-14b", "llama3.1-8b")
BUDGETS = (128, 256, 512)
KS = (3, 4, 6, 8)
ALPHA = 0.05
REFS = ("lasso_fq0.5_M256", "lasso_fq0.5+q0.5_M256", "lasso_fq0.5_M128", "ctxblame")


def certified(families: list, d: int, k: int, parent: list[int] | None = None) -> tuple[list[list[int]], list[list[int]]]:
    """The engine's own certification (``design.split_certify``) plus Phase 7.4 Boolean
    bundle partitioning (``design.partition_bundles``) on the held-out rows."""
    claims, _ = split_certify(families, d, k, "lasso", ALPHA)
    choice_u = [c.unit for c in claims if c.certified and c.what == "choice"]
    pre_u = [c.unit for c in claims if c.certified and c.what == "action"]
    choice_test = next((t for w, _, _, t in families if w == "choice"), [])
    action_test = next((t for w, _, _, t in families if w == "action"), [])
    c_bundles, _ = partition_bundles(choice_u, choice_test, parent, what="choice")
    p_bundles, _ = partition_bundles(pre_u, action_test, parent, what="action") if pre_u and action_test else (
        [[u] for u in pre_u], {}
    )
    return c_bundles, p_bundles


def reports(path: str) -> list[dict]:
    raw = json.loads(Path(path).read_text())
    b, d, parent = raw.get("base", 0), len(raw["units"]), raw.get("parent")
    fq, q = raw["designs"]["fq0.5"]["rows"][b:], raw["designs"]["q0.5"]["rows"][b:]
    ok = decision_ok(raw)
    out = []
    for m in BUDGETS:
        for k in KS:
            for design in ("split:fq+q", "split:fq3+q1", "split:fq"):
                if not ok:
                    rep = {"result": "no_stable_decision", "causes": [], "preconditions": []}
                elif design in ("split:fq+q", "split:fq3+q1"):
                    hf, hq = (m // 4, m // 4) if design == "split:fq+q" else (3 * m // 8, m // 8)
                    causes, pre = certified([("choice", True, fq[:hf], fq[hf:2 * hf]),
                                             ("action", False, q[:hq], q[hq:2 * hq])], d, k, parent)
                    rep = {"causes": causes, "preconditions": pre}
                else:
                    h = m // 2
                    causes, _ = certified([("choice", True, fq[:h], fq[h:2 * h])], d, k, parent)
                    rep = {"causes": causes, "preconditions": []}
                bundles = lambda bs: [{"members": [{"id": raw["units"][i]} for i in grp]} for grp in bs]  # noqa: E731
                if "result" not in rep:
                    rep = {"result": "causes" if rep["causes"] else "not_in_context",
                           "causes": bundles(rep["causes"]), "preconditions": bundles(rep["preconditions"])}
                out.append({"case": raw["case"], "seed": 0, "method": f"{design}:k{k}:M{m}",
                            "report": {**rep, "replays": m + raw.get("base", 0)}})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", type=int, default=0)
    a = ap.parse_args(argv)
    print("# Phase 7.3, offline: certifying the design's top units on held-out rows\n")
    print("`certify73.py` on the 7.1 raw replays (real models, seed 0), release truth. "
          f"Fisher exact (one-sided) on held-out rows, one Holm family over the top k of each question, "
          f"alpha = {ALPHA}. "
          "Replays include the 10-row decision check. References: the checked 7.1 baselines and "
          "ctxblame v0.2.2 (`bench/data/reference`).\n")
    for model in MODELS:
        truth = bscore.load_truth(model)
        files = sorted(str(p) for p in (P7 / f"p71-{model}" / "seed0" / "raw").glob("*.json"))
        with ProcessPoolExecutor(a.jobs or None) as ex:
            rows = [r for rs in ex.map(reports, files, chunksize=4) for r in rs]
        methods: dict[str, list] = {}
        for r in rows:
            methods.setdefault(r["method"], []).append(r)
        for ref in REFS:
            methods[ref] = bscore.load_reports(ROOT / "bench" / "data" / "reference" / model / f"{ref}.jsonl")
        scored = {m: bscore.score_rows(truth, rs) for m, rs in methods.items()}
        print(f"## {model}\n")
        cols = ("f1", "recall", "precision", "precond", "precond_blamed", "probe_fp", "negative_ok", "abstain_ok",
                "replays")
        print("| method | " + " | ".join(bscore.HEAD[bscore.COLUMNS.index(c)] for c in cols) + " |\n|---|"
              + "---:|" * len(cols))
        for m in [*REFS, *sorted((x for x in methods if x not in REFS),
                                 key=lambda x: (x.split(":")[1], int(x.rsplit("M", 1)[1]), x))]:
            s = bscore.summarize(scored[m])
            print(f"| `{m}` | " + " | ".join(bscore.fmt(c, s.get(c)) for c in cols) + " |")
        print()
        engine = "split:fq3+q1:k4:M256"  # the engine's defaults (--design random)
        best = max((x for x in methods if x.startswith("split") and x.endswith(":M256")),
                   key=lambda x: bscore.summarize(scored[x])["f1"] or 0)
        for m_ in dict.fromkeys((engine, best)):
            for ref in ("lasso_fq0.5_M256", "lasso_fq0.5+q0.5_M256", "ctxblame"):
                c = bscore.paired(scored[ref], scored[m_])
                print(f"F1, `{m_}` - `{ref}`: {100 * c['diff']:+.1f} pp [{100 * c['lo']:+.1f}, "
                      f"{100 * c['hi']:+.1f}] over {c['cases']} cases  ")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
