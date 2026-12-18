"""JD jsonl -> 统一 Markdown（带 frontmatter 元数据）。

各来源字段名不统一，以下映射是逐个实测确认的，不是猜的：

    来源            职责字段         要求字段        唯一键
    alibaba         description      requirement     job_id
    bytedance       job_desc（职责+要求混排）        job_id
    cqbys           duties（实测 26 条全为空）        job_id
    liepin          job_desc                        source_url 里的 /job/<id>.shtml
    nowcoder_jobs   duties           requirements    job_id
    tencent         responsibility   requirement     post_id

无正文的记录直接跳过：只有标题和元数据的 JD 对检索没有价值，还会稀释召回。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from config.settings import DATA_MD, SRC_RAG_DATA

# (职责字段, 要求字段, 唯一键字段或正则)
FIELD_MAP: dict[str, dict[str, str]] = {
    "alibaba": {"duties": "description", "req": "requirement", "key": "job_id"},
    "bytedance": {"duties": "job_desc", "req": "", "key": "job_id"},
    "cqbys": {"duties": "duties", "req": "", "key": "job_id"},
    "liepin": {"duties": "job_desc", "req": "", "key": "__url__"},
    "nowcoder_jobs": {"duties": "duties", "req": "requirements", "key": "job_id"},
    "tencent": {"duties": "responsibility", "req": "requirement", "key": "post_id"},
}

# 字节 job_desc 尾部混入了「投递 / 相关职位」推荐列表，属于其他岗位的标题，
# 会污染检索，必须切掉。
BYTEDANCE_TAIL = re.compile(r"\n(?:投递|相关职位)\s*\n")
LIEPIN_ID = re.compile(r"/job/(\d+)\.shtml")


def _yaml_scalar(value: Any) -> str:
    """把任意值写成 YAML 双引号标量。

    JSON 的字符串转义规则是 YAML 双引号标量的子集，所以直接复用 json.dumps。
    """
    if value is None:
        return '""'
    return json.dumps(str(value), ensure_ascii=False)


def _frontmatter(meta: dict[str, Any]) -> str:
    lines = ["---"]
    for k, v in meta.items():
        lines.append(f"{k}: {_yaml_scalar(v)}")
    lines.append("---")
    return "\n".join(lines)


def _clean_duties(source: str, text: str) -> str:
    text = text.strip()
    if source == "bytedance":
        m = BYTEDANCE_TAIL.search(text)
        if m:
            text = text[: m.start()].strip()
    return text


def _pick(record: dict[str, Any], *names: str) -> str:
    """按顺序取第一个非空字段。"""
    for n in names:
        v = record.get(n)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _unique_key(source: str, record: dict[str, Any]) -> str:
    spec = FIELD_MAP[source]["key"]
    if spec == "__url__":
        m = LIEPIN_ID.search(record.get("source_url", ""))
        return m.group(1) if m else ""
    return str(record.get(spec) or "").strip()


def build_markdown(source: str, record: dict[str, Any], doc_id: str) -> str | None:
    """返回完整 md 文本；无正文的记录返回 None。"""
    spec = FIELD_MAP[source]
    duties = _clean_duties(source, _pick(record, spec["duties"]))
    req = _pick(record, spec["req"]) if spec["req"] else ""

    if not duties and not req:
        return None

    meta = {
        "doc_id": doc_id,
        "doc_type": "jd",
        "source": source,
        "source_url": record.get("source_url", ""),
        "job_name": _pick(record, "job_name"),
        "company": _pick(record, "company", "company_full"),
        "city": _pick(record, "city"),
        "category": _pick(record, "category"),
        "degree": _pick(record, "degree", "edu_level"),
        "experience": _pick(record, "experience", "work_year", "work_years"),
        "salary": _pick(record, "salary"),
        "publish_date": _pick(record, "publish_date", "publish_time", "update_time", "update_date"),
        "crawl_time": record.get("crawl_time", ""),
    }

    parts = [_frontmatter(meta), "", f"# {meta['job_name'] or '（无标题）'}", ""]
    for label, value in (
        ("公司", meta["company"]),
        ("城市", meta["city"]),
        ("类别", meta["category"]),
        ("学历", meta["degree"]),
        ("经验", meta["experience"]),
        ("薪资", meta["salary"]),
        ("发布", meta["publish_date"]),
    ):
        if value:
            parts.append(f"- {label}：{value}")
    parts.append("")

    if duties:
        parts += ["## 岗位职责", "", duties, ""]
    if req:
        parts += ["## 任职要求", "", req, ""]

    return "\n".join(parts).rstrip() + "\n"


def convert(out_dir: Path | None = None) -> dict[str, Any]:
    """转换全部 JD。返回统计信息，供自检使用。"""
    out_dir = out_dir or (DATA_MD / "jd")
    out_dir.mkdir(parents=True, exist_ok=True)

    stats: dict[str, Any] = {"per_source": {}, "written": 0, "skipped_empty": 0,
                             "skipped_no_key": 0, "skipped_dup": 0}
    seen: set[str] = set()

    for path in sorted(SRC_RAG_DATA.glob("*_jd_*.jsonl")):
        source = path.name.split("_jd_")[0]
        if source not in FIELD_MAP:
            stats["per_source"][source] = {"error": "未配置字段映射，已跳过"}
            continue

        n_total = n_written = n_empty = n_nokey = n_dup = 0
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                record = json.loads(line)
                n_total += 1

                key = _unique_key(source, record)
                if not key:
                    n_nokey += 1
                    continue

                doc_id = f"jd_{source}_{key}"
                md = build_markdown(source, record, doc_id)
                if md is None:
                    n_empty += 1
                    continue

                # 文件按名称升序处理，同一 doc_id 再次出现说明是更新版本，
                # 增量语义上应当用新的覆盖旧的（实测牛客两个日期的文件有 38 条
                # 交集，差异只在 update_time / crawl_time，正文一致）。
                if doc_id in seen:
                    n_dup += 1
                else:
                    n_written += 1
                seen.add(doc_id)
                (out_dir / f"{doc_id}.md").write_text(md, encoding="utf-8")

        s = stats["per_source"].setdefault(
            source, {"total": 0, "written": 0, "empty_body": 0, "no_key": 0, "dup": 0})
        s["total"] += n_total
        s["written"] += n_written
        s["empty_body"] += n_empty
        s["no_key"] += n_nokey
        s["dup"] += n_dup

        stats["written"] += n_written
        stats["skipped_empty"] += n_empty
        stats["skipped_no_key"] += n_nokey
        stats["skipped_dup"] += n_dup

    return stats


if __name__ == "__main__":
    result = convert()
    print(f"{'来源':16s} {'总条数':>7s} {'写入':>7s} {'无正文':>7s} {'无唯一键':>8s} {'重复':>6s}")
    for src, s in result["per_source"].items():
        if "error" in s:
            print(f"{src:16s} {s['error']}")
            continue
        print(f"{src:16s} {s['total']:7d} {s['written']:7d} {s['empty_body']:7d} "
              f"{s['no_key']:8d} {s['dup']:6d}")
    print(f"\n写入 {result['written']} 篇；"
          f"跳过 无正文 {result['skipped_empty']}、无唯一键 {result['skipped_no_key']}、"
          f"重复 {result['skipped_dup']}")
