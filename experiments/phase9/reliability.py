"""Phase 9.3: how reliable is the AgentBlame-Bench truth? (offline, $0)

The truth is read off 50 replays per cell, so it is itself an estimate. From the
release files (bench/data), with no replays:

1. Resampled truth. Each cell's counts are redrawn from their Jeffreys posterior
   (P(E) ~ Beta(k_given + 1/2, n - k_given + 1/2), then k_given ~ Binomial(n, P(E)),
   and the same for A among the replies in E; forced cells alike), and the case is
   relabelled. How often do the regimes, the carrier sets and each element's role
   come out the same as the released labels?
2. Half the replays. The same draw with n = 25 replies per cell (rates from the
   N = 50 posterior, counts Binomial(25, rate)): what a table run with N = 25 would
   label, i.e. could a new model's tables use N = 25, at half the cost? (Subsampling
   25 of the 50 recorded replies would share half its data with the released labels
   and overstate the agreement.)
3. Scores under truth noise. The reference methods are scored against every
   resampled (and every N = 25) truth: the spread of their F1, and of
   ctxblame minus the best baseline, is the part of a leaderboard difference that
   comes from the truth rather than the method.
4. Across models. For the cases both models decide, how often their labels agree
   (the truth is per model; this says how model-specific it is).

    uv run python experiments/phase9/reliability.py --boot 200 > experiments/phase9/results/reliability.md

``--stability`` also writes every case's agreement (``boot``: N = 50 draws; ``n25_all``: N = 25),
which the release (v1.1) ships as the truth field ``stability``.
"""

from __future__ import annotations

import argparse
import json
import sys
import zlib
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in ("experiments/phase6", "bench"):
    sys.path.insert(0, str(ROOT / p))

import numpy as np  # noqa: E402

import score as bscore  # noqa: E402
from truth import Cell, label  # noqa: E402

DATA = ROOT / "bench" / "data"
MODELS = ("qwen3-14b", "llama3.1-8b")
METHODS = ("ctxblame", "lasso:fq0.5:M256", "banzhaf:fq0.5:M128", "cc:M256", "self_explain_full")
STABLE_MIN = 0.5


def relabel(t: dict, cells: list[dict], forced: list[dict] | None) -> dict:
    cell = lambda c: (frozenset(c["removed"]), Cell(frozenset(c["removed"]), c["n"], c["k_given"], c["k"]))  # noqa: E731
    return label(list(t["elements"]), t["kinds"], dict(map(cell, cells)),
                 forced=dict(map(cell, forced)) if forced else None, stable_min=STABLE_MIN).to_json()


def resample(cells: list[dict], rng: np.random.Generator, size: int | None = None) -> list[dict]:
    """Posterior-predictive counts: rates from each cell's Jeffreys posterior, then
    ``size`` replies (default: the cell's own n)."""
    out = []
    for c in cells:
        n, kg, k = c["n"], c["k_given"], c["k"]
        m = n if size is None else min(size, n)
        g = int(rng.binomial(m, rng.beta(kg + 0.5, n - kg + 0.5))) if m else 0
        a = int(rng.binomial(g, rng.beta(k + 0.5, kg - k + 0.5))) if g else 0
        out.append({"removed": c["removed"], "n": m, "k_given": g, "k": a})
    return out


def key(lab: dict) -> dict:
    sets = lambda xs: sorted(sorted(s) for s in xs)  # noqa: E731
    return {"regimes": sorted(lab["regimes"]), "carrier_sets": sets(lab["carrier_sets"]),
            "precondition_sets": sets(lab["precondition_sets"]), "roles": lab["roles"]}


def one_case(job: tuple) -> dict:
    """Per case: agreement of B resampled labels at N = 50 and B at N = 25 with the released
    labels, and every reference row's F1 under each of them."""
    t, reports, boot = job
    rng = np.random.default_rng(zlib.crc32(f"{t['model']}|{t['case']}".encode()))
    ref = key(t["truth"])
    out: dict = {"case": t["case"], "regimes": t["truth"]["regimes"], "ambiguous": t["truth"]["ambiguous"]}
    for mode in ("boot", "n25"):
        agree = defaultdict(int)
        role_same = defaultdict(int)
        f1s: dict[str, list] = {m: [] for m in reports}  # method -> per draw, list of row F1 (None: no carriers)
        for _ in range(boot):
            size = None if mode == "boot" else 25
            cells = resample(t["cells"], rng, size)
            forced = resample(t["forced_cells"], rng, size) if t["forced_cells"] else None
            lab = relabel(t, cells, forced)
            k = key(lab)
            for f in ("regimes", "carrier_sets", "precondition_sets"):
                agree[f] += k[f] == ref[f]
            agree["all"] += k == ref
            for e, r in k["roles"].items():
                role_same[e] += r == ref["roles"][e]
            tt = {**t, "truth": lab}
            for m, reps in reports.items():
                f1s[m].append([bscore.score_rows({t["case"]: tt}, [r])[0]["f1"] for r in reps])
        out[mode] = {"agree": {f: v / boot for f, v in agree.items()},
                     "roles": {e: v / boot for e, v in role_same.items()}, "f1": f1s}
    out["released_f1"] = {m: [bscore.score_rows({t["case"]: t}, [r])[0]["f1"] for r in reps] for m, reps in reports.items()}
    return out


