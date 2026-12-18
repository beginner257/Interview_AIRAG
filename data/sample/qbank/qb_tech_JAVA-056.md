---
doc_id: "qb_tech_JAVA-056"
doc_type: "qbank"
source: "技术面试题库"
question_id: "JAVA-056"
domain: "java"
domain_name: "Java 后端"
level: "mid"
level_name: "中级"
---

# 线程池的核心参数应该如何设置？

## 参考答案

- CPU 密集型：核心线程数约为 CPU 核数 + 1，减少上下文切换。
- IO 密集型：核数 * (1 + 平均等待时间 / 平均计算时间)，通常为核数的 2 到 4 倍。
- 最终以压测为准，结合 QPS、单任务耗时与下游承载能力。
- 队列必须有界，避免任务堆积导致 OOM；拒绝策略要能感知与降级。
- 不同业务使用独立线程池做隔离，避免相互拖垮。
