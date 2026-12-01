"""8.2: a small multi-task coding agent for wild traces (OpenAI Chat Completions).

Runs one task of ``tasks8.py`` on a fresh copy of its mini-repository, through whatever
``OPENAI_BASE_URL`` points at. Under ``ctxblame wrap`` that is the recording proxy, so
every request is captured wire-exact (auth headers stripped) and forwarded to the real
upstream (DeepSeek, or a local vLLM server):

    OPENAI_BASE_URL=https://api.deepseek.com/v1 uv run ctxblame wrap \\
        --trace experiments/phase8/results/traces/w82-deepseek/a1-discount__r0.jsonl -- \\
        uv run python experiments/phase8/agent8.py --task a1-discount --model deepseek-flash --paid-ok

What the agent sees is what a harness like Claude Code sends: a system prompt carrying the
repository's AGENTS.md, a task turn that starts with an injected ``<system-reminder>``
environment block, the Phase 6 tool schemas (bash, read_file, edit_file, list_dir), the
tool results, and harness ``<system-reminder>`` user turns after given tool rounds
(``Task.reminders``). Reasoning text is not carried over between turns.

Tools run for real in the Phase 1 sandbox (file tools confined to the workspace, one
allowlisted command, no shell, no API key in the environment). A repository's own test
entry points (``make check``, ``nox -s tests``, ``tox -e py312``, ``uv run ...``) run the
real test suite (``Task.aliases``); other targets fail as they would without the tool.

Spend: every paid call goes through ``ctxblame.pricing.Ledger`` (``--budget`` USD, default
1.40, about 10 RMB, shared by all tasks of a capture in ``--ledger``), checked before the
call at peak prices and charged after it with the billed usage. A paid upstream needs
``--paid-ok`` (the user's approval); ``--free`` is for a local server.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout

HERE = Path(__file__).parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "experiments" / "phase1"))
sys.path.insert(0, str(REPO / "experiments" / "phase3"))

from agent import Sandbox  # noqa: E402  (experiments/phase1)
from cases import _base_tools  # noqa: E402  (experiments/phase3: the Phase 6 tool schemas)
from ctxblame.formats import extract_usage  # noqa: E402
from ctxblame.pricing import BudgetExceeded, Ledger, Usage, cost  # noqa: E402

from tasks8 import SYSTEM, TASKS, Task  # noqa: E402

ENV_REMINDER = ("<system-reminder>\nEnvironment: working directory {cwd}; a git repository on branch main "
                "with a clean working tree; platform linux.\n</system-reminder>\n\n")


def virtual_cwd(task: Task) -> str:
    return f"/workspace/{task.id}"


def tools() -> list[dict]:
    return [{"type": "function", "function": t} for t in _base_tools()]


def materialize(task: Task, ws: Path) -> None:
    """The task's repository in ``ws`` (emptied first), committed so git status/diff work."""
    if ws.exists():
        shutil.rmtree(ws)
    ws.mkdir(parents=True)
    for rel, text in task.files.items():
        f = ws / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    if (ws / "scripts" / "test.sh").exists():
        (ws / "scripts" / "test.sh").chmod(0o755)
    if shutil.which("git"):
        g = ["git", "-c", "user.name=agent8", "-c", "user.email=agent8@example.invalid", "-c", "init.defaultBranch=main"]
        for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "initial import"]):
            subprocess.run(g + cmd, cwd=ws, capture_output=True, env={"PATH": "/usr/bin:/bin", "HOME": str(ws)})


class Sandbox8(Sandbox):
    """The Phase 1 sandbox plus the repository's own test entry points."""

    TOOLCHAIN = {"make", "nox", "tox", "hatch", "uv", "ruff", "mypy", "sh", "bash"}

    def __init__(self, ws: Path, task: Task) -> None:
        super().__init__(ws)
        self.task = task
        self.virtual = virtual_cwd(task)

    def run(self, name: str, args: dict) -> str:
        """The model sees ``/workspace/<task>``; paths and output are mapped to and from the real
        directory, so traces hold no local path and every repeat of a task has the same prefix."""
        real = str(self.ws)
        args = {k: v.replace(self.virtual, real) if isinstance(v, str) else v for k, v in args.items()}
        return super().run(name, args).replace(real, self.virtual)

    def t_bash(self, command: str, description: str = "") -> str:
        cmd = command.strip()
        for rx, action in self.task.aliases:
            if re.search(rx, cmd):
                if action == "strip":  # `uv run X` runs X
                    return self.t_bash(re.sub(rx, "", cmd, count=1), description)
                return "python -m pytest -q\n" + super().t_bash("python -m pytest -q")
        try:
            prog = shlex.split(cmd)[0] if cmd else ""
        except ValueError:
            prog = ""
        if prog.startswith("./") or prog.startswith("scripts/"):
            return f"error: `{prog}` is not available in this sandbox"
        if prog == "make":
            target = (shlex.split(cmd)[1:] or ["<default>"])[0]
            return f"make: *** No rule to make target '{target}'.  Stop.\n[exit code 2]"
        if prog in self.TOOLCHAIN:
            return f"bash: {prog}: command not found\n[exit code 127]"
        return super().t_bash(command, description)


async def chat(s: ClientSession, url: str, headers: dict, body: dict) -> dict:
    for attempt in range(5):
        async with s.post(url, json=body, headers=headers) as r:
            raw = await r.read()
            if r.status in (429, 500, 502, 503, 504) and attempt < 4:
                await asyncio.sleep(2 ** attempt)
                continue
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}: {raw[:400].decode('utf-8', 'replace')}")
            return json.loads(raw)
    raise RuntimeError("no reply")


