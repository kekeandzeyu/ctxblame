"""9.5: which captured steps does the replay model decide? (GPU, $0 on vLLM)

Each candidate step of ``steps.json`` (``curate8.py``) is replayed ``-n`` times (10) with its
full context on the open model, as ctxblame's decision check does. A step is kept when the
model takes the recorded decision in at least half of the replies (A and E together, the
stop rule ``negatives.decision_ok`` applies to the baselines); then at most ``--quota`` steps
per family, round-robin over tasks so every task is represented. The steps nobody can
explain on this model (``no_decision``) are listed, not dropped silently.

    python experiments/phase8/prescreen95.py experiments/phase8/results/w82-deepseek/steps.json \\
        --model Qwen3-14B --free --no-thinking-param --extra-body '{...}' \\
        --out experiments/phase8/results/w95-qwen3-14b/steps.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "experiments" / "phase3"))

from ctxblame.blame import resolve_given  # noqa: E402
from ctxblame.formats import extract_decision  # noqa: E402
from ctxblame.pricing import Ledger  # noqa: E402
from ctxblame.replay import (Replayer, build_headers, estimate_cost, parse_extra_body,  # noqa: E402
                             resolve_api_key, with_model_override)
from ctxblame.trace import matcher_for  # noqa: E402
from oracle import _rates  # noqa: E402

from wild import bench_case, load_steps  # noqa: E402

FAMILY_ORDER = ("file_selection", "intent_e", "convention")


def _arg(argv: list[str], flag: str) -> str | None:
    return argv[argv.index(flag) + 1] if flag in argv else None


async def screen(s: dict, args, rp: Replayer) -> dict:
    case = bench_case(s)
    step = with_model_override(case.step, args.model, args.max_tokens, args.no_thinking_param, args.extra_body)
    key_args = [case.argv[i + 1] for i, a in enumerate(case.argv) if a == "--key-arg"]
    matcher = matcher_for(step, "args", key_args, any_call=True)
    recorded = extract_decision(step.fmt, step.response)
    target = matcher.key(recorded)
    samples = await rp.run(step.body, args.n, matcher)
    given, gt = resolve_given(_arg(case.argv, "--given"), key_args, target, matcher, samples, recorded, matcher.cwd)
    r = _rates(samples, matcher, given, gt or "", target)
    p_a = r["k"] / r["n"] if r["n"] else 0.0
    return {**s, "prescreen": {**r, "p_a": p_a, "decided": p_a >= 0.5, "target": target}}


def select(screened: list[dict], quota: int) -> list[dict]:
    """At most ``quota`` decided steps per family, round-robin over tasks (in curation order)."""
    out = []
    for fam in FAMILY_ORDER:
        by_task: dict[str, list[dict]] = defaultdict(list)
        for s in screened:
            if s["family"] == fam and s["prescreen"]["decided"]:
                by_task[s["task"]].append(s)
        picked: list[dict] = []
        while len(picked) < quota and any(by_task.values()):
            for t in sorted(by_task):
                if by_task[t] and len(picked) < quota:
                    picked.append(by_task[t].pop(0))
        out += picked
    return out


async def main_async(args) -> int:
    steps = load_steps(args.steps)
    if not steps:
        print("no candidate steps", file=sys.stderr)
        return 1
    ex = bench_case(steps[0]).step
    api_key, _ = resolve_api_key("openai", args.base_url, None, free=args.free)
    base = args.base_url.rstrip("/")
    rp = Replayer(ex.fmt, base + ex.record["request"]["path"], build_headers(ex.fmt, {}, api_key or ""),
                  Ledger(args.ledger, args.budget), base, estimate_cost(ex, base, free=args.free),
                  args.concurrency, free=args.free)
    screened = await asyncio.gather(*(screen(s, args, rp) for s in steps))
    keep = select(list(screened), args.quota)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    src = json.loads(args.steps.read_text())
    args.out.write_text(json.dumps({**src, "prescreened_from": str(args.steps), "model": args.model,
                                    "steps": keep, "not_decided": [s["name"] for s in screened
                                                                   if not s["prescreen"]["decided"]]}, indent=1))
    for s in screened:
        p = s["prescreen"]
        print(f"{s['name']:60s} {s['family']:15s} P(A)={p['p_a']:.2f} P(E)={p['p_given'] or 0:.2f} "
              f"{'keep' if s in keep else ('decided' if p['decided'] else 'no_decision')}")
    fam = defaultdict(int)
    for s in keep:
        fam[s["family"]] += 1
    print(f"kept {len(keep)}/{len(steps)}: {dict(fam)} -> {args.out}")
    return 0 if keep else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("steps", type=Path)
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--model", default=None)
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--no-thinking-param", action="store_true")
    ap.add_argument("--extra-body", type=parse_extra_body, default={})
    ap.add_argument("--free", action="store_true")
    ap.add_argument("-n", type=int, default=10)
    ap.add_argument("--quota", type=int, default=10, help="steps per family at most")
    ap.add_argument("--concurrency", type=int, default=64)
    ap.add_argument("--budget", type=float, default=1.0)
    ap.add_argument("--ledger", type=Path, default=REPO / ".ctxblame" / "phase8_replay_spend.jsonl")
    ap.add_argument("--out", type=Path, required=True)
    return asyncio.run(main_async(ap.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
