"""A2 四个工具的输入输出 schema。

对应文档 A2 第 1 步「每个工具先写清输入输出 schema」。
先定 schema 再写实现，是为了让工具能独立测试、编排层能按 schema 校验。

四个工具：
    parse_jd       JD 文本            -> JDProfile
    match_resume   JDProfile + 简历   -> MatchResult
    rag_search     查询词             -> 检索片段（复用 A1）
    gen_questions  JDProfile + 片段   -> 面试题清单
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class JDProfile:
    """结构化 JD。"""
    raw: str = ""
    job_name: str = ""
    company: str = ""
    city: str = ""
    degree: str = ""
    experience: str = ""
    salary: str = ""
    skills: list[str] = field(default_factory=list)
    duties: list[str] = field(default_factory=list)
    requirements: list[str] = field(default_factory=list)
    # 哪些字段是规则抽的、哪些是模型兜底的，便于面试时讲清取舍
    field_source: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ResumeProfile:
    """结构化简历。"""
    raw: str = ""
    name: str = ""
    target_role: str = ""
    skills: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)
    education: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Gap:
    requirement: str
    status: str          # 满足 / 部分满足 / 缺失
    evidence: str = ""
    suggestion: str = ""


@dataclass
class MatchResult:
    score: int = 0                    # 0-100
    matched: list[str] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Question:
    question: str
    category: str = ""                # 技术 / 项目 / 场景 / 行为
    why: str = ""                     # 为什么会被问
    source: str = ""                  # 依据的片段或题库

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class QuestionSet:
    questions: list[Question] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
