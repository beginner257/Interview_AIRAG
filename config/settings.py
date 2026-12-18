"""全局配置。所有路径与阈值集中在此，其他模块不硬编码。

路径分两类：
  - SRC_*  外部源数据（用户提供，只读，本项目不修改）
  - ROOT 下 项目自身产物
"""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _env_path(name: str, default: Path) -> Path:
    """读取环境变量里的路径；未设置或为空时回落到项目内默认目录。"""
    value = os.getenv(name, "").strip()
    return Path(value) if value else default

# ---------- 项目内产物 ----------
DATA_RAW = ROOT / "data" / "raw"          # 本地全量原始副本（.gitignore）
DATA_MD = ROOT / "data" / "md"            # 统一 Markdown + frontmatter
DATA_SAMPLE = ROOT / "data" / "sample"    # 仓库抽样（合规子集）
CHROMA_DIR = ROOT / "data" / "chroma"     # 向量库持久化
BM25_PATH = ROOT / "data" / "bm25.pkl"    # BM25 索引
MODELS_DIR = ROOT / "models"              # 本地模型缓存

# ---------- 外部源数据（只读） ----------
# 实际路径通过 .env 或环境变量配置；仓库默认只指向 data/raw 下的占位目录
SRC_RAG_DATA = _env_path("AIRAG_SRC_RAG_DATA", ROOT / "data" / "raw" / "rag_data")
SRC_QBANK = _env_path("AIRAG_SRC_QBANK", ROOT / "data" / "raw" / "qbank")
SRC_NOTES = SRC_QBANK / "technology"
SRC_PLANNING = _env_path("AIRAG_SRC_PLANNING", ROOT / "data" / "raw" / "planning")
SRC_CHARGEOPS_DOCS = _env_path("AIRAG_SRC_CHARGEOPS_DOCS", ROOT / "data" / "raw" / "chargeops_docs")

# ---------- 模型 ----------
HF_ENDPOINT = "https://hf-mirror.com"     # huggingface.co 实测不可达，走镜像
EMBED_MODEL = "BAAI/bge-m3"
RERANK_MODEL = "BAAI/bge-reranker-v2-m3"

# ---------- 切分（对应文档第 2 步） ----------
CHUNK_MIN = 400      # 字
CHUNK_MAX = 800
CHUNK_OVERLAP = 0.12  # 相邻块重叠比例，落在文档要求的 10%–15% 区间

# ---------- 检索（对应文档第 4 步） ----------
RECALL_TOP_K = 20
RERANK_TOP_K = 5

# 按 doc_type 分配召回配额。JD 有 11496 块，面经只有 224 块、笔记 284 块，
# 不设配额的话 top20 会被 JD 全部占满，面经和笔记永远召回不到。
# 未列出的类型（求职经验、笔试）默认不召回：前者是建议不是知识，
# 后者只在明确问笔试题时才需要，用 allow_types 临时放开。
RECALL_QUOTA = {
    "jd": 12,
    "面经": 4,
    "qbank": 2,
    "note": 2,
}
