FROM python:3.11-slim

WORKDIR /app

# 系统依赖（按需增减）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice \
    fonts-noto-cjk \
    curl ca-certificates git \
  && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir docker httpx


COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# 代码挂载运行（compose volumes），这里只放入口点环境
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

EXPOSE 8002

