---
doc_id: "qb_tech_JAVA-108"
doc_type: "qbank"
source: "技术面试题库"
question_id: "JAVA-108"
domain: "java"
domain_name: "Java 后端"
level: "senior"
level_name: "高级"
---

# 如何构建可观测性体系与 SLO？

## 参考答案

- 三支柱：Metrics（Prometheus）、Logging（ELK / Loki）、Tracing（SkyWalking / Jaeger）。
- SLO 由 SLI 定义，如可用性 99.95%、P99 延迟小于 200ms。
- 错误预算 = 1 - SLO，用于平衡发布速度与稳定性。
- 告警基于症状而非原因，分级处理，避免告警风暴。
- TraceId 贯穿网关、服务、MQ 与数据库，支持全链路定位。
