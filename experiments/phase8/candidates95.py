"""9.5: candidate elements for the wild coalition tables (offline, $0).

A wild step has no planted elements, so its table is built over a small pool: the units the
methods blamed (causes and preconditions) and the task's annotated rule/context spans
(``tasks8.Decision.annotated``, those present in the request). At most ``--m`` (4) elements
per step, so the table has at most 16 cells.

Pool and order (deterministic; ``kinds`` and ``sources`` record where each element came from):
  1. up to ``--max-annotated`` (2) annotated spans, in the task's order;
  2. found units by vote: the sum over methods of the share of that method's seeds that
     reported the unit (cause or precondition), highest first, ties in request order;
  3. the remaining slots from whichever list still has entries (annotated first).
A unit nested in an element already chosen (a line of a chosen paragraph or tool pair, or
the reverse) is skipped: elements must not overlap. A found unit that is also an annotated
span is one element of kind ``both``. ``dropped`` lists what did not fit, so a truncated
pool is visible in the scores.

    uv run python experiments/phase8/candidates95.py --steps .../steps.json \\
        --reports ctxblame=experiments/phase8/results/w95-qwen3-14b/seed*/benchmark.json \\
                  random=experiments/phase8/results/w95r-qwen3-14b/seed*/benchmark.json \\
                  baselines=experiments/phase8/results/w95chk-qwen3-14b/seed0/benchmark.json \\
        --out experiments/phase8/results/w95-qwen3-14b/elements.json
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "experiments" / "phase3"))

from ctxblame.blame import chunk_request  # noqa: E402
from oracle import carrier_chunks  # noqa: E402

from wild import bench_case, load_steps  # noqa: E402

# the baseline methods whose findings join the pool (the checked 7.1 opponents at M = 256);
# fq0.5 is skipped by the design itself where E is intent-level, q0.5 covers those steps
BASELINES = ("lasso:fq0.5:M256", "lasso:q0.5:M256", "cc:M256", "self_explain_full")


def nested(a: str, b: str) -> bool:
    return a == b or a.startswith(b + ".") or b.startswith(a + ".")


def unit_order(case) -> list[str]:
    chunks = chunk_request(case.step.fmt, case.step.body, case.protect)
    return [x.id for c in chunks for x in [c, *c.children]]


def votes(reports: dict[str, list[dict]], step: str, methods: tuple[str, ...]) -> dict[str, dict[str, float]]:
    """unit id -> {source: share of that source's (method, seed) rows reporting it}."""
    out: dict[str, dict[str, float]] = defaultdict(dict)
    for src, rows in reports.items():
        mine = [r for r in rows if r["case"] == step and (r["method"] in methods or r["method"].startswith("ctxblame"))]
        by_method: dict[str, list[dict]] = defaultdict(list)
        for r in mine:
            by_method[r["method"]].append(r)
        for m, rs in by_method.items():
            seen: dict[str, int] = defaultdict(int)
            for r in rs:
                ids = {x["id"] for k in ("causes", "preconditions") for c in r["report"].get(k, [])
                       for x in c.get("members", [])}
                for i in ids:
                    seen[i] += 1
            key = src if m.startswith("ctxblame") else f"{src}:{m}"
            for i, n in seen.items():
                out[i][key] = n / len(rs)
    return out


def build(step: dict, reports: dict[str, list[dict]], m: int = 4, max_annotated: int = 2,
          methods: tuple[str, ...] = BASELINES) -> dict:
    case = bench_case(step)
    order = unit_order(case)
    rank = {u: i for i, u in enumerate(order)}
    chunks = chunk_request(case.step.fmt, case.step.body, case.protect)
    annotated = []
    for a in step.get("annotated", []):
        hit = carrier_chunks(chunks, a)
        if hit and hit[0].id not in annotated:
            annotated.append(hit[0].id)
    v = votes(reports, step["name"], methods)
    found = sorted((u for u in v if u in rank), key=lambda u: (-sum(v[u].values()), rank[u]))
    chosen: list[str] = []

    def take(u: str) -> None:
        if len(chosen) < m and not any(nested(u, c) for c in chosen):
            chosen.append(u)

    for u in annotated[:max_annotated]:
        take(u)
    for u in found:
        take(u)
    for u in annotated[max_annotated:] + found:
        take(u)
    names = {u: f"e{i + 1}" for i, u in enumerate(chosen)}
    kind = {u: ("both" if u in annotated and u in v else "annotated" if u in annotated else "found") for u in chosen}
    return {"elements": {names[u]: f"id:{u}" for u in chosen}, "kinds": {names[u]: kind[u] for u in chosen},
            "sources": {names[u]: v.get(u, {}) for u in chosen},
            "dropped": [u for u in dict.fromkeys(annotated + found) if u not in chosen],
            "pool": len(set(annotated) | set(found))}


def load_reports(specs: list[str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for spec in specs:
        name, pattern = spec.split("=", 1)
        rows = []
        for p in sorted(glob.glob(pattern)):
            rows += json.loads(Path(p).read_text())
        out[name] = rows
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--steps", type=Path, required=True)
    ap.add_argument("--reports", nargs="+", default=[], metavar="NAME=GLOB",
                    help="benchmark.json files per source (ctxblame seeds, random seeds, checked baselines)")
    ap.add_argument("-m", type=int, default=4)
    ap.add_argument("--max-annotated", type=int, default=2)
    ap.add_argument("--methods", nargs="+", default=list(BASELINES), help="baseline methods that join the pool")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    reports = load_reports(a.reports)
    out = {}
    for s in load_steps(a.steps):
        e = build(s, reports, a.m, a.max_annotated, tuple(a.methods))
        if e["elements"]:
            out[s["name"]] = e
        print(f"{s['name']:60s} m={len(e['elements'])} pool={e['pool']} dropped={len(e['dropped'])} "
              f"kinds={','.join(e['kinds'].values())}")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1))
    print(f"{len(out)} steps with candidate elements -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
