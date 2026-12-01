"""9.4: complete a 7.1 baseline run with the ContextCite cases it lost (offline, $0).

``baselines.py --resume-cc-from`` writes a fresh ``<tag>/seed0/raw/`` in which the cases
whose ContextCite collection failed now have it, and every other file is a byte copy.
This script turns that into reports without moving any other number:

  benchmark.json   the source run's rows unchanged, plus the ``cc:M*`` rows of the filled
                   cases. Those come from ``estimate.case_reports`` on the filled raw file,
                   i.e. exactly the rows the original run would have written had the
                   collection not failed. The other methods of a filled case keep the
                   source rows: re-estimating them would redraw their permutation nulls
                   (cc shares the case's random stream), and the released v1.1 numbers
                   would move.
  checked          the same rows with ctxblame's decision check (7.1b, ``negatives.decision_ok``),
                   the counterpart of ``p71b-<model>``.

``--verify K`` re-estimates K copied cases and K filled ones and checks that every
non-cc row equals the source (the estimator code has not drifted since the source run).

    uv run --with numpy python experiments/phase7/merge_cc.py \\
        --source experiments/phase7/results/p71-qwen3-14b/seed0 \\
        --run experiments/phase7/results/p94cc-qwen3-14b/seed0 \\
        --checked experiments/phase7/results/p94ccb-qwen3-14b/seed0
"""

from __future__ import annotations

import argparse
import json
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "phase6"))

from estimate import case_reports  # noqa: E402
from checked import checked  # noqa: E402


def is_cc(method: str) -> bool:
    return method.startswith("cc:")


def cc_rows(raw: dict) -> list[dict]:
    seed = zlib.crc32(raw["case"].encode())  # estimate._one's per-case seed
    return [{"case": raw["case"], "method": m, "report": r} for m, r in case_reports(raw, seed=seed) if is_cc(m)]


def merge(source_rows: list[dict], filled: dict[str, dict]) -> list[dict]:
    """Source rows (minus any cc row of a filled case) + the filled cases' cc rows."""
    out = [r for r in source_rows if not (r["case"] in filled and is_cc(r["method"]))]
    for case in sorted(filled):
        out += cc_rows(filled[case])
    return out


def verify(source_rows: list[dict], raws: dict[str, dict], cases: list[str]) -> list[str]:
    """Cases whose re-estimated non-cc rows differ from the source rows."""
    src: dict[tuple, dict] = {(r["case"], r["method"]): r["report"] for r in source_rows}
    bad = []
    for c in cases:
        raw = dict(raws[c])
        if "contextcite_resumed" in raw:  # as the source run saw it: no cc rows
            raw["contextcite"] = raw["contextcite_resumed"]["previous"]
        seed = zlib.crc32(c.encode())
        if any(not is_cc(m) and json.dumps(src.get((c, m)), sort_keys=True) != json.dumps(rep, sort_keys=True)
               for m, rep in json.loads(json.dumps(case_reports(raw, seed=seed)))):
            bad.append(c)
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", type=Path, required=True, help="the finished seed dir (raw/ + benchmark.json)")
    ap.add_argument("--run", type=Path, required=True, help="the resumed seed dir (raw/ from --resume-cc-from)")
    ap.add_argument("--checked", type=Path, default=None, help="also write the decision-checked rows here")
    ap.add_argument("--verify", type=int, default=3, help="re-estimate this many copied and filled cases")
    a = ap.parse_args(argv)
    if a.run.resolve() == a.source.resolve():
        ap.error("--run must not be the source run")
    raws = {r["case"]: r for r in (json.loads(p.read_text()) for p in sorted((a.run / "raw").glob("*.json")))}
    src_raw = len(list((a.source / "raw").glob("*.json")))
    if len(raws) != src_raw:
        print(f"{a.run}/raw has {len(raws)} cases, the source {src_raw}: finish the resume first", file=sys.stderr)
        return 1
    source_rows = json.loads((a.source / "benchmark.json").read_text())
    filled = {c: r for c, r in raws.items() if "contextcite_resumed" in r and (r.get("contextcite") or {}).get("rows")}
    missing = sorted(c for c, r in raws.items() if r.get("call") is not None and not (r.get("contextcite") or {}).get("rows"))
    if a.verify:
        copied = [c for c in sorted(raws) if c not in filled][:a.verify]
        bad = verify(source_rows, raws, copied + sorted(filled)[:a.verify])
        if bad:
            print(f"estimator drift: non-cc rows differ from the source on {bad}", file=sys.stderr)
            return 1
    rows = merge(source_rows, filled)
    (a.run / "benchmark.json").write_text(json.dumps(rows))
    n_cc = len({r["case"] for r in rows if is_cc(r["method"])})
    print(f"{a.run}: {len(filled)} cases filled, ContextCite on {n_cc}/{len(raws)} cases "
          f"({len(missing)} still missing: {missing[:5]}{'...' if len(missing) > 5 else ''})")
    if a.checked:
        a.checked.mkdir(parents=True, exist_ok=True)
        (a.checked / "benchmark.json").write_text(json.dumps(checked(rows, raws)))
        print(f"checked -> {a.checked / 'benchmark.json'}")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
