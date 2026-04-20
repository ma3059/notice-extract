#!/usr/bin/env bash
set -euo pipefail

ROOT="${NOTICE_EXTRACT_ROOT:-/martin/notice-extract}"
APP_CONFIG="${APP_CONFIG:-$ROOT/configs/app.yaml}"
MINERU_CONFIG="${MINERU_CONFIG:-$ROOT/configs/mineru.yaml}"
MODELS_CONFIG="${MODELS_CONFIG:-$ROOT/configs/models.yaml}"
FRONTEND_DIST_DIR="${FRONTEND_DIST_DIR:-$ROOT/frontend/dist}"

VLLM_HOST="${VLLM_HOST:-127.0.0.1}"
VLLM_PORT="${VLLM_PORT:-8000}"
API_HOST="${API_HOST:-0.0.0.0}"
API_PORT="${API_PORT:-6006}"
MODEL_PATH="${MODEL_PATH:-/martin/notice-extract/models/Qwen3-14B-AWQ}"
MODEL_NAME="${MODEL_NAME:-extractor}"
PUBLIC_IP="${PUBLIC_IP:-118.31.111.71}"
AUTO_BUILD_FRONTEND="${AUTO_BUILD_FRONTEND:-0}"
VLLM_EXTRA_ARGS="${VLLM_EXTRA_ARGS:---quantization awq_marlin --enforce-eager --trust-remote-code --tokenizer-mode slow}"
VLLM_REASONING_PARSER="${VLLM_REASONING_PARSER:-qwen3}"
VLLM_CHAT_TEMPLATE_KWARGS="${VLLM_CHAT_TEMPLATE_KWARGS:-{\"enable_thinking\": false}}"
CONDA_ENV_NAME="${CONDA_ENV_NAME:-notice}"
CONDA_PREFIX_DEFAULT="/root/miniconda3/envs/${CONDA_ENV_NAME}"

VLLM_PID_FILE="${VLLM_PID_FILE:-$ROOT/data/tmp/vllm.pid}"
API_PID_FILE="${API_PID_FILE:-$ROOT/data/tmp/api.pid}"

if ! command -v vllm >/dev/null 2>&1; then
  if [ -x "${CONDA_PREFIX_DEFAULT}/bin/vllm" ]; then
    export PATH="${CONDA_PREFIX_DEFAULT}/bin:${PATH}"
    echo "[env] use conda env: ${CONDA_ENV_NAME} (${CONDA_PREFIX_DEFAULT})"
  fi
fi

mkdir -p "$ROOT/data/tmp" "$ROOT/data/tasks" "$ROOT/data/cache" "$ROOT/data/.cache/huggingface/hub"

# -----------------------------
# 强制清理代理污染
# -----------------------------
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY || true

# no_proxy 可保留，本身不是问题
export no_proxy="${no_proxy:-127.0.0.1,localhost,118.31.111.71}"

# 强制让 HF / transformers 优先走本地缓存
export HF_HOME="${HF_HOME:-$ROOT/data/.cache/huggingface}"
export HUGGINGFACE_HUB_CACHE="${HUGGINGFACE_HUB_CACHE:-$ROOT/data/.cache/huggingface/hub}"
export HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"
export TRANSFORMERS_OFFLINE="${TRANSFORMERS_OFFLINE:-1}"

# 给子进程明确当前项目根目录与配置
export NOTICE_EXTRACT_ROOT="$ROOT"
export APP_CONFIG="$APP_CONFIG"
export MINERU_CONFIG="$MINERU_CONFIG"
export MODELS_CONFIG="$MODELS_CONFIG"
export FRONTEND_DIST_DIR="$FRONTEND_DIST_DIR"
export VLLM_BASE_URL="http://${VLLM_HOST}:${VLLM_PORT}/v1"

is_http_ok() {
  local url="$1"
  curl -fsS "$url" >/dev/null 2>&1
}

