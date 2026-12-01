# Shared helpers for the Step 2B GPU scripts (sourced, not executed).
#
#   ensure_server <tag>    start experiments/phase3/serve_vllm.sh for $MODEL as $NAME on $PORT unless
#                          SKIP_SERVE is set or the server on $PORT already serves $NAME; logs to
#                          $LOGS/vllm_<tag>.log, the name vm_status.sh reads. Only the server on our
#                          port is killed (as run_p6.sh / run_p73.sh).
#   stage_time <label> <t0>  one "[label] ... (Ns)" line for the driver log.
#   gpu_total_mib / gpu_compute_cap   of the first visible GPU (empty without nvidia-smi).
#   min_free_mb            MIN_FREE_MB, else min(30000, total - 2048): a 22.5 GB L4 can start too.
#   fp8_args               "--quantization fp8" for online FP8 when FP8=1, or FP8=auto (default) on a
#                          GPU with compute capability >= 8.9 and < 38000 MiB (RTX 5090, L4); nothing
#                          on Ampere (A100: SM80 has no FP8 compute; BF16 fits in 40 GB) or a big H100.
#
# Needs REPO, LOGS, PORT, MODEL, NAME; optional SERVE_ARGS, TOOL_PARSER, VLLM, MIN_FREE_MB, FP8,
# CUDA_VISIBLE_DEVICES.

served_name() {  # the model name the server on $PORT serves, or nothing
  curl -sf -m 10 "http://127.0.0.1:$PORT/v1/models" 2>/dev/null \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["id"])' 2>/dev/null || true
}

gpu_idx() { local i=${CUDA_VISIBLE_DEVICES:-0}; echo "${i%%,*}"; }
gpu_total_mib() {
  nvidia-smi -i "$(gpu_idx)" --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1 | tr -d ' '
}
gpu_compute_cap() {
  nvidia-smi -i "$(gpu_idx)" --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 | tr -d ' '
}
min_free_mb() {
  if [ -n "${MIN_FREE_MB:-}" ]; then echo "$MIN_FREE_MB"; return; fi
  local total; total=$(gpu_total_mib)
  case $total in ''|*[!0-9]*) echo 30000 ;; *) echo $(( total - 2048 < 30000 ? total - 2048 : 30000 )) ;; esac
}
fp8_args() {
  case ${FP8:-auto} in
    1) echo "--quantization fp8"; return ;;
    0) return ;;
  esac
  local cap total; cap=$(gpu_compute_cap); total=$(gpu_total_mib)
  [ -n "$cap" ] && [ -n "$total" ] || return 0
  if awk -v c="$cap" -v t="$total" 'BEGIN{exit !(c >= 8.9 && t < 38000)}'; then echo "--quantization fp8"; fi
}

ensure_server() {
  local tag=$1 server free need
  server="[v]llm serve .* --port $PORT( |$)"
  if [ -n "${SKIP_SERVE:-}" ]; then echo "[$tag] SKIP_SERVE: using the server on :$PORT"; return 0; fi
  if [ "$(served_name)" = "$NAME" ] && [ -z "${FORCE_RESTART:-}" ]; then
    echo "[$tag] $NAME already served on :$PORT"; return 0
  fi
  pkill -f "$server" || true
  need=$(min_free_mb)
  for _ in $(seq 120); do
    free=$(nvidia-smi -i "$(gpu_idx)" --query-gpu=memory.free --format=csv,noheader,nounits | tr -d ' ')
    [ "$free" -ge "$need" ] && break
    sleep 5
  done
  EXTRA_ARGS="${SERVE_ARGS:-}" nohup "$REPO/experiments/phase3/serve_vllm.sh" "$MODEL" "$PORT" "$NAME" \
    > "$LOGS/vllm_$tag.log" 2>&1 &
  sleep 20
  until curl -sf "http://127.0.0.1:$PORT/v1/models" > /dev/null; do
    if ! pgrep -f "$server" > /dev/null; then echo "[$tag] vllm died; see $LOGS/vllm_$tag.log"; return 1; fi
    sleep 5
  done
  echo "[$tag] server ready ($NAME on :$PORT)"
}

stage_time() {
  echo "[$1] done ($(( $(date +%s) - $2 ))s)"
}
