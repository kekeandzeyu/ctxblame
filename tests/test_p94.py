"""9.4 prep, offline: ContextCite resume into a fresh dir, the merge that keeps every other
row, the decision-checked rows, the Mistral-Nemo tool template, the preflight probe, and
the batch driver's plan."""

import asyncio
import json
import os
import re
import subprocess
import sys
import zlib
from argparse import Namespace
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

ROOT = Path(__file__).parents[1]
for p in ("experiments/phase9", "experiments/phase7", "experiments/phase6", "experiments/phase3"):
    sys.path.insert(0, str(ROOT / p))

import baselines  # noqa: E402
import merge_cc  # noqa: E402
import preflight  # noqa: E402
from cases6 import phase6_cases  # noqa: E402
from checked import checked  # noqa: E402
from estimate import _one, case_reports  # noqa: E402
from test_phase7 import FakeModel, _case  # noqa: E402

from ctxblame.pricing import Ledger  # noqa: E402
from ctxblame.replay import Replayer  # noqa: E402

LOST = {"error": "ServerDisconnectedError: Server disconnected"}


def _args(base: str, **kw) -> Namespace:
    a = dict(base_url=base, model=None, max_tokens=256, no_thinking_param=True, extra_body={}, free=True,
             designs=["fq0.5", "q0.5"], m=48, base=10, cc_masks=32, cc_concurrency=8, self_explain=True,
             cases=250, case_seed=0, seed=0, only=None, limit=0, parallel_cases=2, concurrency=16, budget=1.0,
             tables=None, wild_steps=None, resume_cc_from=None)
    a.update(kw)
    return Namespace(**a)


def _source_run(tmp: Path):
    """A finished 'p71' seed dir: case A lost ContextCite, case B (a copy under another name) kept it."""
    tc = _case()
    fake = FakeModel(tc)

    async def collect():
        async with TestServer(fake.app()) as srv:
            base = str(srv.make_url("/v1"))
            rp = Replayer("openai", base + "/chat/completions", {}, Ledger(tmp / "l.jsonl", 1.0), base, 0.0, 16,
                          free=True)
            return await baselines.one_case(tc, _args(base), rp, 0)

    full = json.loads(json.dumps(asyncio.run(collect()), default=str))
    src = tmp / "p71-x" / "seed0"
    (src / "raw").mkdir(parents=True)
    a = {**full, "contextcite": LOST}
    b = {**full, "case": "p6/other/copy"}
    (src / "raw" / baselines._fname(tc.name)).write_text(json.dumps(a))
    (src / "raw" / "p6__other__copy.json").write_text(json.dumps(b))
    rows = [{"case": r["case"], "method": m, "report": rep} for r in (a, b)
            for m, rep in case_reports(r, seed=zlib.crc32(r["case"].encode()))]  # as estimate._one
    (src / "benchmark.json").write_text(json.dumps(rows))
    return tc, fake, full, src


