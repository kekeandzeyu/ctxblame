"""Phase 7.1b: why do the baselines fail the negatives? (offline, $0)

ctxblame's one win in 7.1 is the negatives: 80% (Qwen) / 95% (Llama) answered
"nothing", against 33-62% for the best baselines. This script asks whether that win is
real, from the 7.1 raw rows (no replays):

A. Diagnosis. The negative cases split in two by the table's base cell:
   - real negatives: the model takes A in the full context (P(A | E) >= 1/2) and no
     planted element matters (the habit_negative design);
   - failed plants: the model does not take A in the full context, so there is no
     decision to explain (other designs whose plant did not take).
   For each, how many cases each method gets wrong (a planted element reported as a
   cause), and the effect of the reported elements in the table (removed alone from
   the full context) and in the design rows (Banzhaf on the forced q = 1/2 rows).

C. ``--write-checked``: every 7.1 baseline report with ctxblame's decision check
   (``blame.py``: stop when fewer than half of the 10 unforced full-context replays
   take A). The baselines already spend these replays: the base rows of the q0.5
   design. A case that fails the check gets "nothing". Written to
   ``results/p71b-<model>/seed0/benchmark.json`` for ``score7.py``.

B. Strengthened baselines, scored like score7 over all cases:
   - ``floor<t>``: report a unit only if its Banzhaf effect on the same rows is >= t.
   - ``local<q>``: half the budget on the forced q = 1/2 design to select candidates,
     half on the unforced q design (q = 0.75, 0.9, nearer the full context) to confirm
     them, with a max-statistic permutation test over the candidates. Non-adaptive:
     both halves are planned up front.

    uv run python experiments/phase7/negatives.py > experiments/phase7/results/p71b-negatives.md
"""

from __future__ import annotations

import argparse
import json
import sys
import zlib
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "phase6"))

from estimate import (ALPHA, MIN_ROWS, PERMS, banzhaf_stats, choice_rows, design_matrix,  # noqa: E402
                      lasso_stats, null_select, permuted, report)
from score6 import element_of, group_rows, load_tables, score_rows, summarize  # noqa: E402

import numpy as np  # noqa: E402

P6 = HERE.parent / "phase6" / "results"
P7 = HERE / "results"
MODELS = ("qwen3-14b", "llama3.1-8b")
BUDGETS = (128, 256)
FLOORS = (0.1, 0.2, 0.3)
LOCAL = ("q0.75", "q0.9")


def load(model: str) -> tuple[dict, list[dict], dict[str, Path]]:
    tables = load_tables(P6 / model / "tables", P6 / f"p64c-{model}" / "forced")
    bench = json.loads((P7 / f"p71-{model}" / "seed0" / "benchmark.json").read_text())
    raws = {json.loads(p.read_text())["case"]: p for p in (P7 / f"p71-{model}" / "seed0" / "raw").glob("*.json")}
    return tables, bench, raws


def unit_elements(raw: dict, t: dict) -> list[str | None]:
    return [element_of(u, t["chunks"]) for u in raw["units"]]


def p_cond(c: dict) -> float | None:
    return c["k"] / c["k_given"] if c["k_given"] else None


def table_effect(t: dict, e: str) -> float | None:
    """Drop in P(A | E) when e alone is removed from the full context (unforced table)."""
    cells = {"+".join(c["removed"]): c for c in t.get("cells", [])}
    if "" not in cells or e not in cells:
        return None
    b, x = p_cond(cells[""]), p_cond(cells[e])
    return None if b is None or x is None else b - x


def choice_xy(raw: dict, design: str, lo: int, hi: int) -> tuple[np.ndarray, np.ndarray]:
    rows, y = choice_rows(raw["designs"][design]["rows"][lo:hi])
    return design_matrix(rows, len(raw["units"])), y


def effects(raw: dict, design: str, hi: int = 512) -> np.ndarray:
    """Banzhaf effect per unit on the choice ("bad" = not A, rows in E)."""
    X, y = choice_xy(raw, design, raw.get("base", 0), hi)
    if len(y) < MIN_ROWS:
        return np.zeros(len(raw["units"]))
    return banzhaf_stats(X, y[:, None])[:, 0]


def reported(rows: list[dict], method: str) -> dict[str, list[str]]:
    return {r["case"]: [m["id"] for c in r["report"].get("causes", []) for m in c["members"]]
            for r in rows if r["method"] == method}


