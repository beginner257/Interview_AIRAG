---
doc_id: "qb_tech_JAVA-039"
doc_type: "qbank"
source: "技术面试题库"
question_id: "JAVA-039"
domain: "java"
domain_name: "Java 后端"
level: "mid"
level_name: "中级"
---

# HashMap 在 JDK 1.8 中的扩容机制是怎样的？

## 参考答案

- 扩容触发：元素数量超过 capacity * loadFactor（默认 16 * 0.75 = 12）。
- 容量翻倍为 2 的幂，元素重新分配时利用 hash & oldCap 判断高位，只需拆成低位链与高位链，无需重新计算 hash。
- JDK 1.8 采用尾插法，避免 1.7 头插法在并发扩容时形成环形链表。
- 扩容是 O(n) 操作，频繁扩容影响性能，已知数据量时应预设初始容量。
- 初始容量会调整为最近的 2 的幂，如 new HashMap(1000) 实际容量为 1024。
