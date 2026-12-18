---
doc_id: "qb_tech_JAVA-057"
doc_type: "qbank"
source: "技术面试题库"
question_id: "JAVA-057"
domain: "java"
domain_name: "Java 后端"
level: "mid"
level_name: "中级"
---

# CompletableFuture 常用方法及编排方式有哪些？

## 参考答案

- 创建：supplyAsync（有返回值）、runAsync（无返回值），可指定线程池。
- 转换：thenApply、thenCompose（扁平化嵌套 Future）。
- 组合：thenCombine 合并两个结果、allOf 等待全部、anyOf 取最快。
- 异常：exceptionally 兜底、handle 统一处理、whenComplete 只观察不改变结果。
- 默认使用 ForkJoinPool.commonPool，IO 任务应传入自定义线程池避免阻塞。