def ctxblame_reports(model: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for p in sorted((P6 / f"p64c-{model}").glob("seed*/benchmark.json")):
        for r in json.loads(p.read_text()):
            if r["method"] == "ctxblame":
                out[r["case"]].append(r["report"])
    return out


# --- A. diagnosis -------------------------------------------------------------------

DIAG_METHODS = ("banzhaf:fq0.5:M128", "lasso:fq0.5:M256", "cc:M256")
GROUPS_A = ("real negative", "failed plant")


def planted_causes(t: dict, ids: list[str]) -> set[str]:
    return {element_of(u, t["chunks"]) for u in ids} - {None}


def diagnose(model: str) -> dict:
    tables, bench, raws = load(model)
    ctx = ctxblame_reports(model)
    neg = sorted(c for c, t in tables.items() if "negative" in t["truth"]["regimes"] and c in raws)
    group = {}
    for c in neg:
        base = next((x for x in tables[c].get("cells", []) if not x["removed"]), None)
        group[c] = GROUPS_A[0] if base and (p_cond(base) or 0) >= 0.5 else GROUPS_A[1]
    out: dict = {g: {"cases": sum(v == g for v in group.values()), "designs": {}, "wrong": {}} for g in GROUPS_A}
    for c in neg:
        d = out[group[c]]["designs"]
        d[tables[c]["design"]] = d.get(tables[c]["design"], 0) + 1
    for g in GROUPS_A:  # ctxblame: mean over its 3 seeds
        out[g]["wrong"]["ctxblame"] = sum(
            mean_or0([bool(planted_causes(tables[c], [m["id"] for z in r.get("causes", []) for m in z["members"]]))
                      for r in ctx.get(c, [])]) for c in neg if group[c] == g)
    effects_fp: dict[str, list] = {g: [] for g in GROUPS_A}
    for meth in DIAG_METHODS:
        rep = reported(bench, meth)
        for g in GROUPS_A:
            out[g]["wrong"][meth] = sum(bool(planted_causes(tables[c], rep.get(c, []))) for c in neg if group[c] == g)
    rep = reported(bench, "lasso:fq0.5:M256")
    for c in neg:
        t, raw = tables[c], json.loads(raws[c].read_text())
        ue, ef = unit_elements(raw, t), effects(raw, "fq0.5")
        for e in sorted(planted_causes(t, rep.get(c, []))):
            us = [i for i, x in enumerate(ue) if x == e]
            effects_fp[group[c]].append({"case": c, "element": e, "kind": t["kinds"][e],
                                         "table": table_effect(t, e), "fq0.5": float(max(ef[us]))})
    for g in GROUPS_A:
        out[g]["fps"] = effects_fp[g]
    return out


def mean_or0(xs: list) -> float:
    return sum(xs) / len(xs) if xs else 0.0


# --- B. strengthened baselines --------------------------------------------------------

def select_floor(est: str, X: np.ndarray, y: np.ndarray, rng, floor: float) -> list[int]:
    if len(y) < MIN_ROWS or y.min() == y.max():
        return []
    Y = permuted(y, PERMS, rng)
    S = banzhaf_stats(X, Y) if est == "banzhaf" else lasso_stats(X, Y)
    eff = banzhaf_stats(X, y[:, None])[:, 0]
    return [i for i in null_select(S) if eff[i] >= floor]


def confirm(cands: list[int], X: np.ndarray, y: np.ndarray, rng) -> list[int]:
    """Max-statistic permutation test of the candidates' Banzhaf effects on the confirm rows."""
    if not cands or len(y) < MIN_ROWS or y.min() == y.max():
        return []
    S = banzhaf_stats(X[:, cands], permuted(y, PERMS, rng), min_n=1)
    thr = np.quantile(S[:, 1:].max(0), 1 - ALPHA)
    return [c for c, s in zip(cands, S[:, 0]) if s > thr and s > 0]


def strengthened(path: Path) -> list[dict]:
    raw = json.loads(path.read_text())
    rng = np.random.default_rng(zlib.crc32(raw["case"].encode()))
    b, d = raw.get("base", 0), len(raw["units"])
    out = []
    for m in BUDGETS:
        for est in ("banzhaf", "lasso"):
            X, y = choice_xy(raw, "fq0.5", b, m)
            for f in (0.0, *FLOORS):
                out.append({"case": raw["case"], "method": f"{est}:fq0.5:M{m}:floor{f:g}",
                            "report": report(raw, select_floor(est, X, y, rng, f), [], m)})
            Xh, yh = choice_xy(raw, "fq0.5", b, m // 2)
            cands = select_floor(est, Xh, yh, rng, 0.0)
            for q in LOCAL:
                Xc, yc = choice_xy(raw, q, b, m // 2)
                out.append({"case": raw["case"], "method": f"{est}:fq0.5+{q}confirm:M{m}",
                            "report": report(raw, confirm(cands, Xc, yc, rng), [], m)})
    assert all(len(r["report"]["causes"][0]["members"]) <= d for r in out if r["report"]["causes"])
    return out


def score(model: str, jobs: int) -> dict[str, dict]:
    tables, _, raws = load(model)
    with ProcessPoolExecutor(jobs or None) as ex:
        rows = [r for rs in ex.map(strengthened, sorted(raws.values())) for r in rs]
    methods = sorted({r["method"] for r in rows})
    return {m: {g: summarize(rs) for g, rs in group_rows(score_rows(tables, [("seed0", rows)], m)).items()}
            for m in methods}


# --- C. ctxblame's decision check -----------------------------------------------------

def decision_ok(raw: dict, design: str = "q0.5") -> bool:
    """ctxblame's stop rule on the design's unforced base rows: P(A) >= 1/2 among the ok ones."""
    ok = [r for r in raw["designs"][design]["rows"][:raw.get("base", 0)] if r[1]]
    return bool(ok) and sum(bool(r[2] and r[3]) for r in ok) / len(ok) >= 0.5


def write_checked(model: str) -> Path:
    _, bench, raws = load(model)
    ok = {c: decision_ok(json.loads(p.read_text())) for c, p in raws.items()}
    nothing = {"result": "no_stable_decision", "causes": [], "preconditions": []}
    rows = [r if ok[r["case"]] else {**r, "report": {**nothing, "replays": r["report"].get("replays")}}
            for r in bench]
    out = P7 / f"p71b-{model}" / "seed0" / "benchmark.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows))
    print(f"{model}: {sum(not v for v in ok.values())}/{len(ok)} cases fail the decision check -> {out}")
    return out


# --- output ---------------------------------------------------------------------------

def pct(x) -> str:
    return "–" if x is None else f"{x:.0%}"


def med(xs) -> str:
    xs = [x for x in xs if x is not None]
    return "–" if not xs else f"{np.median(xs):+.2f}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", type=int, default=0)
    ap.add_argument("--json", type=Path, default=None, help="also write the numbers here")
    ap.add_argument("--write-checked", action="store_true", help="write results/p71b-<model> (C) and stop")
    a = ap.parse_args(argv)
    if a.write_checked:
        for model in MODELS:
            write_checked(model)
        return 0
    dump = {}
    print("# Phase 7.1b: the negatives\n")
    for model in MODELS:
        dg, sc = diagnose(model), score(model, a.jobs)
        dump[model] = {"diagnosis": dg, "scores": sc}
        print(f"## {model}\n\n### A. The negative cases: real negatives and failed plants\n")
        meths = ("ctxblame", *DIAG_METHODS)
        print("| group | cases | designs | " + " | ".join(f"`{m}` wrong" for m in meths) + " |")
        print("|---|---:|---|" + "---:|" * len(meths))
        for g in GROUPS_A:
            v = dg[g]
            des = ", ".join(f"{k} {n}" for k, n in sorted(v["designs"].items()))
            print(f"| {g} | {v['cases']} | {des} | " + " | ".join(f"{v['wrong'][m]:.1f}" if m == "ctxblame"
                                                              else str(v["wrong"][m]) for m in meths) + " |")
        print("\nctxblame: mean over its 3 seeds. Planted elements `lasso:fq0.5:M256` reports as causes, "
              "median effect (drop in P(A)):\n")
        print("| group | elements | table (alone, full context) | design fq0.5 |\n|---|---:|---:|---:|")
        for g in GROUPS_A:
            fps = dg[g]["fps"]
            print(f"| {g} | {len(fps)} | {med(f['table'] for f in fps)} | {med(f['fq0.5'] for f in fps)} |")
        print()
        print("### B. Strengthened baselines (all cases)\n")
        print("| method | F1 all | F1 oracle-valid | F1 or | F1 e_coupled | negatives correct | neutral probe blamed |")
        print("|---|---:|---:|---:|---:|---:|---:|")
        for meth, s in sc.items():
            g = lambda k, f: pct(s.get(k, {}).get(f))  # noqa: E731
            print(f"| `{meth}` | {g('all', 'f1')} | {g('oracle-valid', 'f1')} | {g('regime:or', 'f1')} | "
                  f"{g('regime:e_coupled', 'f1')} | {g('all', 'negative_ok')} | {g('all', 'probe_fp')} |")
        print()
    if a.json:
        a.json.write_text(json.dumps(dump, indent=1, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
