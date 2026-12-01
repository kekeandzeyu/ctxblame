"""`--design random` (Phase 7.3): a random design ranked on half its rows and certified on
the other half; and the adaptive search's `--overlap`."""
import json
import random
import sys
from pathlib import Path

import numpy as np
from aiohttp import web

from ctxblame import cli
from ctxblame.blame import chunk_request
from ctxblame.design import (MAX_PARTITION_PROBES, banzhaf, design_units, effective, lasso, masks, outcome_rows,
                             partition_bundles, rank, removal_ids, run_design, split_certify)

from test_blame_cli import PLANT, _make_pnpm_model, _make_step5_like_model, _step5_trace, make_model
from test_replay import ServerThread, anthropic_resp, openai_resp

sys.path.insert(0, str(Path(__file__).parents[1] / "experiments" / "phase7"))
from estimate import banzhaf_stats, design_matrix, lasso_stats  # noqa: E402


def _random_design(n=96, d=20, seed=0):
    rng = random.Random(seed)
    rows = [set(i for i in range(d) if rng.random() < 0.5) for _ in range(n)]
    # an OR pair (0, 1), a single carrier 5 and noise
    y = [1.0 if ({0, 1} <= r or 5 in r) != (rng.random() < 0.1) else 0.0 for r in rows]
    return rows, y, d


def test_lasso_and_banzhaf_match_the_numpy_estimators_of_phase7():
    rows, y, d = _random_design()
    X = design_matrix([[sorted(r)] for r in rows], d)
    Y = np.array(y)[:, None]
    ref = lasso_stats(X, Y, iters=5000)[:, 0]  # FISTA, run to convergence
    assert np.allclose(lasso(rows, y, d), ref, atol=1e-4)
    assert np.allclose(banzhaf(rows, y, d), banzhaf_stats(X, Y)[:, 0])
    order = rank("lasso", rows, y, d)
    assert set(order[:3]) == {0, 1, 5}
    assert rank("lasso", rows[:9], y[:9], d) is None  # too few rows
    assert rank("banzhaf", rows, [0.0] * len(rows), d) is None  # nothing ever changed


