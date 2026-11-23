#!/usr/bin/env bash
# Stop vLLM and ComfyUI if they are running, start both fresh, and wait until both answer.
#
#   deploy/restart-services.sh
#
# Settings (environment, with defaults):
#   MD_HOME       this repo on the box                ($HOME/movie-director)
#   COMFYUI_DIR   the ComfyUI checkout                ($HOME/ComfyUI)
#   COMFY_PYTHON  ComfyUI's Python                    ($HOME/comfy-env/bin/python)
#   VLLM_URL      where vLLM answers                  (http://127.0.0.1:8000)
#   COMFYUI_URL   where ComfyUI answers               (http://127.0.0.1:8188)
set -u
MD_HOME="${MD_HOME:-$HOME/movie-director}"
COMFYUI_DIR="${COMFYUI_DIR:-$HOME/ComfyUI}"
COMFY_PYTHON="${COMFY_PYTHON:-$HOME/comfy-env/bin/python}"
VLLM_URL="${VLLM_URL:-http://127.0.0.1:8000}"
COMFYUI_URL="${COMFYUI_URL:-http://127.0.0.1:8188}"
log() { echo "$(date '+%F %T') $*"; }

"$(dirname "$0")/stop-services.sh"
log "starting vLLM"
setsid nohup "$MD_HOME/deploy/serve-vllm.sh" > "$HOME/vllm.log" 2>&1 < /dev/null &
log "starting ComfyUI"
( cd "$COMFYUI_DIR" && setsid nohup "$COMFY_PYTHON" main.py --listen 127.0.0.1 --port 8188 \
    > "$HOME/comfyui.log" 2>&1 < /dev/null & )
v=000 c=000
for i in $(seq 1 180); do
  v=$(curl -s -m 3 -o /dev/null -w '%{http_code}' "$VLLM_URL/v1/models")
  c=$(curl -s -m 3 -o /dev/null -w '%{http_code}' "$COMFYUI_URL/system_stats")
  [ "$v" = 200 ] && [ "$c" = 200 ] && { log "both services up after $((i * 5))s"; exit 0; }
  sleep 5
done
log "services did not come up within 15 minutes: vllm=$v comfyui=$c (see ~/vllm.log, ~/comfyui.log)"
exit 1
