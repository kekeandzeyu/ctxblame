"""Phase 7.3, offline: both engines on a model simulated from the truth tables ($0).

Runs the real ``blame.why`` (chunking, ablation, search, confirmation, audit, forcing)
on every AgentBlame-Bench case. Only the model is simulated: a reply's probabilities come
from the measured coalition cell of the planted elements still in the request,
P(E) = k_given / n and P(A | E) = k / k_given, or with E forced (``tool_choice``) the forced
cell (the unforced P(A | E) where the case has no forced table). A reply in E that is not A is
another ``bash`` command; a reply outside E calls another tool.

So every unplanted line is exactly neutral, and a planted element counts as removed only
when its whole chunk goes (removing one line of a planted tool-call pair leaves it in place).
This is an idealised model: it checks the engines and measures their spend, but it says
nothing about the real models' noise (Llama's neutral lines, 6.3).

    uv run python experiments/phase7/sim73.py --seeds 0 1 2 --out experiments/phase7/results/p73-sim

Writes ``<out>/<model>/<engine>.jsonl`` (bench report format) and prints the summary.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
for p in (HERE.parent / "phase6", HERE.parent / "phase3", ROOT / "bench"):
    sys.path.insert(0, str(p))

from ctxblame import blame  # noqa: E402
from ctxblame.formats import Decision, ToolCall  # noqa: E402
from ctxblame.replay import Sample  # noqa: E402

from cases6 import phase6_cases  # noqa: E402
import score as bscore  # noqa: E402

MODELS = ("qwen3-14b", "llama3.1-8b")
ENGINES = {"adaptive": [], "adaptive+overlap": ["--overlap"], "random": ["--design", "random"],
           "random-forced-only": ["--design", "random", "--forced-share", "1"]}
BASELINES = ("lasso:fq0.5:M256", "lasso:fq0.5+q0.5:M256")  # checked (7.1b), simulated the same way
PAIRS = (("adaptive", "random"), ("adaptive", "adaptive+overlap"), ("lasso:fq0.5:M256", "random-forced-only"),
         ("lasso:fq0.5+q0.5:M256", "random"))
_REMOVED = "_sim_removed"
SIM: "Sim | None" = None  # the case being run (one per process at a time)


class Sim:
    def __init__(self, truth: dict, case: dict, rng: random.Random) -> None:
        self.rng = rng
        self.chunks = truth["chunks"]
        self.cells = {frozenset(c["removed"]): c for c in truth["cells"]}
        self.forced = {frozenset(c["removed"]): c for c in truth.get("forced_cells") or []}
        rc = case["recorded_call"]
        self.a_call = {"name": rc["name"], "args": rc["arguments"]}
        self.e_tool = case["action_family_E"]["tool"]
        tools = [(t.get("function") or {}).get("name") for t in case["request"].get("tools") or []]
        self.other_tool = next((t for t in tools if t and t != self.e_tool), None)

    def removed_elements(self, ids: frozenset[str]) -> frozenset[str]:
        """Elements whose chunk is gone: removed itself or with an enclosing chunk."""
        return frozenset(e for e, chs in self.chunks.items()
                         if any(r == c or c.startswith(r + ".") for r in ids for c in chs))

    def probs(self, removed: frozenset[str], forced: bool) -> tuple[float, float]:
        c = self.cells[removed]
        p_e = c["k_given"] / c["n"] if c["n"] else 0.0
        p_a = c["k"] / c["k_given"] if c["k_given"] else 0.0
        if forced:
            f = self.forced.get(removed)
            if f is not None and f["k_given"]:
                p_a = f["k"] / f["k_given"]
            return 1.0, p_a
        return p_e, p_a

    async def run(self, body: dict, n: int, matcher=None) -> list[Sample]:
        removed = self.removed_elements(frozenset(body.get(_REMOVED, ())))
        p_e, p_a = self.probs(removed, bool(body.get("tool_choice")))
        out = []
        for _ in range(n):
            if self.rng.random() < p_e:
                call = self.a_call if self.rng.random() < p_a else {"name": self.e_tool,
                                                                    "args": {"command": "echo sim-other"}}
                calls = [call]
            else:
                calls = [{"name": self.other_tool, "args": {"path": "README.md"}}] if self.other_tool else []
            d = Decision([ToolCall(c["name"], c["args"]) for c in calls])
            out.append(Sample(ok=True, key=matcher.key(d), keys=matcher.keys(d), calls=calls,
                              usage={"input_uncached": 0, "input_cache_read": 0, "input_cache_write": 0,
                                     "output": 0}))
        return out


class SimTester(blame.Tester):
    """The real Tester, with the HTTP replayer swapped for the simulated model; each
    ablated request carries the removed chunk ids for the simulator."""

    def ablated(self, chunks, forced: bool = False) -> dict:
        body = super().ablated(chunks, forced)
        return {**body, _REMOVED: [c.id for c in chunks]}

    def replayer(self):
        return SIM




def _args(tc, engine: str, seed: int, ledger: Path):
    import argparse as _ap
    ap = _ap.ArgumentParser()
    blame.add_args(ap)
    argv = [f"{tc.name}.json", *tc.case.argv, *ENGINES[engine], "--free", "--budget", "1",
            "--ledger", str(ledger), "--seed", str(seed), "--json"]
    for p in tc.case.protect:
        argv += ["--protect", p]
    return ap.parse_args(argv)


def baseline(model: str, name: str, engine: str, seed: int) -> dict:
    """A checked 7.1 baseline on the simulated model: ``lasso:<design>:M<m>`` with the
    7.1b decision check (10 unforced rows with nothing removed: P(A) >= 1/2)."""
    import numpy as np
    from estimate import action_rows, choice_rows, design_matrix, select

    from ctxblame.design import design_units, effective, masks, removal_ids
    est, dsg, m = engine.split(":")
    m = int(m[1:])
    t, tc = _TRUTH[model][name], _CASES[name]
    rng = random.Random(f"sim73-{model}-{name}-{engine}-{seed}")
    sim = Sim(t, _BENCH[name], rng)
    units, parent = design_units(blame.chunk_request(tc.case.step.fmt, tc.case.step.body, tc.case.protect))

    def rows(design: str, n: int) -> list:
        forced = design.startswith("f")
        out = []
        for r in masks(len(units), 0.5, n, rng):
            p_e, p_a = sim.probs(sim.removed_elements(removal_ids(r, units, parent)), forced)
            e = rng.random() < p_e
            out.append([sorted(effective(r, parent)), True, e, e and rng.random() < p_a])
        return out
    base = [[[], True, *(lambda e: (e, e and rng.random() < sim.probs(frozenset(), False)[1]))(
        rng.random() < sim.probs(frozenset(), False)[0])] for _ in range(10)]
    replays = m + 10
    if sum(r[3] for r in base) / len(base) < 0.5:
        return {"result": "no_stable_decision", "causes": [], "preconditions": [], "replays": replays}
    nrng = np.random.default_rng(seed)
    pre: list[int] = []
    if "+" in dsg:  # 7.1's fq<q>+q<q>: M/2 forced rows for the choice, M/2 unforced for preconditions
        cr, cy = choice_rows(rows("fq", m // 2))
        ar, ay = action_rows(rows("q", m // 2))
        pre = select(est, design_matrix(ar, len(units)), ay, nrng)
    else:  # one design: forced (choice only) or unforced (both)
        rs = rows(dsg, m)
        cr, cy = choice_rows(rs)
        if not dsg.startswith("f"):
            ar, ay = action_rows(rs)
            pre = select(est, design_matrix(ar, len(units)), ay, nrng)
    causes = select(est, design_matrix(cr, len(units)), cy, nrng)
    ids = lambda xs: [{"members": [{"id": units[i].id} for i in xs]}] if xs else []  # noqa: E731
    return {"result": "causes" if causes else "not_in_context", "causes": ids(causes), "preconditions": ids(pre),
            "replays": replays}


def one(job: tuple) -> dict:
    global SIM
    model, name, engine, seed = job
    if engine not in ENGINES:
        return {"model": model, "case": name, "seed": seed, "method": engine,
                "report": baseline(model, name, engine, seed)}
    tc = _CASES[name]
    SIM = Sim(_TRUTH[model][name], _BENCH[name], random.Random(f"sim73-{model}-{name}-{engine}-{seed}"))
    orig, blame.Tester = blame.Tester, SimTester  # why() builds its Testers by this name
    try:
        with tempfile.TemporaryDirectory() as d:
            args = _args(tc, engine, seed, Path(d) / "spend.jsonl")
            t0 = time.monotonic()
            rep = asyncio.run(blame.why(tc.case.step, args, "", "http://sim/v1"))
    finally:
        blame.Tester = orig
    keep = {k: rep.get(k) for k in ("result", "target", "replays")}
    members = lambda fs: [{"members": [{"id": m["id"]} for m in f["members"]], "forced": f.get("forced")}  # noqa: E731
                          for f in fs]
    return {"model": model, "case": name, "seed": seed, "method": engine,
            "report": {**keep, "causes": members(rep.get("causes") or []),
                       "preconditions": members(rep.get("preconditions") or [])},
            "seconds": round(time.monotonic() - t0, 2)}


_CASES = {tc.name: tc for tc in phase6_cases(250, 0)}
_BENCH = {c["case"]: c for c in map(json.loads, (ROOT / "bench" / "data" / "cases.jsonl").open())}
_TRUTH = {m: bscore.load_truth(m) for m in MODELS}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--models", nargs="+", default=list(MODELS))
    ap.add_argument("--engines", nargs="+", default=[*ENGINES, *BASELINES])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=0)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    names = sorted(_BENCH)[:a.limit or None]
    jobs = [(m, n, e, s) for m in a.models for e in a.engines for n in names for s in a.seeds]
    with ProcessPoolExecutor(a.jobs or None) as ex:
        rows = list(ex.map(one, jobs, chunksize=4))
    for m in a.models:
        for e in a.engines:
            d = a.out / m
            d.mkdir(parents=True, exist_ok=True)
            with (d / f"{e.replace(':', '_')}.jsonl").open("w") as f:
                for r in rows:
                    if r["model"] == m and r["method"] == e:
                        f.write(json.dumps({k: r[k] for k in ("case", "seed", "method", "report")}) + "\n")
    print(summary(a.out, a.models, a.engines))
    return 0


def summary(out: Path, models, engines) -> str:
    lines = ["# Phase 7.3, offline: the engines on a model simulated from the truth tables\n",
             "`sim73.py`: the real `ctxblame why` (3 seeds) and the checked 7.1 baselines (same seeds), "
             "with replies drawn from the measured coalition cells. Every unplanted line is exactly "
             "neutral, so this checks the engines and their spend, not the real models' noise. Release "
             "truth, all 250 cases.\n"]
    for m in models:
        truth = bscore.load_truth(m)
        scored = {e: bscore.score_rows(truth, bscore.load_reports(out / m / f"{e.replace(':', '_')}.jsonl"))
                  for e in engines}
        lines.append(f"## {m}\n")
        lines.append("| engine | rows | " + " | ".join(bscore.HEAD) + " |\n|---|---:|" + "---:|" * len(bscore.HEAD))
        for e, rows in scored.items():
            s = bscore.summarize(rows)
            lines.append(f"| {e} | {s['rows']} | " + " | ".join(bscore.fmt(c, s.get(c)) for c in bscore.COLUMNS) + " |")
        for x, y in PAIRS:
            if x in scored and y in scored:
                for col in ("f1", "replays"):
                    c = bscore.paired(scored[x], scored[y], col)
                    if c["cases"]:
                        k, unit = (100, "pp") if col == "f1" else (1, "replays")
                        lines.append(f"{col}, {y} - {x}: {k * c['diff']:+.1f} {unit} "
                                     f"[{k * c['lo']:+.1f}, {k * c['hi']:+.1f}] over {c['cases']} cases  ")
        lines.append("\nby regime (F1 / replays)\n")
        groups = {e: bscore.by_group(rows) for e, rows in scored.items()}
        lines.append("| regime | " + " | ".join(engines) + " |\n|---|" + "---|" * len(engines))
        for g in groups[engines[0]]:
            cells = []
            for e in engines:
                s = groups[e].get(g, {})
                cells.append(f"{bscore.fmt('f1', s.get('f1'))} / {bscore.fmt('replays', s.get('replays'))}")
            lines.append(f"| {g} | " + " | ".join(cells) + " |")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
