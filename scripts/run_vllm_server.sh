#!/usr/bin/env bash
set -euo pipefail

MODEL_PATH="${MODEL_PATH:-Qwen/Qwen2.5-Coder-1.5B-Instruct}"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"
API_KEY="${MODEL_API_KEY:-EMPTY}"

echo "Starting vLLM server"
echo "MODEL_PATH=${MODEL_PATH}"
echo "HOST=${HOST}"
echo "PORT=${PORT}"

case "${PREFIX_CACHING:-on}" in
  on) CACHE_FLAG=--enable-prefix-caching ;;
  off) CACHE_FLAG=--no-enable-prefix-caching ;;
  *) echo "Set PREFIX_CACHING to on or off" >&2; exit 2 ;;
esac

vllm serve "$MODEL_PATH" \
  "$CACHE_FLAG" \
  --host "$HOST" \
  --port "$PORT" \
  --api-key "$API_KEY"
