---
doc_id: "qb_tech_PY-079"
doc_type: "qbank"
source: "技术面试题库"
question_id: "PY-079"
domain: "py"
domain_name: "Python 与算法"
level: "mid"
level_name: "中级"
---

# 二分查找有哪些常见变体？

## 参考答案

- 查找目标值：标准二分，找到即返回。
- 查找左边界：命中后继续向左收缩，返回第一个等于 target 的位置。
- 查找右边界：命中后向右收缩，或用 bisect_right - 1。
- 查找插入位置：bisect_left 返回第一个大于等于 target 的下标。
- 旋转数组、峰值元素、二分答案等变体，核心是找到单调性与收缩方向。
