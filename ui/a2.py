"""A2 求职助手界面：JD 解析 → 简历匹配 → 面试题生成，并展示每步 trace。

对应文档 A2 第 5 步「复用 Streamlit，展示每步中间结果与耗时、token 消耗，
方便面试现场演示」。

启动：streamlit run ui/a2.py
"""
from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from a1rag.generation.llm import Usage
from a2agent.graph.orchestrator import run
from a2agent.tools.resume_loader import read_resume

st.set_page_config(page_title="A2 求职助手", page_icon="🎯", layout="wide")
st.title("🎯 A2 求职助手")
st.caption("输入 JD 和简历，输出四件套：结构化 JD 解析、匹配评分与差距清单、"
           "简历修改建议、针对该 JD 的模拟面试题。每步都留 trace。")

RESUME_DIR = Path(
    os.getenv("AIRAG_RESUME_DIR", "").strip() or (Path.home() / "resume")
)

with st.sidebar:
    st.header("输入")
    resume_files = sorted(RESUME_DIR.glob("*.docx")) if RESUME_DIR.exists() else []
    pick = st.selectbox(
        "选择简历", ["（不提供）"] + [f.name for f in resume_files],
        help="不提供简历时会跳过匹配评分，只出面试题",
    )
    st.divider()
    st.markdown("**流程分支**\n"
                "- JD 过短 → 追问，不硬猜\n"
                "- 无简历 → 跳过匹配\n"
                "- 检索不到面经 → 降级为仅基于 JD\n"
                "- 工具失败 → 重试 2 次后降级")

jd_text = st.text_area("JD 原文", height=260,
                       placeholder="粘贴完整 JD，包含岗位职责和任职要求")

if st.button("开始分析", type="primary"):
    if not jd_text.strip():
        st.warning("请先粘贴 JD 原文")
    else:
        resume_text = ""
        if pick != "（不提供）":
            resume_text = read_resume(RESUME_DIR / pick)

        usage = Usage()
        try:
            with st.spinner("执行中 ..."):
                state = run(jd_text, resume_text, usage)
        except Exception as exc:  # noqa: BLE001
            st.error(f"执行失败（{type(exc).__name__}）：请检查 .env 中的 "
                     "DEEPSEEK_API_KEY 或稍后重试。")
            st.stop()

        if state.needs_clarification:
            st.warning(f"**需要追问**：{state.clarification}")
        else:
            p = state.profile
            st.subheader("① 结构化 JD 解析")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("岗位", p.job_name or "—")
            c2.metric("公司", p.company or "—")
            c3.metric("城市", p.city or "—")
            c4.metric("学历/经验", f"{p.degree or '—'} / {p.experience or '—'}")
            if p.skills:
                st.write("**技能标签**：" + "、".join(p.skills))
            with st.expander("字段来源（规则 vs 模型）"):
                st.json(p.field_source)

            if state.match:
                st.subheader("② 简历匹配评分与差距清单")
                st.metric("匹配得分", state.match.score)
                st.write(state.match.summary)
                for g in state.match.gaps:
                    icon = {"满足": "✅", "部分满足": "🟡", "缺失": "❌"}.get(g.status, "•")
                    with st.expander(f"{icon} {g.requirement[:60]}"):
                        st.write(f"**状态**：{g.status}")
                        st.write(f"**简历依据**：{g.evidence}")
                        st.write(f"**建议**：{g.suggestion}")
            else:
                st.info("未提供简历，已跳过匹配评分。")

            if state.questions:
                st.subheader("③ 模拟面试题")
                st.caption(state.questions.note)
                for i, q in enumerate(state.questions.questions, 1):
                    with st.expander(f"{i}. [{q.category}] {q.question[:60]}"):
                        st.write(f"**为什么问**：{q.why}")
                        st.write(f"**依据**：{q.source}")

        if state.degraded:
            st.warning("**降级记录**：" + "；".join(state.degraded))

        st.subheader("④ 执行 trace")
        rows = [{"步骤": s.name, "类型": s.kind, "耗时ms": s.elapsed_ms,
                 "输入token": s.tokens_in, "输出token": s.tokens_out,
                 "备注": s.note, "错误": s.error}
                for s in state.trace.steps]
        st.dataframe(rows, use_container_width=True)
        st.caption(usage.summary())
