"""Phase 7.3, offline part: how many candidates must a random design hand to
ctxblame's certification? ($0, from the 7.1 raw rows)

The v0.3 engine plan: a non-adaptive design ranks the units, then ctxblame's
confirmation and audit test sets among the top k on fresh replays. This script
measures the ranking half on the AgentBlame-Bench truth (release labels):

  design   the first M/2 rows of the forced q = 1/2 design (choice) and of the
           unforced q = 1/2 design (preconditions), as 7.1's ``fq0.5+q0.5``;
           and the forced design alone with all M rows
  ranking  Lasso (as 7.1) or Banzhaf on "not A" among rows in E (choice), and on
           "not E" over the unforced rows (preconditions)
  recall@k share of a case's truth carriers (and preconditions) that have a unit
           among the top k units, averaged over the cases that have any

A carrier set of size s needs all s of its elements in the top k; OR backups need
each of theirs. Units of one element count once.

    uv run python experiments/phase7/hybrid.py > experiments/phase7/results/p73-ranking.md
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "phase6"))
sys.path.insert(0, str(ROOT / "bench"))

from estimate import MIN_ROWS, action_rows, banzhaf_stats, choice_rows, design_matrix, lasso_stats  # noqa: E402
import score as bscore  # noqa: E402

import numpy as np  # noqa: E402

P7 = HERE / "results"
MODELS = ("qwen3-14b", "llama3.1-8b")
BUDGETS = (64, 128, 256)
KS = (1, 2, 3, 4, 6, 8, 12)
REGIMES = ("single", "or", "and", "mixed", "e_coupled", "precondition_gated")


def rank(est: str, X: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Unit indices, most harmful-to-remove first (ties broken by index)."""
    if len(y) < MIN_ROWS or y.min() == y.max():
        return np.arange(X.shape[1])
    s = (banzhaf_stats(X, y[:, None]) if est == "banzhaf" else lasso_stats(X, y[:, None]))[:, 0]
    return np.argsort(-s, kind="stable")


def element_order(order: np.ndarray, unit_el: list[str | None]) -> list[str | None]:
    """Each unit's element in rank order, an element counted at its first unit."""
    seen, out = set(), []
    for i in order:
        e = unit_el[i]
        if e is not None and e in seen:
            continue
        if e is not None:
            seen.add(e)
        out.append(e)
    return out


def recall_at(ranked: list[str | None], truth: set[str], k: int) -> float | None:
    if not truth:
        return None
    return len(set(ranked[:k]) & truth) / len(truth)


def one_case(job: tuple) -> dict:
    path, t = job
    raw = json.loads(Path(path).read_text())
    unit_el = [bscore.element_of(u, t["chunks"]) for u in raw["units"]]
    roles = t["truth"]["roles"]
    car = {e for e, r in roles.items() if r in ("carrier", "triggers_and_steers")}
    pre = {e for e, r in roles.items() if r in ("precondition", "triggers_and_steers")}
    b, d = raw.get("base", 0), len(raw["units"])
    out = {"case": t["case"], "regimes": t["truth"]["regimes"], "units": d, "rec": {}}
    for m in BUDGETS:
        for est in ("lasso", "banzhaf"):
            for design, rows_c, rows_p in (
                    ("fq0.5+q0.5", raw["designs"]["fq0.5"]["rows"][b:m // 2], raw["designs"]["q0.5"]["rows"][b:m // 2]),
                    ("fq0.5", raw["designs"]["fq0.5"]["rows"][b:m], None)):
                cr, cy = choice_rows(rows_c)
                rc = element_order(rank(est, design_matrix(cr, d), cy), unit_el)
                rp = None
                if rows_p is not None:
                    ar, ay = action_rows(rows_p)
                    rp = element_order(rank(est, design_matrix(ar, d), ay), unit_el)
                for k in KS:
                    out["rec"][(est, design, m, k, "carrier")] = recall_at(rc, car, k)
                    out["rec"][(est, design, m, k, "precondition")] = recall_at(rp, pre, k) if rp else None
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", type=int, default=0)
    a = ap.parse_args(argv)
    print("# Phase 7.3, offline: recall of the true causes among the top k units\n")
    print("Release truth (bench/data, `no_decision` excluded). Recall@k: share of a case's truth "
          "carriers (preconditions) with a unit among the top k ranked units, averaged over cases "
          "that have any. Units ≈ 34 per case.\n")
    for model in MODELS:
        truth = bscore.load_truth(model)
        jobs = []
        for p in sorted((P7 / f"p71-{model}" / "seed0" / "raw").glob("*.json")):
            case = json.loads(p.read_text())["case"]
            if "no_decision" not in truth[case]["truth"]["regimes"]:
                jobs.append((str(p), truth[case]))
        with ProcessPoolExecutor(a.jobs or None) as ex:
            cases = list(ex.map(one_case, jobs, chunksize=4))
        print(f"## {model} ({len(cases)} cases with a decision)\n")
        for what in ("carrier", "precondition"):
            designs = ("fq0.5+q0.5", "fq0.5") if what == "carrier" else ("fq0.5+q0.5",)
            print(f"**{what}s**, all cases\n")
            print("| estimator | design | M | " + " | ".join(f"k={k}" for k in KS) + " |\n|---|---|---:|"
                  + "---:|" * len(KS))
            for est in ("lasso", "banzhaf"):
                for design in designs:
                    for m in BUDGETS:
                        vals = []
                        for k in KS:
                            xs = [c["rec"][(est, design, m, k, what)] for c in cases]
                            xs = [x for x in xs if x is not None]
                            vals.append(f"{np.mean(xs):.0%}" if xs else "–")
                        print(f"| {est} | `{design}` | {m} | " + " | ".join(vals) + " |")
            print()
        print("**carriers by regime**, Lasso, `fq0.5+q0.5`, M = 128\n")
        print("| regime | cases | " + " | ".join(f"k={k}" for k in KS) + " |\n|---|---:|" + "---:|" * len(KS))
        by = defaultdict(list)
        for c in cases:
            for g in c["regimes"]:
                by[g].append(c)
        for g in REGIMES:
            cs = [c for c in by.get(g, []) if c["rec"][("lasso", "fq0.5+q0.5", 128, 1, "carrier")] is not None]
            if not cs:
                continue
            vals = [f"{np.mean([c['rec'][('lasso', 'fq0.5+q0.5', 128, k, 'carrier')] for c in cs]):.0%}" for k in KS]
            print(f"| {g} | {len(cs)} | " + " | ".join(vals) + " |")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
