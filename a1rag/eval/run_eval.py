"""跑三组对比评测：纯向量 / 混合检索 / 混合+重排。

对应文档第 6 步：50 题评测集跑三组对比，记录命中率与正确率。

指标定义：
  Recall@5    有答案题中，标准来源文档出现在 top5 召回结果里的比例
  MRR@5       标准来源文档首次出现排名的倒数均值
  回答正确率  有答案题中，LLM 判分认为回答与标准答案语义一致的比例
  拒答率      无答案题中，正确回答「未找到相关内容」的比例

关于判分：用的是 LLM-as-judge，会有判分偏差。判分提示词只判「是否语义一致」，
不判表述好坏；最终结果要在 README 里写明判分方式，不能当成绝对准确率。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from a1rag.eval.build_evalset import EVAL_DIR, load
from a1rag.generation.llm import Usage, chat_text
from a1rag.generation.rag import MODES, answer

RESULT_FILE = EVAL_DIR / "results.json"

JUDGE_PROMPT = """判断「候选答案」与「标准答案」在语义上是否一致。

只判断是否一致，不评价表述好坏、不要求措辞相同。
如果候选答案包含了标准答案的核心信息，判为 1；
如果候选答案偏离、遗漏核心信息、或答非所问，判为 0；
如果候选答案回答「未找到相关内容」而标准答案有实质内容，判为 0。

问题：{question}
标准答案：{gold}
候选答案：{candidate}

只输出一个数字，1 或 0。"""


@dataclass
class ModeResult:
    mode: str
    recall_at_5: float = 0.0
    mrr_at_5: float = 0.0
    answer_accuracy: float = 0.0
    refusal_rate: float = 0.0
    n_answerable: int = 0
    n_unanswerable: int = 0
    seconds: float = 0.0
    bad_cases: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "recall_at_5": round(self.recall_at_5, 4),
            "mrr_at_5": round(self.mrr_at_5, 4),
            "answer_accuracy": round(self.answer_accuracy, 4),
            "refusal_rate": round(self.refusal_rate, 4),
            "n_answerable": self.n_answerable,
            "n_unanswerable": self.n_unanswerable,
            "seconds": round(self.seconds, 1),
            "bad_cases": self.bad_cases,
        }


def judge(question: str, gold: str, candidate: str,
          usage: Usage | None = None) -> int:
    out = chat_text(
        [{"role": "user", "content": JUDGE_PROMPT.format(
            question=question, gold=gold, candidate=candidate)}],
        usage=usage, max_tokens=8,
    )
    return 1 if out.strip().startswith("1") else 0


def run_mode(mode: str, items: list[dict[str, Any]],
             usage: Usage | None = None) -> ModeResult:
    res = ModeResult(mode=mode)
    t0 = time.time()

    hits_at_5 = 0
    rr_sum = 0.0
    correct = 0
    refused_ok = 0

    for i, it in enumerate(items, start=1):
        r = answer(it["question"], mode=mode, usage=usage)
        got_docs = [h.doc_id for h in r.hits]

        if it["answerable"]:
            res.n_answerable += 1
            gold = set(it["gold_doc_ids"])
            rank = next((k for k, d in enumerate(got_docs, start=1) if d in gold), 0)
            if rank:
                hits_at_5 += 1
                rr_sum += 1.0 / rank
            ok = judge(it["question"], it["gold_answer"], r.answer, usage)
            correct += ok
            if not ok:
                res.bad_cases.append({
                    "qid": it["qid"], "question": it["question"],
                    "gold": it["gold_answer"], "answer": r.answer,
                    "gold_rank": rank, "retrieved": got_docs,
                })
        else:
            res.n_unanswerable += 1
            if r.refused:
                refused_ok += 1
            else:
                res.bad_cases.append({
                    "qid": it["qid"], "question": it["question"],
                    "gold": "应拒答", "answer": r.answer,
                    "retrieved": got_docs,
                })

        if i % 10 == 0:
            print(f"    {mode} {i}/{len(items)}", flush=True)

    res.recall_at_5 = hits_at_5 / max(res.n_answerable, 1)
    res.mrr_at_5 = rr_sum / max(res.n_answerable, 1)
    res.answer_accuracy = correct / max(res.n_answerable, 1)
    res.refusal_rate = refused_ok / max(res.n_unanswerable, 1)
    res.seconds = time.time() - t0
    return res


def run_all(modes: tuple[str, ...] = MODES) -> dict[str, Any]:
    items = load()
    usage = Usage()
    results: list[ModeResult] = []

    for mode in modes:
        print(f"\n=== {mode} ===", flush=True)
        results.append(run_mode(mode, items, usage))

    payload = {
        "n_questions": len(items),
        "results": [r.to_dict() for r in results],
        "usage": {
            "calls": usage.calls,
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "cache_hit_tokens": usage.cache_hit_tokens,
            "cost_cny_offpeak": round(usage.cost_cny(peak=False), 4),
        },
    }
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    RESULT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                           encoding="utf-8")

    print("\n" + "=" * 74)
    print(f"{'模式':<16}{'Recall@5':>10}{'MRR@5':>9}{'回答正确率':>12}{'拒答率':>9}{'耗时':>9}")
    for r in results:
        print(f"{r.mode:<16}{r.recall_at_5:>10.1%}{r.mrr_at_5:>9.3f}"
              f"{r.answer_accuracy:>12.1%}{r.refusal_rate:>9.1%}{r.seconds:>8.0f}s")
    print("=" * 74)
    print(usage.summary())
    print(f"结果写入 {RESULT_FILE}")
    return payload


if __name__ == "__main__":
    run_all()
