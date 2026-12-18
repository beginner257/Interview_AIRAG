# 镜像只装代码和依赖，模型与数据通过 volume 挂载。
# 原因：bge-m3 + bge-reranker 合计 6.4GB，打进镜像会让镜像膨胀到 8GB 以上，
# 每次重建都要重新拷贝，得不偿失。
# 基础镜像可通过 --build-arg 覆盖，方便在拉不到 Docker Hub 的网络下换镜像源：
#   docker compose build --build-arg BASE_IMAGE=docker.m.daocloud.io/library/python:3.12-slim
ARG BASE_IMAGE=python:3.12-slim
FROM ${BASE_IMAGE}

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_ENDPOINT=https://hf-mirror.com

WORKDIR /app

# torch 装 CPU 版：容器里默认没有 GPU 直通（Windows + WSL2 需要额外配置
# nvidia-container-toolkit），CPU 版体积小得多，演示够用。
# 要用 GPU 的话把 requirements-cpu.txt 换成 requirements-cu124.txt。
COPY requirements.txt requirements-cpu.txt ./
RUN pip install --no-cache-dir -r requirements-cpu.txt \
        && pip install --no-cache-dir -r requirements.txt

# 以非 root 用户运行；/ingest 需要写入挂载的 data 目录，宿主机目录需对 uid 1000 可写
RUN useradd --create-home --uid 1000 appuser

COPY --chown=appuser:appuser config/ ./config/
COPY --chown=appuser:appuser a1rag/ ./a1rag/
COPY --chown=appuser:appuser a2agent/ ./a2agent/
COPY --chown=appuser:appuser api/ ./api/
COPY --chown=appuser:appuser ui/ ./ui/

EXPOSE 8000 8501

USER appuser

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
