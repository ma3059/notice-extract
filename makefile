SHELL := /bin/bash

ROOT ?= /martin/notice-extract
API_HOST ?= 0.0.0.0
API_PORT ?= 6006
VLLM_HOST ?= 127.0.0.1
VLLM_PORT ?= 8000
MODEL_PATH ?= /martin/notice-extract/models/Qwen3-14B-AWQ
MODEL_NAME ?= extractor
PUBLIC_IP ?= 118.31.111.71
CONDA_ENV_NAME ?= notice

.PHONY: help
help:
	@echo "Targets:"
	@echo "  make init-up    # 首次：安装依赖并启动系统"
	@echo "  make init       # 首次：仅安装依赖"
	@echo "  make up         # 启动 vLLM + API（本机直跑）"
	@echo "  make down       # 停止 vLLM + API"
	@echo "  make health     # 检查 API 健康"
	@echo "  make models     # 检查 vLLM /v1/models"
	@echo "  make logs       # 查看运行日志"
	@echo "  make front      # 前端开发模式"

.PHONY: init-up init up down health models logs front
init-up: init up

init:
	NOTICE_EXTRACT_ROOT=$(ROOT) \
	bash scripts/bootstrap_aliyun.sh

up:
	NOTICE_EXTRACT_ROOT=$(ROOT) \
	VLLM_HOST=$(VLLM_HOST) \
	VLLM_PORT=$(VLLM_PORT) \
	API_HOST=$(API_HOST) \
	API_PORT=$(API_PORT) \
	MODEL_PATH=$(MODEL_PATH) \
	PUBLIC_IP=$(PUBLIC_IP) \
	MODEL_NAME=$(MODEL_NAME) \
	CONDA_ENV_NAME=$(CONDA_ENV_NAME) \
	AUTO_BUILD_FRONTEND=1 \
	bash scripts/start_aliyun.sh

down:
	-pkill -f "vllm serve.*$(MODEL_NAME)"
	-pkill -f "vllm serve"
	-pkill -f "vllm.entrypoints.openai.api_server"
	-pkill -f "uvicorn backend.app.main:app"
	-rm -f $(ROOT)/data/tmp/vllm.pid

health:
	curl -s http://localhost:$(API_PORT)/health || true; echo

models:
	curl -s http://localhost:$(VLLM_PORT)/v1/models || true; echo

logs:
	@echo "vLLM log: $(ROOT)/data/tmp/vllm-runtime.log"
	@echo "API log:  $(ROOT)/data/tmp/api-runtime.log"
	@mkdir -p $(ROOT)/data/tmp
	@touch $(ROOT)/data/tmp/vllm-runtime.log $(ROOT)/data/tmp/api-runtime.log
	@echo "Following logs... press Ctrl+C to stop."
	@tail -n +1 -F $(ROOT)/data/tmp/vllm-runtime.log $(ROOT)/data/tmp/api-runtime.log

front:
	cd frontend && npm run dev -- --host 0.0.0.0 --port 5173
