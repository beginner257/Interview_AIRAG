---
doc_id: "qb_big_java_mid_012"
doc_type: "qbank"
source: "大厂面试题库"
domain: "java"
domain_name: "Java 后端"
level: "mid"
level_name: "中级"
topic: "JVM"
companies: "阿里,字节"
---

# 常见垃圾收集器及适用场景？

## 参考答案

- Serial/Serial Old：单线程、STW，适合小堆与客户端；Parallel Scavenge/Old：吞吐优先，JDK 8 默认。
- CMS：并发标记清除、低停顿，但有碎片与并发模式失败；JDK 9 起废弃，14 移除。
- G1：可预测停顿、Region 化，JDK 9 起默认；ZGC/Shenandoah：亚毫秒停顿，适合大堆。
