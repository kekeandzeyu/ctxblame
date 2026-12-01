import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "phase9"))

from reliability import key, resample  # noqa: E402


def test_resample_counts_and_size():
    cells = [{"removed": [], "n": 50, "k_given": 50, "k": 48}, {"removed": ["c1"], "n": 50, "k_given": 40, "k": 2},
             {"removed": ["c2"], "n": 0, "k_given": 0, "k": 0}]
    rng = np.random.default_rng(0)
    for size in (None, 25):
        for _ in range(200):
            out = resample(cells, rng, size)
            for c, o in zip(cells, out):
                assert o["removed"] == c["removed"]
                assert o["n"] == (c["n"] if size is None else min(size, c["n"]))
                assert 0 <= o["k"] <= o["k_given"] <= o["n"]
    a = resample(cells, np.random.default_rng(1), 25)
    assert a == resample(cells, np.random.default_rng(1), 25)  # deterministic per seed


def test_resample_tracks_the_rates():
    cells = [{"removed": [], "n": 50, "k_given": 45, "k": 9}]
    rng = np.random.default_rng(0)
    draws = [resample(cells, rng)[0] for _ in range(4000)]
    assert abs(np.mean([d["k_given"] for d in draws]) / 50 - 0.9) < 0.02
    assert abs(sum(d["k"] for d in draws) / sum(d["k_given"] for d in draws) - 0.2) < 0.02


def test_key_ignores_set_order():
    lab = {"regimes": ["or", "e_coupled"], "carrier_sets": [["c2", "c1"]], "precondition_sets": [],
           "roles": {"c1": "carrier", "c2": "carrier"}}
    other = {**lab, "regimes": ["e_coupled", "or"], "carrier_sets": [["c1", "c2"]]}
    assert key(lab) == key(other)
