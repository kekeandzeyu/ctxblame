#!/usr/bin/env bash
# 8.2: capture wild traces, run locally (not on the GPU box). Every task of tasks8.py,
# REPEATS times, each run of agent8.py wrapped by `ctxblame wrap` into its own trace.
# A trace that exists is skipped, so a capture can be resumed.
#
# PAID (needs the user's approval): DeepSeek through its OpenAI-compatible API.
#   PAID_OK=1 DEEPSEEK_API_KEY=... experiments/phase8/capture8.sh
# FREE: a local vLLM server (e.g. Qwen3-14B on the GPU box):
#   UPSTREAM=http://127.0.0.1:8000/v1 MODEL=Qwen3-14B FREE=1 TAG=w82-qwen3-14b \
#     EXTRA_BODY='{"chat_template_kwargs": {"enable_thinking": false}, "temperature": 0.7}' experiments/phase8/capture8.sh
#
# Optional: TAG (w82-deepseek), MODEL (deepseek-flash), UPSTREAM (https://api.deepseek.com/v1),
# REPEATS (2), TASKS (all), BUDGET (USD over the whole ledger, 1.40 ~ 10 RMB), EXTRA_BODY, MAX_STEPS (16),
# PY (the Python that runs ctxblame and the agent; default `uv run python`, e.g. PY=python on a GPU box).
# Writes experiments/phase8/results/traces/<TAG>/<task>__r<k>.jsonl (+ .episode.json), then
# curates them into experiments/phase8/results/<TAG>/steps.json (curate8.py). Spend is logged in
# .ctxblame/phase8_spend.jsonl (never committed).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
cd "$REPO"
TAG=${TAG:-w82-deepseek}
MODEL=${MODEL:-deepseek-flash}
UPSTREAM=${UPSTREAM:-https://api.deepseek.com/v1}
REPEATS=${REPEATS:-2}
PY=${PY:-uv run python}
TASKS=${TASKS:-$($PY -c 'import sys; sys.path.insert(0, "experiments/phase8"); from tasks8 import TASKS; print(" ".join(TASKS))')}
OUT=$REPO/experiments/phase8/results/traces/$TAG
mkdir -p "$OUT"
if [ -n "${FREE:-}" ]; then MODE=(--free); else
  [ -n "${PAID_OK:-}" ] || { echo "paid capture: set PAID_OK=1 once the spend is approved (or FREE=1 for a local server)"; exit 2; }
  [ -n "${DEEPSEEK_API_KEY:-}" ] || { echo "set DEEPSEEK_API_KEY"; exit 2; }
  MODE=(--paid-ok)
fi
for r in $(seq 0 $((REPEATS - 1))); do
  for t in $TASKS; do
    tr=$OUT/${t}__r$r.jsonl
    [ -s "$tr" ] && continue
    OPENAI_BASE_URL=$UPSTREAM $PY -m ctxblame.cli wrap -q --trace "$tr" -- \
      $PY experiments/phase8/agent8.py --task "$t" --model "$MODEL" "${MODE[@]}" \
        --budget "${BUDGET:-1.40}" --max-steps "${MAX_STEPS:-16}" ${EXTRA_BODY:+--extra-body "$EXTRA_BODY"} \
        --log "$OUT/${t}__r$r.episode.json" || echo "[$TAG] $t r$r failed (see above)"
  done
done
$PY experiments/phase8/curate8.py "$OUT" --tag "$TAG" --out "$REPO/experiments/phase8/results/$TAG/steps.json"
