"""7.1b's decision check on any baseline run (offline, $0): the counterpart of
``negatives.py --write-checked`` for runs other than p71.

Every report of a case whose unforced base rows fail ctxblame's stop rule
(``negatives.decision_ok``: fewer than half of the 10 full-context replays take A) becomes
"nothing". The baselines already spent those replays.

    uv run --with numpy python experiments/phase7/checked.py experiments/phase9/results/p94base-<m>/seed0 \\
        experiments/phase9/results/p94chk-<m>/seed0
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "phase6"))

from negatives import decision_ok  # noqa: E402

NOTHING = {"result": "no_stable_decision", "causes": [], "preconditions": []}


def checked(rows: list[dict], raws: dict[str, dict]) -> list[dict]:
    ok = {c: decision_ok(r) for c, r in raws.items()}
    return [r if ok.get(r["case"], True) else {**r, "report": {**NOTHING, "replays": r["report"].get("replays")}}
            for r in rows]


def write_checked(seed_dir: Path, out_dir: Path) -> Path:
    if out_dir.resolve() == seed_dir.resolve():
        raise ValueError("the checked rows go to a separate directory")
    raws = {r["case"]: r for r in (json.loads(p.read_text()) for p in sorted((seed_dir / "raw").glob("*.json")))}
    rows = checked(json.loads((seed_dir / "benchmark.json").read_text()), raws)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "benchmark.json").write_text(json.dumps(rows))
    failed = sum(not decision_ok(r) for r in raws.values())
    print(f"{seed_dir}: {failed}/{len(raws)} cases fail the decision check -> {out_dir / 'benchmark.json'}")
    return out_dir / "benchmark.json"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("seed_dir", type=Path, help="raw/ + benchmark.json (estimate.py)")
    ap.add_argument("out_dir", type=Path)
    a = ap.parse_args(argv)
    write_checked(a.seed_dir, a.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
