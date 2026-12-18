---
doc_id: "qb_tech_PY-067"
doc_type: "qbank"
source: "技术面试题库"
question_id: "PY-067"
domain: "py"
domain_name: "Python 与算法"
level: "mid"
level_name: "中级"
---

# 最长递增子序列（LIS）如何求解？

## 参考答案

- 动态规划：dp[i] 表示以 i 结尾的 LIS 长度，转移 dp[i] = max(dp[j]) + 1，O(n²)。
- 贪心 + 二分：维护 tails 数组，记录长度为 i+1 的 LIS 的最小结尾，O(n log n)。
- tails 不是真实的 LIS，只能求长度；需要具体序列时另存前驱。
- bisect_left 用于严格递增，bisect_right 用于非严格递增。
- 变体：最长公共子序列、俄罗斯套娃信封。
