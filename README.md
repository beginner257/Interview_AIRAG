# AIRAG · 求职知识库问答与 Agent 工作流

面向求职场景的检索增强问答（A1）+ 多工具 Agent 工作流（A2）。
答案只依据检索到的片段生成，每条结论标注引用编号；依据不足时直接说未找到，不编造。

## 架构

```
                    ┌─────────────────────────────────────┐
   原始语料          │  JD 6599 · 面经 120 · 笔记 22       │
   (jsonl/html/md)  │  题库 1075                          │
                    └──────────────┬──────────────────────┘
                                   │ convert_*  统一转 Markdown + frontmatter
                                   ▼
                    ┌─────────────────────────────────────┐
                    │  data/md/  7816 篇                   │
                    └──────────────┬──────────────────────┘
                                   │ chunk  按标题层级切 400–800 字
                                   │         重叠 10–15%，表格整块不拆
                                   ▼
              ┌────────────────────┴────────────────────┐
              ▼                                         ▼
   ┌─────────────────────┐                   ┌─────────────────────┐
   │ bge-m3 → Chroma     │                   │ jieba → BM25        │
   │ 稠密向量 1024 维     │                   │ 关键词精确命中       │
   └──────────┬──────────┘                   └──────────┬──────────┘
              └────────────────────┬────────────────────┘
                                   │ RRF 融合 → 按 doc_type 配额 → top20
                                   ▼
                    ┌─────────────────────────────────────┐
                    │  bge-reranker-v2-m3 重排 → top5     │
                    └──────────────┬──────────────────────┘
                                   ▼
                    ┌─────────────────────────────────────┐
                    │  DeepSeek 生成                       │
                    │  强制引用编号 + 拒答约束             │
                    └─────────────────────────────────────┘
```

A2 在 A1 之上：`parse_jd` → `rag_search`（调 A1）→ `match_resume` → `gen_questions`，
状态机编排，每步留 trace。

## 评测数据

50 题评测集（40 题有答案 + 10 题知识库无答案），三组对比：

| 检索模式 | Recall@5 | MRR@5 | 回答正确率 | 拒答率 | 耗时 |
|---|---|---|---|---|---|
| 纯向量 | 92.5% | 0.856 | 87.5% | 100% | 85s |
| 混合检索（向量+BM25） | 100.0% | 0.904 | 92.5% | 100% | 58s |
| **混合 + 重排** | 100.0% | **0.988** | 92.5% | 100% | 84s |

- **拒答率 100%**：10 道无答案题在三种模式下全部正确拒答，没有编造。
- 混合检索把 Recall@5 从 92.5% 拉到 100%；重排不再提升命中率，但把
  **MRR 从 0.904 提到 0.988**——也就是把标准来源文档更稳定地排到第一位。
  回答正确率三组分别是 87.5% / 92.5% / 92.5%，重排没有带来额外增益，
  说明当前错误主要不在排序，而在检索不到或题目本身有歧义。
- 判分方式是 LLM-as-judge，只判「是否语义一致」，存在判分偏差，不是绝对准确率。

### 评测集不随仓库提交

`data/eval/` 已在 `.gitignore` 里。原因是 40 道有答案题里约三分之一派生自
登录态采集的阿里 JD，按合规口径不进仓库。仓库保留生成与评测脚本，
在本地重跑即可重建：

```bash
python -m a1rag.eval.build_evalset      # 抽样 + 生成 50 题
python -m a1rag.eval.build_evalset fix  # 修正含指代词的题目
python -m a1rag.eval.run_eval           # 三组对比
```

上表数字由这三条命令在本地跑出。

### 为什么按 doc_type 分配召回配额

JD 有 11446 个检索块，面经只有 224 个、笔记 280 个。不设配额的话 top20 会被 JD
全部占满，面经和笔记永远召回不到。所以每轮召回按类型限额（JD 12 / 面经 4 /
题库 2 / 笔记 2），「求职经验」和「笔试」默认不召回——前者是建议不是知识。

### 评测集踩过的坑

首次生成的 40 道有答案题里，有 10 道用了「该岗位」「材料中」这类指代词，
脱离原文后根本无法理解——这些题实际是「无答案题」，会把正确率拉低。
修正生成规则（强制问题自包含）后重跑，指标才可信。这个坑在 `build_evalset.py`
的 `fix_deictic` 里有记录。

