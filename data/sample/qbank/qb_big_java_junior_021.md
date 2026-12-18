---
doc_id: "qb_big_java_junior_021"
doc_type: "qbank"
source: "大厂面试题库"
domain: "java"
domain_name: "Java 后端"
level: "junior"
level_name: "初级"
topic: "Java 基础"
companies: "阿里,华为"
---

# 什么是 SPI 机制？

## 参考答案

- 接口方定义规范，实现方在 META-INF/services/接口全限定名 文件中声明实现类。
- ServiceLoader 按需加载实现，实现解耦；JDBC 4 起靠 SPI 自动注册 Driver。
- 缺点：全量加载、不能按 key 获取、无优先级；Dubbo 自研 SPI 增加了名称与 Adaptive 扩展。
