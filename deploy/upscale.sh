#!/usr/bin/env bash
# Upscale a finished film to 1080p with SeedVR2, put its sound back, and encode it for YouTube.
#
#   deploy/upscale.sh <input.mp4> <output.mp4>
#
# Queues itself: if another SeedVR2 upscale is running, it waits for it to finish, so several can
# be scheduled at once. Run it detached - a 20-minute film takes more than a day:
#
#   setsid nohup deploy/upscale.sh in.mp4 out.mp4 > upscale.log 2>&1 < /dev/null &
#
# Needs the GPU to itself: stop vLLM and ComfyUI first (deploy/stop-services.sh).
#
# Settings (environment, with defaults):
#   SEEDVR2_DIR         the SeedVR2 checkout   ($HOME/ComfyUI/custom_nodes/ComfyUI-SeedVR2_VideoUpscaler)
#   SEEDVR2_MODELS      model folder           ($HOME/ComfyUI/models/SEEDVR2; downloaded on first use)
#   SEEDVR2_MODEL       model file             (seedvr2_ema_7b_fp16.safetensors)
#   SEEDVR2_RESOLUTION  output height          (1080)
#   COMFY_PYTHON        Python with SeedVR2's requirements ($HOME/comfy-env/bin/python)
set -u
IN="${1:?usage: upscale.sh <input.mp4> <output.mp4>}"
OUT="${2:?usage: upscale.sh <input.mp4> <output.mp4>}"
SEEDVR2_DIR="${SEEDVR2_DIR:-$HOME/ComfyUI/custom_nodes/ComfyUI-SeedVR2_VideoUpscaler}"
SEEDVR2_MODELS="${SEEDVR2_MODELS:-$HOME/ComfyUI/models/SEEDVR2}"
SEEDVR2_MODEL="${SEEDVR2_MODEL:-seedvr2_ema_7b_fp16.safetensors}"
SEEDVR2_RESOLUTION="${SEEDVR2_RESOLUTION:-1080}"
COMFY_PYTHON="${COMFY_PYTHON:-$HOME/comfy-env/bin/python}"
IN=$(realpath "$IN"); OUT=$(realpath -m "$OUT")
picture="${OUT%.mp4}-picture-only.mp4"
log() { echo "$(date '+%F %T') $*"; }

while pgrep -f '[i]nference_cli.py' > /dev/null; do sleep 30; done
log "upscaling $IN to ${SEEDVR2_RESOLUTION}p"
s=$(date +%s)
cd "$SEEDVR2_DIR"
# --chunk_size streams the film 330 frames at a time: a whole film at 1080p does not fit in
# memory. --cache_* keeps the models loaded between chunks.
"$COMFY_PYTHON" inference_cli.py "$IN" --output "$picture" \
  --model_dir "$SEEDVR2_MODELS" --dit_model "$SEEDVR2_MODEL" \
  --resolution "$SEEDVR2_RESOLUTION" --batch_size 33 --uniform_batch_size --temporal_overlap 3 \
  --chunk_size 330 --cache_dit --cache_vae --dit_offload_device cpu --vae_offload_device cpu \
  --video_backend ffmpeg || { log "SeedVR2 failed"; exit 1; }
log "SeedVR2 done in $(( ($(date +%s) - s) / 60 )) min"
# SeedVR2 writes picture only: take the sound from the input. Crop to exactly 16:9 (H3's frame is
# slightly wider) and encode the way YouTube recommends.
ffmpeg -nostdin -y -v error -i "$picture" -i "$IN" -map 0:v:0 -map 1:a:0 \
  -vf "crop=trunc(ih*16/9/2)*2:ih" -c:v libx264 -preset slow -crf 16 -profile:v high \
  -pix_fmt yuv420p -r 24 -c:a aac -b:a 320k -ar 48000 -movflags +faststart -shortest "$OUT" \
  && log "finished: $OUT" || { log "final encode failed"; exit 1; }
