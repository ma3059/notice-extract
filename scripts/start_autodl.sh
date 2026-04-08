#!/usr/bin/env bash
set -euo pipefail

ROOT="${NOTICE_EXTRACT_ROOT:-/root/autodl-tmp/notice-extract}"
export NOTICE_EXTRACT_ROOT="$ROOT"
export APP_CONFIG="${APP_CONFIG:-$ROOT/configs/app.yaml}"
export MINERU_CONFIG="${MINERU_CONFIG:-$ROOT/configs/mineru.yaml}"
export MODELS_CONFIG="${MODELS_CONFIG:-$ROOT/configs/models.yaml}"
export FRONTEND_DIST_DIR="${FRONTEND_DIST_DIR:-$ROOT/frontend/dist}"
AUTO_INSTALL="${AUTO_INSTALL:-1}"
BUILD_FRONTEND="${BUILD_FRONTEND:-1}"

mkdir -p "$ROOT/models" "$ROOT/data/tmp" "$ROOT/data/tasks" "$ROOT/data/cache"

if [ "$AUTO_INSTALL" = "1" ]; then
  echo "[1/5] install backend dependencies"
  python -m pip install -U pip setuptools wheel
  python -m pip install -r "$ROOT/backend/requirements.txt"
else
  echo "[1/5] skip dependency installation (AUTO_INSTALL=$AUTO_INSTALL)"
fi

if [ "$AUTO_INSTALL" = "1" ]; then
  echo "[2/5] install runtime tools (vLLM / MinerU)"
  if ! python -c "import vllm" >/dev/null 2>&1; then
    python -m pip install -U vllm
  fi
  if ! command -v mineru >/dev/null 2>&1; then
    if ! command -v git >/dev/null 2>&1; then
      echo "git not found. Please install git first."
      exit 1
    fi
    TMP_DIR="$(mktemp -d)"
    git clone https://github.com/opendatalab/MinerU.git "$TMP_DIR/MinerU"
    python -m pip install -e "$TMP_DIR/MinerU[all]"
  fi
else
  echo "[2/5] skip runtime installation (AUTO_INSTALL=$AUTO_INSTALL)"
fi

if [ "$BUILD_FRONTEND" = "1" ]; then
  echo "[3/5] build frontend"
  if ! command -v npm >/dev/null 2>&1; then
    echo "npm not found. Please install Node.js 18+ on this AutoDL instance."
    exit 1
  fi
  cd "$ROOT/frontend"
  if [ ! -d "node_modules" ]; then
    npm ci
  else
    npm install
  fi
  npm run build
else
  echo "[3/5] skip frontend build (BUILD_FRONTEND=$BUILD_FRONTEND)"
fi

echo "[4/5] prepare startup env"
cd "$ROOT"

echo "[5/5] start unified backend+frontend service on :6006"
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 6006
