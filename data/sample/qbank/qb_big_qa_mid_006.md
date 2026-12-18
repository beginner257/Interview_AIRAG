---
doc_id: "qb_big_qa_mid_006"
doc_type: "qbank"
source: "大厂面试题库"
domain: "qa"
domain_name: "测试开发"
level: "mid"
level_name: "中级"
topic: "自动化"
companies: "阿里,美团"
---

# 接口自动化如何做数据驱动？

## 参考答案

- 用例与数据分离：CSV/JSON/YAML 存参数与预期，代码只负责执行与断言。
- 用 pytest 参数化或 TestNG DataProvider；支持变量提取与上下文传递。
- 数据要可重复、可清理，避免用例间耦合。
