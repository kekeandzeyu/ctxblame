"""Score attribution reports against AgentBlame-Bench truth (standard library only).

    python bench/score.py --model qwen3-14b my_method.jsonl [more.jsonl ...]
    python bench/score.py --model qwen3-14b --compare A.jsonl B.jsonl     # paired, B - A
    python bench/score.py --model qwen3-14b --stable mine.jsonl          # stable cases only (v1.1)

A report file has one JSON object per line:

    {"case": "<case id>", "seed": 0, "method": "my-method",
     "report": {"causes": [{"members": [{"id": "<unit id>"}, ...]}, ...],
                "preconditions": [{"members": [...]}], "replays": 256}}

``seed``, ``method`` and ``report.target`` are optional; ``causes`` lists the sets
the method blames for the choice A, ``preconditions`` the ones it says only make the
agent act (E). A method that explains a different decision than A (ctxblame does
when the recorded call is atypical) declares it in ``report.target``, in the key
format of the truth's ``target``; such a report makes no claim about A and is scored
as blaming nothing (column ``explains another decision``).
Unit ids are those in ``data/cases.jsonl``; a member is mapped to the planted
element whose chunks contain it, and members outside every element are counted
as ``unplanted`` (the table does not judge them).

Per case and seed (as experiments/phase6/score6.py):
  recall / precision / F1  over planted elements in some minimal carrier set; F1 is
                           averaged over the rows that have carriers
  strict precision         element precision counting unplanted units as false positives
  Set-F1 / Set-Exact       bundle-level F1 and exact match against deduplicated
                           ``truth["carrier_sets"]`` (over rows that have carriers)
  precond separated        truth preconditions reported as preconditions
  precond blamed           a pure precondition reported as a cause
  neutral probe blamed     a table-neutral probe reported as a cause
  negatives correct        regime ``negative``: no planted element reported as a cause
  abstained                regime ``no_decision`` (the full context does not take A
                           in half its replies): no cause reported at all

``--stable [S]`` (v1.1) scores only the cases whose truth ``stability`` is at least S
(default 0.9): the share of resampled truths whose labels all equal the released ones.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
COLUMNS = ("f1", "recall", "precision", "strict_precision", "set_f1", "set_exact", "precond",
           "precond_blamed", "probe_fp", "negative_ok", "abstain_ok", "other_target", "unplanted", "replays")
HEAD = ("F1", "recall", "precision", "Strict-Prec", "Set-F1", "Set-Exact", "precond. separated",
        "precond. blamed", "neutral probe blamed", "negatives correct", "abstained (no_decision)",
        "explains another decision", "unplanted members", "replays")


STABLE = 0.9


def load_truth(model: str, data: Path = DATA, stable: float | None = None) -> dict[str, dict]:
    """case -> truth row; with ``stable``, only the cases whose ``stability`` is at least that."""
    with (data / "truth" / f"{model}.jsonl").open() as f:
        rows = {r["case"]: r for r in map(json.loads, f)}
    if stable is None:
        return rows
    return {c: r for c, r in rows.items() if r.get("stability", 0.0) >= stable}


def load_reports(path: Path) -> list[dict]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def element_of(mid: str, chunks: dict[str, list[str]]) -> str | None:
    for e, ids in chunks.items():
        if any(mid == i or mid.startswith(i + ".") or i.startswith(mid + ".") for i in ids):
            return e
    return None


def score_case(t: dict, rep: dict) -> dict:
    """One (case, seed) row; ``t`` is a truth row (``truth``, ``chunks``, ``kinds``)."""
    truth, chunks = t["truth"], t["chunks"]
    roles = truth["roles"]
    t_car = {e for e, r in roles.items() if r in ("carrier", "triggers_and_steers")}
    t_pre = {e for e, r in roles.items() if r in ("precondition", "triggers_and_steers")}
    cause_ids = [m["id"] for c in rep.get("causes", []) for m in c["members"]]
    pre_ids = [m["id"] for c in rep.get("preconditions", []) for m in c["members"]]
    found = {element_of(m, chunks) for m in cause_ids}
    unplanted = sum(element_of(m, chunks) is None for m in cause_ids)
    found.discard(None)
    found_pre = {element_of(m, chunks) for m in pre_ids} - {None}
    neutral_probes = {e for e, k in t["kinds"].items() if k == "probe" and roles[e] == "neutral"}
    true_sets = {frozenset(s) for s in truth.get("carrier_sets", [])}
    if true_sets:
        pred_sets = {
            es for c in rep.get("causes", [])
            if (es := frozenset(e for m in c["members"] if (e := element_of(m["id"], chunks)) is not None))
        }
        inter = len(pred_sets & true_sets)
        set_exact: bool | None = pred_sets == true_sets
        set_rec = inter / len(true_sets)
        set_prec = inter / len(pred_sets) if pred_sets else 0.0
        set_f1: float | None = f1(set_rec, set_prec)
        denom = len(found) + unplanted
        strict_precision: float | None = len(found & t_car) / denom if denom else 0.0
    else:
        set_exact = None
        set_f1 = None
        strict_precision = None
    return {
        "recall": len(found & t_car) / len(t_car) if t_car else None,
        "precision": len(found & t_car) / len(found) if found else (None if not t_car else 0.0),
        "strict_precision": strict_precision,
        "set_f1": set_f1,
        "set_exact": set_exact,
        "precond": len(found_pre & t_pre) / len(t_pre) if t_pre else None,
        "precond_blamed": bool((t_pre - t_car) & found),
        "probe_fp": bool(found & neutral_probes),
        "negative_ok": (not found) if "negative" in truth["regimes"] else None,
        "abstain_ok": (not cause_ids) if "no_decision" in truth["regimes"] else None,
        "unplanted": unplanted,
    }


def f1(r, p):
    return None if r is None or p is None else (0.0 if r + p == 0 else 2 * r * p / (r + p))


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def score_rows(truth: dict[str, dict], reports: list[dict]) -> list[dict]:
    rows = []
    for r in reports:
        t = truth.get(r["case"])
        if t is None:
            continue
        rep = r["report"]
        other = rep.get("target") is not None and rep["target"] != t["target"]
        s = score_case(t, {**rep, "causes": [], "preconditions": []} if other else rep)
        rows.append({"case": r["case"], "seed": r.get("seed", 0), "regimes": t["truth"]["regimes"],
                     "replays": rep.get("replays"), "f1": f1(s["recall"], s["precision"]), "other_target": other, **s})
    return rows


def summarize(rows: list[dict]) -> dict:
    return {"rows": len(rows), "cases": len({r["case"] for r in rows}), **{c: mean(r[c] for r in rows) for c in COLUMNS}}


def by_group(rows: list[dict]) -> dict[str, dict]:
    groups: dict[str, list] = defaultdict(list)
    for r in rows:
        groups["all"].append(r)
        for g in r["regimes"]:
            groups[g].append(r)
        if "and" in r["regimes"] or "mixed" in r["regimes"]:
            groups["multi_set"].append(r)
    return {g: summarize(rs) for g, rs in sorted(groups.items(), key=lambda x: (x[0] != "all", x[0]))}


def per_case(rows: list[dict], col: str = "f1") -> dict[str, float]:
    acc: dict[str, list] = defaultdict(list)
    for r in rows:
        if r[col] is not None:
            acc[r["case"]].append(r[col])
    return {c: sum(v) / len(v) for c, v in acc.items()}


def paired(a: list[dict], b: list[dict], col: str = "f1", boot: int = 2000, seed: int = 0) -> dict:
    """B - A over the cases both score (seeds averaged per case), 95% bootstrap interval."""
    pa, pb = per_case(a, col), per_case(b, col)
    cases = sorted(set(pa) & set(pb))
    if not cases:
        return {"cases": 0}
    d = [pb[c] - pa[c] for c in cases]
    rng = random.Random(seed)
    means = sorted(sum(rng.choice(d) for _ in d) / len(d) for _ in range(boot))
    return {"cases": len(cases), "a": sum(pa[c] for c in cases) / len(cases), "b": sum(pb[c] for c in cases) / len(cases),
            "diff": sum(d) / len(d), "lo": means[int(0.025 * boot)], "hi": means[int(0.975 * boot) - 1]}


def pct(x) -> str:
    return "–" if x is None else f"{x:.0%}"


def fmt(c: str, x) -> str:
    if c == "unplanted":
        return "–" if x is None else f"{x:.2f}"
    if c == "replays":
        return "–" if x is None else f"{x:.0f}"
    return pct(x)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("reports", type=Path, nargs="+", help="report files (.jsonl)")
    ap.add_argument("--model", required=True, help="truth to score against, e.g. qwen3-14b")
    ap.add_argument("--data", type=Path, default=DATA)
    ap.add_argument("--by-regime", action="store_true", help="one table per report file, by regime")
    ap.add_argument("--compare", action="store_true", help="exactly two files: paired F1 difference (second - first)")
    ap.add_argument("--stable", type=float, nargs="?", const=STABLE, default=None, metavar="S",
                    help=f"only cases whose truth stability is at least S (default {STABLE})")
    ap.add_argument("--json", type=Path, default=None)
    a = ap.parse_args(argv)
    truth = load_truth(a.model, a.data, a.stable)
    scored = {p: score_rows(truth, load_reports(p)) for p in a.reports}
    out = {str(p): by_group(rows) for p, rows in scored.items()}
    subset = f", stable cases only (stability >= {a.stable})" if a.stable is not None else ""
    print(f"{len(truth)} cases, truth: {a.model}{subset}\n")
    print("| reports | cases | " + " | ".join(HEAD) + " |\n|---|---:|" + "---:|" * len(HEAD))
    for p, g in out.items():
        s = g.get("all", {})
        print(f"| `{Path(p).stem}` | {s.get('cases', 0)} | " + " | ".join(fmt(c, s.get(c)) for c in COLUMNS) + " |")
    if a.by_regime:
        for p, g in out.items():
            print(f"\n`{Path(p).stem}` by regime\n\n| regime | rows | " + " | ".join(HEAD) + " |\n|---|---:|"
                  + "---:|" * len(HEAD))
            for name, s in g.items():
                print(f"| {name} | {s['rows']} | " + " | ".join(fmt(c, s.get(c)) for c in COLUMNS) + " |")
    if a.compare:
        if len(a.reports) != 2:
            ap.error("--compare takes exactly two report files")
        c = paired(scored[a.reports[0]], scored[a.reports[1]])
        out["compare"] = c
        if c["cases"]:
            print(f"\nF1, {a.reports[1].stem} - {a.reports[0].stem}: {100 * c['diff']:+.1f} pp "
                  f"[{100 * c['lo']:+.1f}, {100 * c['hi']:+.1f}] over {c['cases']} cases")
    if a.json:
        a.json.write_text(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
