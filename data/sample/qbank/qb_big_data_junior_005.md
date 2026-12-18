---
doc_id: "qb_big_data_junior_005"
doc_type: "qbank"
source: "大厂面试题库"
domain: "data"
domain_name: "数据 · BA/DS"
level: "junior"
level_name: "初级"
topic: "SQL"
companies: "字节,阿里"
---

# UNION 与 UNION ALL 的区别？

## 参考答案

- UNION 去重并排序，代价高；UNION ALL 直接拼接，保留重复、性能好。
- 已知无重复或业务允许重复时优先 UNION ALL。
- 列数、类型、顺序必须一致；列名以第一个查询为准。
