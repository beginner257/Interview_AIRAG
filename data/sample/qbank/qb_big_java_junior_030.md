---
doc_id: "qb_big_java_junior_030"
doc_type: "qbank"
source: "大厂面试题库"
domain: "java"
domain_name: "Java 后端"
level: "junior"
level_name: "初级"
topic: "JVM"
companies: "阿里,华为"
---

# Java 的四种引用有什么区别？

## 参考答案

- 强引用：只要可达就不回收，宁可 OOM。
- 软引用：内存不足时回收，适合缓存；弱引用：下次 GC 必收，用于 ThreadLocalMap key、WeakHashMap。
- 虚引用：仅用于回收通知，配合 ReferenceQueue 管理堆外内存。
