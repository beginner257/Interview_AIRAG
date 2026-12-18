"""生成可提交到仓库的抽样数据与合规脚本。

仓库只放「合规允许」的部分，规则如下：

  脚本  排除 ali_huawei_login.py（复制浏览器登录态）和 alibaba_jobs.py
        （依赖前者带登录态/CSRF）。这两个脚本只在本地保留，不进仓库。

  数据  排除 alibaba_jd_*.jsonl：它是用登录态采集的。
        其余来源（腾讯、字节、猎聘、牛客、cqbys）按每平台固定条数抽样。
        面试题库与自建技术笔记是自有内容，全量放行。

用法：python -m a1rag.ingest.build_sample
"""
from __future__ import annotations

import json
import os
import random
import shutil
from pathlib import Path
from typing import Any

from config.settings import DATA_MD, DATA_SAMPLE, ROOT, SRC_NOTES, SRC_QBANK, SRC_RAG_DATA

SEED = 20261217

# 排除清单：原因写清楚，避免以后有人误加回来
EXCLUDED_SCRIPTS = {
    "ali_huawei_login.py": "复制 Edge 登录态（Cookies）访问招聘站",
    "alibaba_jobs.py": "依赖 ali_huawei_login.py 提供的登录态与 CSRF",
}
EXCLUDED_DATA = {
    "alibaba": "通过登录态采集，不进仓库",
}

JD_PER_SOURCE = 50
INTERVIEW_N = 30
QBANK_N = 20

CRAWLER_SRC = Path(
    os.getenv("AIRAG_CRAWLER_SRC", "").strip()
    or (ROOT / "data" / "raw" / "crawler_src")
)
CRAWLER_DST = ROOT / "crawler"


def copy_crawler() -> dict[str, Any]:
    CRAWLER_DST.mkdir(parents=True, exist_ok=True)
    copied, skipped = [], []
    for path in sorted(CRAWLER_SRC.glob("*.py")):
        if path.name in EXCLUDED_SCRIPTS:
            skipped.append((path.name, EXCLUDED_SCRIPTS[path.name]))
            continue
        shutil.copy2(path, CRAWLER_DST / path.name)
        copied.append(path.name)
    return {"copied": copied, "skipped": skipped}


def sample_jsonl(src: Path, dst: Path, n: int, rng: random.Random) -> int:
    rows = [json.loads(l) for l in src.open(encoding="utf-8") if l.strip()]
    picked = rng.sample(rows, min(n, len(rows)))
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("w", encoding="utf-8") as fh:
        for r in picked:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(picked)


def build() -> dict[str, Any]:
    rng = random.Random(SEED)
    DATA_SAMPLE.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"crawler": copy_crawler(), "jd": {}, "skipped_data": {}}

    for path in sorted(SRC_RAG_DATA.glob("*_jd_*.jsonl")):
        source = path.name.split("_jd_")[0]
        if source in EXCLUDED_DATA:
            report["skipped_data"][path.name] = EXCLUDED_DATA[source]
            continue
        n = sample_jsonl(path, DATA_SAMPLE / "jd" / path.name, JD_PER_SOURCE, rng)
        report["jd"][path.name] = n

    iv = SRC_RAG_DATA / "nowcoder_interview_posts_20261216.jsonl"
    report["interview"] = sample_jsonl(
        iv, DATA_SAMPLE / "interview" / iv.name, INTERVIEW_N, rng)

    # 题库与自建笔记是自有内容，抽少量样例即可
    qbank = sorted((DATA_MD / "qbank").glob("*.md"))
    qb_dir = DATA_SAMPLE / "qbank"
    qb_dir.mkdir(parents=True, exist_ok=True)
    for p in rng.sample(qbank, min(QBANK_N, len(qbank))):
        shutil.copy2(p, qb_dir / p.name)
    report["qbank"] = min(QBANK_N, len(qbank))

    note_dir = DATA_SAMPLE / "note"
    note_dir.mkdir(parents=True, exist_ok=True)
    notes = sorted(SRC_NOTES.glob("*.md"))
    for p in notes:
        shutil.copy2(p, note_dir / p.name)
    report["note"] = len(notes)

    return report


if __name__ == "__main__":
    r = build()
    print("=== 合规脚本 ===")
    print(f"  拷贝 {len(r['crawler']['copied'])} 个：{', '.join(r['crawler']['copied'])}")
    for name, why in r["crawler"]["skipped"]:
        print(f"  排除 {name} —— {why}")
    print("\n=== JD 抽样 ===")
    for k, v in r["jd"].items():
        print(f"  {k:42s} {v} 条")
    for k, v in r["skipped_data"].items():
        print(f"  排除 {k} —— {v}")
    print(f"\n=== 其他 ===")
    print(f"  面经 {r['interview']} 条 · 题库 {r['qbank']} 题 · 自建笔记 {r['note']} 篇（全量）")
    print(f"\n抽样目录：{DATA_SAMPLE}")