def test_resume_cc_fills_only_the_lost_case_and_merge_keeps_every_other_row(tmp_path):
    tc, fake, full, src = _source_run(tmp_path)
    before = {p.name: p.read_bytes() for p in (src / "raw").glob("*.json")}
    out = tmp_path / "p94cc-x" / "seed0"

    async def resume(**kw):
        async with TestServer(fake.app()) as srv:
            return await baselines.main_async(_args(str(srv.make_url("/v1")), resume_cc_from=src, out=out, **kw))

    assert asyncio.run(resume(seed=1)) == 2  # other masks than the source run drew: refused
    assert asyncio.run(baselines.main_async(_args("http://x/v1", resume_cc_from=src, out=src))) == 2
    assert asyncio.run(resume()) == 0
    assert {p.name: p.read_bytes() for p in (src / "raw").glob("*.json")} == before  # source untouched
    assert (out / "raw" / "p6__other__copy.json").read_bytes() == before["p6__other__copy.json"]  # byte copy
    filled = json.loads((out / "raw" / baselines._fname(tc.name)).read_text())
    assert filled["contextcite"]["rows"] == full["contextcite"]["rows"]  # the masks the source would have drawn
    assert filled["contextcite_resumed"]["previous"] == LOST
    assert {k: v for k, v in filled.items() if not k.startswith("contextcite")} == \
        {k: v for k, v in full.items() if not k.startswith("contextcite")}
    man = json.loads((out.parent / "seed0" / "resume_cc.json").read_text())
    assert man["filled"] == [tc.name] and man["still_missing"] == []
    chats = fake.chats
    assert asyncio.run(resume()) == 0 and fake.chats == chats  # rerun: nothing left to do

    chk = tmp_path / "p94ccb-x" / "seed0"
    assert merge_cc.main(["--source", str(src), "--run", str(out), "--checked", str(chk), "--verify", "1"]) == 0
    src_rows = json.loads((src / "benchmark.json").read_text())
    rows = json.loads((out / "benchmark.json").read_text())
    key = lambda r: (r["case"], r["method"])  # noqa: E731
    new = {key(r): r["report"] for r in rows}
    assert all(new[key(r)] == r["report"] for r in src_rows if not r["method"].startswith("cc:"))
    want = {(tc.name, m): rep for m, rep in json.loads(json.dumps(case_reports(full, seed=zlib.crc32(tc.name.encode()))))
            if m.startswith("cc:")}
    assert want and all(new[k] == v for k, v in want.items())  # as if the source run had not lost it
    assert len(rows) == len(src_rows) + len(want)
    assert len(json.loads((chk / "benchmark.json").read_text())) == len(rows)


def test_estimate_budgets_and_checked_rows_match_p71b(tmp_path):
    raw = sorted((ROOT / "experiments/phase7/results/p71-qwen3-14b/seed0/raw").glob("*.json"))[:3]
    rows = _one(str(raw[0]), budgets=(64, 128))
    assert {re.search(r"M(\d+)$", r["method"]).group(1) for r in rows if "M" in r["method"]} == {"64", "128"}
    p71 = json.loads((ROOT / "experiments/phase7/results/p71-qwen3-14b/seed0/benchmark.json").read_text())
    p71b = json.loads((ROOT / "experiments/phase7/results/p71b-qwen3-14b/seed0/benchmark.json").read_text())
    raws = {json.loads(p.read_text())["case"]: json.loads(p.read_text()) for p in raw}
    mine = [r for r in p71 if r["case"] in raws]
    assert checked(mine, raws) == [r for r in p71b if r["case"] in raws]


# ------------------------------------------------------------------ Mistral-Nemo template

TEMPLATE = ROOT / "experiments/phase9/mistral_nemo_tool_template.jinja"


def _render():
    jinja2 = pytest.importorskip("jinja2")
    import jinja2.ext
    from jinja2.sandbox import ImmutableSandboxedEnvironment
    env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True, extensions=[jinja2.ext.loopcontrols])
    env.filters["tojson"] = lambda x, **k: json.dumps(x, ensure_ascii=False)  # as transformers

    def boom(msg):
        raise jinja2.exceptions.TemplateError(msg)
    env.globals["raise_exception"] = boom
    t = env.from_string(TEMPLATE.read_text())

    def render(body: dict) -> str:  # vLLM passes tool call arguments as dicts (_postprocess_messages)
        msgs = json.loads(json.dumps(body["messages"]))
        for m in msgs:
            for tc in m.get("tool_calls") or []:
                tc["function"]["arguments"] = json.loads(tc["function"]["arguments"])
        return t.render(messages=msgs, tools=body.get("tools"), bos_token="<s>", eos_token="</s>",
                        add_generation_prompt=True)
    return render


