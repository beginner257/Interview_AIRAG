# AIRAG · 求职知识库问答与 Agent 工作流

面向求职场景的检索增强问答（A1）与多工具 Agent 工作流（A2）。

- **A1**：基于 7816 篇求职语料（JD / 面经 / 题库 / 技术笔记）做混合检索与重排，答案只依据检索片段生成，逐条标注引用编号；依据不足时直接回答「未找到相关内容」。
- **A2**：在 A1 之上编排 JD 解析、知识库检索、简历匹配、模拟面试题生成四步，带分支、重试、降级与全链路 trace。

## 项目特点

- **双链路设计**：A1 负责可溯源的 RAG 问答，A2 负责多工具 Agent 工作流，两者共享同一套检索底座。
- **混合检索 + 重排**：bge-m3 稠密向量与 BM25 关键词召回并行，RRF 融合后按文档类型分配配额，再由 bge-reranker-v2-m3 精排。
- **按类型配额召回**：针对 JD、面经、题库、笔记的体量差异设置召回上限，避免单一类型占满候选集。
- **结构化切分**：按标题层级切分，块长 400–800 字、相邻重叠 12%，表格整块保留。
- **引用溯源与拒答约束**：系统提示词强制结论标注 `[n]` 引用编号，资料不足时必须拒答。
- **规则与模型协同**：A2 中字段抽取、技能重合度等确定性部分用规则完成，语义判断交给模型，结果可解释、可复现。
- **工程化交付**：FastAPI 服务、Streamlit 双界面、Docker 部署、依赖锁定、27 项自动化测试与 CI 密钥扫描。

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

A2 在 A1 之上：`parse_jd` → `rag_search`（复用 A1）→ `match_resume` → `gen_questions`，状态机编排，每步记录 trace。

## 核心原理

### 1. 语料统一与切分

- `a1rag/ingest/convert_*` 将不同来源的 JSONL / HTML 统一转为 Markdown，并写入 `doc_id`、`doc_type`、标题等 frontmatter。
- `chunk` 先按 Markdown 标题层级拆成章节，再合并过短章节、切分过长章节：目标 400–800 字，相邻块重叠 12%，表格不拆分。
- 每个块生成 `chunk_id = <doc_id>#<序号>`，标题路径拼回块首，提升检索时的上下文命中率。

### 2. 混合召回与配额

- **稠密检索**：bge-m3 生成 1024 维归一化向量，存入 Chroma（cosine 距离）。
- **稀疏检索**：jieba 分词并过滤停用词后构建 BM25 倒排索引，负责公司名、岗位名、技术名词等精确匹配。
- **RRF 融合**：两路各取前 50 个候选，按 `Σ 1 / (60 + rank)` 计算融合分并排序，无需手工调整权重。
- **类型配额**：JD 12 / 面经 4 / 题库 2 / 笔记 2，共取 20 条进入重排；「求职经验」「笔试」默认不召回，可通过 `allow_types` 临时放开。

### 3. 重排与生成

- `bge-reranker-v2-m3` 作为 CrossEncoder 对 query–passage 逐对打分，取 top5；GPU 下模型以 fp16 加载。
- 生成阶段关闭思考模式，系统提示词约束：只依据给定片段回答、每条结论标注引用编号、资料不足时只回复「未找到相关内容」。
- 服务层解析答案中的 `[n]` 引用并返回对应片段（含 `title_path`、`doc_type`、`source_url`），同时给出 `refused` 标记。

### 4. A2 Agent 工作流

- **parse_jd**：先用规则抽取岗位、公司、城市、学历、经验等字段，规则缺失时由模型补全并记录字段来源。
- **rag_search**：用岗位名与公司名检索知识库中的面经与题库片段，检索不到时降级为仅基于 JD 出题。
- **match_resume**：规则计算 JD 技能与简历的重合度，再把重合结果与原文交给模型生成评分、差距清单和修改建议。
- **gen_questions**：结合 JD 要求与检索片段生成 8–12 道技术/项目/场景/行为题，每题标注依据来源。
- **编排**：固定状态机而非自由 ReAct 循环；JD 少于 120 字时返回追问；单个工具失败重试 2 次后降级，全过程写入 trace（步骤耗时、token、错误）。

### 5. 评测方法

自建 50 题评测集（40 题有答案 + 10 题知识库无答案），对比三种检索模式：

