#!/usr/bin/env bash
set -euo pipefail

ROOT="${NOTICE_EXTRACT_ROOT:-/martin/notice-extract}"
PYTHON_BIN="${PYTHON_BIN:-python}"
AUTO_APT="${AUTO_APT:-1}"
MARKER="$ROOT/data/.bootstrap_done"
APT_OPTS='-o Acquire::http::Proxy=false -o Acquire::https::Proxy=false'
MINERU_GIT_URLS="${MINERU_GIT_URLS:-https://github.com/opendatalab/MinerU.git https://ghproxy.com/https://github.com/opendatalab/MinerU.git}"
USE_CN_MIRROR="${USE_CN_MIRROR:-1}"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://mirrors.aliyun.com/pypi/simple/}"
PIP_TRUSTED_HOST="${PIP_TRUSTED_HOST:-mirrors.aliyun.com}"
NPM_REGISTRY="${NPM_REGISTRY:-https://registry.npmmirror.com}"

echo "[bootstrap] root: $ROOT"
mkdir -p "$ROOT/data" "$ROOT/data/tmp" "$ROOT/data/tasks" "$ROOT/data/cache"

if [ -f "$MARKER" ]; then
  echo "[bootstrap] marker exists: $MARKER"
  echo "[bootstrap] dependencies were already installed before, skip."
  exit 0
fi

unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY no_proxy NO_PROXY || true

PIP_MIRROR_ARGS=()
if [ "$USE_CN_MIRROR" = "1" ]; then
  PIP_MIRROR_ARGS=( -i "$PIP_INDEX_URL" --trusted-host "$PIP_TRUSTED_HOST" )
  echo "[bootstrap] use pip mirror: $PIP_INDEX_URL"
fi

install_mineru_with_git() {
  local tmp_dir
  tmp_dir="$(mktemp -d)"
  for repo in $MINERU_GIT_URLS; do
    echo "[bootstrap] try clone MinerU from: $repo"
    if git clone --depth 1 "$repo" "$tmp_dir/MinerU"; then
      "$PYTHON_BIN" -m pip install "${PIP_MIRROR_ARGS[@]}" -e "$tmp_dir/MinerU[all]" && return 0
    fi
  done
  return 1
}

if [ "$AUTO_APT" = "1" ] && command -v apt-get >/dev/null 2>&1; then
  echo "[bootstrap] install system packages via apt-get"
  export DEBIAN_FRONTEND=noninteractive
  apt-get $APT_OPTS update
  apt-get $APT_OPTS install -y --no-install-recommends \
    curl \
    git \
    build-essential \
    libreoffice \
    fonts-noto-cjk || {
      echo "[bootstrap] apt full install failed, retry with minimal packages (without libreoffice/fonts)"
      apt-get $APT_OPTS install -y --no-install-recommends \
        curl \
        git \
        build-essential
      echo "[bootstrap] warning: libreoffice not installed, docx->pdf may fail until you install it manually."
    }
fi

echo "[bootstrap] install backend python deps"
"$PYTHON_BIN" -m pip install "${PIP_MIRROR_ARGS[@]}" -U pip setuptools wheel
"$PYTHON_BIN" -m pip install "${PIP_MIRROR_ARGS[@]}" -r "$ROOT/backend/requirements.txt"

echo "[bootstrap] install vllm"
"$PYTHON_BIN" -m pip install "${PIP_MIRROR_ARGS[@]}" -U vllm

if ! command -v mineru >/dev/null 2>&1; then
  echo "[bootstrap] mineru command not found, try install mineru[all] from pip first"
  "$PYTHON_BIN" -m pip install "${PIP_MIRROR_ARGS[@]}" -U "mineru[all]" || true
fi

if ! command -v mineru >/dev/null 2>&1; then
  echo "[bootstrap] mineru[all] failed, try plain mineru"
  "$PYTHON_BIN" -m pip install "${PIP_MIRROR_ARGS[@]}" -U mineru || true
fi

if ! command -v mineru >/dev/null 2>&1; then
  echo "[bootstrap] pip mineru failed, try install magic-pdf"
  "$PYTHON_BIN" -m pip install "${PIP_MIRROR_ARGS[@]}" -U "magic-pdf[full]" || true
fi

if ! command -v mineru >/dev/null 2>&1; then
  echo "[bootstrap] pip install failed, fallback to git source install"
  if ! install_mineru_with_git; then
    echo "[bootstrap] MinerU install failed."
    echo "[bootstrap] You can retry with mirror, example:"
    echo "  MINERU_GIT_URLS='https://ghproxy.com/https://github.com/opendatalab/MinerU.git' make init"
    exit 1
  fi
fi

if command -v npm >/dev/null 2>&1; then
  echo "[bootstrap] install frontend deps and build"
  cd "$ROOT/frontend"
  if [ "$USE_CN_MIRROR" = "1" ]; then
    npm config set registry "$NPM_REGISTRY"
    echo "[bootstrap] use npm mirror: $NPM_REGISTRY"
  fi
  if [ ! -d node_modules ]; then
    npm install
  else
    npm install
  fi
  npm run build
else
  echo "[bootstrap] npm not found, skip frontend build"
fi

date '+%F %T %z' > "$MARKER"
echo "[bootstrap] done"
