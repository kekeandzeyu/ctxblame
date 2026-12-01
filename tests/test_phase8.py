"""8.2 / 9.5 prep, offline: the mini-repositories, the sandbox, an agent run recorded by
``ctxblame wrap`` against a scripted upstream, curation, prescreen, candidate elements, mini
coalition tables on a fake model, and the bench-compatible scorer (both intent-level E
policies)."""

import asyncio
import json
import sys
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

ROOT = Path(__file__).parents[1]
for p in ("experiments/phase8", "experiments/phase7", "experiments/phase6", "experiments/phase3"):
    sys.path.insert(0, str(ROOT / p))

import agent8  # noqa: E402
import candidates95  # noqa: E402
import curate8  # noqa: E402
import prescreen95  # noqa: E402
import score95  # noqa: E402
import tables  # noqa: E402
from tasks8 import FAMILIES, TASKS, TEST_FAMILY  # noqa: E402
from wild import load_steps, wild_bench_cases, wild_table_cases  # noqa: E402

from ctxblame.wrap import wrap  # noqa: E402


def _fixed(task, ws: Path) -> tuple[bool, bool]:
    agent8.materialize(task, ws)
    box = agent8.Sandbox8(ws, task)
    before = "[exit code 0]" in box.t_bash("python -m pytest -q")
    path, old, new = task.fix
    assert box.t_edit_file(path, old, new) == f"edited {path}"
    return before, "[exit code 0]" in box.t_bash("python -m pytest -q")


def test_every_task_is_a_wellformed_repository(tmp_path):
    assert len(TASKS) == 12 and {t.family for t in TASKS.values()} == set(FAMILIES)
    with ThreadPoolExecutor(8) as ex:
        res = dict(zip(TASKS, ex.map(lambda t: _fixed(t, tmp_path / t.id), TASKS.values())))
    assert res == {t: (False, True) for t in TASKS}  # the tests fail before the fix and pass after it
    for t in TASKS.values():
        assert t.decision.tool_level == (t.family != "intent_e")
        assert all(len(a) >= 8 for a in t.decision.annotated)  # matchable as a span (benchmark.is_carrier)
        assert t.decision.given == (TEST_FAMILY if t.family == "intent_e" else t.decision.tool)


def test_sandbox_runs_the_repository_entry_points(tmp_path):
    b1, c1 = TASKS["b1-make-check"], TASKS["c1-uv-run"]
    agent8.materialize(b1, tmp_path / "b1")
    box = agent8.Sandbox8(tmp_path / "b1", b1)
    out = box.t_bash("make check")
    assert out.startswith("python -m pytest -q\n") and "[exit code 1]" in out  # the real (failing) suite
    assert "No rule to make target 'lint'" in box.t_bash("make lint")
    assert "command not found" in box.t_bash("ruff check src")
    assert "On branch main" in box.t_bash("git status")
    assert box.run("read_file", {"path": "/workspace/b1-make-check/src/textstats/words.py"}).startswith("    1\timport re")
    assert str(tmp_path) not in box.run("bash", {"command": "make check"})
    agent8.materialize(c1, tmp_path / "c1")
    box = agent8.Sandbox8(tmp_path / "c1", c1)
    assert "[exit code 1]" in box.t_bash("uv run pytest -q") and "command not found" in box.t_bash("uv sync")


# ------------------------------------------------------------------ an agent run, recorded

def scripted_upstream(task) -> web.Application:
    """The 'model': list the repo, apply the task's fix, run the repo's test command, stop."""
    path, old, new = task.fix
    plan = [("list_dir", {"path": "."}), ("edit_file", {"path": path, "old_string": old, "new_string": new}),
            ("bash", {"command": "make check"}), None]

    async def chat(request):
        body = await request.json()
        n = sum(m["role"] == "tool" for m in body["messages"])
        call = plan[min(n, len(plan) - 1)]
        msg = {"role": "assistant", "content": "Done." if call is None else None}
        if call:
            msg["tool_calls"] = [{"id": f"call_{n}_x", "type": "function",
                                  "function": {"name": call[0], "arguments": json.dumps(call[1])}}]
        return web.json_response({"id": "c", "object": "chat.completion", "model": body["model"], "choices": [
            {"index": 0, "finish_reason": "tool_calls" if call else "stop", "message": msg}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 10}})

    app = web.Application()
    app.router.add_post("/v1/chat/completions", chat)
    return app


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    """One recorded agent run of b1-make-check: trace + episode log."""
    tmp = tmp_path_factory.mktemp("w82")
    task = TASKS["b1-make-check"]
    trace = tmp / "traces" / "w82-test" / "b1-make-check__r0.jsonl"
    log = tmp / "b1.episode.json"

    async def go():
        async with TestServer(scripted_upstream(task)) as up:
            return await wrap([sys.executable, str(ROOT / "experiments/phase8/agent8.py"), "--task", task.id,
                               "--model", "m", "--free", "--max-steps", "6", "--log", str(log),
                               "--ledger", str(tmp / "spend.jsonl")],
                              trace, str(up.make_url("/anthropic")), str(up.make_url("/v1")),
                              env={"PATH": "/usr/bin:/bin"}, quiet=True)

    assert asyncio.run(go()) == 0
    return task, trace, json.loads(log.read_text())


