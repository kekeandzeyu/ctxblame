"""AgentBlame-Bench release (Phase 9.2): the shipped data and scorer agree with the
experiment code they were exported from."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in ("experiments/phase3", "experiments/phase6", "experiments/phase7", "bench"):
    sys.path.insert(0, str(ROOT / p))

import score as bench_score  # noqa: E402
from remove import load_cases, unit_chunks, without  # noqa: E402

DATA = ROOT / "bench" / "data"
pytestmark = pytest.mark.skipif(not (DATA / "cases.jsonl").exists(), reason="bench/data not exported")


@pytest.fixture(scope="module")
def cases():
    return load_cases(DATA)


def test_release_units_rederive(cases):
    """The ids a third party gets from the pinned chunker are the shipped ones."""
    for c in cases.values():
        us, parent = unit_chunks(c)
        assert [u.id for u in us] == [u["id"] for u in c["units"]], c["case"]
        assert parent == [u["parent"] for u in c["units"]], c["case"]


def test_without_removes_a_pair_and_keeps_the_request_valid(cases):
    c = next(c for c in cases.values() if any(u["id"].startswith("pair:") for u in c["units"]))
    pair = next(u["id"] for u in c["units"] if u["id"].startswith("pair:"))
    call_id = pair.split(":", 1)[1]
    body = without(c, [pair])
    dumped = json.dumps(body)
    assert call_id in json.dumps(c["request"]) and call_id not in dumped
    assert body["messages"][0]["role"] == "system"
    with pytest.raises(KeyError):
        without(c, ["no-such-unit"])


@pytest.mark.parametrize("model", ["qwen3-14b", "llama3.1-8b"])
def test_scorer_matches_score6(model):
    """With the Phase 6/7 labels, the release scorer gives score6's row for every report."""
    from score6 import load_tables, score_case

    P6 = ROOT / "experiments" / "phase6" / "results"
    old = load_tables(P6 / model / "tables", P6 / f"p64c-{model}" / "forced")
    release = bench_score.load_truth(model, DATA)
    ref = DATA / "reference" / model
    n = 0
    for name in ("ctxblame", "lasso_fq0.5_M256", "banzhaf_fq0.5+q0.5_M512", "cc_M128", "self_explain_full"):
        for r in bench_score.load_reports(ref / f"{name}.jsonl"):
            if r["report"].get("target", release[r["case"]]["target"]) != release[r["case"]]["target"]:
                continue  # explains another decision: score6 scored these as about A (9.2 fixes that)
            t = {**release[r["case"]], "truth": old[r["case"]]["truth"]}
            mine = bench_score.score_case(t, r["report"])
            theirs = score_case(old[r["case"]], r["report"])
            assert {k: mine[k] for k in theirs if k in mine} == {k: theirs[k] for k in theirs if k in mine}, r["case"]
            n += 1
    assert n > 1000


def test_release_labels(cases):
    """no_decision exactly where the full context takes A in under half its replies;
    every other case keeps the Phase 6/7 truth."""
    from score6 import load_tables

    P6 = ROOT / "experiments" / "phase6" / "results"
    for model in ("qwen3-14b", "llama3.1-8b"):
        old = load_tables(P6 / model / "tables", P6 / f"p64c-{model}" / "forced")
        for case, t in bench_score.load_truth(model, DATA).items():
            assert case in cases
            base = next(c for c in t["cells"] if not c["removed"])
            if base["k"] / base["n"] < 0.5:
                assert t["truth"]["regimes"] == ["no_decision"], case
                assert set(t["truth"]["roles"].values()) == {"neutral"}
            else:
                o = old[case]["truth"]
                assert (t["truth"]["carrier_sets"], t["truth"]["roles"], t["truth"]["regimes"]) == (
                    o["carrier_sets"], o["roles"], o["regimes"]), case


def test_abstain_and_paired():
    t = {"truth": {"roles": {"c1": "neutral"}, "regimes": ["no_decision"]}, "chunks": {"c1": ["sys@msg0.p1.1"]},
         "kinds": {"c1": "carrier"}}
    assert bench_score.score_case(t, {"causes": []})["abstain_ok"] is True
    assert bench_score.score_case(t, {"causes": [{"members": [{"id": "msg[1].2"}]}]})["abstain_ok"] is False
    t["target"] = "bash(A)"
    other = bench_score.score_rows({"x": {**t, "case": "x"}}, [{"case": "x", "report": {
        "target": "bash(B)", "causes": [{"members": [{"id": "sys@msg0.p1.1"}]}]}}])[0]
    assert other["other_target"] and other["abstain_ok"]
    a = [{"case": f"c{i}", "f1": 0.5} for i in range(20)]
    b = [{"case": f"c{i}", "f1": 0.7} for i in range(20)]
    c = bench_score.paired(a, b)
    assert c["cases"] == 20 and abs(c["diff"] - 0.2) < 1e-9 and c["lo"] - 1e-9 <= 0.2 <= c["hi"] + 1e-9