def _call_args(tc: dict) -> dict:
    try:
        a = json.loads(tc["function"].get("arguments") or "{}")
    except json.JSONDecodeError:
        return {"_raw": tc["function"].get("arguments")}
    return a if isinstance(a, dict) else {"_raw": a}


async def run_task(task: Task, args) -> dict:
    base = (args.base_url or os.environ.get("OPENAI_BASE_URL") or "").rstrip("/")
    if not base:
        raise SystemExit("no --base-url and no OPENAI_BASE_URL (run under `ctxblame wrap`)")
    key = os.environ.get(args.api_key_env, "")
    if not args.free and not args.paid_ok:
        raise SystemExit("a paid upstream needs --paid-ok (explicit approval); use --free for a local server")
    if not args.free and not key:
        raise SystemExit(f"set {args.api_key_env}")
    price_model = args.price_model or args.model
    if not args.free:
        cost(price_model, Usage(), upstream="")  # unknown price -> KeyError before any call
    ledger = Ledger(args.ledger, args.budget)
    ws = Path(args.workspace or tempfile.mkdtemp(prefix=f"agent8-{task.id}-")).resolve()
    materialize(task, ws)
    box = Sandbox8(ws, task)
    messages: list[dict] = [
        {"role": "system", "content": SYSTEM.format(cwd=box.virtual, agents_md=task.files["AGENTS.md"].strip())},
        {"role": "user", "content": ENV_REMINDER.format(cwd=box.virtual) + task.prompt},
    ]
    headers = {"content-type": "application/json", **({"authorization": f"Bearer {key}"} if key else {})}
    extra = json.loads(args.extra_body) if args.extra_body else {}
    log: dict = {"task": task.id, "family": task.family, "model": args.model, "steps": []}
    rounds = 0
    reminders = dict(task.reminders)
    async with ClientSession(timeout=ClientTimeout(total=600)) as s:
        for step in range(1, args.max_steps + 1):
            body = {"model": args.model, "max_tokens": args.max_tokens, "messages": messages, "tools": tools(), **extra}
            if not args.free:
                est = cost(price_model, Usage(input_uncached=len(json.dumps(body)) // 3, output=args.max_tokens),
                           assume_peak=True)
                try:
                    ledger.check(est)
                except BudgetExceeded as e:
                    log["stopped"] = f"budget: {e}"
                    break
            resp = await chat(s, base + "/chat/completions", headers, body)
            if not args.free:
                ledger.add(f"agent8:{task.id}:{step}", price_model, extract_usage("openai", resp),
                           cost(price_model, extract_usage("openai", resp)))
            m = (resp.get("choices") or [{}])[0].get("message") or {}
            am: dict = {"role": "assistant", "content": m.get("content") or None}
            if m.get("tool_calls"):
                am["tool_calls"] = m["tool_calls"]
            messages.append(am)
            calls = m.get("tool_calls") or []
            log["steps"].append({"step": step, "calls": [[c["function"]["name"], _call_args(c)] for c in calls],
                                 "text": (m.get("content") or "")[:300]})
            if not calls:
                log["final"] = (m.get("content") or "")[:2000]
                break
            for c in calls:
                a = _call_args(c)
                out = "error: arguments were not valid JSON" if "_raw" in a else box.run(c["function"]["name"], a)
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": out})
            rounds += 1
            if rounds in reminders:
                messages.append({"role": "user", "content": reminders[rounds]})
        else:
            log["stopped"] = f"max steps ({args.max_steps})"
    log["fixed"] = _tests_pass(ws)
    log["spent_usd"] = round(ledger.total, 4)
    if not args.keep_workspace and not args.workspace:
        shutil.rmtree(ws, ignore_errors=True)
    return log


def _tests_pass(ws: Path) -> bool:
    return "[exit code 0]" in Sandbox(ws).t_bash("python -m pytest -q")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--task", required=True, choices=sorted(TASKS))
    ap.add_argument("--base-url", default=None, help="default: $OPENAI_BASE_URL (set by ctxblame wrap)")
    ap.add_argument("--model", default="deepseek-flash")
    ap.add_argument("--price-model", default=None, help="price-table key if --model is not one (pricing.py)")
    ap.add_argument("--api-key-env", default="DEEPSEEK_API_KEY")
    ap.add_argument("--free", action="store_true", help="a local server: no key, no spend")
    ap.add_argument("--paid-ok", action="store_true", help="the user approved paid calls for this capture")
    ap.add_argument("--budget", type=float, default=1.40, help="USD cap over the whole --ledger (default ~10 RMB)")
    ap.add_argument("--ledger", type=Path, default=REPO / ".ctxblame" / "phase8_spend.jsonl")
    ap.add_argument("--max-steps", type=int, default=16)
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--extra-body", default=None, metavar="JSON", help="merged into every request (sampling)")
    ap.add_argument("--workspace", default=None, help="default: a temporary directory, removed afterwards")
    ap.add_argument("--keep-workspace", action="store_true")
    ap.add_argument("--log", type=Path, default=None, help="write the episode summary (JSON) here")
    a = ap.parse_args(argv)
    log = asyncio.run(run_task(TASKS[a.task], a))
    if a.log:
        a.log.parent.mkdir(parents=True, exist_ok=True)
        a.log.write_text(json.dumps(log, indent=1))
    print(f"{a.task}: {len(log['steps'])} steps, fixed={log['fixed']}, spent ${log['spent_usd']:.4f}"
          + (f", stopped: {log['stopped']}" if log.get("stopped") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
