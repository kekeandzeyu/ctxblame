"""Remove units from a benchmark request (needs ``pip install ctxblame==0.2.2``).

    from bench.remove import load_cases, without
    case = load_cases()["p6/0-1005/ruff/tooldesc"]
    body = without(case, ["tooldesc:bash.2", "pair:call_1005_1"])   # a valid request

Units are re-derived from the request with the chunker the release was built with,
so the ids match ``data/cases.jsonl``. Removing a tool-call pair (``pair:<id>``)
removes the call, its result and every line under it; ``apply_chunks`` keeps the
request valid (paired calls/results, no empty turns, merged same-role messages).
"""

from __future__ import annotations

import json
from pathlib import Path

from ctxblame.blame import Chunk, apply_chunks, chunk_request

DATA = Path(__file__).resolve().parent / "data"


def load_cases(data: Path = DATA) -> dict[str, dict]:
    with (data / "cases.jsonl").open() as f:
        return {r["case"]: r for r in map(json.loads, f)}


def unit_chunks(case: dict) -> tuple[list[Chunk], list[int]]:
    """Every removable unit (lines, and each tool-call pair as one unit), as in 7.1."""
    out: list[Chunk] = []
    parent: list[int] = []
    for c in chunk_request(case["format"], case["request"]):
        if c.kind == "thinking":
            continue
        if c.id.startswith("pair:"):
            out.append(c)
            parent.append(-1)
            p = len(out) - 1
            for ch in c.children:
                out.append(ch)
                parent.append(p)
        else:
            for ch in c.children or [c]:
                out.append(ch)
                parent.append(-1)
    return out, parent


def without(case: dict, unit_ids: list[str]) -> dict:
    """The case's request with ``unit_ids`` removed (unknown ids raise ``KeyError``)."""
    us, parent = unit_chunks(case)
    idx = {u.id: i for i, u in enumerate(us)}
    removed = {idx[u] for u in unit_ids}
    chunks = [us[i] for i in sorted(removed) if parent[i] not in removed]
    return apply_chunks(case["format"], case["request"], chunks) if chunks else case["request"]