@pytest.mark.parametrize("model", ["qwen3-14b", "llama3.1-8b"])
def test_stability_matches_reliability_and_filters(model):
    """v1.1.1: each truth row's stability is the 9.3 agreement of its labels, and --stable
    keeps exactly the cases at or above it."""
    rel = json.loads((ROOT / "experiments" / "phase9" / "results" / "stability_v1_1_1.json").read_text())[model]
    truth = bench_score.load_truth(model, DATA)
    assert set(truth) == set(rel)
    for case, t in truth.items():
        assert t["stability"] == rel[case]["all"] and 0.0 <= t["stability"] <= 1.0
        assert t["stability_detail"]["draws"] == 200 and t["stability_detail"]["n25_all"] == rel[case]["n25_all"]
    stable = bench_score.load_truth(model, DATA, stable=0.9)
    assert set(stable) == {c for c, t in truth.items() if t["stability"] >= 0.9}
    meta = json.loads((DATA / "meta.json").read_text())
    assert meta["version"] == "1.1.1" and meta["models"][model]["stable_cases"] == len(stable)


def test_dual_level_set_metrics_strict_precision_and_multi_set_group():
    chunks = {"c1": ["sys@msg0.p1.1"], "c2": ["sys@msg0.p1.2"], "p1": ["msg[1].1"]}
    kinds = {"c1": "carrier", "c2": "carrier", "p1": "probe"}
    and_truth = {
        "case": "and_case", "target": "bash(A)", "chunks": chunks, "kinds": kinds,
        "truth": {
            "roles": {"c1": "carrier", "c2": "carrier", "p1": "neutral"},
            "carrier_sets": [["c1"], ["c2"]],
            "regimes": ["and"],
        },
    }
    or_truth = {
        "case": "or_case", "target": "bash(A)", "chunks": chunks, "kinds": kinds,
        "truth": {
            "roles": {"c1": "carrier", "c2": "carrier", "p1": "neutral"},
            "carrier_sets": [["c1", "c2"]],
            "regimes": ["or"],
        },
    }
    neg_truth = {
        "case": "neg_case", "target": "bash(A)", "chunks": chunks, "kinds": kinds,
        "truth": {"roles": {"c1": "neutral", "c2": "neutral", "p1": "neutral"}, "carrier_sets": [], "regimes": ["negative"]},
    }
    # Single combined bundle on AND: 100% Element-F1, 0% Set-Exact / Set-F1
    s_bundle = bench_score.score_case(and_truth, {"causes": [{"members": [{"id": "sys@msg0.p1.1"}, {"id": "sys@msg0.p1.2"}]}]})
    assert s_bundle["recall"] == 1.0 and s_bundle["precision"] == 1.0 and s_bundle["strict_precision"] == 1.0
    assert s_bundle["set_exact"] is False and s_bundle["set_f1"] == 0.0
    # Two singletons on AND + one unplanted unit: Set-Exact True (planted sets match), Strict-Prec = 2/3
    s_split = bench_score.score_case(and_truth, {"causes": [
        {"members": [{"id": "sys@msg0.p1.1"}]},
        {"members": [{"id": "sys@msg0.p1.2"}, {"id": "msg[2].9"}]},
    ]})
    assert s_split["set_exact"] is True and s_split["set_f1"] == 1.0
    assert s_split["precision"] == 1.0 and abs(s_split["strict_precision"] - 2 / 3) < 1e-9 and s_split["unplanted"] == 1
    # Singletons on OR: 0% Set-Exact / Set-F1; combined bundle on OR: 100% Set-Exact
    assert bench_score.score_case(or_truth, {"causes": [{"members": [{"id": "sys@msg0.p1.1"}]},
                                                        {"members": [{"id": "sys@msg0.p1.2"}]}]})["set_exact"] is False
    assert bench_score.score_case(or_truth, {"causes": [{"members": [{"id": "sys@msg0.p1.1"},
                                                                     {"id": "sys@msg0.p1.2"}]}]})["set_exact"] is True
    # Negative / no_decision: set metrics & strict_precision are None
    s_neg = bench_score.score_case(neg_truth, {"causes": []})
    assert s_neg["set_exact"] is None and s_neg["set_f1"] is None and s_neg["strict_precision"] is None
    # other_target clears causes so Set-Exact = False, Set-F1 = 0.0, Strict-Prec = 0.0
    rows = bench_score.score_rows(
        {"and_case": and_truth, "or_case": or_truth},
        [
            {"case": "and_case", "report": {"target": "bash(B)", "causes": [{"members": [{"id": "sys@msg0.p1.1"}]}]}},
            {"case": "or_case", "report": {"causes": [{"members": [{"id": "sys@msg0.p1.1"}, {"id": "sys@msg0.p1.2"}]}]}},
        ],
    )
    assert rows[0]["other_target"] is True and rows[0]["set_exact"] is False and rows[0]["set_f1"] == 0.0
    assert rows[0]["strict_precision"] == 0.0
    groups = bench_score.by_group(rows)
    assert "multi_set" in groups and groups["multi_set"]["cases"] == 1 and groups["multi_set"]["set_exact"] == 0.0