def test_units_pairs_and_outcomes():
    body = {"model": "m", "tools": [{"type": "function", "function": {"name": "bash", "parameters": {}}}],
            "messages": [
                {"role": "system", "content": "Rule one.\nRule two.\nRule three."},
                {"role": "user", "content": "Do it."},
                {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "bash", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": "c1", "content": "line a\nline b"}]}
    coarse = chunk_request("openai", body)
    units, parent = design_units(coarse)
    ids = [u.id for u in units]
    p = ids.index("pair:c1")
    kids = [i for i, x in enumerate(parent) if x == p]
    assert [ids[i] for i in kids] == ["pair:c1.1", "pair:c1.2"]
    assert removal_ids([p, kids[0]], units, parent) == frozenset({"pair:c1"})  # the pair takes its lines
    assert effective([p], parent) == {p, *kids}
    rows = masks(len(units), 0.5, 50, random.Random(1))
    assert len(rows) == 50 and masks(len(units), 0.5, 50, random.Random(1)) == rows
    r = [({0}, True, True, False), ({1}, True, False, False), ({2}, False, False, False)]
    assert outcome_rows(r, "choice") == ([{0}], [1.0])
    assert outcome_rows(r, "action") == ([{0}, {1}], [0.0, 1.0])


def _rows(n, d, flip, rng):
    out = []
    for _ in range(n):
        gone = {i for i in range(d) if rng.random() < 0.5}
        out.append((gone, True, True, not flip(gone, rng)))
    return out


def test_split_certify_finds_carriers_and_holds_alpha_under_the_null():
    d = 20
    rng = random.Random(3)
    flip = lambda g, r: ({0, 1} <= g or 5 in g) != (r.random() < 0.05)  # noqa: E731
    rows = _rows(256, d, flip, rng)
    claims, informative = split_certify([("choice", True, rows[:128], rows[128:])], d, k=4)
    assert informative == {"choice": True} and len(claims) == 4
    assert all(c.p_adjusted >= c.p_value for c in claims)
    certified = {c.unit for c in claims if c.certified}
    assert 5 in certified and certified <= {0, 1, 5}
    five = next(c for c in claims if c.unit == 5)
    assert five.effect > 0.5 and five.forced and five.rank == 0
    # null: the outcome ignores every unit; the report's family-wise error stays near alpha
    false = 0
    for seed in range(200):
        r = random.Random(seed)
        rows = _rows(128, d, lambda g, rr: rr.random() < 0.3, r)
        claims, _ = split_certify([("choice", False, rows[:64], rows[64:]),
                                   ("action", False, rows[:64], rows[64:])], d, k=4)
        false += any(c.certified for c in claims)
    assert false / 200 <= 0.08


def _anthropic_plant_trace(tmp_path, base):
    body = {"model": "deepseek-flash", "max_tokens": 100,
            "system": "You are a coding agent.\n\n## Style\n- Be brief.\n- Use tools.\n\nThat is all.",
            "tools": [{"name": "Bash", "description": "Run a command.", "input_schema": {"type": "object"}}],
            "messages": [
                {"role": "user", "content": f"Hi. This is our web shop. {PLANT} The app is in apps/web."},
                {"role": "assistant", "content": "Thanks, what should I do?"},
                {"role": "user", "content": "Add lodash."}]}
    rec = {"format": "anthropic", "upstream": base + "/anthropic",
           "request": {"path": "/v1/messages", "headers": {"anthropic-version": "2023-06-01"}, "body": body},
           "response": {"streamed": False, "body": anthropic_resp("Bash", "pnpm add lodash")}}
    p = tmp_path / "t.json"
    p.write_text(json.dumps(rec))
    return p


def test_why_design_random_certifies_the_planted_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-fake")
    with ServerThread(make_model()) as base:
        p = _anthropic_plant_trace(tmp_path, base)
        rc = cli.main(["why", str(p), "--key-arg", r"command~\bpnpm\b", "--budget", "1", "--design", "random",
                       "--design-rows", "64", "--given", "none",
                       "--ledger", str(tmp_path / "spend.jsonl"), "--out", str(tmp_path / "runs")])
    out = capsys.readouterr().out
    assert rc == 0, out
    rep = json.loads(next((tmp_path / "runs").glob("*.why.json")).read_text())
    d = rep["design"]
    assert d["rows"] == 64 and d["forced_rows"] == 0 and d["informative"] == {"choice": True}  # no E: choice only
    assert [t["what"] for t in d["tested"]] == ["choice"] * 4
    assert rep["result"] == "causes" and len(rep["causes"]) == 1
    c = rep["causes"][0]
    assert c["members"][0]["text"] == PLANT and c["certified"] is True and c["relation"] == "average_effect"
    assert c["effect"]["removed"] == [c["effect"]["removed"][1], c["effect"]["removed"][1]]  # always flips
    assert c["effect"]["kept"][0] == 0 and c["p_adjusted"] <= 0.05
    assert rep["preconditions"] == [] and len(rep["uncertified"]) == 3
    assert "Design:    64 rows" in out and "certified on held-out design rows" in out
    assert [t["rows"] for t in rep["tests"] if t.get("design")] == [64] and rep["replays"] == 64 + 10


def test_why_design_random_separates_precondition_from_or_carriers(tmp_path, monkeypatch):
    """The step5 shape: an edit_file precondition and three redundant pytest carriers.
    E is intent-level (run pytest), so nothing is forced and every row is unforced."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with ServerThread(_make_step5_like_model()) as base:
        p = _step5_trace(tmp_path, base)
        rc = cli.main(["why", str(p), "--key-arg", r"command~^python -m pytest", "--model", "Qwen/Qwen3-14B",
                       "--free", "--design", "random", "--json",
                       "--ledger", str(tmp_path / "spend.jsonl"), "--out", str(tmp_path / "runs")])
    assert rc == 0
    rep = json.loads(next((tmp_path / "runs").glob("*.why.json")).read_text())
    d = rep["design"]
    assert d["forced_rows"] == 0 and d["unforced_rows"] == 256
    assert [m["id"] for pre in rep["preconditions"] for m in pre["members"]] == ["pair:call_2"]
    cause_ids = {m["id"] for c in rep["causes"] for m in c["members"]}
    carriers = {"pair:call_1"}
    assert cause_ids and all(c in carriers or c.startswith(("tooldesc:bash", "sys@msg0.")) for c in cause_ids)
    assert len(cause_ids) >= 2  # OR members have a small but positive average effect
    assert all(c["certified"] and not c["forced"] for c in rep["causes"])


def test_why_design_random_forces_E_for_the_choice_rows(tmp_path, monkeypatch, capsys):
    """A tool-level E: 3/4 of the rows force it (choice), 1/4 do not (preconditions). The
    package.json edit stops E and, with E forced, changes the choice: triggers and steers."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    tools = [{"type": "function", "function": {"name": n, "description": d, "parameters": {"type": "object"}}}
             for n, d in (("bash", "Run one shell command."), ("edit_file", "Edit a file."))]
    body = {"model": "m", "tools": tools, "messages": [
        {"role": "system", "content": "You are a coding agent.\n\n## Rules\n- Keep diffs small.\n"
                                      "- Always install dependencies with pnpm; never npm.\n"},
        {"role": "user", "content": "Add zod to package.json and install dependencies."},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "call_edit", "type": "function",
             "function": {"name": "edit_file", "arguments": json.dumps({"path": "package.json"})}}]},
        {"role": "tool", "tool_call_id": "call_edit", "content": "edited package.json"}]}
    with ServerThread(_make_pnpm_model()) as base:
        rec = {"format": "openai", "upstream": base + "/v1",
               "request": {"path": "/chat/completions", "headers": {}, "body": body},
               "response": {"streamed": False, "body": openai_resp("bash", "pnpm install --frozen-lockfile")}}
        p = tmp_path / "pnpm.json"
        p.write_text(json.dumps(rec))
        rc = cli.main(["why", str(p), "--key-arg", r"command~^pnpm install", "--given", "bash", "--free",
                       "--design", "random", "--ledger", str(tmp_path / "spend.jsonl"),
                       "--out", str(tmp_path / "runs")])
    out = capsys.readouterr().out
    assert rc == 0, out
    rep = json.loads(next((tmp_path / "runs").glob("*.why.json")).read_text())
    d = rep["design"]
    assert d["forced_rows"] == 192 and d["unforced_rows"] == 64
    forced_rows = next(t for t in rep["tests"] if t.get("design") and t["forced"])
    assert forced_rows["in_e"] == forced_rows["ok"] == 192  # the fake model honours tool_choice
    pre = rep["preconditions"][0]
    assert [m["id"] for m in pre["members"]] == ["pair:call_edit"] and pre["steers"] is True
    causes = {m["id"]: c for c in rep["causes"] for m in c["members"]}
    assert causes["pair:call_edit"]["forced"] is True
    assert any(i.startswith("sys@msg0.") for i in causes)  # the pnpm rule
    assert "triggers_and_steers: pair:call_edit" in out and "with bash forced" in out


