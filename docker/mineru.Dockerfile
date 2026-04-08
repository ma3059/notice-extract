FROM python:3.11-slim

WORKDIR /app

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

# 基础系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc g++ make \
    git curl ca-certificates \
    libgl1 libglib2.0-0 \
  && rm -rf /var/lib/apt/lists/*

RUN pip3 install --no-cache-dir -U pip

# 安装 MinerU（按你的方式）
RUN git clone https://github.com/opendatalab/MinerU.git /opt/MinerU \
    && cd /opt/MinerU \
    && pip3 install -e .[all]

# 让 loader 更容易找到 CUDA driver（WSL/Toolkit 场景）
ENV LD_LIBRARY_PATH=/usr/lib/wsl/drivers:/usr/local/nvidia/lib64:/usr/local/nvidia/lib:/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH}

# 运行时修复脚本（关键：必须在容器启动后做）
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]

# 把 configs 放进镜像（你也会 volume 覆盖它，不冲突）
COPY configs /app/configs

# 默认给个命令，compose 会覆盖
CMD ["bash"]
