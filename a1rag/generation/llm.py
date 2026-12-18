"""LLM 客户端（DeepSeek，OpenAI 兼容接口）。

接口签名全部实测确认，不是猜的：
  - base_url            https://api.deepseek.com
  - 可用模型            deepseek-flash / deepseek-v4-pro
  - 思考模式默认开启    用 extra_body={"thinking": {"type": "disabled"}} 关闭
  - 思考模式不支持      temperature / presence_penalty / frequency_penalty
                        （传了不报错但不生效）
  - 用量字段            prompt_cache_hit_tokens / prompt_cache_miss_tokens

RAG 生成一律关闭思考模式：思维链按输出计费，而检索增强场景下答案已被片段约束，
再花一遍推理 token 性价比很低。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

MODEL = os.getenv("LLM_MODEL", "deepseek-flash")


@dataclass
class Usage:
    """累计用量，用于成本核算。"""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_hit_tokens: int = 0
    cache_miss_tokens: int = 0
    calls: int = 0

    def add(self, u: Any) -> None:
        self.calls += 1
        self.prompt_tokens += getattr(u, "prompt_tokens", 0) or 0
        self.completion_tokens += getattr(u, "completion_tokens", 0) or 0
        self.cache_hit_tokens += getattr(u, "prompt_cache_hit_tokens", 0) or 0
        self.cache_miss_tokens += getattr(u, "prompt_cache_miss_tokens", 0) or 0

    def cost_cny(self, peak: bool = False) -> float:
        """按官方定价折算。空闲时段单价是高峰的一半。

        deepseek-flash  空闲：输入未命中 1 元/M、命中 0.02 元/M、输出 4 元/M
                        高峰：输入未命中 2 元/M、命中 0.04 元/M、输出 8 元/M
        """
        k = 2.0 if peak else 1.0
        return (
            self.cache_miss_tokens / 1e6 * 1.0 * k
            + self.cache_hit_tokens / 1e6 * 0.02 * k
            + self.completion_tokens / 1e6 * 4.0 * k
        )

    def summary(self) -> str:
        return (f"调用 {self.calls} 次 | 输入 {self.prompt_tokens} "
                f"(命中缓存 {self.cache_hit_tokens}) | 输出 {self.completion_tokens} | "
                f"约 {self.cost_cny():.4f} 元（空闲时段价）")


@lru_cache(maxsize=1)
def get_client():
    from openai import OpenAI

    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError("未配置 DEEPSEEK_API_KEY，请写入项目根目录的 .env")
    return OpenAI(
        api_key=key,
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        timeout=60,
        max_retries=2,
    )


def chat(messages: list[dict[str, Any]], model: str = MODEL,
         max_tokens: int = 1200, usage: Usage | None = None,
         tools: list[dict[str, Any]] | None = None) -> Any:
    """一次非流式对话。默认关闭思考模式。"""
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "extra_body": {"thinking": {"type": "disabled"}},
    }
    if tools:
        kwargs["tools"] = tools
    resp = get_client().chat.completions.create(**kwargs)
    if usage is not None:
        usage.add(resp.usage)
    return resp


def chat_text(messages: list[dict[str, Any]], **kw: Any) -> str:
    return (chat(messages, **kw).choices[0].message.content or "").strip()


if __name__ == "__main__":
    u = Usage()
    out = chat_text([{"role": "user", "content": "用一句话说明什么是混合检索。"}],
                    usage=u, max_tokens=200)
    print("回答：", out)
    print("用量：", u.summary())