## 数据构成

| 类别 | 数量 | 说明 |
|---|---|---|
| JD | 6599 篇 | 源 7014 条中剔除无正文 165、无唯一键 81、重复 39 |
| 面经 | 120 篇 | 按内容重标为 面经 82 / 求职经验 34 / 笔试 4 |
| 题库 | 1075 题 | 从两个单页应用 HTML 的内嵌 JS 数组抽出 |
| 技术笔记 | 22 篇 | 含 15 篇自建技术笔记、4 篇求职规划、3 篇项目文档 |

合计 7816 篇，切分后 **13211 个检索块**。

### 数据质量说明

各来源字段名不统一（阿里 `description`、字节 `job_desc`、腾讯 `responsibility`），
逐个实测确认后映射。实际有效率差异很大：阿里/腾讯/牛客 100%，字节仅 10%，
猎聘 29%，cqbys 0%（26 条全无正文）。**有效 JD 是 6599 而非表面上的 6884。**

## 快速开始

```bash
# 1. 环境（Python 3.12）
python -m venv .venv
# torch 按机器二选一：
.venv/Scripts/pip install -r requirements-cpu.txt      # 无 GPU / Docker 演示
.venv/Scripts/pip install -r requirements-cu124.txt    # NVIDIA GPU
.venv/Scripts/pip install -r requirements.txt

# 2. 配置 key
cp .env.example .env    # 填入 DEEPSEEK_API_KEY；可选设置 AIRAG_API_TOKEN

# 3. 转换语料 → 切分 → 建索引
python -m a1rag.ingest.convert_jd
python -m a1rag.ingest.convert_interview
python -m a1rag.ingest.convert_qbank
python -m a1rag.ingest.convert_notes
python -m a1rag.retrieval.index        # 约 6 分钟（GPU）

# 4. 问答
python -m a1rag.generation.rag
python -m a1rag.eval.run_eval          # 三组对比评测

# 5. 服务
uvicorn api.main:app --port 8000
streamlit run ui/app.py                # A1 聊天界面
streamlit run ui/a2.py                 # A2 求职助手
```

Docker 一键部署：

```bash
python -m a1rag.retrieval.index        # 先在宿主机建好索引
docker compose -f deploy/docker-compose.yml up -d
```

模型（6.4GB）与索引通过 volume 挂载，不打进镜像。端口默认只映射到 `127.0.0.1`（8000 / 8501）；需要对外访问时请自行修改 compose 端口，并在 `.env` 设置 `AIRAG_API_TOKEN`（请求需带 `X-API-Token` 头）。

## 成本

| 环节 | 调用 | 费用 |
|---|---|---|
| 构建评测集 | 50 次 | 0.024 元 |
| 三组对比评测 | 270 次 | 0.117 元 |
| A2 单次全流程 | 3 次 | 0.019 元 |

开发期全流程不到 1 元。用 `deepseek-flash` 且在空闲时段（工作日 9–12、14–18 之外）
跑，费用减半。固定系统提示词让缓存命中率达到 70%。

## 目录结构

```
a1rag/
  ingest/      convert_jd / convert_interview / convert_qbank / convert_notes / chunk
  retrieval/   models（bge-m3 + reranker）/ index（Chroma + BM25）/ search（混合召回）
  generation/  llm（DeepSeek 客户端）/ rag（溯源生成）
  eval/        build_evalset / run_eval
a2agent/
  tools/       parse_jd / match_resume / rag_search / gen_questions / resume_loader
  graph/       orchestrator（状态机 + 分支 + 重试 + 降级）
  trace/       logger
api/  ui/  deploy/  config/  data/  tests/
```

## 已知限制

- **数仓方向面经只有 4 条**。知识库在 AI Agent 方向覆盖充分，数仓方向偏薄，
  A2 生成的面试题在这个方向会明显偏少。
- 判分用 LLM-as-judge，有偏差。
- 容器内默认用 CPU 版 torch，演示够用但慢；要 GPU 需配 nvidia-container-toolkit。
- 6GB 显存下 bge-m3 与 reranker 都转 fp16 才是 3.2GB；fp32 会被挤爆。
