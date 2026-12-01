# ctxblame

"git blame" for LLM agent decisions: replay one recorded LLM request with
pieces of context removed and report which chunk caused the decision.
Works with any model: the evidence comes from replays, not from the model's
own explanation. Status: v0.2.2, validated on open models (see
[docs/WRITEUP.md](docs/WRITEUP.md)). v0.2.1 added correct chunking of Claude
Code–style traces and audits reported causes on fresh replays (family-wise
error ≤ α). v0.2.2 tells a rule that makes the agent act *and* picks what it
does from one that only makes it act, by replaying with the tool forced.

```sh
uvx ctxblame --help        # or: pip install ctxblame
```

![ctxblame demo: separating a precondition and isolating a 3-way redundant OR cause on a real coding-agent step](assets/demo.gif)

*Real v0.2.1 trace (`real/run1/step21`, Qwen3-14B on local vLLM): `ctxblame` separates the `edit_file` precondition, catches all 3 redundant `--tb=line` carriers that leave-one-out misses (`5/5 kept` alone), and certifies the bundle on 20 fresh replays (`p = 1.9e-6`, 91% KV-cache hit).*

The examples below use `uv run ctxblame` from a checkout; `uvx ctxblame` works the same.

Two wire formats are supported, which covers most models: Anthropic Messages
(`/v1/messages`) and OpenAI Chat Completions (`/chat/completions`).

## Record

The simplest way is to wrap the agent command:

```sh
uv run ctxblame wrap -- claude -p "fix the failing test"   # or any agent command
```

`wrap` starts two recording proxies on free local ports (Anthropic and OpenAI
format) and runs the command with `ANTHROPIC_BASE_URL` and `OPENAI_BASE_URL`
pointing at them. Base URLs you have already set become the upstreams, so an
agent pointed at DeepSeek or a local vLLM server keeps using it (or pass
`--anthropic-upstream` / `--openai-upstream`). The proxies stop when the
command exits, and `wrap` exits with the command's code. Only clients that
read these variables are captured; calls to other APIs (e.g. the OpenAI
Responses API) are forwarded but not recorded.

To run the proxy yourself on a fixed port:

```sh
# Anthropic format (Claude, or DeepSeek's Anthropic endpoint)
uv run ctxblame record --upstream https://api.deepseek.com/anthropic
ANTHROPIC_BASE_URL=http://127.0.0.1:8787 your-agent ...

# OpenAI format (OpenAI, DeepSeek, Qwen, OpenRouter, vLLM, Ollama, ...)
uv run ctxblame record --upstream https://api.deepseek.com
OPENAI_BASE_URL=http://127.0.0.1:8787 your-agent ...
```

The proxy appends every `POST /v1/messages` or `POST /chat/completions`
exchange to one JSON-lines trace (`traces/<time>-<id>.jsonl`, or `--trace
FILE`), numbered in send order: the request body, and either the response
body or (for streams) every raw SSE event plus the reassembled message. Auth
headers are forwarded but never written to disk. `traces/` is git-ignored
because it holds your prompts.

```sh
uv run ctxblame steps traces/<trace>.jsonl          # one line per LLM call and its decision
```

## Replay

```sh
export DEEPSEEK_API_KEY=...        # or ANTHROPIC_API_KEY / OPENAI_API_KEY; see --api-key-env
uv run ctxblame replay traces/<trace>.jsonl --step 14 -n 10
```

Re-sends the recorded request unchanged N times (no tool is executed) and
reports how often the same decision comes back, with a 95% interval. "Same
decision" defaults to `--match intent`: what the call does, whichever tool
does it (`Read src/a.py` and `Bash cat src/a.py` are both `read src/a.py`).
`--match exact|args|name` and `--key-arg` are stricter or looser.
Every call is priced and logged to `.ctxblame/spend.jsonl`; `--budget`
(default $5) is a hard cap across runs.

## Ablation

