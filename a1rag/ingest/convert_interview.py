"""牛客面经 jsonl -> 统一 Markdown，并按内容重标 doc_type。

为什么重标：源数据 120 条的 doc_type 全部是「面经」，但实测约四成是求职经验、
行业观察、内推广告。问「字节 Agent 一面问了什么」时如果召回「简历迎来大通胀时代」，
检索就废了。所以按标题内容重新分三类：

    面经      —— 真的记录了面试过程/题目
    笔试      —— 笔试题与解析
    求职经验  —— 建议、观察、话术、计划、行业评论

规则命中不了的一律标 needs_review=true，交给人工复核，不硬猜。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from config.settings import DATA_MD, SRC_RAG_DATA

SRC_FILE = "nowcoder_interview_posts_20261216.jsonl"

WRITTEN = ("笔试", "机考")

# 强面经信号：出现即可判定为面经
INTERVIEW_STRONG = (
    "面经", "一面", "二面", "三面", "终面", "HR面", "HR 面", "主管面",
    "凉经", "岗位面试", "秋招实录", "面试复盘",
)
# 弱面经信号：单独出现不足以判定，需排除经验类与疑问句式
INTERVIEW_WEAK = ("面试",)
INTERVIEW_TAIL = re.compile(r"(?:面|凉)$")

# 经验/观点类信号，优先级高于弱面经信号
EXPERIENCE = (
    "经验", "总结", "感悟", "指南", "话术", "建议", "分享", "准备", "怎么办",
    "攻略", "速成", "八股", "边界", "视角", "测评", "越来越难", "别再", "别先",
    "思路", "时代", "计划", "指导", "路线", "规划", "观察", "复盘",
    "时间线", "内推", "流程", "实战",
)
# 疑问句式：标题在提问，说明是在讨论方法而不是记录面试
QUESTION = ("？", "?", "吗", "怎么", "如何", "为什么", "该不该", "要不要", "还是")

# 标题没有任何信号时，看正文开头。面经正文几乎都会以自我介绍/面试官提问开场，
# 求职经验类正文不会。实测「上海国企」「网易游戏测试」「小红书 AI全栈」这类
# 标题只有公司名的帖子，正文都是面试记录。
CONTENT_INTERVIEW = ("自我介绍", "面试官", "反问", "一面", "二面", "三面", "手撕", "问了")
CONTENT_HEAD_CHARS = 600


def classify(title: str, content: str = "") -> tuple[str, bool, str]:
    """返回 (doc_type, 是否确信, 命中规则)。"""
    t = (title or "").strip()
    if not t:
        return "求职经验", False, "标题为空"

    for m in WRITTEN:
        if m in t:
            return "笔试", True, f"含「{m}」"

    is_question = any(m in t for m in QUESTION)
    exp_hit = next((m for m in EXPERIENCE if m in t), "")

    for m in INTERVIEW_STRONG:
        if m in t:
            # 「一篇面经里的问题，真要全答上吗」这类是讨论面经而非记录面经
            if is_question:
                return "求职经验", True, f"含「{m}」但为疑问句式"
            return "面经", True, f"含「{m}」"

    if exp_hit:
        return "求职经验", True, f"含「{exp_hit}」"

    if is_question:
        return "求职经验", True, "疑问句式"

    for m in INTERVIEW_WEAK:
        if m in t:
            return "面经", True, f"含「{m}」"

    if INTERVIEW_TAIL.search(t):
        return "面经", True, "标题以「面」或「凉」结尾"

    head = (content or "")[:CONTENT_HEAD_CHARS]
    hit = next((m for m in CONTENT_INTERVIEW if m in head), "")
    if hit:
        return "面经", True, f"标题无信号，正文开头含「{hit}」"

    return "求职经验", False, "无规则命中"


def _yaml_scalar(value: Any) -> str:
    if value is None:
        return '""'
    return json.dumps(str(value), ensure_ascii=False)


def build_markdown(record: dict[str, Any], doc_id: str, doc_type: str,
                   confident: bool, reason: str) -> str:
    meta = {
        "doc_id": doc_id,
        "doc_type": doc_type,
        "doc_type_original": record.get("doc_type", ""),
        "needs_review": "false" if confident else "true",
        "classify_reason": reason,
        "source": record.get("source", ""),
        "source_url": record.get("source_url", ""),
        "post_id": record.get("post_id", ""),
        "title": record.get("title", ""),
        "publish_month": record.get("publish_month", ""),
        "deidentified": str(record.get("deidentified", "")),
        "crawl_time": record.get("crawl_time", ""),
    }
    lines = ["---"]
    lines += [f"{k}: {_yaml_scalar(v)}" for k, v in meta.items()]
    lines += ["---", "", f"# {record.get('title', '（无标题）')}", ""]
    lines.append((record.get("content") or "").strip())
    return "\n".join(lines).rstrip() + "\n"


def convert(out_dir: Path | None = None) -> dict[str, Any]:
    out_dir = out_dir or (DATA_MD / "interview")
    out_dir.mkdir(parents=True, exist_ok=True)

    src = SRC_RAG_DATA / SRC_FILE
    rows = [json.loads(l) for l in src.open(encoding="utf-8") if l.strip()]

    stats: dict[str, Any] = {"total": len(rows), "written": 0,
                             "by_type": {}, "needs_review": []}
    for r in rows:
        post_id = str(r.get("post_id") or "").strip()
        if not post_id:
            continue
        doc_id = f"iv_{post_id}"
        doc_type, confident, reason = classify(r.get("title", ""), r.get("content", ""))
        md = build_markdown(r, doc_id, doc_type, confident, reason)
        (out_dir / f"{doc_id}.md").write_text(md, encoding="utf-8")

        stats["written"] += 1
        stats["by_type"][doc_type] = stats["by_type"].get(doc_type, 0) + 1
        if not confident:
            stats["needs_review"].append((doc_id, r.get("title", ""), reason))

    return stats


if __name__ == "__main__":
    s = convert()
    print(f"总条数 {s['total']}，写入 {s['written']}")
    for k, v in sorted(s["by_type"].items(), key=lambda x: -x[1]):
        print(f"  {k:8s} {v:4d} 条  ({v / s['written'] * 100:.1f}%)")
    print(f"\n需人工复核 {len(s['needs_review'])} 条：")
    for doc_id, title, reason in s["needs_review"]:
        print(f"  {doc_id:26s} {title[:44]:46s} [{reason}]")