wait_http_ok() {
  local url="$1"
  local max_wait="${2:-180}"
  local waited=0
  while ! is_http_ok "$url"; do
    sleep 2
    waited=$((waited + 2))
    if [ "$waited" -ge "$max_wait" ]; then
      echo "timeout waiting url: $url"
      return 1
    fi
  done
  return 0
}

if ! command -v vllm >/dev/null 2>&1; then
  echo "vllm command not found. Please install vllm in current python environment."
  exit 1
fi

if ! command -v python >/dev/null 2>&1; then
  echo "python command not found in current PATH."
  exit 1
fi

if ! command -v mineru >/dev/null 2>&1; then
  echo "mineru command not found. Please install MinerU first."
  exit 1
fi

if [ ! -d "$MODEL_PATH" ]; then
  echo "model path not found: $MODEL_PATH"
  exit 1
fi

CHAT_TEMPLATE_ARGS=()
if vllm serve --help 2>&1 | grep -q -- "--default-chat-template-kwargs"; then
  CHAT_TEMPLATE_ARGS=(--default-chat-template-kwargs "$VLLM_CHAT_TEMPLATE_KWARGS")
elif vllm serve --help 2>&1 | grep -q -- "--chat-template-kwargs"; then
  CHAT_TEMPLATE_ARGS=(--chat-template-kwargs "$VLLM_CHAT_TEMPLATE_KWARGS")
else
  echo "[vLLM] warning: chat-template kwargs flag not supported by this vLLM version, skip."
fi

if is_http_ok "http://${VLLM_HOST}:${VLLM_PORT}/v1/models"; then
  echo "[vLLM] already running at ${VLLM_HOST}:${VLLM_PORT}"
else
  echo "[vLLM] starting model: $MODEL_PATH"
  nohup vllm serve \
    "$MODEL_PATH" \
    --served-model-name "$MODEL_NAME" \
    --host "$VLLM_HOST" \
    --port "$VLLM_PORT" \
    --reasoning-parser "$VLLM_REASONING_PARSER" \
    "${CHAT_TEMPLATE_ARGS[@]}" \
    --max-model-len 20480 \
    --gpu-memory-utilization 0.75 \
    --tensor-parallel-size 1 \
    $VLLM_EXTRA_ARGS \
    > "$ROOT/data/tmp/vllm-runtime.log" 2>&1 &
  echo $! > "$VLLM_PID_FILE"
  echo "[vLLM] pid: $(cat "$VLLM_PID_FILE")"
fi

echo "[vLLM] waiting ready..."
wait_http_ok "http://${VLLM_HOST}:${VLLM_PORT}/v1/models" 240

if [ "$AUTO_BUILD_FRONTEND" = "1" ] && [ -d "$ROOT/frontend" ]; then
  if [ ! -f "$FRONTEND_DIST_DIR/index.html" ] && command -v npm >/dev/null 2>&1; then
    echo "[frontend] dist not found, building..."
    (cd "$ROOT/frontend" && npm install && npm run build)
  fi
fi

if is_http_ok "http://127.0.0.1:${API_PORT}/health"; then
  echo "[API] already running at 127.0.0.1:${API_PORT}"
else
  echo "[API] starting on ${API_HOST}:${API_PORT}"
  nohup python -m uvicorn backend.app.main:app \
    --host "$API_HOST" \
    --port "$API_PORT" \
    > "$ROOT/data/tmp/api-runtime.log" 2>&1 &
  echo $! > "$API_PID_FILE"
  echo "[API] pid: $(cat "$API_PID_FILE")"
fi

echo "[API] waiting ready..."
wait_http_ok "http://127.0.0.1:${API_PORT}/health" 120

echo "done"
echo "local api:  http://127.0.0.1:${API_PORT}"
echo "public api: http://${PUBLIC_IP}:${API_PORT}"
echo "models:     http://${VLLM_HOST}:${VLLM_PORT}/v1/models"
echo "tip: ensure aliyun security-group allows tcp ${API_PORT}"
