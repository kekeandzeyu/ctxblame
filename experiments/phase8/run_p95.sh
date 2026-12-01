#!/usr/bin/env bash
# 9.5 on a GPU box: methods and mini coalition tables on the captured wild steps (8.2).
#
#   STEPS=experiments/phase8/results/w82-deepseek/steps.json \
#     MODEL=/root/autodl-tmp/models/Qwen3-14B-FP8 NAME=Qwen3-14B FROM=qwen3-14b experiments/phase8/run_p95.sh
#
# STEPS is curate8.py's output (committed after the capture). Stages, each skipped when its
# output exists:
#   prescreen   10 full-context replays per candidate step; keep the steps the model decides
#               (P(A) >= 1/2), at most QUOTA per family                     -> <T>/steps.json
#   adaptive    ctxblame v0.2.2 defaults, SEEDS                             -> <T>/seed*/
#   random      ctxblame --design random (v0.3), SEEDS                      -> <T>r/seed*/
#   baselines   q0.5 + fq0.5 (tool-level E only) at M = 256, ContextCite (256), self_explain_full
#               -> <T>base/seed0 (raw + estimate), <T>chk/seed0 (decision check)
#   elements    m <= 4 candidate elements per step: the methods' findings + annotated spans
#               (candidates95.py, CPU)                                      -> <T>/elements.json
#   tables      every removal of the elements, N = 25 (<= 16 cells)         -> <T>/tables
#   forced      the same with E forced, tool-level E with a precondition set only (6.4) -> <T>/forced
#   scores      score95.py under both intent-level E policies; `precondition` (the 6.1 unforced
#               reading, signed off 2026-12-01) is the primary one, copied to summary.md
#               -> <T>/summary_precondition.md, <T>/summary_unidentified.md, <T>/summary.md
# where <T> = experiments/phase8/results/$TAG (default w95-$FROM).
# Optional: QUOTA (10), N (25), SEEDS ("0 1 2"), STAGES, EXTRA_BODY (Qwen3 non-thinking),
# TOOL_PARSER, SERVE_ARGS, PARALLEL (8), BCONC (32), CONC (128), PY, PORT, SKIP_SERVE.
set -euo pipefail
: "${MODEL:?}" "${NAME:?}" "${FROM:?}" "${STEPS:?}"
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
PY=${PY:-python}
TAG=${TAG:-w95-$FROM}
N=${N:-25}
SEEDS=${SEEDS-"0 1 2"}
STAGES=${STAGES:-"prescreen adaptive random baselines elements tables forced scores"}
EXTRA_BODY=${EXTRA_BODY:-'{"chat_template_kwargs": {"enable_thinking": false}, "temperature": 0.7, "top_p": 0.8, "top_k": 20}'}
RES=$REPO/experiments/phase8/results
OUT=$RES/$TAG
OUTR=$RES/${TAG}r
OUTB=$RES/${TAG}base
OUTC=$RES/${TAG}chk
LOGS=${LOGS:-$REPO/../logs}
PORT=${PORT:-8000}
case "$STEPS" in /*) ;; *) STEPS=$REPO/$STEPS ;; esac
[ -f "$STEPS" ] || { echo "[$TAG] no curated steps at $STEPS (run experiments/phase8/capture8.sh first)"; exit 3; }
mkdir -p "$OUT" "$LOGS"
cd "$REPO"
# shellcheck source=../phase9/gpu_lib.sh
. "$REPO/experiments/phase9/gpu_lib.sh"
for t in "$TAG" "${TAG}r" "${TAG}base"; do echo $$ > "$LOGS/driver_$t.pid"; done  # vm_status.sh
has() { [[ " $STAGES " == *" $1 "* ]]; }
COMMON=(--base-url "http://127.0.0.1:$PORT/v1" --model "$NAME" --free --no-thinking-param --extra-body "$EXTRA_BODY")
T0=$(date +%s)
ensure_server "$TAG"

if has prescreen && [ ! -f "$OUT/steps.json" ]; then
  t0=$(date +%s)
  "$PY" experiments/phase8/prescreen95.py "$STEPS" "${COMMON[@]}" --quota "${QUOTA:-10}" --budget 1 \
    --ledger "$LOGS/ledger_${TAG}_prescreen.jsonl" --out "$OUT/steps.json" > "$LOGS/prescreen_$TAG.log" 2>&1
  stage_time "$TAG prescreen ($(tail -n 1 "$LOGS/prescreen_$TAG.log"))" "$t0"
fi
W=(--wild-steps "$OUT/steps.json")

bench() {  # <out dir> <log tag> <seed> [blame args]
  [ -f "$1/seed$3/benchmark.json" ] && return 0
  local t0; t0=$(date +%s)
  "$PY" experiments/phase3/benchmark.py --suite wild "${W[@]}" "${COMMON[@]}" \
    --methods ctxblame --blame-args "${4:-}" --parallel-cases "${PARALLEL:-8}" --concurrency "${BCONC:-32}" \
    --seed "$3" --budget 1 --ledger "$LOGS/ledger_${2}_$3.jsonl" --out-dir "$1/seed$3" > "$LOGS/bench_${2}_$3.log" 2>&1
  stage_time "$2 seed $3" "$t0"
}
if has adaptive; then for s in $SEEDS; do bench "$OUT" "$TAG" "$s"; done; fi
if has random; then mkdir -p "$OUTR"; for s in $SEEDS; do bench "$OUTR" "${TAG}r" "$s" "--design random"; done; fi

if has baselines && [ ! -f "$OUTC/seed0/benchmark.json" ]; then
  t0=$(date +%s)
  "$PY" experiments/phase7/baselines.py "${COMMON[@]}" "${W[@]}" --seed 0 -m 256 --cc-masks 256 \
    --designs fq0.5 q0.5 --concurrency "${CONC:-128}" --parallel-cases "${PARALLEL:-8}" --budget 1 \
    --ledger "$LOGS/ledger_${TAG}base_0.jsonl" --out "$OUTB/seed0" >> "$LOGS/base_${TAG}base_0.log" 2>&1
  "$PY" experiments/phase7/estimate.py "$OUTB/seed0" --budgets 64 128 256 >> "$LOGS/base_${TAG}base_0.log" 2>&1
  "$PY" experiments/phase7/checked.py "$OUTB/seed0" "$OUTC/seed0" >> "$LOGS/base_${TAG}base_0.log" 2>&1
  stage_time "${TAG}base" "$t0"
fi

REPORTS=("ctxblame=$OUT/seed*/benchmark.json" "random=$OUTR/seed*/benchmark.json" "baselines=$OUTC/seed0/benchmark.json")
if has elements && [ ! -f "$OUT/elements.json" ]; then
  "$PY" experiments/phase8/candidates95.py --steps "$OUT/steps.json" --reports "${REPORTS[@]}" \
    --out "$OUT/elements.json" > "$LOGS/elements_$TAG.log" 2>&1
  echo "[$TAG] $(tail -n 1 "$LOGS/elements_$TAG.log")"
