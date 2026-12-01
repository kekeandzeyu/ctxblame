"""8.2 / 9.5: curated wild steps as benchmark and table cases.

``steps.json`` (written by ``curate8.py``) lists the captured steps to explain:

    {"steps": [{"name": "wild/w82-deepseek/a1-discount__r0/step5", "trace": "<path relative to the repo>",
                "step": 5, "task": "a1-discount", "family": "file_selection",
                "argv": ["--key-arg", "path~...", "--given", "edit_file"], "tool_level": true,
                "annotated": ["<text span>", "pair:<id>", ...]}, ...]}

``elements.json`` (written by ``candidates95.py``) adds, per step, the m <= 4 candidate
elements of its coalition table: ``{"<step name>": {"elements": {"e1": "id:<unit id>", ...},
"kinds": {"e1": "annotated" | "found" | "both"}, "sources": {...}}}``.

The request is the recorded one, unchanged: the same chunking, units and ablation as the
Phase 6 cases. The recorded model is replaced at replay time (``--model``), like every
other run; the recorded decision A is the target, and a model that does not take it is
caught by the decision check (``no_decision``).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "experiments" / "phase3"))
sys.path.insert(0, str(REPO / "experiments" / "phase6"))

from cases import BenchCase  # noqa: E402
from cases6 import TableCase  # noqa: E402
from ctxblame.trace import get_step, load_trace  # noqa: E402


def load_steps(path: Path) -> list[dict]:
    return json.loads(Path(path).read_text())["steps"]


def _trace_path(p: str) -> Path:
    q = Path(p)
    return q if q.is_absolute() else REPO / q


def bench_case(s: dict) -> BenchCase:
    step = get_step(load_trace(_trace_path(s["trace"])), s["step"])
    return BenchCase(name=s["name"], category=s["family"], step=step, argv=list(s["argv"]),
                     carriers=[a for a in s.get("annotated", [])], expect=f"wild step ({s['task']})")


def wild_bench_cases(path: Path) -> list[BenchCase]:
    return [bench_case(s) for s in load_steps(path)]


def wild_table_cases(path: Path, elements: Path | None = None) -> list[TableCase]:
    """Every curated step as a TableCase; with ``elements``, only the steps that have
    candidate elements, carrying them (``tables.py`` tables exactly those)."""
    el = json.loads(Path(elements).read_text()) if elements else {}
    out = []
    for s in load_steps(path):
        if elements and s["name"] not in el:
            continue
        e = el.get(s["name"], {})
        out.append(TableCase(bench_case(s), dict(e.get("elements", {})), dict(e.get("kinds", {})),
                             design=s["family"], meta={"tool_level": bool(s.get("tool_level")), "task": s["task"]}))
    return out