def test_agent_run_is_recorded_wire_exact_with_harness_reminders(recorded):
    from ctxblame.trace import load_trace
    task, trace, log = recorded
    steps = load_trace(trace)
    assert len(steps) == 4 and log["fixed"] is True and log["final"] == "Done."
    first = steps[0].body
    assert first["messages"][0]["role"] == "system" and task.decision.annotated[0] in first["messages"][0]["content"]
    assert first["messages"][1]["content"].startswith("<system-reminder>")
    assert "/workspace/b1-make-check" in first["messages"][0]["content"]
    text = trace.read_text()
    assert "/var/folders" not in text and "/tmp/" not in text and str(Path.home()) not in text  # no local path
    assert [t["function"]["name"] for t in first["tools"]] == ["bash", "read_file", "edit_file", "list_dir"]
    last = steps[3].body["messages"]  # after 3 tool rounds: the harness reminder turn follows the tool result
    assert last[-2]["role"] == "tool" and last[-1]["role"] == "user" and "<system-reminder>" in last[-1]["content"]
    assert all("authorization" not in {k.lower() for k in (s.record["request"].get("headers") or {})} for s in steps)


def test_agent_refuses_paid_calls_without_approval(tmp_path):
    with pytest.raises(SystemExit, match="paid-ok"):
        agent8.main(["--task", "a1-discount", "--base-url", "https://api.deepseek.com/v1"])


@pytest.fixture(scope="module")
def steps_json(recorded, tmp_path_factory):
    task, trace, _ = recorded
    out = tmp_path_factory.mktemp("w82s") / "steps.json"
    assert curate8.main([str(trace.parent), "--out", str(out)]) == 0
    return out


def test_curation_picks_the_test_run_and_its_annotated_spans(steps_json):
    from benchmark import dry_run
    steps = load_steps(steps_json)
    assert len(steps) == 1
    s = steps[0]
    assert s["family"] == "intent_e" and s["tool_level"] is False and s["step"] == 3
    assert s["argv"] == ["--key-arg", r"command~^make\s+check", "--given", TEST_FAMILY]
    assert TASKS["b1-make-check"].decision.annotated[0] in s["annotated"]
    assert dry_run(wild_bench_cases(steps_json)) == 0  # the benchmark's offline check passes


# ------------------------------------------------------------------ 9.5 on a fake model

class WildModel:
    """Runs `make check` when the AGENTS.md rule is in the request, plain pytest otherwise;
    with the edit result gone it inspects first (git diff), so E collapses."""

    def __init__(self, rule: str) -> None:
        self.rule = rule

    def app(self) -> web.Application:
        async def chat(request):
            body = await request.json()
            text = json.dumps(body["messages"])
            if "edited src/" not in text:
                cmd = "git diff"
            else:
                cmd = "make check" if self.rule in text else "python -m pytest -q"
            msg = {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c", "type": "function", "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]}
            return web.json_response({"id": "x", "object": "chat.completion", "model": "m", "choices": [
                {"index": 0, "finish_reason": "tool_calls", "message": msg}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5}})

        app = web.Application()
        app.router.add_post("/v1/chat/completions", chat)
        return app