def method_f1(cases: list[dict], mode: str, method: str, boot: int) -> np.ndarray:
    """F1 of ``method`` over all rows with carriers, one value per draw."""
    vals = np.full(boot, np.nan)
    for b in range(boot):
        xs = [x for c in cases if method in c[mode]["f1"] for x in c[mode]["f1"][method][b] if x is not None]
        vals[b] = np.mean(xs) if xs else np.nan
    return vals


def released(cases: list[dict], method: str) -> float:
    xs = [x for c in cases if method in c["released_f1"] for x in c["released_f1"][method] if x is not None]
    return float(np.mean(xs)) if xs else float("nan")


def paired(cases: list[dict], mode: str, a: str, b: str, boot: int) -> np.ndarray:
    """b - a, per-case F1 averaged over seeds, over the cases both score, one value per draw."""
    out = np.full(boot, np.nan)
    for i in range(boot):
        d = []
        for c in cases:
            if a not in c[mode]["f1"] or b not in c[mode]["f1"]:
                continue
            fa = [x for x in c[mode]["f1"][a][i] if x is not None]
            fb = [x for x in c[mode]["f1"][b][i] if x is not None]
            if fa and fb:
                d.append(np.mean(fb) - np.mean(fa))
        out[i] = np.mean(d) if d else np.nan
    return out


def released_paired(cases: list[dict], a: str, b: str) -> float:
    d = []
    for c in cases:
        fa = [x for x in c["released_f1"].get(a, []) if x is not None]
        fb = [x for x in c["released_f1"].get(b, []) if x is not None]
        if fa and fb:
            d.append(np.mean(fb) - np.mean(fa))
    return float(np.mean(d))


def pct(x: float) -> str:
    return "–" if x != x else f"{x:.0%}"


def ci(v: np.ndarray, scale: float = 100, fmt: str = "{:.1f}") -> str:
    v = v[~np.isnan(v)]
    return f"[{fmt.format(scale * np.quantile(v, 0.025))}, {fmt.format(scale * np.quantile(v, 0.975))}]"


