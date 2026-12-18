"""本地模型加载：bge-m3 嵌入 + bge-reranker-v2-m3 重排。

huggingface.co 在本机实测不可达（curl 超时），hf-mirror.com 可达，
所以在导入 huggingface_hub 之前把 HF_ENDPOINT 指到镜像。
模型缓存在项目内 models/ 目录，不污染全局缓存。
"""
from __future__ import annotations

import os
from functools import lru_cache

from config.settings import EMBED_MODEL, HF_ENDPOINT, MODELS_DIR, RERANK_MODEL

os.environ.setdefault("HF_ENDPOINT", HF_ENDPOINT)
os.environ.setdefault("HF_HOME", str(MODELS_DIR))

MODELS_DIR.mkdir(parents=True, exist_ok=True)


def _cached(name: str) -> bool:
    """模型是否已在本地缓存里。"""
    return (MODELS_DIR / f"models--{name.replace('/', '--')}").exists()


# 模型已在本地时切到离线模式。
# 实测 hf-mirror 有 1 万次/5 分钟的 API 配额，首次下载会把配额耗尽，之后每次加载
# 都要撞 429 并等 120 秒重试——整轮索引构建因此卡死过 50 分钟。离线后不再发任何请求。
if _cached(EMBED_MODEL) and _cached(RERANK_MODEL):
    os.environ.setdefault("HF_HUB_OFFLINE", "1")


def _device() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


@lru_cache(maxsize=1)
def get_embedder():
    """bge-m3，输出 1024 维稠密向量。GPU 上用 fp16 省显存。"""
    import torch
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(
        EMBED_MODEL,
        device=_device(),
        cache_folder=str(MODELS_DIR),
    )
    if _device() == "cuda":
        model.half()
    return model


@lru_cache(maxsize=1)
def get_reranker():
    """bge-reranker-v2-m3，CrossEncoder，输出 query-passage 相关性分数。

    同样转 fp16：fp32 下它占约 2.3GB，加上嵌入模型 1.2GB，在 6GB 显存上
    和其他占用 GPU 的程序（比如动态壁纸）一起跑会被挤爆，表现为进程静默卡死
    而不是报 OOM。实测切 fp16 后总占用从 5.7GB 降到 3.2GB。
    """
    from sentence_transformers import CrossEncoder

    model = CrossEncoder(
        RERANK_MODEL,
        device=_device(),
        cache_folder=str(MODELS_DIR),
    )
    # 检索块最长 1161 token，1024 足够；不设的话按 8192 预留，容易触发显存峰值
    model.max_length = 1024
    if _device() == "cuda":
        model.model.half()
    return model


if __name__ == "__main__":
    import torch

    print(f"HF_ENDPOINT = {os.environ['HF_ENDPOINT']}")
    print(f"device      = {_device()}")
    if _device() == "cuda":
        print(f"GPU         = {torch.cuda.get_device_name(0)}")

    print("\n加载 bge-m3 ...")
    emb = get_embedder()
    vec = emb.encode(["RAG 切分策略有哪些？", "岗位职责：负责数据仓库模型设计"],
                     normalize_embeddings=True)
    print(f"  输出形状 {vec.shape}  dtype {vec.dtype}")
    sim = float(vec[0] @ vec[1])
    print(f"  两条不相关文本的余弦相似度 {sim:.4f}（应明显小于 1）")

    print("\n加载 bge-reranker-v2-m3 ...")
    rr = get_reranker()
    pairs = [
        ("RAG 切分策略有哪些？", "切分决定了 RAG 的召回上限，常见五种切法：固定长度、按结构、语义切分、父子块、按业务单元。"),
        ("RAG 切分策略有哪些？", "岗位职责：负责电机控制器的单板功能电路设计与调试。"),
    ]
    scores = rr.predict(pairs)
    print(f"  相关片段得分 {scores[0]:.4f}  无关片段得分 {scores[1]:.4f}")
    assert scores[0] > scores[1], "重排模型未能区分相关与无关片段"

    if _device() == "cuda":
        print(f"\n显存占用 {torch.cuda.memory_allocated() / 1024 ** 3:.2f} GB / "
              f"{torch.cuda.get_device_properties(0).total_memory / 1024 ** 3:.1f} GB")
    print("\n模型自检通过")
