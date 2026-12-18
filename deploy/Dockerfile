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
# 要用 GPU 的话把下面这行换成 requirements.txt 里的 cu124 版本。
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install --no-cache-dir \
        chromadb==1.5.9 \
        sentence-transformers==6.3.0 \
        rank-bm25==0.2.2 \
        jieba==0.42.1 \
        openai \
        python-dotenv \
        fastapi \
        uvicorn \
        streamlit

COPY config/ ./config/
COPY a1rag/ ./a1rag/
COPY a2agent/ ./a2agent/
COPY api/ ./api/
COPY ui/ ./ui/

EXPOSE 8000 8501

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