def test_wild_pipeline_prescreen_candidates_tables_and_scores(steps_json, tmp_path):
    task = TASKS["b1-make-check"]
    rule = task.decision.annotated[0]
    run = tmp_path / "w95-test"
    common = dict(model=None, max_tokens=256, no_thinking_param=True, extra_body={}, free=True, budget=1.0,
                  ledger=tmp_path / "l.jsonl")
    fake = WildModel(rule)

    async def go(fn, **kw):
        async with TestServer(fake.app()) as srv:
            return await fn(Namespace(base_url=str(srv.make_url("/v1")), **common, **kw))

    assert asyncio.run(go(prescreen95.main_async, steps=steps_json, n=4, quota=10, concurrency=8,
                          out=run / "steps.json")) == 0
    sel = json.loads((run / "steps.json").read_text())
    assert len(sel["steps"]) == 1 and sel["steps"][0]["prescreen"]["p_a"] == 1.0

    step = sel["steps"][0]["name"]
    case = wild_bench_cases(run / "steps.json")[0]
    units = candidates95.unit_order(case)
    # a ctxblame report blaming the rule line, a baseline blaming an unrelated line and the edit pair
    from oracle import carrier_chunks
    from ctxblame.blame import chunk_request
    chunks = chunk_request("openai", case.step.body)
    rule_id = carrier_chunks(chunks, rule)[0].id
    edit_pair = next(c.id for c in chunks if c.id.startswith("pair:call_1_x"))
    other = next(u for u in units if u.startswith("sys@") and u != rule_id and "." in u and not rule_id.startswith(u))
    rep = lambda ids, pre=(): {"causes": [{"members": [{"id": i} for i in ids]}],  # noqa: E731
                               "preconditions": [{"members": [{"id": i} for i in pre]}] if pre else []}
    reports = {"ctxblame": [{"case": step, "method": "ctxblame", "report": rep([rule_id], [edit_pair])}] * 2,
               "baselines": [{"case": step, "method": "lasso:q0.5:M256", "report": rep([other])}]}
    for name, rows in reports.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(rows))
    el = candidates95.build(sel["steps"][0], reports)
    assert list(el["elements"].values())[0] == f"id:{rule_id}" and el["kinds"]["e1"] == "both"
    assert f"id:{edit_pair}" in el["elements"].values() and f"id:{other}" in el["elements"].values()
    assert len(el["elements"]) <= 4
    (run / "elements.json").write_text(json.dumps({step: el}))

    targs = dict(n=12, cases=250, seed=0, limit=0, only=None, concurrency=32, parallel_cases=2, out=run,
                 forced=False, base_tables=None, forced_all=False, wild_steps=run / "steps.json",
                 wild_elements=run / "elements.json")
    assert asyncio.run(go(tables.main_async, **targs)) == 0
    t = json.loads(next((run / "tables").glob("*.json")).read_text())
    assert len(t["cells"]) == 2 ** len(el["elements"])
    roles = t["truth"]["roles"]
    by_id = {v[3:]: k for k, v in el["elements"].items()}
    assert roles[by_id[rule_id]] == "carrier" and roles[by_id[edit_pair]] == "precondition"
    assert roles[by_id[other]] == "neutral"
    # intent-level E: no forced table, even with a precondition set
    assert asyncio.run(go(tables.main_async, **{**targs, "forced": True, "base_tables": run / "tables"})) == 0
    assert not list((run / "forced").glob("*.json"))

    specs = [f"ctxblame={tmp_path}/ctxblame.json", f"baselines={tmp_path}/baselines.json"]
    with pytest.raises(SystemExit, match="intent-e-policy"):
        score95.main([str(run), "--reports", *specs])
    out = {}
    for pol in score95.POLICIES:
        assert score95.main([str(run), "--reports", *specs, "--intent-e-policy", pol,
                             "--json", str(tmp_path / f"{pol}.json")]) == 0
        out[pol] = json.loads((tmp_path / f"{pol}.json").read_text())
    c = out["precondition"]["scores"]["ctxblame"]
    assert c["all"]["f1"] == 1.0 and c["all"]["set_exact"] == 1.0 and c["all"]["precond"] == 1.0
    assert "family:intent_e" in c and "E:intent" in c
    b = out["precondition"]["scores"]["baselines:lasso:q0.5:M256"]["all"]
    assert b["f1"] == 0.0 and b["strict_precision"] == 0.0
    u = out["unidentified"]
    assert u["unidentified"] == 1 and u["scores"]["ctxblame"]["all"]["precond"] is None  # the edit pair is left out


def test_prescreen_quota_is_round_robin_over_tasks():
    mk = lambda t, f, i, d=True: {"name": f"{t}/{i}", "task": t, "family": f, "prescreen": {"decided": d}}  # noqa: E731
    steps = [mk("a1", "file_selection", i) for i in range(3)] + [mk("a2", "file_selection", 0)] + \
            [mk("b1", "intent_e", 0, False), mk("b2", "intent_e", 0)]
    got = [s["name"] for s in prescreen95.select(steps, 2)]
    assert got == ["a1/0", "a2/0", "b2/0"]


def test_wild_table_cases_carry_tool_level_and_only_steps_with_elements(steps_json, tmp_path):
    name = load_steps(steps_json)[0]["name"]
    (tmp_path / "el.json").write_text(json.dumps({name: {"elements": {"e1": "id:x"}, "kinds": {"e1": "found"}}}))
    tcs = wild_table_cases(steps_json, tmp_path / "el.json")
    assert [t.name for t in tcs] == [name] and tcs[0].meta["tool_level"] is False and tcs[0].elements == {"e1": "id:x"}
    (tmp_path / "none.json").write_text("{}")
    assert wild_table_cases(steps_json, tmp_path / "none.json") == []