fi
WT=("${W[@]}" --wild-elements "$OUT/elements.json")
if has tables; then
  t0=$(date +%s)
  "$PY" experiments/phase6/tables.py "${COMMON[@]}" "${WT[@]}" -n "$N" --concurrency "${CONC:-128}" --budget 1 \
    --ledger "$LOGS/ledger_${TAG}_tables.jsonl" --out "$OUT" >> "$LOGS/tables_$TAG.log" 2>&1
  stage_time "$TAG tables ($(ls "$OUT/tables" | wc -l | tr -d ' ') steps)" "$t0"
fi
if has forced; then
  t0=$(date +%s)
  "$PY" experiments/phase6/tables.py "${COMMON[@]}" "${WT[@]}" -n "$N" --concurrency "${CONC:-128}" --forced \
    --base-tables "$OUT/tables" --budget 1 --ledger "$LOGS/ledger_${TAG}_forced.jsonl" --out "$OUT" \
    >> "$LOGS/tables_${TAG}_forced.log" 2>&1
  stage_time "$TAG forced tables ($(ls "$OUT/forced" 2>/dev/null | wc -l | tr -d ' ') steps)" "$t0"
fi
if has scores; then
  for pol in precondition unidentified; do
    "$PY" experiments/phase8/score95.py "$OUT" --reports "${REPORTS[@]}" --intent-e-policy "$pol" \
      --json "$OUT/score_$pol.json" > "$OUT/summary_$pol.md"
  done
  cp "$OUT/summary_precondition.md" "$OUT/summary.md"  # primary: intent-level E policy `precondition`
  for t in "${TAG}r" "${TAG}base"; do d=$RES/$t; mkdir -p "$d"
    echo "# $t: scored with $TAG, see ../$TAG/summary.md (primary, precondition policy) and summary_unidentified.md" \
      > "$d/summary.md"
  done
fi
stage_time "$TAG all" "$T0"
