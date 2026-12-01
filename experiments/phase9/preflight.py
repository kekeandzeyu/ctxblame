"""Preflight for a newly served model (9.4, $0 on vLLM): does the serving stack do what the
runs need, before an hour of GPU time goes into them?

Against the server at ``--base-url``, on a few Phase 6 cases (multi-turn tool histories):

  models      the server serves ``--model``
  auto        unforced replays return parsed tool calls (the tool parser and the chat
              template read the model's call format) in at least ``--min-call-rate`` of them
  forced      every replay with ``tool_choice`` naming the case's E tool returns a call to
              that tool with JSON arguments (6.4 forced tables, ``fq0.5`` designs, ctxblame's
              forced tests all depend on it)
  ids         the replies' tool call ids, and a history whose ids are not 9 alphanumeric
              characters (``call_1000_1``, ContextCite's ``call_cc``) is accepted
  tokenize    ``/tokenize`` renders the chat template with a reply turn, and
              ``/v1/completions`` returns prompt log-probabilities (ContextCite)

Prints one JSON object; exits 1 if any check fails. Nothing is written to results/.

    python experiments/phase9/preflight.py --base-url http://127.0.0.1:8000/v1 --model Mistral-Nemo-12B \\
        --no-thinking-param --extra-body '{"temperature": 0.3}'
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "phase6"))
sys.path.insert(0, str(HERE.parent / "phase3"))

from ctxblame.blame import force_tool_choice  # noqa: E402
from ctxblame.formats import extract_decision  # noqa: E402
from ctxblame.replay import parse_extra_body, with_model_override  # noqa: E402

from cases6 import phase6_cases  # noqa: E402

# a plain case, a gated one (precondition pair) and a longer history
PROBE_CASES = ("p6/0-1000/tox/doc", "p6/0-1040/tox/system+pre")


def _root(base: str) -> str:
    return base[:-3] if base.endswith("/v1") else base


async def _post(s: ClientSession, url: str, body: dict) -> tuple[int, dict | str]:
    async with s.post(url, json=body) as r:
        raw = await r.read()
        try:
            return r.status, json.loads(raw)
        except json.JSONDecodeError:
            return r.status, raw[:300].decode("utf-8", "replace")


async def run(args) -> dict:
    base = args.base_url.rstrip("/")
    cases = {tc.name: tc for tc in phase6_cases(250, 0)}
    probes = [cases[n] for n in args.cases if n in cases]
    out: dict = {"model": args.model, "checks": {}}
    async with ClientSession(timeout=ClientTimeout(total=300)) as s:
        async with s.get(base + "/models") as r:
            models = [m["id"] for m in (await r.json()).get("data", [])] if r.status == 200 else []
        out["checks"]["models"] = {"ok": args.model in models, "served": models}
        try:
            async with s.get(_root(base) + "/version") as r:
                out["vllm"] = (await r.json()).get("version") if r.status == 200 else None
        except Exception:  # noqa: BLE001 - provenance only
            out["vllm"] = None

        auto_calls = auto_n = forced_ok = forced_n = 0
        ids: list[str] = []
        errors: list[str] = []
        for tc in probes:
            step = with_model_override(tc.case.step, args.model, args.max_tokens, args.no_thinking_param,
                                       args.extra_body)
            tool = "bash"
            reqs = [(False, step.body)] * args.n + [(True, force_tool_choice("openai", step.body, tool))] * args.n
            res = await asyncio.gather(*(_post(s, base + "/chat/completions", b) for _, b in reqs))
            for (forced, _), (status, resp) in zip(reqs, res):
                if status != 200 or not isinstance(resp, dict):
                    errors.append(f"{tc.name} {'forced' if forced else 'auto'} HTTP {status}: {str(resp)[:200]}")
                    continue
                calls = extract_decision("openai", resp).calls
                ids += [c.get("id", "") for c in (resp["choices"][0]["message"].get("tool_calls") or [])]
                if forced:
                    forced_n += 1
                    forced_ok += bool(calls) and calls[0].name == tool and isinstance(calls[0].args, dict) \
                        and "command" in calls[0].args
                else:
                    auto_n += 1
                    auto_calls += bool(calls)
        rate = auto_calls / auto_n if auto_n else 0.0
        out["checks"]["auto"] = {"ok": auto_n > 0 and rate >= args.min_call_rate, "tool_call_rate": rate,
                                 "n": auto_n}
        out["checks"]["forced"] = {"ok": forced_n > 0 and forced_ok == forced_n, "bash_calls": forced_ok,
                                   "n": forced_n}
        out["checks"]["ids"] = {"ok": not errors, "reply_ids": sorted(set(ids))[:6], "errors": errors[:5]}

        body = with_model_override(probes[0].case.step, args.model, None, args.no_thinking_param,
                                   args.extra_body).body
        reply = {"role": "assistant", "content": "", "tool_calls": [{"id": "call_cc", "type": "function", "function": {
            "name": "bash", "arguments": json.dumps({"command": "tox -e py312"})}}]}
        tk = {"model": args.model, "messages": body["messages"] + [reply], "tools": body["tools"],
              "add_generation_prompt": False, "add_special_tokens": False}
        if args.extra_body.get("chat_template_kwargs"):
            tk["chat_template_kwargs"] = args.extra_body["chat_template_kwargs"]
        st, toks = await _post(s, _root(base) + "/tokenize", tk)
        tok_ok = st == 200 and isinstance(toks, dict) and bool(toks.get("tokens"))
        lp_ok = False
        if tok_ok:
            st2, lp = await _post(s, base + "/completions", {"model": args.model, "prompt": toks["tokens"][-64:],
                                                              "max_tokens": 1, "prompt_logprobs": 0, "temperature": 0})
            lp_ok = st2 == 200 and isinstance(lp, dict) and bool(lp["choices"][0].get("prompt_logprobs"))
        out["checks"]["tokenize"] = {"ok": tok_ok and lp_ok, "tokens": len(toks.get("tokens", [])) if tok_ok else 0,
                                     "prompt_logprobs": lp_ok, "error": None if tok_ok else str(toks)[:200]}
    out["ok"] = all(c["ok"] for c in out["checks"].values())
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--model", required=True)
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--no-thinking-param", action="store_true")
    ap.add_argument("--extra-body", type=parse_extra_body, default={})
    ap.add_argument("--free", action="store_true", help="accepted for symmetry with the other scripts (no spend here)")
    ap.add_argument("--cases", nargs="+", default=list(PROBE_CASES))
    ap.add_argument("-n", type=int, default=4, help="replays per case and mode")
    ap.add_argument("--min-call-rate", type=float, default=0.5)
    a = ap.parse_args(argv)
    out = asyncio.run(run(a))
    print(json.dumps(out, indent=1))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
