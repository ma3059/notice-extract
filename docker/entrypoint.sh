#!/usr/bin/env bash
set -euo pipefail

echo "[entrypoint] start..."

# 在 WSL2 + NVIDIA Container Toolkit 场景里，libcuda.so.1 常在这里
WSL_DRIVERS_DIR="/usr/lib/wsl/drivers"
TARGET_DIR="/usr/lib/x86_64-linux-gnu"

if [ -d "${WSL_DRIVERS_DIR}" ]; then
  CUDA_PATH="$(find "${WSL_DRIVERS_DIR}" -maxdepth 2 -name "libcuda.so.1" 2>/dev/null | head -n 1 || true)"
  if [ -n "${CUDA_PATH}" ]; then
    echo "[entrypoint] Found libcuda.so.1 at: ${CUDA_PATH}"
    ln -sf "${CUDA_PATH}" "${TARGET_DIR}/libcuda.so.1"
    ln -sf "${TARGET_DIR}/libcuda.so.1" "${TARGET_DIR}/libcuda.so"
    ldconfig
  else
    echo "[entrypoint] No libcuda.so.1 found under ${WSL_DRIVERS_DIR}"
  fi
else
  echo "[entrypoint] ${WSL_DRIVERS_DIR} not mounted"
fi

# 快速自检（不影响启动）
python - << 'PY'
import torch
print("[entrypoint] torch:", torch.__version__)
print("[entrypoint] cuda available:", torch.cuda.is_available())
if torch.cuda.is_available():
    print("[entrypoint] device:", torch.cuda.get_device_name(0))
PY

echo "[entrypoint] exec: $*"
exec "$@"
