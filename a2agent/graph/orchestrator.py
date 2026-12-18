"""A2 编排层：状态机 + 分支 + 重试 + 降级。

对应文档 A2 第 3 步「编排层：用 Function Calling 原生实现或 LangGraph 状态机；
定义分支（信息不足 -> 追问）与失败重试、降级路径」。

为什么用固定状态机而不是自由 ReAct 循环：
  这个任务的步骤是确定的（解析 -> 检索 -> 匹配 -> 出题），让模型自己决定下一步
  只会增加 token 成本和不确定性。状态机每一步都可预期、可测试、好讲。
  自由 ReAct 留给步骤不确定的任务。

分支：
  JD 信息不足      -> 不硬猜，返回追问内容，流程终止
  未提供简历        -> 跳过匹配，继续出题，产出里标注
  检索不到面经      -> 降级为仅基于 JD 出题，在 note 里如实说明
  某个工具失败      -> 重试 2 次，仍失败则降级并记录 trace
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

from a1rag.generation.llm import Usage
from a2agent.tools.gen_questions import gen_questions
from a2agent.tools.match_resume import match_resume
from a2agent.tools.parse_jd import parse_jd
from a2agent.tools.rag_search import rag_search
from a2agent.tools.schemas import JDProfile, MatchResult, QuestionSet
from a2agent.trace.logger import Trace

MAX_RETRY = 2
MIN_JD_CHARS = 120          # 少于这个字数判定为信息不足
CLARIFY = ("请补充完整的 JD 原文（至少包含岗位职责和任职要求）。"
           "当前内容过短，无法可靠解析出技能与要求。")


@dataclass
class AgentState:
    jd_text: str
    resume_text: str = ""
    profile: JDProfile | None = None
    match: MatchResult | None = None
    questions: QuestionSet | None = None
    contexts: list[dict[str, Any]] = field(default_factory=list)
    needs_clarification: bool = False
    clarification: str = ""
    degraded: list[str] = field(default_factory=list)
    trace: Trace | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "needs_clarification": self.needs_clarification,
            "clarification": self.clarification,
            "profile": self.profile.to_dict() if self.profile else None,
            "match": self.match.to_dict() if self.match else None,
            "questions": self.questions.to_dict() if self.questions else None,
            "n_contexts": len(self.contexts),
            "degraded": self.degraded,
        }


def _with_retry(trace: Trace, name: str, fn: Callable[[], Any],
                fallback: Any, state: AgentState) -> Any:
    """工具调用失败重试；仍失败则降级并记录，不让整条流程崩掉。"""
    last_err = ""
    for attempt in range(1, MAX_RETRY + 2):
        with trace.timer(name, "tool") as step:
            step.input = {"attempt": attempt}
            try:
                out = fn()
                step.output = _brief(out)
                return out
            except Exception as exc:                     # noqa: BLE001
                last_err = f"{type(exc).__name__}: {exc}"
                step.error = last_err
        if attempt <= MAX_RETRY:
            time.sleep(0.5 * attempt)
    state.degraded.append(f"{name} 失败（{last_err}），已降级")
    trace.add(f"{name}_fallback", "branch", note=last_err)
    return fallback


def _brief(obj: Any) -> Any:
    """trace 里只留摘要，避免把整份 JD 写进日志。"""
    if isinstance(obj, JDProfile):
        return {"job_name": obj.job_name, "company": obj.company,
                "skills": obj.skills[:10], "field_source": obj.field_source}
    if isinstance(obj, MatchResult):
        return {"score": obj.score, "n_gaps": len(obj.gaps)}
    if isinstance(obj, QuestionSet):
        return {"n_questions": len(obj.questions), "note": obj.note}
    if isinstance(obj, list):
        return [{"doc_type": c.get("doc_type"), "title_path": c.get("title_path", "")[:50]}
                for c in obj[:5]]
    return obj


def run(jd_text: str, resume_text: str = "",
        usage: Usage | None = None) -> AgentState:
    """跑完整条 A2 流程。"""
    state = AgentState(jd_text=jd_text, resume_text=resume_text)
    trace = Trace(task="A2 求职助手：JD 解析 → 简历匹配 → 面试题生成")
    state.trace = trace

    # 分支 1：信息不足直接追问，不硬猜
    if len(jd_text.strip()) < MIN_JD_CHARS:
        trace.add("clarify", "branch", note=f"JD 仅 {len(jd_text.strip())} 字，判定信息不足")
        state.needs_clarification = True
        state.clarification = CLARIFY
        return state

    state.profile = _with_retry(
        trace, "parse_jd", lambda: parse_jd(jd_text, usage), None, state)
    if state.profile is None:
        state.needs_clarification = True
        state.clarification = "JD 解析失败，请检查内容格式后重试。"
        return state

    # 检索面经与题库；检索不到就降级，不影响出题
    query = f"{state.profile.job_name} {state.profile.company} 面试题".strip()
    state.contexts = _with_retry(
        trace, "rag_search", lambda: rag_search(query, top_k=6), [], state)
    if not state.contexts:
        state.degraded.append("未检索到相关面经或题库，面试题仅基于 JD 要求生成")

    # 分支 2：没给简历就跳过匹配
    if resume_text.strip():
        state.match = _with_retry(
            trace, "match_resume",
            lambda: match_resume(state.profile, resume_text, usage), None, state)
        if state.match is None:
            state.degraded.append("简历匹配失败，已跳过评分")
    else:
        trace.add("skip_match", "branch", note="未提供简历，跳过匹配评分")

    state.questions = _with_retry(
        trace, "gen_questions",
        lambda: gen_questions(state.profile, state.contexts, usage), None, state)
    if state.questions is None:
        state.degraded.append("面试题生成失败")

    trace.save("a2")
    return state


if __name__ == "__main__":
    import sys
    from pathlib import Path

    from a2agent.tools.resume_loader import read_resume

    jd = Path(sys.argv[1]).read_text(encoding="utf-8") if len(sys.argv) > 1 else ""
    resume = read_resume(sys.argv[2]) if len(sys.argv) > 2 else ""
    u = Usage()
    st = run(jd, resume, u)
    print(st.trace.summary())
    print("\n" + "=" * 70)
    if st.needs_clarification:
        print("需要追问：", st.clarification)
    else:
        p = st.profile
        print(f"岗位：{p.job_name} / {p.company} / {p.city} / {p.degree} / {p.experience}")
        print(f"技能：{', '.join(p.skills)}")
        print(f"字段来源：{p.field_source}")
        if st.match:
            print(f"\n匹配得分：{st.match.score}")
            for g in st.match.gaps[:6]:
                print(f"  [{g.status}] {g.requirement[:44]} — {g.suggestion[:44]}")
        if st.questions:
            print(f"\n面试题 {len(st.questions.questions)} 道（{st.questions.note}）")
            for i, q in enumerate(st.questions.questions, 1):
                print(f"  {i}. [{q.category}] {q.question[:56]}")
                print(f"     依据：{q.source[:70]}")
        if st.degraded:
            print("\n降级：", st.degraded)
    print("\n" + u.summary())
