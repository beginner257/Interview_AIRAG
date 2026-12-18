"""Streamlit 聊天界面。

对应文档第 5 条「Streamlit 聊天界面」。答案下方可展开每个引用片段，
面试现场演示时能直接点开看依据。

启动：streamlit run ui/app.py
"""
from __future__ import annotations

import time

import streamlit as st

from a1rag.generation.rag import MODES, answer

st.set_page_config(page_title="AIRAG 求职知识库", page_icon="📚", layout="wide")

st.title("📚 AIRAG 求职知识库问答")
st.caption("答案只依据检索到的片段生成，每条结论都标注引用编号；依据不足时直接说未找到。")

with st.sidebar:
    st.header("检索设置")
    mode = st.selectbox(
        "检索模式", MODES, index=2,
        help="vector 纯向量 / hybrid 混合召回 / hybrid_rerank 混合+重排",
    )
    top_k = st.slider("送入生成的片段数", 1, 10, 5)
    show_ctx = st.checkbox("展示引用片段", value=True)
    st.divider()
    st.markdown(
        "**知识库构成**\n"
        "- JD 6599 篇\n"
        "- 面经 120 篇\n"
        "- 技术笔记 22 篇\n"
        "- 题库 1075 题\n\n"
        "共 13211 个检索块"
    )

if "history" not in st.session_state:
    st.session_state.history = []

for turn in st.session_state.history:
    with st.chat_message("user"):
        st.write(turn["question"])
    with st.chat_message("assistant"):
        st.write(turn["answer"])
        if turn["refused"]:
            st.info("知识库中没有相关内容，未作推测。")
        if show_ctx and turn["contexts"]:
            with st.expander(f"引用片段（{len(turn['contexts'])} 条）"):
                for c in turn["contexts"]:
                    mark = "✅ 被引用" if c["idx"] in turn["citations"] else ""
                    st.markdown(f"**[{c['idx']}] {c['title_path']}** · `{c['doc_type']}` {mark}")
                    st.text(c["text"][:900])
                    if c["source_url"]:
                        st.caption(c["source_url"])
                    st.divider()

q = st.chat_input("问点什么，比如：字节 AI Agent 一面问了什么？")
if q:
    with st.chat_message("user"):
        st.write(q)
    with st.chat_message("assistant"):
        try:
            with st.spinner("检索中 ..."):
                t0 = time.time()
                r = answer(q, mode=mode, top_k=top_k)
                elapsed = time.time() - t0
        except Exception as exc:  # noqa: BLE001
            st.error(f"调用失败（{type(exc).__name__}）：请检查 .env 中的 "
                     "DEEPSEEK_API_KEY 或服务状态后重试。")
            st.stop()
        st.write(r.answer)
        if r.refused:
            st.info("知识库中没有相关内容，未作推测。")
        st.caption(f"模式 {mode} · 引用 {r.citations} · {elapsed:.1f}s")
        if show_ctx and r.hits:
            with st.expander(f"引用片段（{len(r.hits)} 条）"):
                for i, h in enumerate(r.hits, start=1):
                    mark = "✅ 被引用" if i in r.citations else ""
                    st.markdown(f"**[{i}] {h.title_path}** · `{h.doc_type}` {mark}")
                    st.text(h.text[:900])
                    if h.meta.get("source_url"):
                        st.caption(h.meta["source_url"])
                    st.divider()

    st.session_state.history.append({
        "question": q, "answer": r.answer, "refused": r.refused,
        "citations": r.citations, "contexts": r.to_dict()["contexts"],
    })