def test_mistral_template_renders_every_case_with_9_char_ids():
    from ctxblame.blame import apply_chunks, chunk_request
    render = _render()
    for tc in phase6_cases(250, 0):
        body = tc.case.step.body
        for b in [body] + [apply_chunks("openai", body, [c]) for c in chunk_request("openai", body)[:3]]:
            s = render(b)
            calls, res = re.findall(r'"id": "([^"]*)"', s), re.findall(r'"call_id": "([^"]*)"', s)
            assert all(re.fullmatch(r"[A-Za-z0-9]{9}", i) for i in calls + res)
            assert sorted(calls) == sorted(res) and len(set(calls)) == len(calls)
            assert s.count("[AVAILABLE_TOOLS]") == 1 and s.startswith("<s>")
    body = phase6_cases(250, 0)[0].case.step.body
    reply = {"role": "assistant", "content": None, "tool_calls": [{"id": "call_cc", "type": "function", "function": {
        "name": "bash", "arguments": json.dumps({"command": "tox -e py312"})}}]}
    msgs = body["messages"] + [{"role": "user", "content": "<system-reminder>x</system-reminder>"}, reply]
    s = render({"messages": msgs, "tools": body["tools"]})  # a user turn after tool results: no exception
    assert '"id": "000callcc"' in s and "call10001" in s
    assert s.index("[AVAILABLE_TOOLS]") < s.index("<system-reminder>x")  # tools and system before the last user turn
    assert s.index("You are a careful coding agent") > s.index("[TOOL_RESULTS]")


# ------------------------------------------------------------------ preflight

def _preflight_app(fake: FakeModel, honour_tool_choice: bool = True) -> web.Application:
    app = fake.app()

    async def models(request):
        return web.json_response({"data": [{"id": "M"}]})

    async def version(request):
        return web.json_response({"version": "0.34.0"})

    @web.middleware
    async def ignore_tool_choice(request, handler):  # a server that answers forced replays in text
        if request.path == "/v1/chat/completions" and "tool_choice" in await request.json():
            return FakeModel._reply({"content": "I would rather not."})
        return await handler(request)

    if not honour_tool_choice:
        app.middlewares.append(ignore_tool_choice)
    app.router.add_get("/v1/models", models)
    app.router.add_get("/version", version)
    return app


@pytest.mark.parametrize("honour", [True, False])
def test_preflight_passes_on_a_working_server_and_fails_when_tool_choice_is_ignored(honour):
    fake = FakeModel(_case())

    async def go():
        async with TestServer(_preflight_app(fake, honour)) as srv:
            a = Namespace(base_url=str(srv.make_url("/v1")), model="M", max_tokens=256, no_thinking_param=True,
                          extra_body={}, cases=[_case().name], n=3, min_call_rate=0.5)
            return await preflight.run(a)

    out = asyncio.run(go())
    assert out["vllm"] == "0.34.0" and out["checks"]["models"]["ok"] and out["checks"]["tokenize"]["ok"]
    assert out["checks"]["auto"]["tool_call_rate"] == 1.0
    assert out["checks"]["forced"]["ok"] is honour and out["ok"] is honour


# ------------------------------------------------------------------ the batch driver

def test_batch_plan_lists_every_stage_and_scales_with_seeds(tmp_path):
    env = {**os.environ, "PLAN": "1", "LOGS": str(tmp_path), "STEPS": str(tmp_path / "none.json")}
    full = subprocess.run(["bash", str(ROOT / "experiments/phase9/run_gpu_batch.sh")], env=env, capture_output=True,
                          text=True, check=True).stdout
    for st in ("cc-qwen", "cc-llama", "p73-qwen", "p73-llama", "p94-mistral", "p95-qwen"):
        assert re.search(rf"^{st}\s+(todo|done|nosteps)", full, re.M), st
    one = subprocess.run(["bash", str(ROOT / "experiments/phase9/run_gpu_batch.sh")],
                         env={**env, "P73_SEEDS": "0", "P94_SEEDS": "0", "P95_SEEDS": "0"},
                         capture_output=True, text=True, check=True).stdout
    hours = lambda s: float(re.search(r"still to run: ([\d.]+)", s).group(1))  # noqa: E731
    assert hours(one) < hours(full)
    for sh in ("phase9/run_gpu_batch.sh", "phase9/run_p94.sh", "phase7/run_cc_resume.sh", "phase8/run_p95.sh",
               "phase8/capture8.sh", "phase3/vm_status.sh"):
        subprocess.run(["bash", "-n", str(ROOT / "experiments" / sh)], check=True)
