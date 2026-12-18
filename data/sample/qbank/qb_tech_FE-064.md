---
doc_id: "qb_tech_FE-064"
doc_type: "qbank"
source: "技术面试题库"
question_id: "FE-064"
domain: "fe"
domain_name: "前端开发"
level: "mid"
level_name: "中级"
---

# 前端路由的原理是什么？hash 和 history 有什么区别？

## 参考答案

- hash 模式监听 hashchange，URL 带 #，改变 hash 不触发页面刷新，兼容性好。
- history 模式使用 pushState / replaceState 修改地址，需服务端配置 fallback 到 index.html。
- history 模式 URL 更美观、利于 SEO，但刷新子路由可能 404。
- 路由守卫在跳转前执行，可做鉴权、埋点、滚动位置恢复。
- 前端路由本质是地址与组件树的映射，配合懒加载实现按路由分包。
