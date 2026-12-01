#!/usr/bin/env bash
# 9.4 on a GPU box: a third open-model family on the 250-case Phase 6 suite, core designs only.
# Default: Mistral-Nemo-Instruct-2407 (12B, Apache 2.0) with vLLM's mistral tool parser.
#
#   MODEL=/root/autodl-tmp/models/Mistral-Nemo-Instruct-2407 experiments/phase9/run_p94.sh
#
# Stages, each skipped when its output exists (restart = rerun the same command):
#   0 preflight   tool parser, forced tool_choice, ids, /tokenize + prompt logprobs (preflight.py);
#                 a failure stops the run before any table is replayed
#   1 tables      every removal, N = 25 (9.3: half the cost, labels as stable)  -> <T>/tables
#   2 forced      the gated cases again with E forced, N = 25 (6.4)             -> <T>/forced
#   3 adaptive    ctxblame v0.2.2 defaults, SEEDS                               -> <T>/seed*/
#   4 random      ctxblame --design random (v0.3), SEEDS                        -> <T>r/seed*/
#   5 baselines   fq0.5 + q0.5 at M = 256, ContextCite (256 prefills), self_explain_full
#                 -> <T>base/seed0 (raw + estimate at M = 64/128/256), <T>chk/seed0 (decision check)
#   6 scores      <T>/summary.md (adaptive, score6), <T>r/summary.md and <T>chk/summary.md (score7)
# where <T> = $TAG (default p94-$FROM) under experiments/phase9/results/. Only the q0.5/fq0.5
# designs at M <= 256 run: no q0.25/q0.75/q0.9, no M = 512 (9.4 scope).
#
# Defaults are for Mistral-Nemo; override for another family:
#   NAME (served name, Mistral-Nemo-12B), FROM (results tag stem, mistral-nemo-12b),
#   TOOL_PARSER (mistral), SERVE_ARGS (HF tokenizer + config, the patched template, online FP8 where
#   fp8_args says so), FP8 (auto | 1 | 0),
#   EXTRA_BODY (the model card's temperature 0.3), N (25), SEEDS ("0 1 2"), STAGES (all),
#   PARALLEL (8), BCONC (32), CONC (tables, 128), PY, PORT, SKIP_SERVE, CUDA_VISIBLE_DEVICES.
set -euo pipefail
: "${MODEL:?}"
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
PY=${PY:-python}
NAME=${NAME:-Mistral-Nemo-12B}
FROM=${FROM:-mistral-nemo-12b}
TAG=${TAG:-p94-$FROM}
N=${N:-25}
SEEDS=${SEEDS-"0 1 2"}
STAGES=${STAGES:-"preflight tables forced adaptive random baselines scores"}
export TOOL_PARSER=${TOOL_PARSER:-mistral}
# --tokenizer-mode hf: vLLM's "auto" picks the mistral_common tokenizer for this repo (tekken.json),
# which truncates tool call ids to their last 9 characters and rejects non-alphanumeric ones
# ("call_1000_1" -> "ll_1000_1"). The HF tokenizer renders the committed template instead, which
# maps ids to 9 alphanumeric characters itself. --config-format hf / --load-format safetensors keep
# vLLM on the HF files (params.json would win otherwise). Online FP8 only where it is needed and
# runs (fp8_args, gpu_lib.sh): on a 32 GB RTX 5090 it leaves ~19 GB for the KV cache; an A100 (SM80)
# serves the BF16 weights as they are. FP8=1 / FP8=0 overrides the detection.
# shellcheck source=gpu_lib.sh
. "$HERE/gpu_lib.sh"
SERVE_ARGS=${SERVE_ARGS:-"--tokenizer-mode hf --config-format hf --load-format safetensors $(fp8_args) --chat-template $REPO/experiments/phase9/mistral_nemo_tool_template.jinja"}
SERVE_ARGS=${SERVE_ARGS//  / }
EXTRA_BODY=${EXTRA_BODY:-'{"temperature": 0.3}'}
RES=$REPO/experiments/phase9/results
OUT=$RES/$TAG
OUTR=$RES/${TAG}r
OUTB=$RES/${TAG}base
OUTC=$RES/${TAG}chk
LOGS=${LOGS:-$REPO/../logs}
PORT=${PORT:-8000}
export SERVE_ARGS
mkdir -p "$OUT" "$LOGS"
cd "$REPO"
echo "[$TAG] serve args: $SERVE_ARGS"
for t in "$TAG" "${TAG}r" "${TAG}base" "${TAG}chk"; do echo $$ > "$LOGS/driver_$t.pid"; done  # vm_status.sh
has() { [[ " $STAGES " == *" $1 "* ]]; }
COMMON=(--base-url "http://127.0.0.1:$PORT/v1" --model "$NAME" --free --no-thinking-param --extra-body "$EXTRA_BODY")
T0=$(date +%s)

ensure_server "$TAG"

if has preflight && [ ! -f "$OUT/preflight.json" ]; then
  t0=$(date +%s)
  if ! "$PY" experiments/phase9/preflight.py "${COMMON[@]}" > "$OUT/preflight.json.tmp" 2> "$LOGS/preflight_$TAG.log"; then
    mv "$OUT/preflight.json.tmp" "$OUT/preflight.failed.json"
    echo "[$TAG] PREFLIGHT FAILED: $OUT/preflight.failed.json (nothing else ran)"; exit 1
  fi
  mv "$OUT/preflight.json.tmp" "$OUT/preflight.json"
  stage_time "$TAG preflight" "$t0"
fi

if has tables; then
  t0=$(date +%s)
  "$PY" experiments/phase6/tables.py "${COMMON[@]}" -n "$N" --cases 250 --concurrency "${CONC:-128}" \
    --budget 1 --ledger "$LOGS/ledger_${TAG}_tables.jsonl" --out "$OUT" >> "$LOGS/tables_$TAG.log" 2>&1
  stage_time "$TAG tables ($(ls "$OUT/tables" | wc -l | tr -d ' ') cases)" "$t0"
fi
if has forced; then
  t0=$(date +%s)
  "$PY" experiments/phase6/tables.py "${COMMON[@]}" -n "$N" --cases 250 --concurrency "${CONC:-128}" \
    --forced --base-tables "$OUT/tables" --budget 1 --ledger "$LOGS/ledger_${TAG}_forced.jsonl" --out "$OUT" \
    >> "$LOGS/tables_${TAG}_forced.log" 2>&1
  stage_time "$TAG forced tables ($(ls "$OUT/forced" 2>/dev/null | wc -l | tr -d ' ') gated cases)" "$t0"
fi

mapfile -t names < <(ls "$OUT/tables" | sed 's/\.json$//; s#__#/#g')
bench() {  # <out dir> <log tag> <seed> [blame args]
  [ -f "$1/seed$3/benchmark.json" ] && return 0
  local t0; t0=$(date +%s)
  "$PY" experiments/phase3/benchmark.py --suite phase6 --gen-n 250 --only "${names[@]}" "${COMMON[@]}" \
    --methods ctxblame --blame-args "${4:-}" --parallel-cases "${PARALLEL:-8}" --concurrency "${BCONC:-32}" \
    --seed "$3" --budget 1 --ledger "$LOGS/ledger_${2}_$3.jsonl" --out-dir "$1/seed$3" > "$LOGS/bench_${2}_$3.log" 2>&1
  stage_time "$2 seed $3" "$t0"
}
if has adaptive; then for s in $SEEDS; do bench "$OUT" "$TAG" "$s"; done; fi
if has random; then mkdir -p "$OUTR"; for s in $SEEDS; do bench "$OUTR" "${TAG}r" "$s" "--design random"; done; fi

if has baselines && [ ! -f "$OUTC/seed0/benchmark.json" ]; then
  t0=$(date +%s)
  "$PY" experiments/phase7/baselines.py "${COMMON[@]}" --tables "$OUT/tables" --seed 0 -m 256 --cc-masks 256 \
    --designs fq0.5 q0.5 --concurrency "${CONC:-128}" --parallel-cases "${PARALLEL:-8}" --budget 1 \
    --ledger "$LOGS/ledger_${TAG}base_0.jsonl" --out "$OUTB/seed0" >> "$LOGS/base_${TAG}base_0.log" 2>&1
  stage_time "${TAG}base raw data" "$t0"
  "$PY" experiments/phase7/estimate.py "$OUTB/seed0" --budgets 64 128 256 >> "$LOGS/base_${TAG}base_0.log" 2>&1
  "$PY" experiments/phase7/checked.py "$OUTB/seed0" "$OUTC/seed0" >> "$LOGS/base_${TAG}base_0.log" 2>&1
  stage_time "${TAG}base estimated + checked" "$t0"
fi

if has scores; then
  FARGS=(); [ -d "$OUT/forced" ] && FARGS=(--forced "$OUT/forced")
  if ls "$OUT"/seed*/benchmark.json > /dev/null 2>&1; then
    "$PY" experiments/phase6/score6.py "$OUT/tables" "$OUT"/seed*/benchmark.json "${FARGS[@]}" \
      --out "$OUT/score.json" > "$OUT/summary.md"
  fi
  if [ -f "$OUTC/seed0/benchmark.json" ]; then
    CTX=(); ls "$OUT"/seed*/benchmark.json > /dev/null 2>&1 && CTX=(--ctxblame "$OUT"/seed*/benchmark.json)
    "$PY" experiments/phase7/score7.py "$OUTB/seed0" --tables "$OUT/tables" "${FARGS[@]}" "${CTX[@]}" \
      --out "$OUTB/score.json" > "$OUTB/summary.md"
    "$PY" experiments/phase7/score7.py "$OUTC/seed0" --tables "$OUT/tables" "${FARGS[@]}" "${CTX[@]}" \
      --out "$OUTC/score.json" > "$OUTC/summary.md"
    if ls "$OUTR"/seed*/benchmark.json > /dev/null 2>&1; then
      "$PY" experiments/phase7/score7.py "$OUTC/seed0" --tables "$OUT/tables" "${FARGS[@]}" \
        --ctxblame "$OUTR"/seed*/benchmark.json --out "$OUTR/score.json" > "$OUTR/summary.md"
    fi
  fi
fi
stage_time "$TAG all" "$T0"
echo "[$TAG] summaries: $OUT/summary.md $OUTR/summary.md $OUTC/summary.md"
