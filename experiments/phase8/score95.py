"""9.5: score every method on the wild coalition tables (offline, $0).

Truth per step is read exactly as the released benchmark's (``bench/export.py``):
``truth.label`` over the unforced cells, the forced cells where the step's E is a tool and
was forced (6.4), and ``stable_min = 0.5`` (``no_decision``). Reports are cleaned as the
release's reference reports and scored with ``bench/score.py`` itself, so ``F1``
(Element-F1), ``Set-F1``, ``Set-Exact``, ``Strict-Prec``, ``unplanted members`` and
``precond. separated`` mean what they mean on the leaderboard. Rows are grouped by decision
family and by whether E is tool-level (forceable) or intent-level.

Intent-level E (``--intent-e-policy``, required when such a step has an element whose removal
collapses E): without forced cells the table cannot say whether that element also steers
the choice (positivity, 6.4), so its role is not identified. Two readings, neither assumed:

  precondition   the unforced 6.1 reading: the element is a precondition; a method that
                 blames it as a cause is charged ``precond. blamed`` and loses precision
  unidentified   the element is left out of the scoring of that step: members mapped to it
                 are dropped from every report, and it counts neither as carrier nor as
                 precondition (the number of such elements is reported)

    uv run python experiments/phase8/score95.py experiments/phase8/results/w95-qwen3-14b \\
        --reports ctxblame=.../w95-qwen3-14b/seed*/benchmark.json random=.../w95r-qwen3-14b/seed*/benchmark.json \\
                  baselines=.../w95chk-qwen3-14b/seed0/benchmark.json --intent-e-policy <policy>
"""

from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "experiments" / "phase6"))
sys.path.insert(0, str(REPO / "bench"))

import score as bench_score  # noqa: E402  (bench/score.py)
from truth import Cell, label  # noqa: E402

STABLE_MIN = 0.5  # as bench/export.py
POLICIES = ("precondition", "unidentified")


def _cell(c: dict) -> tuple[frozenset, Cell]:
    return frozenset(c["removed"]), Cell(frozenset(c["removed"]), c["n"], c["k_given"], c["k"])


def truth_rows(run: Path, steps: dict[str, dict]) -> dict[str, dict]:
    forced = {json.loads(p.read_text())["case"]: json.loads(p.read_text()) for p in (run / "forced").glob("*.json")}
    out = {}
    for p in sorted((run / "tables").glob("*.json")):
        t = json.loads(p.read_text())
        fz = forced.get(t["case"])
        lab = label(list(t["elements"]), t["kinds"], dict(map(_cell, t["cells"])),
                    forced=dict(map(_cell, fz["forced_cells"])) if fz else None, stable_min=STABLE_MIN).to_json()
        s = steps.get(t["case"], {})
        out[t["case"]] = {"case": t["case"], "target": t["target"], "given": t["given"], "chunks": t["chunks"],
                          "kinds": t["kinds"], "truth": lab, "family": s.get("family", "?"),
                          "tool_level": bool(s.get("tool_level")), "forced": fz is not None}
    return out


def unidentified(t: dict) -> set[str]:
    """Elements whose role an intent-level E leaves open: they collapse E (precondition sets)
    and no forced cell can say whether they also steer A."""
    if t["tool_level"] or t["forced"]:
        return set()
    return {e for e, r in t["truth"]["roles"].items() if r in ("precondition", "triggers_and_steers")}


