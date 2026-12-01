# Shared helpers for the Step 2B GPU scripts (sourced, not executed).
#
#   ensure_server <tag>    start experiments/phase3/serve_vllm.sh for $MODEL as $NAME on $PORT unless
#                          SKIP_SERVE is set or the server on $PORT already serves $NAME; logs to
#                          $LOGS/vllm_<tag>.log, the name vm_status.sh reads. Only the server on our
#                          port is killed (as run_p6.sh / run_p73.sh).
#   stage_time <label> <t0>  one "[label] ... (Ns)" line for the driver log.
#
# Needs REPO, LOGS, PORT, MODEL, NAME; optional SERVE_ARGS, TOOL_PARSER, VLLM, MIN_FREE_MB,
# CUDA_VISIBLE_DEVICES.

served_name() {  # the model name the server on $PORT serves, or nothing
  curl -sf -m 10 "http://127.0.0.1:$PORT/v1/models" 2>/dev/null \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["id"])' 2>/dev/null || true
}

ensure_server() {
  local tag=$1 gpu_idx server free
  gpu_idx=${CUDA_VISIBLE_DEVICES:-0}; gpu_idx=${gpu_idx%%,*}
  server="[v]llm serve .* --port $PORT( |$)"
  if [ -n "${SKIP_SERVE:-}" ]; then echo "[$tag] SKIP_SERVE: using the server on :$PORT"; return 0; fi
  if [ "$(served_name)" = "$NAME" ] && [ -z "${FORCE_RESTART:-}" ]; then
    echo "[$tag] $NAME already served on :$PORT"; return 0
  fi
  pkill -f "$server" || true
  for _ in $(seq 120); do
    free=$(nvidia-smi -i "$gpu_idx" --query-gpu=memory.free --format=csv,noheader,nounits | tr -d ' ')
    [ "$free" -ge "${MIN_FREE_MB:-30000}" ] && break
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