```sh
uv run ctxblame replay T.jsonl --step 14 --list-units          # what can be removed
uv run ctxblame replay T.jsonl --step 14 -n 20 --remove pair:toolu_12
uv run ctxblame replay T.jsonl --step 14 -n 20 --remove-text "We use pnpm in this repo."
uv run ctxblame replay T.jsonl --step 14 -n 10 --remove-random 45 --seed 1 --protect "<the user's task>"
```

Removing a tool call always removes its result too (and the reverse), empty
messages are dropped and same-role neighbours merged, so the ablated request
stays valid. `--key-arg 'command~\bpnpm\b'` makes "same decision" mean "the
command matches this regex" instead of exact arguments. `--any-call` counts a reply as the same
decision when any of its parallel tool calls matches. `thinking:msg[i]`
removes one turn's reasoning (its calls get fresh ids, so a provider that
keeps reasoning server-side cannot restore it).

## Blame

```sh
uv run ctxblame why traces/<trace>.jsonl --step 14

# Conditional / contrastive blame (auto-enabled with --key-arg; --given none to disable)
uv run ctxblame why traces/<trace>.jsonl --step 5 --key-arg 'command~^python -m pytest'

# Run against a local or Google Colab vLLM/Ollama server at $0 API cost
uv run ctxblame why traces/<trace>.jsonl --step 5 --key-arg 'command~^python -m pytest' \
    --base-url http://127.0.0.1:8000/v1 --model Qwen/Qwen3-8B --max-tokens 2048 --no-thinking-param --free
```

```
Decision:  Bash({"command~\\bpnpm\\b": true})
Baseline:  10/10 replays (stable)
Given:     Bash (10/10 baseline; P(decision | given) = 10/10)
Chunks:    8 (3 tool desc, 1 system, 1 user, 2 assistant, 1 tool call)
Everything but the task removed: 0/10 (given 10/10)  -> the decision comes from the context

Cause 1 (removing it flips the decision: 1/20 (given 20/20)):
  - turn 0 user message sentence 3: 'We use pnpm in this repo, never npm or yarn.'
  controls (random same-size removals): 5/5 (given 5/5), 5/5 (given 5/5)

Tests: 16, replays: 160, cost $0.07
```

How it works:

1. **Baseline & Conditioning (`--given`).** Replay the step unchanged. If no
   decision comes back reliably it stops ("coin flip"); if the recorded call is
   unusual it explains the usual one instead. When `--key-arg` or `--given` is
   set, blame conditions on the coarser action family `E` (e.g. `run pytest` or
   tool `Bash`) and scores `P(decision | E)` separately from `P(E)`.
2. **Chunks & KV-Cache Tiers.** System-prompt paragraphs, earlier user and
   assistant text, each tool call with its result, each turn's reasoning, and
   tool descriptions are partitioned from prefix to suffix (`Tool Schemas →
   System Prompt → Early History → Tail History`). The task (the latest user
   message with text) is never removed.
3. **Suffix-First Stratified Search & Precondition Isolation.** Instead of
   mutating byte `0` upfront, search widens from tail history toward prefix
   tiers to preserve KV prompt-cache hits. If removing a subset collapses
   `P(E)` (e.g. removing an earlier `edit_file` makes the agent stop running
   tests altogether), that workflow precondition is isolated, reported under
   `Preconditions`, and auto-protected while choice search continues on
   `P(decision | E)`.
4. **Hitchhiker Pruning & Refinement.** Multi-member bundles are verified via a
   leave-one-in restoration check (`C \ {c_i}`): holding all other carriers
   removed must prove each `c_i` alone restores the decision (pruning noisy
   hitchhikers and distinguishing single necessary `AND` chunks from minimal
   `OR` hitting sets). Each surviving member is refined to the lines that
   matter.
5. **Check.** Each finding is compared with random removals of the same size.
   Findings that random removals reproduce too are reported as *context the
   decision needs (not specific)*, not as causes.