| 检索模式 | Recall@5 | MRR@5 | 回答正确率 | 拒答率 | 耗时 |
|---|---|---|---|---|---|
| 纯向量 | 92.5% | 0.856 | 87.5% | 100% | 84s |
| 混合检索（向量+BM25） | 100.0% | 0.904 | 92.5% | 100% | 48s |
| **混合 + 重排** | 100.0% | **0.988** | 92.5% | 100% | 79s |

- **Recall@5**：标准来源文档是否出现在 top5；**MRR@5**：标准来源文档首次出现排名的倒数均值。
- **回答正确率**：由 LLM-as-judge 按语义一致性判定；**拒答率**：无答案题中正确拒答的比例。
- 混合检索将 Recall@5 提升到 100%，重排进一步把 MRR 提升到 0.988；10 道无答案题在三组模式下均正确拒答。

评测集与结果保存在本地 `data/eval/`，可通过脚本重建与重跑：

```bash
python -m a1rag.eval.build_evalset      # 抽样 + 生成 50 题
python -m a1rag.eval.build_evalset fix  # 修正含指代词的题目
python -m a1rag.eval.run_eval           # 三组对比
```

## 数据构成

| 类别 | 数量 | 说明 |
|---|---|---|
| JD | 6599 篇 | 清洗、去重后的有效岗位描述 |
| 面经 | 120 篇 | 按内容标注为 面经 82 / 求职经验 34 / 笔试 4 |
| 题库 | 1075 题 | 技术题库与大厂面试题库 |
| 技术笔记 | 22 篇 | 自建技术笔记、求职规划与项目文档 |

合计 7816 篇，切分后 **13211 个检索块**。面经类数据入库前经过联系方式、学校名称、昵称等去标识化处理。

## 快速开始

```bash
# 1. 环境（Python 3.12）
python -m venv .venv
# torch 按机器二选一：
.venv/Scripts/pip install -r requirements-cpu.txt      # 无 GPU / Docker
.venv/Scripts/pip install -r requirements-cu124.txt    # NVIDIA GPU
.venv/Scripts/pip install -r requirements.txt

# 2. 配置 key
cp .env.example .env    # 填入 DEEPSEEK_API_KEY；可选设置 AIRAG_API_TOKEN

# 3. 转换语料 → 切分 → 建索引
python -m a1rag.ingest.convert_jd
python -m a1rag.ingest.convert_interview
python -m a1rag.ingest.convert_qbank
python -m a1rag.ingest.convert_notes
python -m a1rag.retrieval.index

# 4. 问答与评测
python -m a1rag.generation.rag
python -m a1rag.eval.run_eval

# 5. 服务
uvicorn api.main:app --port 8000
streamlit run ui/app.py                # A1 聊天界面
streamlit run ui/a2.py                 # A2 求职助手
```

外部语料源路径（`AIRAG_SRC_*`、`AIRAG_CRAWLER_SRC`、`AIRAG_RESUME_DIR`）在 `.env` 中配置，留空时使用 `data/raw/` 下的默认目录；crawler 脚本直接读取系统环境变量 `AIRAG_DATA_DIR`。

### API

| 接口 | 说明 |
|---|---|
| `POST /query` | 输入问题、检索模式、`top_k`，返回答案、引用编号与引用片段 |
| `POST /ingest` | 增量入库一篇文档（`doc_id`、`doc_type`、`title`、`content`），同步更新向量库与 BM25 索引 |
| `GET /health` | 健康检查 |

```bash
curl -X POST http://127.0.0.1:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question":"RAG 切分策略有哪些？","mode":"hybrid_rerank","top_k":5}'
```

设置 `AIRAG_API_TOKEN` 后，`/query` 与 `/ingest` 需携带请求头 `X-API-Token`。

### Docker

```bash
python -m a1rag.retrieval.index        # 先在宿主机建好索引
docker compose -f deploy/docker-compose.yml up -d
```

模型（6.4GB）与索引通过 volume 挂载，不打进镜像。compose 只启动 API 服务，界面在宿主机运行：

```bash
streamlit run ui/app.py
streamlit run ui/a2.py
```

API 端口默认只映射到 `127.0.0.1:8000`；需要对外访问时请自行修改 compose 端口，并在 `.env` 设置 `AIRAG_API_TOKEN`。

### 测试

```bash
pytest -q
```

覆盖切分、分词、面经分类、JD 规则字段、技能归一、docx 解析、评测集指代词校验、API 输入校验与 Token 鉴权；CI 同时执行 gitleaks 密钥扫描。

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