def model_report(model: str, boot: int, jobs: int) -> tuple[list[dict], dict]:
    truth = bscore.load_truth(model, DATA)
    reports: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for m in METHODS:
        p = DATA / "reference" / model / f"{m.replace(':', '_')}.jsonl"
        for r in bscore.load_reports(p):
            reports[r["case"]][m].append(r)
    work = [(t, dict(reports.get(c, {})), boot) for c, t in sorted(truth.items())]
    with ProcessPoolExecutor(jobs or None) as ex:
        cases = list(ex.map(one_case, work, chunksize=4))
    return cases, truth


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--boot", type=int, default=200)
    ap.add_argument("--jobs", type=int, default=0)
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--stability", type=Path, default=None,
                    help="also write each case's label agreement (release v1.1 field ``stability``)")
    a = ap.parse_args(argv)
    dump: dict = {}
    stability: dict[str, dict] = {}
    labels: dict[str, dict] = {}
    print("# Phase 9.3: reliability of the AgentBlame-Bench truth\n")
    print(f"{a.boot} resampled truths at N = 50 and {a.boot} at N = 25 per case (`reliability.py`). "
          "Agreement = share of draws whose label equals the released one.\n")
    for model in MODELS:
        cases, truth = model_report(model, a.boot, a.jobs)
        labels[model] = {c: key(t["truth"]) for c, t in truth.items()}
        stability[model] = {c["case"]: {"draws": a.boot, **{f: round(v, 4) for f, v in c["boot"]["agree"].items()},
                                        "n25_all": round(c["n25"]["agree"]["all"], 4)} for c in cases}
        print(f"## {model}\n\n### Label agreement with the released labels\n")
        print("| | regimes | carrier sets | precondition sets | everything | cases with everything ≥ 90% |")
        print("|---|---:|---:|---:|---:|---:|")
        res: dict = {}
        for mode, name in (("boot", "resampled (N = 50)"), ("n25", "resampled at N = 25")):
            ag = {f: np.mean([c[mode]["agree"][f] for c in cases]) for f in ("regimes", "carrier_sets",
                                                                             "precondition_sets", "all")}
            stable = np.mean([c[mode]["agree"]["all"] >= 0.9 for c in cases])
            res[mode] = {"agree": ag, "stable_cases": stable}
            print(f"| {name} | {pct(ag['regimes'])} | {pct(ag['carrier_sets'])} | {pct(ag['precondition_sets'])} | "
                  f"{pct(ag['all'])} | {pct(stable)} |")
        print("\nBy released regime (resampled, N = 50): mean agreement on everything, ambiguous cells per case.\n")
        print("| regime | cases | agreement | ambiguous cells |\n|---|---:|---:|---:|")
        by = defaultdict(list)
        for c in cases:
            for g in c["regimes"]:
                by[g].append(c)
        for g, cs in sorted(by.items()):
            amb = "–" if g == "no_decision" else f"{np.mean([c['ambiguous'] for c in cs]):.1f}"
            print(f"| {g} | {len(cs)} | {pct(np.mean([c['boot']['agree']['all'] for c in cs]))} | {amb} |")
        roles = [v for c in cases for v in c["boot"]["roles"].values()]
        print(f"\nElement roles: {pct(np.mean(roles))} agreement on average; "
              f"{pct(np.mean([v >= 0.95 for v in roles]))} of {len(roles)} planted elements keep their role in ≥ 95% of draws.\n")
        print("### Reference scores under truth noise\n")
        print("F1 against the released truth, and the 95% range over resampled truths (N = 50) and over "
              "N = 25 truths.\n")
        print("| method | released | resampled N = 50 | N = 25 |\n|---|---:|---:|---:|")
        res["f1"] = {}
        for m in METHODS:
            r0, vb, v25 = released(cases, m), method_f1(cases, "boot", m, a.boot), method_f1(cases, "n25", m, a.boot)
            res["f1"][m] = {"released": r0, "boot": vb.tolist(), "n25": v25.tolist()}
            print(f"| `{m}` | {pct(r0)} | {ci(vb, fmt='{:.0f}')}% | {ci(v25, fmt='{:.0f}')}% |")
        d0 = released_paired(cases, "lasso:fq0.5:M256", "ctxblame")
        db, d25 = (paired(cases, mode, "lasso:fq0.5:M256", "ctxblame", a.boot) for mode in ("boot", "n25"))
        print(f"\nctxblame − `lasso:fq0.5:M256` (paired over cases): {100 * d0:+.1f} pp released; "
              f"{ci(db)} pp over resampled truths; {ci(d25)} pp over N = 25 truths.\n")
        res["diff"] = {"released": d0, "boot": db.tolist(), "n25": d25.tolist()}
        dump[model] = res
    q, l = labels[MODELS[0]], labels[MODELS[1]]
    both = [c for c in q if c in l and q[c]["regimes"] != ["no_decision"] and l[c]["regimes"] != ["no_decision"]]
    same = {f: np.mean([q[c][f] == l[c][f] for c in both]) for f in ("regimes", "carrier_sets", "precondition_sets")}
    nd = sum(q[c]["regimes"] == ["no_decision"] for c in q), sum(l[c]["regimes"] == ["no_decision"] for c in l)
    nd_both = sum(q[c]["regimes"] == ["no_decision"] and l[c]["regimes"] == ["no_decision"] for c in q)
    print("## Across models\n")
    print(f"{len(both)} cases have a stable decision on both models. Their labels agree on: regimes "
          f"{pct(same['regimes'])}, carrier sets {pct(same['carrier_sets'])}, precondition sets "
          f"{pct(same['precondition_sets'])}. `no_decision`: {nd[0]} (Qwen) and {nd[1]} (Llama) cases, "
          f"{nd_both} on both.")
    dump["across"] = {"cases": len(both), **same, "no_decision": nd, "no_decision_both": nd_both}
    if a.json:
        a.json.write_text(json.dumps(dump, default=float))
    if a.stability:
        a.stability.write_text(json.dumps(stability, indent=0, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
