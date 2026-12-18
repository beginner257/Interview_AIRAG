---
doc_id: "qb_tech_PY-012"
doc_type: "qbank"
source: "技术面试题库"
question_id: "PY-012"
domain: "py"
domain_name: "Python 与算法"
level: "junior"
level_name: "初级"
---

# with 语句的原理是什么？

## 参考答案

- with 依赖上下文管理器协议：__enter__ 返回资源，__exit__ 负责清理。
- 无论代码块是否异常，__exit__ 都会执行，异常信息通过参数传入。
- __exit__ 返回 True 可抑制异常，一般不应这样做。
- 可用 contextlib.contextmanager 装饰生成器函数快速实现。
- 文件、锁、数据库连接、临时目录都支持 with。
