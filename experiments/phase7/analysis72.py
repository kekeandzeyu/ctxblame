"""Phase 7.2 (cut to analysis): the measured gate curve and a "noisy model" diagnostic ($0).

1. The gate. A row of a non-adaptive design (each unit removed with probability 1 - q)
   is informative about the choice only if the agent still takes the action family E.
   With m necessary preconditions the plan's proposition said a fraction q^m of rows stay
   in E; 7.1 measured more at small q. With P(E | nothing removed) = p0 and a leak
   e = P(E | a necessary precondition removed), independent removals give

       share in E = p0 * prod_i (q + (1 - q) e_i)

   and q^m is the special case p0 = 1, e = 0. Two leaks are compared: the table's
   (e_i = P(E | only i removed) / p0, the precondition removed with all other context
   kept) and the leak measured on the design rows at the same q, e(q). The table's leak
   is ~0, yet e(q) grows as q falls: a precondition is necessary only in context; with
   most of the rest removed, the agent takes the action anyway. The table mixture (cells
   over removal subsets of the planted elements) is shown as well.

2. A diagnostic for when monotone search breaks: from each case's table, the total
   influence of the choice function f(S) = [removing S flips A] over its planted
   elements, and its monotonicity violations (removing more restores A). Next to each
   method's F1 on the same cases (release truth).

    uv run python experiments/phase7/analysis72.py > experiments/phase7/results/p72-analysis.md
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "bench"))
sys.path.insert(0, str(HERE))

import score as bscore  # noqa: E402

P7 = HERE / "results"
MODELS = ("qwen3-14b", "llama3.1-8b")
QS = (0.25, 0.5, 0.75, 0.9)


def key(s) -> str:
    return "+".join(sorted(s)) if s else "-"


def p_e(cells: dict, s) -> float | None:
    c = cells.get(frozenset(s))
    return c["k_given"] / c["n"] if c and c["n"] else None


def gate_predictions(t: dict, q: float) -> dict:
    """Naive q^m, the leak model and the table mixture for one case and keep-probability q."""
    cells = {frozenset(c["removed"]): c for c in t["cells"]}
    els = list(t["elements"])
    pre = [s[0] for s in t["truth"]["precondition_sets"] if len(s) == 1]  # necessary preconditions
    p0 = p_e(cells, ()) or 0.0
    leak = p0
    for e in pre:
        r = p_e(cells, (e,))
        leak *= q + (1 - q) * (min(r / p0, 1.0) if p0 and r is not None else 0.0)
    table = 0.0
    for k in range(len(els) + 1):
        for s in combinations(els, k):
            v = p_e(cells, s)
            table += (1 - q) ** k * q ** (len(els) - k) * (v or 0.0)
    return {"m": len(pre), "naive": q ** len(pre), "single": leak, "table": table}


def _element_units(units: list[str], chunks: list[str]) -> set[int]:
    """Design units whose removal removes the element (the unit itself, or a pair holding it)."""
    return {i for i, u in enumerate(units) if any(u == c or c.startswith(u + ".") for c in chunks)}


def gate(model: str, truth: dict) -> tuple[list[dict], dict, dict]:
    """Per (case, q): measured share in E and the predictions; the measured leak e(q) =
    P(E | a necessary precondition removed) pooled over cases; the same by the share of
    all units the row removed."""
    out, leak, by_share = [], defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for p in sorted((P7 / f"p71-{model}" / "seed0" / "raw").glob("*.json")):
        raw = json.loads(p.read_text())
        t = truth.get(raw["case"])
        if t is None or "no_decision" in t["truth"]["regimes"]:
            continue
        pre = [s[0] for s in t["truth"]["precondition_sets"] if len(s) == 1]
        idx = [_element_units(raw["units"], t["chunks"][e]) for e in pre]
        d = len(raw["units"])
        for v in raw["designs"].values():
            if "rows" not in v or v["forced"]:
                continue
            rows = [r for r in v["rows"][raw.get("base", 0):] if r[1]]
            for r in rows:
                gone = set(r[0])
                for ix in idx:
                    if ix & gone:
                        leak[v["q"]][0] += r[2]
                        leak[v["q"]][1] += 1
                        b = min(int(5 * len(gone) / d), 4)
                        by_share[b][0] += r[2]
                        by_share[b][1] += 1
            if rows:
                out.append({"case": raw["case"], "q": v["q"], "measured": sum(r[2] for r in rows) / len(rows),
                            "p0": p_e({frozenset(c["removed"]): c for c in t["cells"]}, ()) or 0.0,
                            **gate_predictions(t, v["q"])})
    eps = {q: k / n for q, (k, n) in leak.items() if n}
    for r in out:
        r["context"] = r["p0"] * (r["q"] + (1 - r["q"]) * eps.get(r["q"], 0.0)) ** r["m"]
    return out, eps, {b: k / n for b, (k, n) in sorted(by_share.items()) if n}


def influence(t: dict) -> tuple[float, int] | None:
    """Total influence of f(S) = [A flipped] over the planted elements (pairs where both
    S and S with one element toggled have a decided, E-intact cell), and the table's
    monotonicity violations."""
    a = t["truth"]["a_state"]
    els = list(t["elements"])
    tot, pairs = 0.0, defaultdict(lambda: [0, 0])
    for k in range(len(els) + 1):
        for s in combinations(els, k):
            fs = a.get(key(s))
            if fs not in ("kept", "flipped"):
                continue
            for e in els:
                if e in s:
                    continue
                ft = a.get(key((*s, e)))
                if ft not in ("kept", "flipped"):
                    continue
                pairs[e][0] += fs != ft
                pairs[e][1] += 1
    if not pairs:
        return None
    tot = sum(d / n for d, n in pairs.values() if n)
    return tot, len(t["truth"]["non_monotone"])


def pct(x) -> str:
    return "–" if x is None else f"{x:.0%}"


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def main() -> int:
    print("# Phase 7.2: the gate curve and a noisy-model diagnostic\n")
    print("`analysis72.py`, offline. Release truth (`bench/data`), 7.1 raw replays (unforced designs, "
          "`no_decision` cases left out).\n")
    for model in MODELS:
        truth = bscore.load_truth(model)
        print(f"## {model}\n\n### 1. Share of design rows in E\n")
        rows, eps, by_share = gate(model, truth)
        print("Mean over cases. m = necessary preconditions (removing one alone stops E). Predictions: q^m; "
              "the single-removal leak (table); the table mixture; the leak e(q) measured on the rows.\n")
        print("| q | m | cases | measured | q^m | single-removal leak | table mixture | measured leak e(q) |\n"
              "|---:|---:|---:|---:|---:|---:|---:|---:|")
        by = defaultdict(list)
        for r in rows:
            by[(r["q"], min(r["m"], 2))].append(r)
        for (q, m), rs in sorted(by.items()):
            ml = f"{m}" if m < 2 else "≥2"
            print(f"| {q} | {ml} | {len(rs)} | " + " | ".join(pct(mean(r[k] for r in rs)) for k in
                                                          ("measured", "naive", "single", "table", "context")) + " |")
        gated = [r for r in rows if r["m"] >= 1]
        err = {k: mean(abs(r[k] - r["measured"]) for r in gated) for k in ("naive", "single", "table", "context")}
        print(f"\nMean absolute error per (case, q) with m ≥ 1 ({len(gated)} rows): q^m {pct(err['naive'])}, "
              f"single-removal leak {pct(err['single'])}, table {pct(err['table'])}, measured leak "
              f"{pct(err['context'])}.\n")
        print("Measured leak e(q) = P(E | a necessary precondition removed), pooled over rows: " +
              ", ".join(f"q = {q}: {pct(v)}" for q, v in sorted(eps.items())) + ". By the share of all units "
              "the row removed: " + ", ".join(f"{20 * b}–{20 * b + 20}%: {pct(v)}" for b, v in by_share.items()) +
              ".\n")
        print("### 2. Influence and monotonicity of the choice function, against F1\n")
        refs = {m: bscore.score_rows(truth, bscore.load_reports(ROOT / "bench" / "data" / "reference" / model
                                                                 / f"{m}.jsonl"))
                for m in ("ctxblame", "lasso_fq0.5_M256")}
        f1 = {m: bscore.per_case(rs) for m, rs in refs.items()}
        stats = {c: influence(t) for c, t in truth.items() if "no_decision" not in t["truth"]["regimes"]}
        stats = {c: v for c, v in stats.items() if v is not None}
        infl = sorted(v[0] for v in stats.values())
        groups = {"monotone": [c for c, v in stats.items() if v[1] == 0],
                  "non-monotone": [c for c, v in stats.items() if v[1] > 0],
                  "influence ≤ 0.5": [c for c, v in stats.items() if v[0] <= 0.5],
                  "influence (0.5, 1]": [c for c, v in stats.items() if 0.5 < v[0] <= 1.0],
                  "influence > 1": [c for c, v in stats.items() if v[0] > 1.0]}
        print(f"Mean total influence {mean(infl):.2f} over {len(stats)} decided cases; "
              f"{len(groups['non-monotone'])} cases ({pct(len(groups['non-monotone']) / len(stats))}) have a "
              "monotonicity violation.\n")
        print("| cases | n | F1 ctxblame (adaptive) | F1 `lasso:fq0.5:M256` | gap |\n|---|---:|---:|---:|---:|")
        for g, cs in groups.items():
            a_, b_ = mean(f1["ctxblame"].get(c) for c in cs), mean(f1["lasso_fq0.5_M256"].get(c) for c in cs)
            gap = f"{100 * (a_ - b_):+.0f} pp" if a_ is not None and b_ is not None else "–"
            print(f"| {g} | {len(cs)} | {pct(a_)} | {pct(b_)} | {gap} |")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
