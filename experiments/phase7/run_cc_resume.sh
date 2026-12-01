#!/usr/bin/env bash
# 9.4 on a GPU box, one model: ContextCite for the cases the 7.1 run lost (35 Qwen, 55 Llama:
# dropped server connections, no retry at the time), into a fresh results dir. The p71 run
# is read, never written.
#
#   MODEL=/root/autodl-tmp/models/Qwen3-14B-FP8 NAME=Qwen3-14B FROM=qwen3-14b \
#     experiments/phase7/run_cc_resume.sh
#   (Llama: FROM=llama3.1-8b TOOL_PARSER=llama3_json
#    SERVE_ARGS="--chat-template experiments/phase6/llama31_tool_template.jinja"
#    EXTRA_BODY='{"temperature": 0.6, "top_p": 0.9}', as the p71 run)
#
# Writes (TAG defaults to p94cc-<FROM>):
#   results/<TAG>/seed0/raw/        250 raw files: copies, and the filled ones
#   results/<TAG>/seed0/resume_cc.json, benchmark.json (merge_cc.py: source rows + the new cc rows)
#   results/<TAG>b/seed0/benchmark.json   with ctxblame's decision check (the p71b counterpart)
#   results/<TAG>/summary.md        score7 of the checked rows next to ctxblame (p64c), the milestone
# Optional: PY, CC (prefills per case, must match the source run: 512), PARALLEL (cases at once,
# default 8), EXTRA_BODY, TOOL_PARSER, SERVE_ARGS, SKIP_SERVE=1, PORT, CUDA_VISIBLE_DEVICES.
set -euo pipefail
: "${MODEL:?}" "${NAME:?}" "${FROM:?}"
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
PY=${PY:-python}
TAG=${TAG:-p94cc-$FROM}
EXTRA_BODY=${EXTRA_BODY:-'{"chat_template_kwargs": {"enable_thinking": false}, "temperature": 0.7, "top_p": 0.8, "top_k": 20}'}
P6=$REPO/experiments/phase6/results
P7=$REPO/experiments/phase7/results
SRC=$P7/p71-$FROM/seed0
OUT=$P7/$TAG
CHK=$P7/${TAG}b
LOGS=${LOGS:-$REPO/../logs}
PORT=${PORT:-8000}
[ -f "$SRC/benchmark.json" ] || { echo "no source run at $SRC"; exit 1; }
[ "$OUT" != "$P7/p71-$FROM" ] || { echo "refusing to write into the source run"; exit 1; }
mkdir -p "$OUT/seed0" "$LOGS"
cd "$REPO"
# shellcheck source=../phase9/gpu_lib.sh
. "$REPO/experiments/phase9/gpu_lib.sh"
echo $$ > "$LOGS/driver_$TAG.pid"  # vm_status.sh: is this tag's driver alive

if [ -f "$OUT/summary.md" ]; then echo "[$TAG] already done"; exit 0; fi
t0=$(date +%s)
still_missing() {  # true while the last collection pass left cases without ContextCite
  "$PY" -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1]))["still_missing"] else 1)' \
    "$OUT/seed0/resume_cc.json" 2>/dev/null
}
if [ ! -f "$OUT/seed0/benchmark.json" ] || still_missing; then
  ensure_server "$TAG"
  for pass in 1 2; do  # a second pass retries only what is still missing
    "$PY" experiments/phase7/baselines.py --resume-cc-from "$SRC" --out "$OUT/seed0" \
      --base-url "http://127.0.0.1:$PORT/v1" --model "$NAME" --free --no-thinking-param --extra-body "$EXTRA_BODY" \
      --seed 0 --cc-masks "${CC:-512}" --parallel-cases "${PARALLEL:-8}" --budget 1 \
      --ledger "$LOGS/ledger_${TAG}_0.jsonl" >> "$LOGS/base_${TAG}_0.log" 2>&1 && break
    echo "[$TAG] collection pass $pass left cases missing"
  done
  stage_time "$TAG cc collection" "$t0"
  "$PY" experiments/phase7/merge_cc.py --source "$SRC" --run "$OUT/seed0" --checked "$CHK/seed0" \
    | tee -a "$LOGS/base_${TAG}_0.log" || echo "[$TAG] merge reports cases still missing (see the log)"
fi
"$PY" experiments/phase7/score7.py "$CHK/seed0" --tables "$P6/$FROM/tables" --forced "$P6/p64c-$FROM/forced" \
  --ctxblame "$P6/p64c-$FROM"/seed*/benchmark.json --out "$OUT/score.json" > "$OUT/summary.md"
stage_time "$TAG" "$t0"
echo "[$TAG] summary: $OUT/summary.md"
