"""trace 日志：记录每一步的工具调用、输入输出、耗时与 token 消耗。

对应文档 A2 第 5 步「每步执行留 trace 日志可回放」，以及加分项
「每步中间结果与耗时、token 消耗，方便面试现场演示」。

设计取舍：只记录结构化 JSON，不做分布式追踪——单机演示场景，
能回放、能看清每一步就够，上 OpenTelemetry 属于过度工程。
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from config.settings import ROOT

TRACE_DIR = ROOT / "data" / "trace"


@dataclass
class Step:
    name: str                      # 工具名或阶段名
    kind: str                      # tool / llm / branch / error
    input: Any = None
    output: Any = None
    elapsed_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    note: str = ""
    error: str = ""


@dataclass
class Trace:
    task: str
    steps: list[Step] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)

    def add(self, name: str, kind: str = "tool", **kw: Any) -> Step:
        s = Step(name=name, kind=kind, **kw)
        self.steps.append(s)
        return s

    def timer(self, name: str, kind: str = "tool") -> "_Timer":
        return _Timer(self, name, kind)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "started_at": self.started_at,
            "total_ms": int((time.time() - self.started_at) * 1000),
            "steps": [asdict(s) for s in self.steps],
        }

    def save(self, name: str = "") -> Path:
        TRACE_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        path = TRACE_DIR / f"{name or 'trace'}_{stamp}.json"
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
                        encoding="utf-8")
        return path

    def summary(self) -> str:
        lines = [f"任务：{self.task}"]
        for i, s in enumerate(self.steps, 1):
            flag = f" ⚠ {s.error}" if s.error else ""
            tok = f" | in {s.tokens_in} out {s.tokens_out}" if s.tokens_in else ""
            lines.append(f"  {i}. [{s.kind}] {s.name}  {s.elapsed_ms}ms{tok}"
                         f"{' | ' + s.note if s.note else ''}{flag}")
        lines.append(f"总耗时 {int((time.time() - self.started_at) * 1000)}ms")
        return "\n".join(lines)


class _Timer:
    """with trace.timer("parse_jd") as t: ...  t.step.output = ..."""

    def __init__(self, trace: Trace, name: str, kind: str) -> None:
        self.trace = trace
        self.step = trace.add(name, kind)

    def __enter__(self) -> Step:
        self._t0 = time.time()
        return self.step

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.step.elapsed_ms = int((time.time() - self._t0) * 1000)
        if exc is not None:
            self.step.error = f"{exc_type.__name__}: {exc}"
        return False
