#!/usr/bin/env bash
# Phase 7.3 on a GPU box, one model: the confirmation run of the v0.3 engine
# (ctxblame why --design random) on the Phase 6 suite, 3 seeds, scored next to the
# checked 7.1 baselines (p71b) on the same truth. Results go to
# experiments/phase7/results/<tag>/.
#
#   MODEL=/root/autodl-tmp/models/Qwen3-14B-FP8 NAME=Qwen3-14B TAG=p73-qwen3-14b FROM=qwen3-14b \
#     experiments/phase7/run_p73.sh
#   (Llama: FROM=llama3.1-8b, TOOL_PARSER=llama3_json,
#    SERVE_ARGS="--chat-template experiments/phase6/llama31_tool_template.jinja",
#    EXTRA_BODY='{"temperature": 0.6, "top_p": 0.9}', and PORT/CUDA_VISIBLE_DEVICES per GPU)
#
# FROM: the Phase 6 model tag. Truth = results/<FROM>/tables with the forced tables of
# results/p64c-<FROM>/forced; baselines = phase7/results/p71b-<FROM>/seed0 (checked, 7.1b).
# Optional: PY, SEEDS (default "0 1 2"), BLAME_ARGS (default "--design random"), LIMIT,
# PARALLEL (cases at once, default 8), BCONC (requests in flight per case, default 32),
# EXTRA_BODY, TOOL_PARSER, SERVE_ARGS, SKIP_SERVE=1, PORT (default 8000) and
# CUDA_VISIBLE_DEVICES, as run_p6.sh.
set -euo pipefail
: "${TAG:?}" "${MODEL:?}" "${NAME:?}" "${FROM:?}"
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
PY=${PY:-python}
SEEDS=${SEEDS-"0 1 2"}
LIMIT=${LIMIT:-0}
BLAME_ARGS=${BLAME_ARGS:-"--design random"}
EXTRA_BODY=${EXTRA_BODY:-'{"chat_template_kwargs": {"enable_thinking": false}, "temperature": 0.7, "top_p": 0.8, "top_k": 20}'}
OUT=$REPO/experiments/phase7/results/$TAG
P6=$REPO/experiments/phase6/results
TABLES=$P6/$FROM/tables
FORCED=$P6/p64c-$FROM/forced
BASE=$REPO/experiments/phase7/results/p71b-$FROM/seed0
LOGS=${LOGS:-$REPO/../logs}
PORT=${PORT:-8000}
GPU_IDX=${CUDA_VISIBLE_DEVICES:-0}; GPU_IDX=${GPU_IDX%%,*}
SERVER="[v]llm serve .* --port $PORT( |$)"
[ -d "$TABLES" ] || { echo "no tables at $TABLES"; exit 1; }
[ -f "$BASE/benchmark.json" ] || { echo "no checked baselines at $BASE"; exit 1; }
mkdir -p "$OUT" "$LOGS"
cd "$REPO"

echo $$ > "$LOGS/driver_$TAG.pid"  # vm_status.sh: is this tag's driver alive

if [ -z "${SKIP_SERVE:-}" ]; then
  pkill -f "$SERVER" || true  # only the server on our port
  for _ in $(seq 120); do
    free=$(nvidia-smi -i "$GPU_IDX" --query-gpu=memory.free --format=csv,noheader,nounits | tr -d ' ')
    [ "$free" -ge "${MIN_FREE_MB:-30000}" ] && break
    sleep 5
  done
  EXTRA_ARGS="${SERVE_ARGS:-}" nohup "$REPO/experiments/phase3/serve_vllm.sh" "$MODEL" "$PORT" "$NAME" \
    > "$LOGS/vllm_$TAG.log" 2>&1 &
  sleep 20
  until curl -sf "http://127.0.0.1:$PORT/v1/models" > /dev/null; do
    if ! pgrep -f "$SERVER" > /dev/null; then echo "vllm died; see $LOGS/vllm_$TAG.log"; exit 1; fi
    sleep 5
  done
fi
echo "[$TAG] server ready"

COMMON=(--base-url "http://127.0.0.1:$PORT/v1" --model "$NAME" --free --no-thinking-param --extra-body "$EXTRA_BODY")
mapfile -t names < <(ls "$TABLES" | sed 's/\.json$//; s#__#/#g')
[ "$LIMIT" -gt 0 ] && names=("${names[@]:0:$LIMIT}")
for s in $SEEDS; do
  [ -f "$OUT/seed$s/benchmark.json" ] && continue
  t0=$(date +%s)
  "$PY" experiments/phase3/benchmark.py --suite phase6 --gen-n 250 --only "${names[@]}" "${COMMON[@]}" \
    --methods ctxblame --blame-args "$BLAME_ARGS" --parallel-cases "${PARALLEL:-8}" --concurrency "${BCONC:-32}" \
    --seed "$s" --budget 1 --ledger "$LOGS/ledger_${TAG}_$s.jsonl" --out-dir "$OUT/seed$s" \
    > "$LOGS/bench_${TAG}_$s.log" 2>&1
  echo "[$TAG] seed $s done ($(( $(date +%s) - t0 ))s)"
done
"$PY" experiments/phase7/score7.py "$BASE" --tables "$TABLES" --forced "$FORCED" \
  --ctxblame "$OUT"/seed*/benchmark.json --out "$OUT/score.json" > "$OUT/summary.md"
echo "[$TAG] summary: $OUT/summary.md"
