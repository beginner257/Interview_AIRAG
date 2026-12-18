# Python 装饰器与上下文管理器

> 类型：课程向 ｜ 方向：Python ｜ 关联：高阶函数、with 协议、contextlib

## 0. 一句话结论

**装饰器**是接收函数、返回新函数的高阶函数，用 `@` 语法糖把「横切逻辑」（日志、重试、计时、鉴权）包在目标函数外面；**上下文管理器**是实现 `__enter__` / `__exit__` 协议的对象，`with` 语句保证无论是否异常都会执行清理逻辑。两者都是「用协议而不是继承」来扩展行为的典型。

## 1. 为什么需要它 / 什么场景会遇到

接口要统一加日志和耗时统计、爬虫请求要失败重试、数据库连接和文件句柄要确保关闭——如果每个函数里都手写一遍 `try/finally`，代码会又臭又长。装饰器把「重复的横切逻辑」抽出去，上下文管理器把「进入和退出」标准化，这是 Python 工程代码里最常见的两种抽象。

## 2. 核心机制

### 2.1 装饰器

```python
import functools, time

def timer(func):
    @functools.wraps(func)          # 保留原函数的 __name__ / __doc__
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        try:
            return func(*args, **kwargs)
        finally:
            print(f"{func.__name__} 耗时 {time.perf_counter() - start:.3f}s")
    return wrapper

@timer
def fetch(n): ...
```

- `@timer` 等价于 `fetch = timer(fetch)`；
- **带参数的装饰器**要再套一层：`@retry(times=3)` → `retry(times=3)` 返回一个装饰器，再用它去装饰函数，共三层；
- **类装饰器**：类实现 `__call__`，实例可以像函数一样被调用；
- 多个装饰器叠加时**自下而上执行**（离函数近的先包）。

### 2.2 上下文管理器

```python
class DBConn:
    def __enter__(self):
        self.conn = connect()
        return self.conn            # as 拿到的就是它
    def __exit__(self, exc_type, exc, tb):
        self.conn.close()
        return False                # 返回 True 会吞掉异常
```

- `with` 进入时调用 `__enter__`，退出时**无论是否异常**都调用 `__exit__`；
- `__exit__` 返回 `True` 表示「异常已处理」，不再向上抛；返回 `False`/`None` 则继续抛；
- 用生成器写更省事：`@contextlib.contextmanager` + `yield`，`yield` 之前是进入逻辑，`yield` 的值就是 `as` 拿到的值，`yield` 之后（放在 `finally` 里）是清理逻辑。

## 3. 边界与坑（最多 3 条）

1. **忘记 `functools.wraps`**：被装饰函数的 `__name__`、`__doc__`、签名都会变成 `wrapper`，日志、调试、文档工具全部失灵。
2. **装饰器顺序有语义**：`@auth` 在 `@log` 上面，意味着先鉴权再打日志；顺序反了就可能记录到未授权请求。自下而上包装、自上而下执行。
3. **`with` 里 `return`/`break` 也会触发 `__exit__`**：清理逻辑一定会跑，但别在 `__exit__` 里再抛异常覆盖掉原异常。

工程里最常见的两个例子：Flask 的 `@app.route` 本质就是把 URL 注册逻辑塞进装饰器；FastAPI 的依赖注入、pytest 的 fixture 也是同一套思路的变体。读框架源码时先认出「这是装饰器」，能省很多理解成本。

## 4. 面试官会怎么追问（3 问）

**Q1：手写一个带参数的重试装饰器？**
A：三层结构——最外层接收重试次数和异常类型，中间层接收函数并返回 `wrapper`，`wrapper` 里用 `for` 循环 `try/except`，失败 `time.sleep` 后重试，超过次数再抛出。

**Q2：`__exit__` 的三个参数是什么？**
A：`exc_type`（异常类）、`exc_val`（异常实例）、`exc_tb`（traceback）；没有异常时三个都是 `None`。

**Q3：同时管理多个上下文怎么办？**
A：`with open(a) as fa, open(b) as fb:` 一行写多个；更复杂的动态场景用 `contextlib.ExitStack`，可以按需注册多个清理回调。

## 5. 来源与日期

Python 官方文档 `functools.wraps`、`contextlib`、with 语句参考；PEP 343（with 语句）；整理日期 2026-12-17。

## 6. 我的复述

装饰器是高阶函数，`@` 是语法糖，`f = deco(f)`；带参数的装饰器要套三层；一定要用 `functools.wraps` 保留元信息，多个装饰器自下而上包装。上下文管理器实现 `__enter__`/`__exit__`，`with` 保证异常时也清理，`__exit__` 返回 True 会吞异常；用 `@contextmanager` 的 yield 写法更简洁。