def _overlap_model():
    """{L1, L2} and {L2, L3} are both minimal: removing either pair flips pnpm to npm."""
    lines = ("Use pnpm for installs.", "Never call npm directly.", "pnpm is the package manager.")

    async def handler(request):
        raw = json.dumps(await request.json())
        gone = {i for i, s in enumerate(lines) if s not in raw}
        cmd = "npm install lodash" if {0, 1} <= gone or {1, 2} <= gone else "pnpm add lodash"
        return web.json_response(anthropic_resp("Bash", cmd))
    app = web.Application()
    app.router.add_post("/anthropic/v1/messages", handler)
    return app, lines


def test_overlap_search_finds_causes_that_share_a_member(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-fake")
    app, lines = _overlap_model()
    with ServerThread(app) as base:
        body = {"model": "m", "max_tokens": 100,
                "system": "You are a coding agent.\n\n## Packages\n" + "\n".join(f"- {s}" for s in lines) + "\n",
                "tools": [{"name": "Bash", "description": "Run a command.", "input_schema": {"type": "object"}}],
                "messages": [{"role": "user", "content": "Add lodash."}]}
        rec = {"format": "anthropic", "upstream": base + "/anthropic",
               "request": {"path": "/v1/messages", "headers": {"anthropic-version": "2023-06-01"}, "body": body},
               "response": {"streamed": False, "body": anthropic_resp("Bash", "pnpm add lodash")}}
        p = tmp_path / "t.json"
        p.write_text(json.dumps(rec))
        common = ["why", str(p), "--key-arg", r"command~\bpnpm\b", "--given", "none", "--controls", "0",
                  "--budget", "1", "--json", "--ledger", str(tmp_path / "spend.jsonl")]
        sets = {}
        for flag in ([], ["--overlap"]):
            out = tmp_path / ("runs" + "".join(flag))
            assert cli.main(common + flag + ["--out", str(out)]) == 0
            rep = json.loads(next(out.glob("*.why.json")).read_text())
            sets[bool(flag)] = sorted(sorted(m["text"] for m in c["members"]) for c in rep["causes"])
    want = sorted([sorted(f"- {lines[i]}" for i in s) for s in ({0, 1}, {1, 2})])
    assert len(sets[False]) == 1 and sets[False][0] in want  # disjoint search: one of the two
    assert sets[True] == want


def test_partition_bundles_recovers_or_and_mixed_overlapping_and_preserves_union():
    d = 12
    # 1. Empty and singleton
    assert partition_bundles([], [])[0] == []
    assert partition_bundles([3], [])[0] == [[3]]

    # 2. OR pair {0, 1}
    rows_or = _rows(128, d, lambda g, r: {0, 1} <= g, random.Random(10))
    b_or, _ = partition_bundles([0, 1], rows_or)
    assert b_or == [[0, 1]]

    # 3. AND pair {0}, {1}
    rows_and = _rows(128, d, lambda g, r: 0 in g or 1 in g, random.Random(11))
    b_and, _ = partition_bundles([0, 1], rows_and)
    assert b_and == [[0], [1]]

    # 4. Mixed: {0} AND ({1, 2} OR)
    rows_mix = _rows(256, d, lambda g, r: 0 in g or {1, 2} <= g, random.Random(12))
    b_mix, _ = partition_bundles([0, 1, 2], rows_mix)
    assert b_mix == [[0], [1, 2]]

    # 5. Overlapping minimal sets: {0, 1} and {1, 2}
    rows_ov = _rows(256, d, lambda g, r: {0, 1} <= g or {1, 2} <= g, random.Random(13))
    b_ov, _ = partition_bundles([0, 1, 2], rows_ov)
    assert b_ov == [[0, 1], [1, 2]]

    # 6. Parent + child collapse: unit 1 is a child of pair unit 0, unit 2 is a separate AND carrier
    parent = [-1, 0, -1] + [-1] * (d - 3)
    rows_pc = []
    rng = random.Random(14)
    for _ in range(128):
        raw = {i for i in range(d) if rng.random() < 0.5}
        eff = set(raw) | ({1} if 0 in raw else set())
        flip = 0 in eff or 2 in eff
        rows_pc.append((eff, True, True, not flip))
    b_pc, _ = partition_bundles([0, 1, 2], rows_pc, parent=parent)
    assert b_pc == [[0, 1], [2]]
    assert {u for grp in b_pc for u in grp} == {0, 1, 2}

    # 7. Sparse subcells with fresh singleton_probes override + union invariance
    sparse_rows = [(set(), True, True, True)] * 4  # no removals observed in held-out rows
    b_fallback, _ = partition_bundles([0, 1], sparse_rows)
    assert b_fallback == [[0, 1]]  # conservative fallback preserves union
    b_probed, _ = partition_bundles([0, 1], sparse_rows, singleton_probes={0: (5, 5), 1: (5, 5)})
    assert b_probed == [[0], [1]]


def test_run_design_partitions_and_caps_sparse_probes_at_20():
    import asyncio
    from ctxblame.blame import Chunk

    coarse = [Chunk(f"u{i}", "system", f"u{i}", f"rule {i}", [], 10, children=[]) for i in range(8)]

    class FakeTester:
        given_matcher = None
        given_target = None
        force_tool = None
        baseline_rate = 1.0

        def __init__(self, flip_fn):
            self.flip_fn = flip_fn
            self.calls = []

        async def rows(self, plan, forced=False):
            self.calls.append((len(plan), forced))
            return [(True, True, not self.flip_fn(r)) for r in plan]

    # AND model on 64 rows: u0 and u1 both flip alone -> two singleton bundles
    t_and = FakeTester(lambda r: "u0" in r or "u1" in r)
    res_and = asyncio.run(run_design(t_and, coarse, rows=64, q=0.5, k=4, seed=0))
    assert sorted(res_and.info["cause_bundles"]) == [["u0"], ["u1"]]
    assert res_and.info["partition_probes"] <= MAX_PARTITION_PROBES

    # OR model on 96 rows: only {u0, u1} together flips -> one OR bundle
    t_or = FakeTester(lambda r: {"u0", "u1"} <= r)
    res_or = asyncio.run(run_design(t_or, coarse, rows=96, q=0.5, k=4, seed=1))
    assert res_or.info["cause_bundles"] == [["u0", "u1"]]
    assert res_or.info["partition_probes"] <= MAX_PARTITION_PROBES

    # Null model: zero false-certificate inflation from partitioning (500 seeds <= 0.05)
    false = 0
    for seed in range(500):
        rng = random.Random(1000 + seed)
        rows = _rows(128, 20, lambda g, rr: rr.random() < 0.3, rng)
        claims, _ = split_certify([("choice", False, rows[:64], rows[64:]),
                                   ("action", False, rows[:64], rows[64:])], 20, k=4)
        u_cert = [c.unit for c in claims if c.certified and c.what == "choice"]
        bundles, _ = partition_bundles(u_cert, rows[64:])
        assert {u for grp in bundles for u in grp} == set(u_cert)
        false += any(c.certified for c in claims)
    assert false / 500 <= 0.055
