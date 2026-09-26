#!/usr/bin/env bash
# Serve the language/vision model for all three roles on the GX10 (Phase 11).
#
# vLLM JIT-compiles kernels at startup and shells out to `ninja`, which lives in the venv's bin/.
# Calling `vllm` by absolute path is NOT enough: the venv's bin/ must be on PATH, or startup fails
# with "FileNotFoundError: ninja" after the weights have already loaded.
set -euo pipefail
VENV="${VLLM_VENV:-$HOME/vllm-env}"
export PATH="$VENV/bin:$HOME/.local/bin:$PATH"
exec vllm serve "${VLLM_MODEL:-nvidia/Qwen3.6-35B-A3B-NVFP4}" \
  --host 127.0.0.1 --port "${VLLM_PORT:-8000}" \
  --served-model-name "${VLLM_SERVED_NAME:-qwen3.6-35b-a3b-nvfp4}" \
  --gpu-memory-utilization "${VLLM_GPU_UTIL:-0.35}" \
  --max-model-len 32768 \
  --reasoning-parser qwen3
