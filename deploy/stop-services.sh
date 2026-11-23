#!/usr/bin/env bash
# Stop vLLM and ComfyUI, freeing the GPU for other work such as upscaling.
#
#   deploy/stop-services.sh
#
# The bracketed patterns ('[v]llm') keep pkill from matching the shell that runs it: over ssh,
# a plain `pkill -f vllm` can kill your own session.
pkill -f '[v]llm serve'
pkill -f '[m]ain.py --listen'
for _ in $(seq 1 30); do
  pgrep -f '[v]llm serve|[m]ain.py --listen' > /dev/null || break
  sleep 2
done
pkill -9 -f '[v]llm serve'
pkill -9 -f '[m]ain.py --listen'
echo "$(date '+%F %T') vLLM and ComfyUI stopped"
