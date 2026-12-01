#!/usr/bin/env bash
# Step 2B: the whole single-GPU session, resumable. Stages (default ORDER loads each model once:
# cc-qwen p73-qwen p95-qwen cc-llama p73-llama p94-mistral):
#   cc-qwen cc-llama     9.4  ContextCite for the 35 + 55 cases p71 lost (phase7/run_cc_resume.sh)
#   p73-qwen p73-llama   7.3  v0.3 engine confirmation, P73_SEEDS (phase7/run_p73.sh)
#   p94-mistral          9.4  third family: N = 25 tables + forced, ctxblame adaptive + random (P94_SEEDS),
#                             fq0.5 / q0.5 at M = 256, ContextCite, self_explain_full (phase9/run_p94.sh)
#   p95-qwen             9.5  wild steps: prescreen, methods (P95_SEEDS), mini tables (phase8/run_p95.sh).
#                             Without curated STEPS and with AUTO_CAPTURE_FREE=1 (default), the 8.2 capture
#                             runs first, free, against the live Qwen server (capture8.sh, TAG w82-qwen3-14b)
# A stage whose milestone exists is skipped, and every stage script skips its own finished
# parts, so a restart is the same command. A failed stage is logged and the next one starts
# (STOP_ON_FAIL=1 to stop instead). The server is only restarted when the next stage needs
# another model. Launch detached, as AGENTS.md says:
#
#   cd <repo> && setsid nohup experiments/phase9/run_gpu_batch.sh > ../logs/run_gpu_batch.log 2>&1 < /dev/null & disown
#   experiments/phase3/vm_status.sh            # about 60 s later, then from a watcher
#   PLAN=1 experiments/phase9/run_gpu_batch.sh # print the stages, done / to do, and the estimate
#
# Models (paths on the box): QWEN_MODEL, LLAMA_MODEL, MISTRAL_MODEL. Seeds: P73_SEEDS, P94_SEEDS,
# P95_SEEDS (default "0 1 2" each). STEPS: curated wild steps (default
# experiments/phase8/results/w82-deepseek/steps.json). Also PY, PORT, LOGS, CUDA_VISIBLE_DEVICES.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
cd "$REPO"
export PY=${PY:-python}
export LOGS=${LOGS:-$REPO/../logs}
export PORT=${PORT:-8000}
ORDER=${ORDER:-"cc-qwen p73-qwen p95-qwen cc-llama p73-llama p94-mistral"}
AUTO_CAPTURE_FREE=${AUTO_CAPTURE_FREE:-1}
QWEN_MODEL=${QWEN_MODEL:-/root/autodl-tmp/models/Qwen3-14B-FP8}
LLAMA_MODEL=${LLAMA_MODEL:-/root/autodl-tmp/models/Llama-3.1-8B-Instruct}
MISTRAL_MODEL=${MISTRAL_MODEL:-/root/autodl-tmp/models/Mistral-Nemo-Instruct-2407}
P73_SEEDS=${P73_SEEDS-"0 1 2"}
P94_SEEDS=${P94_SEEDS-"0 1 2"}
P95_SEEDS=${P95_SEEDS-"0 1 2"}
STEPS=${STEPS:-experiments/phase8/results/w82-deepseek/steps.json}
FREE_STEPS=experiments/phase8/results/w82-qwen3-14b/steps.json
# a paid capture that already exists wins; otherwise the free on-box capture (or its earlier result)
if [ ! -f "$STEPS" ] && { [ "$AUTO_CAPTURE_FREE" = 1 ] || [ -f "$FREE_STEPS" ]; }; then STEPS=$FREE_STEPS; fi
QWEN_BODY='{"chat_template_kwargs": {"enable_thinking": false}, "temperature": 0.7, "top_p": 0.8, "top_k": 20}'
LLAMA_BODY='{"temperature": 0.6, "top_p": 0.9}'
LLAMA_SERVE="--chat-template $REPO/experiments/phase6/llama31_tool_template.jinja"
P6=experiments/phase6/results
P7=experiments/phase7/results
mkdir -p "$LOGS"
. "$HERE/gpu_lib.sh"

seeds_n() { echo $#; }
# milestone <stage>: the file whose existence means the stage is done
milestone() {
  case $1 in
    cc-qwen) echo "$P7/p94cc-qwen3-14b/summary.md" ;;
    cc-llama) echo "$P7/p94cc-llama3.1-8b/summary.md" ;;
    p73-qwen) echo "$P7/p73-qwen3-14b/summary.md" ;;
    p73-llama) echo "$P7/p73-llama3.1-8b/summary.md" ;;
    p94-mistral) echo "experiments/phase9/results/p94-mistral-nemo-12br/summary.md" ;;
    p95-qwen) echo "experiments/phase8/results/w95-qwen3-14b/summary.md" ;;
  esac
}
# estimate <stage>: GPU hours, from measured rates on one RTX 5090 (see the readiness report):
# designs ~22 rows/s (Qwen, p71) / ~19 (Llama), tables ~70/s, ctxblame adaptive ~23 min/seed (p64c),
# v0.3 random 266 replays/case, ContextCite ~20k prefill tokens/s; plus ~5 min per model load.
estimate() {
  local n73 n94 n95
  n73=$(seeds_n $P73_SEEDS); n94=$(seeds_n $P94_SEEDS); n95=$(seeds_n $P95_SEEDS)
  case $1 in
    cc-qwen) echo "0.35" ;;
    cc-llama) echo "0.35" ;;
    p73-qwen) awk -v s="$n73" 'BEGIN{printf "%.1f", 0.08 + s * 250 * 266 / 22 / 3600}' ;;
    p73-llama) awk -v s="$n73" 'BEGIN{printf "%.1f", 0.08 + s * 250 * 266 / 19 / 3600}' ;;
    p94-mistral) awk -v s="$n94" 'BEGIN{printf "%.1f", 0.08 + 0.47 + 0.17 + s * (0.39 + 250 * 266 / 22 / 3600) + 1.6 + 0.9 + 0.1}' ;;
    p95-qwen) awk -v s="$n95" 'BEGIN{printf "%.1f", 0.15 + s * (0.1 + 30 * 266 / 7 / 3600) + 0.6 + 0.45 + 0.15}' ;;
  esac
}

