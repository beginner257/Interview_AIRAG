"""match_resume：简历与 JD 的匹配评分与差距清单。

对应文档 A2 输出四件套里的「简历匹配评分与差距清单」。

做法：先用规则算技能重合度（确定、可复现、不花钱），再把结果作为事实喂给模型
做差距分析和评分。模型只做语义判断，不负责"数"技能——这样评分有据可依，
也避免模型编造简历里没有的技能。
"""
from __future__ import annotations

import re
from typing import Any

from a1rag.generation.llm import Usage, chat_text
from a2agent.tools.schemas import Gap, JDProfile, MatchResult

# 技能归一：同义词映射到同一个键，避免「LLM」和「大模型」被算成两个技能
ALIASES = {
    "大模型": "llm", "llm": "llm", "大语言模型": "llm",
    "langchain": "langchain", "langgraph": "langgraph",
    "向量数据库": "vectordb", "向量库": "vectordb", "chroma": "vectordb",
    "milvus": "vectordb", "qdrant": "vectordb",
    "检索增强": "rag", "rag": "rag",
    "智能体": "agent", "agent": "agent",
    "实时计算": "flink", "flink": "flink",
    "spark": "spark", "hive": "hive",
    "数据仓库": "datawarehouse", "数仓": "datawarehouse",
    "维度建模": "datamodeling", "建模": "datamodeling",
    "docker": "docker", "kubernetes": "k8s", "k8s": "k8s",
    "python": "python", "java": "java", "golang": "go", "go": "go",
    "c++": "cpp", "cpp": "cpp", "sql": "sql", "mysql": "mysql",
    "redis": "redis", "kafka": "kafka", "fastapi": "fastapi",
    "streamlit": "streamlit", "duckdb": "duckdb",
    "function calling": "functioncalling", "工具调用": "functioncalling",
    "提示词": "prompt", "prompt": "prompt",
    "微调": "finetune", "finetune": "finetune", "lora": "finetune",
    "评测": "evaluation", "评估": "evaluation", "evaluation": "evaluation",
}

PROMPT = """你是一名资深技术面试官。请根据下面的信息，给出简历与 JD 的匹配分析。

JD 技能要求：{jd_skills}
简历技能：{resume_skills}
规则计算的技能重合度：{overlap:.0%}（命中 {hit}/{total}）

JD 原文：
{jd}

简历原文：
{resume}

只输出 JSON，不要任何解释：
{{
  "score": 0-100 的整数,
  "matched": ["简历里已经满足的要求"],
  "gaps": [
    {{"requirement": "JD 的一条要求", "status": "满足/部分满足/缺失",
      "evidence": "简历里的依据，没有就写「简历未体现」",
      "suggestion": "怎么补"}}
  ],
  "summary": "两句话总结"
}}

要求：gaps 必须来自 JD 原文里的要求，不要编造 JD 没提的东西。
status 为「缺失」时，evidence 必须写「简历未体现」。"""


def normalize(skill: str) -> str:
    s = skill.strip().lower()
    s = re.sub(r"[\s\-_/]+", "", s)
    return ALIASES.get(s, ALIASES.get(skill.strip().lower(), s))


def skill_overlap(jd_skills: list[str], resume_text: str) -> tuple[list[str], list[str]]:
    """规则计算：JD 技能里哪些在简历中命中。返回 (命中, 未命中)。"""
    haystack = normalize(resume_text)
    raw_lower = resume_text.lower()
    hit, miss = [], []
    for s in jd_skills:
        key = normalize(s)
        if key in haystack or s.lower() in raw_lower:
            hit.append(s)
        else:
            miss.append(s)
    return hit, miss


def match_resume(jd: JDProfile, resume_text: str,
                 usage: Usage | None = None) -> MatchResult:
    import json

    hit, miss = skill_overlap(jd.skills, resume_text)
    total = max(len(jd.skills), 1)

    text = chat_text(
        [{"role": "user", "content": PROMPT.format(
            jd_skills=", ".join(jd.skills) or "（未抽取到）",
            resume_skills=", ".join(hit) or "（未命中）",
            overlap=len(hit) / total,
            hit=len(hit), total=total,
            jd=jd.raw[:4000], resume=resume_text[:4000],
        )}],
        usage=usage, max_tokens=1800,
    )
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return MatchResult(score=0, matched=hit,
                           summary="模型返回解析失败，仅给出规则命中结果")
    try:
        d = json.loads(m.group())
    except json.JSONDecodeError:
        return MatchResult(score=0, matched=hit,
                           summary="模型返回 JSON 解析失败，仅给出规则命中结果")

    gaps = [
        Gap(requirement=str(g.get("requirement", "")),
            status=str(g.get("status", "")),
            evidence=str(g.get("evidence", "")),
            suggestion=str(g.get("suggestion", "")))
        for g in (d.get("gaps") or []) if isinstance(g, dict)
    ]
    return MatchResult(
        score=int(d.get("score") or 0),
        matched=[str(x) for x in (d.get("matched") or hit)],
        gaps=gaps,
        summary=str(d.get("summary") or ""),
    )
