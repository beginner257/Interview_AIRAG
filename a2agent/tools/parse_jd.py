"""parse_jd：把 JD 文本解析成结构化字段。

对应文档 A2 第 2 步「能用规则做的不用模型（如日期解析、字段抽取校验）」。

分工：
  规则  学历 / 经验 / 薪资 / 城市 / 公司 / 岗位名——格式高度规整，正则比模型准且零成本
  模型  技能标签、职责条目、要求条目——需要语义理解，规则抽不干净

field_source 记录每个字段的来源，面试时能直接讲清「哪一步为什么用规则而不是模型」。
"""
from __future__ import annotations

import re
from typing import Any

from a2agent.tools.schemas import JDProfile
from a1rag.generation.llm import Usage, chat_text

DEGREE = re.compile(r"(博士|硕士|本科|大专|专科|中专|不限|学历不限)")
EXPERIENCE = re.compile(r"(\d+\s*[-~至到]\s*\d+\s*年|\d+\s*年以上|\d+\s*年|应届|不限|实习)")
SALARY = re.compile(r"(\d+\s*[-~]\s*\d+\s*[kK](?:·\d+薪)?|\d+\s*[-~]\s*\d+\s*元|面议|不限)")
CITY = re.compile(
    r"(北京|上海|广州|深圳|杭州|成都|南京|武汉|西安|苏州|天津|重庆|长沙|郑州|"
    r"青岛|厦门|合肥|福州|济南|大连|沈阳|昆明|香港|澳门|台北)"
)
COMPANY = re.compile(r"^(?:公司|企业|招聘方)[：:]\s*(.+)$", re.M)
JOB_NAME = re.compile(r"^(?:岗位|职位|招聘岗位)[：:]\s*(.+)$", re.M)
HEADER_JOB = re.compile(r"^#\s+(.+)$", re.M)

LLM_PROMPT = """把下面这段 JD 解析成结构化 JSON。

只输出 JSON，不要任何解释。字段：
  job_name    岗位名
  company     公司名
  skills      技能/技术栈标签，数组，最多 15 个，每个是短词
  duties      岗位职责条目，数组，每条一句话
  requirements 任职要求条目，数组，每条一句话

无法确定的字段填空字符串或空数组，不要编造。

JD：
{jd}"""


def _rule_fields(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    m = HEADER_JOB.search(raw) or JOB_NAME.search(raw)
    if m:
        out["job_name"] = m.group(1).strip()
    m = COMPANY.search(raw)
    if m:
        out["company"] = m.group(1).strip()
    for key, pat in (("degree", DEGREE), ("experience", EXPERIENCE),
                     ("salary", SALARY), ("city", CITY)):
        m = pat.search(raw)
        if m:
            out[key] = m.group(1).strip()
    return out


def _llm_fields(raw: str, usage: Usage | None) -> dict[str, Any]:
    import json

    text = chat_text([{"role": "user", "content": LLM_PROMPT.format(jd=raw[:6000])}],
                     usage=usage, max_tokens=1200)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        d = json.loads(m.group())
    except json.JSONDecodeError:
        return {}
    return d if isinstance(d, dict) else {}


def parse_jd(jd_text: str, usage: Usage | None = None) -> JDProfile:
    """解析 JD。规则字段优先，模型只补规则覆盖不了的。"""
    p = JDProfile(raw=jd_text)

    for k, v in _rule_fields(jd_text).items():
        setattr(p, k, v)
        p.field_source[k] = "rule"

    got = _llm_fields(jd_text, usage)
    for k in ("job_name", "company"):
        if not getattr(p, k) and got.get(k):
            setattr(p, k, str(got[k]).strip())
            p.field_source[k] = "llm"
    for k in ("skills", "duties", "requirements"):
        v = got.get(k)
        if isinstance(v, list):
            setattr(p, k, [str(x).strip() for x in v if str(x).strip()])
            p.field_source[k] = "llm"
    return p


if __name__ == "__main__":
    sample = """# 腾讯 Agent 开发工程师

公司：腾讯
城市：深圳
学历：本科
经验：3年以上
薪资：30-60k

## 岗位职责
1. 负责智能 Agent 系统的架构设计与开发；
2. 负责多轮对话与上下文工程。

## 任职要求
1. 本科及以上学历，计算机相关专业；
2. 熟悉 Python、LangChain、RAG、向量数据库；
3. 有大模型应用落地经验优先。
"""
    u = Usage()
    prof = parse_jd(sample, u)
    for k, v in prof.to_dict().items():
        if k == "raw":
            continue
        print(f"{k:14s} {v}")
    print("\n" + u.summary())