def apply_policy(t: dict, rep: dict, policy: str | None) -> tuple[dict, dict]:
    """(truth row, report) as scored under ``policy`` for an intent-level step."""
    hidden = unidentified(t)
    if not hidden:
        return t, rep
    if policy is None:
        raise SystemExit(f"{t['case']}: intent-level E with elements of unidentified role {sorted(hidden)}; "
                         f"choose --intent-e-policy ({' / '.join(POLICIES)})")
    if policy == "precondition":
        return t, rep
    truth = json.loads(json.dumps(t["truth"]))
    for e in hidden:
        truth["roles"][e] = "unidentified"
    truth["carrier_sets"] = [s for s in truth.get("carrier_sets", []) if not set(s) & hidden]
    chunks = {e: ids for e, ids in t["chunks"].items() if e not in hidden}
    hidden_ids = [i for e in hidden for i in t["chunks"][e]]

    def keep(m: dict) -> bool:
        return not any(m["id"] == i or m["id"].startswith(i + ".") or i.startswith(m["id"] + ".") for i in hidden_ids)

    clean = {**rep}
    for k in ("causes", "preconditions"):
        clean[k] = [c2 for c in rep.get(k, []) if (c2 := {**c, "members": [m for m in c["members"] if keep(m)]})["members"]]
    return {**t, "truth": truth, "chunks": chunks}, clean


def _clean(rep: dict) -> dict:  # bench/export.py._clean
    keep = ("result", "target", "causes", "preconditions", "replays")
    r = {k: rep[k] for k in keep if k in rep}
    for k in ("causes", "preconditions"):
        r[k] = [{"members": [{"id": m["id"]} for m in c["members"]]} for c in r.get(k, [])]
    return r


def load_reports(specs: list[str]) -> list[dict]:
    """[{case, seed, method, report}] with method = <source> for ctxblame, <source>:<method> otherwise."""
    rows = []
    for spec in specs:
        name, pattern = spec.split("=", 1)
        for p in sorted(glob.glob(pattern)):
            m = re.search(r"seed(\d+)", p)
            for r in json.loads(Path(p).read_text()):
                meth = name if r["method"].startswith("ctxblame") else f"{name}:{r['method']}"
                rows.append({"case": r["case"], "seed": int(m.group(1)) if m else 0, "method": meth,
                             "report": _clean(r["report"])})
    return rows


def score(truth: dict[str, dict], reports: list[dict], policy: str | None) -> dict[str, list[dict]]:
    by_method: dict[str, list[dict]] = defaultdict(list)
    for r in reports:
        t = truth.get(r["case"])
        if t is None:
            continue
        t2, rep = apply_policy(t, r["report"], policy)
        row = bench_score.score_rows({r["case"]: t2}, [{**r, "report": rep}])[0]
        row["regimes"] = row["regimes"] + [f"family:{t['family']}", "E:tool" if t["tool_level"] else "E:intent"]
        row["unidentified"] = len(unidentified(t)) if policy == "unidentified" else 0
        by_method[r["method"]].append(row)
    return by_method


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run", type=Path, help="the 9.5 run dir (tables/, forced/, steps.json)")
    ap.add_argument("--reports", nargs="+", required=True, metavar="NAME=GLOB")
    ap.add_argument("--intent-e-policy", choices=POLICIES, default=None)
    ap.add_argument("--json", type=Path, default=None)
    a = ap.parse_args(argv)
    steps = {s["name"]: s for s in json.loads((a.run / "steps.json").read_text())["steps"]}
    truth = truth_rows(a.run, steps)
    scored = score(truth, load_reports(a.reports), a.intent_e_policy)
    out = {m: bench_score.by_group(rows) for m, rows in sorted(scored.items())}
    cols, head = bench_score.COLUMNS, bench_score.HEAD
    n_hidden = sum(len(unidentified(t)) for t in truth.values())
    print(f"# 9.5 wild steps: {len(truth)} tabled steps; intent-level E policy: {a.intent_e_policy or '-'} "
          f"({n_hidden} elements of unidentified role)\n")
    groups = sorted({g for v in out.values() for g in v}, key=lambda g: (g != "all", g))
    for g in groups:
        print(f"## {g}\n\n| method | rows | cases | " + " | ".join(head) + " |\n|---|---:|---:|" + "---:|" * len(head))
        for m, v in out.items():
            if g in v:
                s = v[g]
                print(f"| `{m}` | {s['rows']} | {s['cases']} | " + " | ".join(bench_score.fmt(c, s.get(c)) for c in cols) + " |")
        print()
    if a.json:
        a.json.write_text(json.dumps({"policy": a.intent_e_policy, "unidentified": n_hidden, "scores": out}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
