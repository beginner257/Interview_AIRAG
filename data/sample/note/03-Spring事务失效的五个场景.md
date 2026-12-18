# Spring 事务失效的五个场景

> 类型：面试向 ｜ 方向：Java / Spring ｜ 关联：AOP、声明式事务

## 0. 一句话结论

`@Transactional` 是基于 AOP 代理实现的声明式事务，**只要调用没经过代理、异常没抛出、或数据库/线程本身不支持，事务就会失效**。高频的五个场景是：非 public 方法、同类自调用、异常被吞或抛受检异常、传播行为配错、多线程/存储引擎不支持。

## 1. 为什么需要它 / 什么场景会遇到

转账、下单、扣库存这类操作要么全成功要么全回滚。很多人加了注解就以为万事大吉，结果上线后发现「库存扣了、订单没生成」，排查半天才发现是自调用或者异常被 `catch` 了。面试问这个，考的是你对 AOP 代理和事务传播的理解深度。

## 2. 核心机制

- **代理机制**：Spring 给 Bean 生成代理对象，`@Transactional` 的切面在代理里开启/提交/回滚事务；只有**外部调用经过代理**才会生效。
- **默认回滚规则**：只对 `RuntimeException` 和 `Error` 回滚，受检异常（如 `IOException`）默认**不回滚**，需要写 `rollbackFor = Exception.class`。
- **传播行为**：默认 `REQUIRED`（有事务就加入，没有就新建）；`REQUIRES_NEW` 挂起当前事务另开一个；`NESTED` 是嵌套事务（基于 savepoint）；`NOT_SUPPORTED`、`NEVER` 等会让当前方法不跑在事务里。

五个失效场景逐一对应：

1. **方法不是 public**：JDK 动态代理只能代理接口的 public 方法，private/protected 直接失效（CGLIB 也有限制）。
2. **同类自调用**：`this.method()` 不走代理对象，注解形同虚设。解法是注入自身、`AopContext.currentProxy()` 或拆到另一个 Bean。
3. **异常被吞**：`try { ... } catch (Exception e) { log.error(...) }` 之后没再抛，事务管理器感知不到异常，照常提交。
4. **抛受检异常**：默认不回滚，需要显式 `rollbackFor`。
5. **多线程 / 引擎不支持**：新开线程用的是另一个数据库连接，不在同一个事务里；MySQL 的 MyISAM 引擎根本不支持事务。

## 3. 边界与坑（最多 3 条）

1. **事务里别做远程调用和长耗时操作**：会长时间占着数据库连接，把连接池拖垮，大事务还容易造成主从延迟。
2. **只读事务要标 `readOnly = true`**：能提示数据库做优化，也能防止误写。
3. **自调用用 `TransactionTemplate` 更干净**：比起 `AopContext.currentProxy()` 这种依赖代理暴露的写法，编程式事务不挑调用方式，也不怕代理失效。

## 4. 面试官会怎么追问（3 问）

**Q1：事务传播行为有哪几种？**
A：七种——`REQUIRED`、`REQUIRES_NEW`、`NESTED`、`SUPPORTS`、`NOT_SUPPORTED`、`MANDATORY`、`NEVER`。最常用的是前三个，区别在于「加入现有事务、挂起后新建、还是基于 savepoint 嵌套」。

**Q2：为什么默认不对受检异常回滚？**
A：设计上认为受检异常是「可预期的业务分支」，调用方应该处理；运行时异常才是意外。但实际业务里经常需要统一回滚，所以建议显式写 `rollbackFor = Exception.class`。

**Q3：`REQUIRES_NEW` 和 `NESTED` 的区别？**
A：`REQUIRES_NEW` 会挂起外层事务、独立提交或回滚，两个事务互不影响；`NESTED` 是外层事务的子事务，内层回滚不影响外层，但外层回滚会带着内层一起回滚。

## 5. 来源与日期

Spring Framework 官方文档「Declarative Transaction Management」；《Spring 实战》第 6 版；整理日期 2026-12-17。

## 6. 我的复述

`@Transactional` 靠代理生效：非 public、自调用、异常被吞、抛受检异常、多线程或引擎不支持，这五种都会让事务失效。默认只回滚运行时异常，所以最好写 `rollbackFor = Exception.class`。事务里别做远程调用和长耗时操作，自调用优先用 `TransactionTemplate`。
