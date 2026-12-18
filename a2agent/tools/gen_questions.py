"""gen_questions：针对某个 JD 生成模拟面试题清单。

对应文档 A2 输出四件套里的「针对该 JD 的模拟面试题清单」。

题目必须可追溯：每道题都要标明依据——是来自 JD 要求、还是来自知识库里
真实问过的面经或题库。凭空生成的题没有价值，面试时也讲不清。

流程：先检索相关面经与题库片段，再让模型基于「JD 要求 + 检索片段」出题。
检索不到面经时如实降级，只基于 JD 要求出题，并在 note 里说明。
"""
from __future__ import annotations

import json
import re
from typing import Any

from a1rag.generation.llm import Usage, chat_text
from a2agent.tools.schemas import JDProfile, Question, QuestionSet

PROMPT = """你是一名资深技术面试官。请针对下面这个岗位生成模拟面试题。

岗位：{job_name}（{company}）
技能要求：{skills}
任职要求：
{requirements}

知识库中该岗位方向真实问过的题目（供参考，可借鉴风格和深度）：
{contexts}

只输出 JSON，不要任何解释：
{{
  "questions": [
    {{"question": "题目", "category": "技术/项目/场景/行为",
      "why": "为什么这个岗位会问这道题",
      "source": "依据：JD要求 / 面经原题 / 题库原题，并写出具体依据"}}
  ],
  "note": "一句话说明生成依据"
}}

要求：
1. 生成 8-12 道题，覆盖技术、项目、场景、行为四类。
2. 优先出知识库里真实问过的题（可改写得更贴合本岗位），其次基于 JD 要求推导。
3. 每道题的 source 必须写清依据，不许编造「面经里问过」——没检索到面经就写「JD要求」。
4. 如果知识库里没有该方向的面经，note 里要如实说明。"""


def gen_questions(jd: JDProfile, contexts: list[dict[str, Any]],
                  usage: Usage | None = None) -> QuestionSet:
    ctx_text = "\n\n".join(
        f"[{c['idx']}] {c['doc_type']} | {c['title_path']}\n{c['text'][:700]}"
        for c in contexts
    ) or "（未检索到相关面经或题库）"

    text = chat_text(
        [{"role": "user", "content": PROMPT.format(
            job_name=jd.job_name or "（未知）",
            company=jd.company or "（未知）",
            skills=", ".join(jd.skills) or "（未抽取到）",
            requirements="\n".join(f"- {r}" for r in jd.requirements) or "（未抽取到）",
            contexts=ctx_text,
        )}],
        usage=usage, max_tokens=2400,
    )

    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return QuestionSet(note="模型返回解析失败，未生成题目")
    try:
        d = json.loads(m.group())
    except json.JSONDecodeError:
        return QuestionSet(note="模型返回 JSON 解析失败，未生成题目")

    qs = [
        Question(question=str(q.get("question", "")),
                 category=str(q.get("category", "")),
                 why=str(q.get("why", "")),
                 source=str(q.get("source", "")))
        for q in (d.get("questions") or []) if isinstance(q, dict) and q.get("question")
    ]
    return QuestionSet(questions=qs, note=str(d.get("note") or ""))
