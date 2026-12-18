---
doc_id: "qb_tech_PY-006"
doc_type: "qbank"
source: "技术面试题库"
question_id: "PY-006"
domain: "py"
domain_name: "Python 与算法"
level: "junior"
level_name: "初级"
---

# Python 的切片规则是什么？有哪些易错点？

## 参考答案

- 语法 seq[start:stop:step]，左闭右开，省略时取默认边界。
- 负数索引表示从末尾计数，-1 是最后一个元素。
- step 为负数时反向切片，如 s[::-1] 反转字符串。
- 切片越界不会报错，会自动截断；单个索引越界会抛 IndexError。
- 切片是浅拷贝，对列表切片赋值可批量替换元素。
