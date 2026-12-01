"""8.2: pick the steps to explain from captured wild traces (offline, $0).

For every trace ``<task>__r<k>.jsonl`` under the capture directory, a step is a candidate
when its recorded reply takes the task's decision A (``Decision.tool`` called with an
argument matching ``Decision.key_arg``). The first ``--per-trace`` such steps of each
trace are kept; the annotated spans of the task that occur in the step's request (as a
chunk ctxblame can remove) go along. Every candidate is checked as the benchmark's
``--dry-run`` checks a case: chunking, ablation validity, annotated spans found.

    uv run python experiments/phase8/curate8.py experiments/phase8/results/traces/w82-deepseek \\
        --out experiments/phase8/results/w82-deepseek/steps.json

The GPU session then replays each candidate's full context (``run_p95.sh``, prescreen) and
keeps at most ``--quota`` per family among those the open model decides (P(A) >= 1/2).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "experiments" / "phase3"))

from ctxblame.ablate import validate  # noqa: E402
from ctxblame.blame import apply_chunks, chunk_request  # noqa: E402
from ctxblame.formats import extract_decision  # noqa: E402
from ctxblame.trace import load_trace  # noqa: E402
from oracle import carrier_chunks  # noqa: E402

from tasks8 import TASKS, Task  # noqa: E402


def takes_a(task: Task, calls) -> bool:
    arg, rx = task.decision.key_arg.split("~", 1)
    return any(c.name == task.decision.tool and isinstance(c.args, dict) and re.search(rx, str(c.args.get(arg, "")))
               for c in calls)


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(REPO))
    except ValueError:
        return str(p.resolve())


def candidates(trace: Path, tag: str, per_trace: int = 2) -> list[dict]:
    task_id = trace.stem.split("__")[0]
    task = TASKS.get(task_id)
    if task is None:
        return []
    out = []
    for st in load_trace(trace):
        if st.fmt != "openai" or not takes_a(task, extract_decision(st.fmt, st.response).calls):
            continue
        chunks = chunk_request(st.fmt, st.body)
        if validate(st.fmt, apply_chunks(st.fmt, st.body, chunks)):
            continue  # the request cannot be ablated cleanly
        found = [a for a in task.decision.annotated if carrier_chunks(chunks, a)]
        out.append({"name": f"wild/{tag}/{trace.stem}/step{st.step}", "trace": _rel(trace), "step": st.step,
                    "task": task_id, "family": task.family,
                    "argv": ["--key-arg", task.decision.key_arg, "--given", task.decision.given],
                    "tool_level": task.decision.tool_level, "annotated": found,
                    "messages": len(st.body.get("messages", [])), "chars": len(json.dumps(st.body))})
        if len(out) >= per_trace:
            break
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("traces", type=Path, help="a capture directory of <task>__r<k>.jsonl traces")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tag", default=None, help="step-name prefix (default: the directory name)")
    ap.add_argument("--per-trace", type=int, default=2)
    a = ap.parse_args(argv)
    tag = a.tag or a.traces.name
    steps = [s for t in sorted(a.traces.glob("*.jsonl")) for s in candidates(t, tag, a.per_trace)]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"tag": tag, "steps": steps}, indent=1))
    fam = Counter(s["family"] for s in steps)
    print(f"{len(steps)} candidate steps from {len(list(a.traces.glob('*.jsonl')))} traces: "
          + ", ".join(f"{f}={n}" for f, n in sorted(fam.items())) + f" -> {a.out}")
    for s in steps:
        print(f"  {s['name']:60s} {s['family']:15s} msgs={s['messages']:2d} chars={s['chars']:6d} "
              f"annotated={len(s['annotated'])}")
    return 0 if steps else 1


if __name__ == "__main__":
    sys.exit(main())