6. **Audit.** The search decides *what* to report; fresh replays it never saw
   decide *whether* to report it. For each finding: `--audit-n` (default 20) new
   replays of the removal, plus 20 of each leave-one-in restore, are tested with
   exact one-sided binomial tests (intersection-union inside a bundle). Holm's
   correction across findings then holds the family-wise error at `--alpha`
   (default 0.05). Findings that fail are listed as `uncertified`.
   `--audit-n 0` turns the audit off (the v0.2 behaviour).
7. **Forced action (v0.2.2).** When E is a tool (`--given bash`), a
   precondition is also replayed with that tool forced by `tool_choice`. The
   choice rate there is compared with the equally forced baseline, never with
   the unforced one. If removing the precondition still changes the choice, it
   is reported as *triggers and steers*: it makes the agent act and also picks
   what it does. It is then listed as a cause "with E forced" and audited like
   any finding. `coupled` bundle members get the same forced test of whether
   they restore the choice. The report also says what the forced replies did
   instead (`instead: run git status 12`), so a line that decides *what to do
   next* can be told from one that decides *how* (`instead: run flake8`). With
   an intent-level E, or Anthropic extended thinking, E cannot be forced and the
   report says so. `--no-force` gives the v0.2.1 behaviour. On the Phase 6 suite
   this raises F1 on such cases by 9–10 points (Qwen3-14B, Llama-3.1-8B).

If whether the agent acts at all depends on context spread over many chunks
(every precondition found reveals another), the search keeps a minimal set
that keeps it acting (*diffuse context*), then keeps searching for what
decides the choice. Context a harness injects into user turns
(`<system-reminder>`, `<environment_details>`, `<context>`) is removable like
any other chunk; only the user's own text is protected. Anthropic
`cache_control` breakpoints are moved to the unchanged prefix of each ablated
request.

Each test replays in batches of 5 until the rate is clearly above or below
half the baseline rate (a flip needs at least 10 replays). By default a reply
counts as the same decision when *any* of its parallel calls matches
(`--first-call` to compare only the first). Removing reasoning gives those
calls fresh ids; a provider that then demands the reasoning makes it
"not removable", and the report says so. `--budget` caps the spend, `--free`
(or any unknown model on `localhost`/`127.0.0.1`) runs at `$0`, and the full
log of tests plus `cache_stats` is saved as JSON in `runs/`.

### Random design (`--design random`, unreleased, the v0.3 engine)

```sh
uv run ctxblame why traces/<id>.jsonl --step 14 --design random   # 256 replays + baseline
```

Instead of searching, `ctxblame` replays 256 copies of the request, each with every
line (and every tool-call pair) removed with probability 1/2. When E is a tool, 3/4 of
them force it with `tool_choice` (these measure the choice), and the rest do not
(these measure preconditions). Half of the rows rank the units by Lasso. On the other
half, each of the top 4 per question gets a Fisher exact test, comparing rows that
removed it with rows that kept it, and Holm runs over all of them. Every reported unit
comes with its held-out effect (`A in 5/40 rows with it removed vs 80/85 kept`) and a
family-wise error guarantee. A unit is a cause when removing it lowers the decision's
rate *on average*, so each member of a redundant bundle is listed on its own.

On the AgentBlame-Bench replays it scores within 2.5 points of F1 of the best
steelmanned baseline (within 1 point with `--forced-share 1`), and 9–16 points above
the adaptive search, at a lower spend (Phase 7.3).
`--forced-share 1` spends every row on the choice, `--top-k` and `--design-rows` set
the size, and `--rank banzhaf` switches the estimator. The default stays `adaptive`
until the end-to-end GPU check.

## Run at $0 on Google Colab (vLLM)

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/kekeandzeyu/ctxblame/blob/main/notebooks/colab_vllm.ipynb)

Open [notebooks/colab_vllm.ipynb](notebooks/colab_vllm.ipynb) on a Colab **L4**
or **A100** GPU to serve an open tool-calling model (`Qwen/Qwen3-8B` or
`Qwen3-14B`) via `vLLM --enable-prefix-caching` and run `ctxblame why` or the
Phase 3 attribution benchmark at **$0 API cost**.

