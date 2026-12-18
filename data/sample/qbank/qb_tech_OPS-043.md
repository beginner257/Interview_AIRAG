---
doc_id: "qb_tech_OPS-043"
doc_type: "qbank"
source: "技术面试题库"
question_id: "OPS-043"
domain: "ops"
domain_name: "测试与运维"
level: "mid"
level_name: "中级"
---

# 显式等待、隐式等待和强制等待有什么区别？

## 参考答案

- 强制等待 sleep 固定阻塞，浪费时间且不稳定，应尽量避免。
- 隐式等待全局设置，查找元素时轮询直到超时，只对元素存在生效。
- 显式等待针对具体条件轮询，如可见、可点击、文本出现，最推荐。
- 两者混用可能导致超时叠加，通常只保留显式等待。
- Playwright 有自动等待机制，多数场景无需手写等待。
