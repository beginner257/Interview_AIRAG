"""确定性部分的单元测试。

对应文档 A2 第 2 步「每个工具独立可测试（pytest），能用规则做的不用模型」。
这里只测不依赖 LLM 和 GPU 的纯规则逻辑，保证 CI 里能快速跑完。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from a1rag.eval.build_evalset import DEICTIC
from a1rag.ingest.chunk import _is_table, merge_sections, split_sections, split_text
from a1rag.ingest.convert_interview import classify
from a1rag.retrieval.index import tokenize
from a2agent.tools.match_resume import normalize, skill_overlap
from a2agent.tools.parse_jd import _rule_fields
from a2agent.tools.resume_loader import read_docx


# ---------- 切分 ----------

def test_split_sections_tracks_heading_path():
    body = "# 标题\n\n正文一\n\n## 小节A\n\n正文二\n\n## 小节B\n\n正文三"
    secs = split_sections(body)
    paths = [" > ".join(p) for p, _ in secs]
    assert paths == ["标题", "标题 > 小节A", "标题 > 小节B"]


def test_merge_sections_joins_small_sections():
    """JD 天然是标题+职责+要求三段，合并后应接近上限而不是三个碎片。"""
    secs = split_sections("# 岗位\n\n- 公司：腾讯\n\n## 岗位职责\n\n" + "职责" * 150 +
                          "\n\n## 任职要求\n\n" + "要求" * 150)
    merged = merge_sections(secs, max_len=800)
    assert len(merged) == 1
    assert "岗位职责 / 任职要求" in merged[0][0]


def test_split_text_respects_max_len():
    text = "\n\n".join("段落" * 100 for _ in range(10))
    chunks = split_text(text, max_len=800, overlap=0.12)
    assert all(len(c) <= 800 for c in chunks)
    assert len(chunks) > 1


def test_table_never_split():
    table = "| 列 | 值 |\n| --- | --- |\n" + "\n".join(f"| 行{i} | 值{i} |" for i in range(60))
    assert _is_table(table)
    chunks = split_text(table, max_len=200)
    assert chunks == [table], "表格必须整块保留，不能拆散"


# ---------- 分词 ----------

def test_tokenize_drops_stopwords_and_single_chars():
    tokens = tokenize("我们需要一个熟悉 Python 和 Flink 的工程师")
    assert "python" in tokens or "Python" in tokens
    assert "的" not in tokens
    assert all(len(t) > 1 for t in tokens)


# ---------- 评测集指代词 ----------

def test_deictic_regex_covers_variants():
    assert DEICTIC.search("该AI安全方向岗位在隐私计算技术方面要求候选人熟悉哪些具体技术？")
    assert DEICTIC.search("该岗位要求哪些技能？")
    assert DEICTIC.search("上述技术分别用于什么场景？")
    assert not DEICTIC.search("字节跳动 AI Agent 开发工程师一面问了什么？")


# ---------- 面经分类 ----------

def test_classify_interview_markers():
    assert classify("字节跳动 AI Agent 开发工程师 一面")[0] == "面经"
    assert classify("上海 AiLab笔试 机考笔试题与解析")[0] == "笔试"
    assert classify("面试被问到不会的问题 3种临场应对话术")[0] == "求职经验"


def test_classify_deictic_question_is_not_interview():
    """「一篇面经里的问题，真要全答上吗」是讨论面经，不是记录面经。"""
    assert classify("一篇面经里的问题，真要全答上吗")[0] == "求职经验"


def test_classify_falls_back_to_content():
    """标题只有公司名时，看正文开头有没有自我介绍。"""
    doc_type, confident, _ = classify("网易游戏测试", "自我介绍 Agent评测介绍一下 怎么确定评测维度")
    assert doc_type == "面经" and confident


def test_classify_flags_uncertain():
    doc_type, confident, _ = classify("Java 不香了，Agent 挤爆了，金融科技在抢人")
    assert not confident, "无规则命中时必须标为待复核，不能硬判"


# ---------- JD 规则字段 ----------

def test_rule_fields_extracts_structured_values():
    jd = "# 腾讯 Agent 开发工程师\n\n公司：腾讯\n城市：深圳\n学历：本科\n经验：3年以上\n薪资：30-60k"
    got = _rule_fields(jd)
    assert got["job_name"] == "腾讯 Agent 开发工程师"
    assert got["company"] == "腾讯"
    assert got["city"] == "深圳"
    assert got["degree"] == "本科"
    assert got["experience"] == "3年以上"
    assert got["salary"] == "30-60k"


def test_rule_fields_ignores_empty():
    assert _rule_fields("") == {}


# ---------- 技能归一 ----------

def test_normalize_maps_synonyms():
    assert normalize("大模型") == normalize("LLM") == "llm"
    assert normalize("向量数据库") == normalize("Chroma") == "vectordb"
    assert normalize("Flink") == normalize("实时计算") == "flink"


def test_skill_overlap_splits_hit_and_miss():
    hit, miss = skill_overlap(["Python", "Flink", "Rust"],
                              "熟悉 Python 与 Flink 实时计算")
    assert set(hit) == {"Python", "Flink"}
    assert miss == ["Rust"]


# ---------- 简历读取 ----------

def test_read_docx_strips_all_xml(tmp_path):
    import zipfile

    docx = tmp_path / "resume.docx"
    body = "项目经历：RAG 知识库问答系统，负责检索、重排与评测。" * 10
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:p><w:r><w:t>{body}</w:t></w:r></w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(docx, "w") as zf:
        zf.writestr("word/document.xml", xml)
    text = read_docx(docx)
    assert "<w:" not in text and "</w:" not in text
    assert "RAG 知识库问答系统" in text
    assert len(text) > 200