## Experiments & Benchmarks

- **Phase 0** ([experiments/phase0](experiments/phase0/README.md)): five
  planted-cause scenarios, both wire formats, two DeepSeek models.
- **Phase 1** ([experiments/phase1](experiments/phase1/README.md)): planted
  causes in real agent traces with thinking on. Causes are usually redundant,
  the agent's own history takes over later in a run, and DeepSeek restores
  removed reasoning server-side unless the call ids change.
- **Phase 2** ([experiments/phase2/results/results.md](experiments/phase2/results/results.md)):
  end-to-end validation of the original `ddmin` engine, exposing precondition
  confounding (`step5`/`step7`), hitchhikers, and byte-0 cache invalidation.
- **Phase 3–4** ([experiments/phase3/RESULTS.md](experiments/phase3/RESULTS.md)):
  attribution benchmark on open models at $0 (Qwen3-8B, Qwen3-14B-FP8 with
  thinking off and on, Llama-3.1-8B; vLLM, 3 seeds, oracle-validated cases): generated cases (8 tool conventions
  × 5 carrier places, redundancy, preconditions, negatives), ~35k-char
  prompts, and 15 real recorded agent runs. ctxblame against
  `--given none`, ContextCite, leave-one-out and self-explanation:

  | F1 | Qwen3-8B gen | Qwen3-14B gen | Qwen3-14B gen, thinking on | Llama-3.1-8B gen | Qwen3-14B real traces | Qwen3-14B long prompts |
  |---|---:|---:|---:|---:|---:|---:|
  | **ctxblame** | **94%** | **95%** | **95%** | **85%** | **92%** | **95%** |
  | ctxblame `--given none` | 79% | 76% | 81% | 77% | 60% | – |
  | ContextCite | 71% | 84% | 83% | 84% | 29% | – |
  | self-explanation | 73% | 60% | 80% | 67% | 46% | – |
  | leave-one-out | 34% | 39% | 34% | 36% | 0% | – |

  On the noisier Llama-3.1-8B, ctxblame ties ContextCite on F1 but is still
  the only method that separates preconditions and gets negatives right.
  On long requests the suffix-first search needs 27% fewer replays and 34–38%
  less uncached input than a flat search; on short ones it saves nothing.
  ```sh
  uv run python experiments/phase3/benchmark.py --dry-run   # offline check ($0)
  ```
- **Phase 6** ([experiments/phase6](experiments/phase6/README.md)): truth
  independent of any method. Every removal of a case's planted elements is replayed
  50 times (250 cases × 2 models, no case dropped).
- **Phase 7** ([experiments/phase7](experiments/phase7/README.md)): steelmanned
  baselines at matched replay budgets. **A random-removal design with a standard
  estimator beats ctxblame's adaptive search**: Lasso at 256 replays scores 95% / 89%
  F1 (Qwen3-14B / Llama-3.1-8B) against ctxblame's 85% / 70% at 320–370 replays.
  ctxblame's edge on negatives turned out to be its 10-replay decision check, which
  any method can use (7.1b).
- **AgentBlame-Bench v1** ([bench/](bench/README.md)): the Phase 6 cases, truth
  and reference results as a release, with a standard-library scorer, a datasheet
  and Croissant metadata. [Leaderboard](bench/LEADERBOARD.md).

## Related Work & Limitations