run_stage() {
  case $1 in
    cc-qwen) MODEL=$QWEN_MODEL NAME=Qwen3-14B FROM=qwen3-14b EXTRA_BODY=$QWEN_BODY TOOL_PARSER=hermes SERVE_ARGS= \
               experiments/phase7/run_cc_resume.sh ;;
    cc-llama) MODEL=$LLAMA_MODEL NAME=Llama-3.1-8B FROM=llama3.1-8b EXTRA_BODY=$LLAMA_BODY TOOL_PARSER=llama3_json \
                SERVE_ARGS=$LLAMA_SERVE experiments/phase7/run_cc_resume.sh ;;
    p73-qwen) NAME=Qwen3-14B; [ "$(served_name)" = "$NAME" ] && skip=1 || skip=
              MODEL=$QWEN_MODEL NAME=$NAME TAG=p73-qwen3-14b FROM=qwen3-14b EXTRA_BODY=$QWEN_BODY TOOL_PARSER=hermes \
                SERVE_ARGS= SEEDS=$P73_SEEDS SKIP_SERVE=$skip experiments/phase7/run_p73.sh ;;
    p73-llama) NAME=Llama-3.1-8B; [ "$(served_name)" = "$NAME" ] && skip=1 || skip=
               MODEL=$LLAMA_MODEL NAME=$NAME TAG=p73-llama3.1-8b FROM=llama3.1-8b EXTRA_BODY=$LLAMA_BODY \
                 TOOL_PARSER=llama3_json SERVE_ARGS=$LLAMA_SERVE SEEDS=$P73_SEEDS SKIP_SERVE=$skip experiments/phase7/run_p73.sh ;;
    p94-mistral) MODEL=$MISTRAL_MODEL SEEDS=$P94_SEEDS experiments/phase9/run_p94.sh ;;
    p95-qwen) if [ ! -f "$STEPS" ] && [ "$AUTO_CAPTURE_FREE" = 1 ]; then
                MODEL=$QWEN_MODEL NAME=Qwen3-14B TOOL_PARSER=hermes SERVE_ARGS= ensure_server w82-qwen3-14b || return 1
                local t0; t0=$(date +%s)
                FREE=1 UPSTREAM="http://127.0.0.1:$PORT/v1" MODEL=Qwen3-14B TAG=w82-qwen3-14b EXTRA_BODY=$QWEN_BODY \
                  experiments/phase8/capture8.sh > "$LOGS/capture_w82-qwen3-14b.log" 2>&1
                echo "[batch] free capture: $(tail -n 1 "$LOGS/capture_w82-qwen3-14b.log") ($(( $(date +%s) - t0 ))s)"
              fi
              if [ ! -f "$STEPS" ]; then echo "[batch] p95-qwen: no curated wild steps at $STEPS; skipped"; return 0; fi
              MODEL=$QWEN_MODEL NAME=Qwen3-14B FROM=qwen3-14b STEPS=$STEPS EXTRA_BODY=$QWEN_BODY TOOL_PARSER=hermes \
                SERVE_ARGS= SEEDS=$P95_SEEDS experiments/phase8/run_p95.sh ;;
    *) echo "[batch] unknown stage $1"; return 2 ;;
  esac
}

if [ -n "${PLAN:-}" ]; then
  total=0
  printf "%-12s %-6s %6s  %s\n" stage state est_h milestone
  for st in $ORDER; do
    m=$(milestone "$st"); h=$(estimate "$st")
    if [ -f "$m" ]; then state=done; else state=todo; total=$(awk -v a="$total" -v b="$h" 'BEGIN{print a + b}'); fi
    [ "$st" = p95-qwen ] && [ ! -f "$STEPS" ] && [ "$AUTO_CAPTURE_FREE" != 1 ] && state=nosteps
    printf "%-12s %-6s %6s  %s\n" "$st" "$state" "$h" "$m"
  done
  echo "estimated GPU hours still to run: $total (seeds: p73=[$P73_SEEDS] p94=[$P94_SEEDS] p95=[$P95_SEEDS])"
  exit 0
fi

echo $$ > "$LOGS/driver_batch.pid"
B0=$(date +%s)
echo "[batch] start $(date -u +%FT%TZ): $ORDER"
for st in $ORDER; do
  m=$(milestone "$st")
  if [ -f "$m" ]; then echo "[batch] $st already done ($m)"; continue; fi
  t0=$(date +%s)
  echo "[batch] $st start $(date -u +%FT%TZ) (estimate $(estimate "$st") h)"
  run_stage "$st"; rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "[batch] $st FAILED rc=$rc after $(( $(date +%s) - t0 ))s"
    [ -n "${STOP_ON_FAIL:-}" ] && exit "$rc"
  else
    echo "[batch] $st done ($(( $(date +%s) - t0 ))s)"
  fi
done
echo "[batch] all stages finished in $(( $(date +%s) - B0 ))s"
