---
doc_id: "qb_tech_FE-103"
doc_type: "qbank"
source: "技术面试题库"
question_id: "FE-103"
domain: "fe"
domain_name: "前端开发"
level: "senior"
level_name: "高级"
---

# 如何设计一个高性能埋点 SDK？

## 参考答案

- 采集：自动埋点（点击、曝光、页面）+ 手动埋点 API，曝光用 IntersectionObserver。
- 队列：内存队列 + 批量上报 + 定时 flush + 页面隐藏时 sendBeacon。
- 可靠性：失败重试、本地持久化补传、去重与采样。
- 性能：避免阻塞主线程，序列化与压缩放 Worker，控制包体积。
- 合规：用户授权、脱敏、可关闭采集、遵守隐私法规。