### How `ctxblame` differs from prior work
- **Logprob-based context attribution ([ContextCite](https://arxiv.org/abs/2409.00729)):** Fits a sparse linear surrogate over random context ablations using token log-probabilities. That works well for single-turn text generation on open-logprob endpoints, whereas `ctxblame` targets **discrete black-box tool decisions** (`/v1/messages` and closed thinking models expose no input/output logprobs), handles **redundant `OR`-carriers** (where single-chunk leave-one-out effects are ~0 because `AGENTS.md`, tool schemas, and earlier turns back each other up), and separates **workflow preconditions from choice carriers** (`--given`). In the Phase 3 benchmark a simple ContextCite (whole tool call scored, fixed selection threshold) blamed workflow preconditions as causes, never answered "nothing in the context", and dropped to 29% F1 on real agent traces (ctxblame: 92%). Steelmanned in Phase 7 (contrastive scoring given the action, a permutation null, ctxblame's decision check), it reaches 86–90% F1 at 256 prefills on AgentBlame-Bench, above ctxblame's 70–85%, and separates preconditions better; random-removal designs with a Lasso or Banzhaf estimator do better still.
- **Trajectory-level auditing (Counterfactual Trace Auditing, LangSmith / Braintrust playgrounds):** Whole-run audits re-execute entire multi-step sessions with or without a skill, while UI playgrounds rely on manual prompt editing. `ctxblame` automates exact **single-step request blame** with statistical stopping rules and KV-cache-aware search.

### Scope & practical limits
- **An MRI for stubborn bugs, not an every-turn linter:** Isolating minimal causes takes ~200 replays per blamed step on short requests and ~300–550 on long agent traces (`$0` on local/Colab `vLLM`, `~$0.05–$0.10` on DeepSeek/Flash with prefix caching, but up to several dollars and 1–2 minutes on 60k+ token frontier models). Run it on the specific turn where an agent went off the rails.
- **Upfront proxy capture (until `v0.3` log import):** `ctxblame` currently requires recording traffic through `ctxblame wrap` or `ctxblame record` before the failure happens; retroactive import from existing local CLI transcripts is scheduled next (`v0.3`).
- **High-entropy / coin-flip turns:** If the unablated step already splits ~50/50 across decisions on replay, there is no stable decision for context ablation to explain (`ctxblame` detects this on baseline replay and stops early).

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) for the audit, the theory plan and the exit gate of each phase:

- **Phase 5, engine correctness:** split `<system-reminder>` blocks inside user turns into removable chunks, keep searching past diffuse preconditions, audit every reported cause on fresh replays (intersection-union + Holm), pin Anthropic `cache_control` breakpoints.
- **Phase 6, ground truth independent of the method:** exhaustive $2^m$ removal tables per case (no oracle dropping), neutral probe lines, matched `tool_choice` interventions for rules that both trigger and steer the action. *Done:* 250 cases × 2 models. ctxblame scores 95% / 85% F1 on the cases `v0.2`'s oracle kept and 71% / 44% on the ones it dropped (Qwen3-14B / Llama-3.1-8B). With the action forced (6.4, v0.2.2), F1 on rules that trigger and steer rises from 53% to 62% (Qwen) and from 46% to 56% (Llama).
- **Phase 7, steelmanned baselines & `v0.3` design:** *7.1–7.3 done offline.* Non-adaptive random-removal designs beat the adaptive search on marginal `Element-F1` (`7.1`–`7.2`), while 1D linear estimators fail to separate Boolean `AND` from `OR` minimal sets (`7.4`). `ctxblame why --design random` (`7.3`) certifies top units on held-out rows within 1–2.5 F1 points of the best checked baseline; next is `7.4` Boolean bundle partitioning and the end-to-end GPU confirmation.
- **Phase 9, AgentBlame-Bench:** `v1.1` in [bench/](bench/README.md) adds per-case truth stability. Next (`v1.2`, budget-capped): dual-level scoring (`Element-F1` + `Set-Exact` / `Fix-Rate` + `unplanted`), complete `250/250` `ContextCite` coverage, a 3rd model family at `N = 25`, and `25–30` real wild steps with measured truth (`9.5`), ahead of an **arXiv** preprint and **COLM / NeurIPS D&B** submission.
- **Phase 8, external validity:** `ctxblame wrap` (*done*), `25–30` multi-decision wild steps (`file selection`, `intent-level E`, `convention`), and one approved `$6–$8` closed-API cache & attribution slice (`--budget 7.0`). `ctxblame import` and `verify` follow in `v0.3`.

## Tests

```sh
uv run pytest
```
