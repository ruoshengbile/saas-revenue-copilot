# New Thread Prompt

Use this as the first message in a new conversation:

```text
继续 C:\Users\miro\Desktop\saas-revenue-copilot 的开发。

请先阅读：
- docs/HANDOFF.md
- docs/B3_REPORT.md
- docs/TUTOR_PROMPT.md
- docs/B10_PLAN.md
- README.md

当前状态：
- B1 数据底座完成。
- B2 Text2SQL Agent 完成，真实 DeepSeek 执行 30/30，semantic 30/30。
- B3 SQL 安全、修复、置信度门控、审计完成。
- B4.1 MRR 预测基线完成：MA6，回测 MAPE 6.94%，预测 2026-10 到 2026-12。
- B4.2 APAC 2026-07 流失异常检测完成。
- B4.3 2026-09 MRR 下降归因完成，Enterprise 为主要套餐驱动。
- B4.4 data_analysis 工具与主 Agent 路由完成。
- B5.1 NDJSON 流式事件契约完成。
- B5.2 FastAPI 流式接口与 SQLite Checkpointer 对话恢复完成。
- B5.3 Streamlit UI 完成，支持 SQL、表格、分析图表和线程历史。
- B5.4 有界上下文、确定性摘要和跟进问题完成。
- B5.5 按 user_id 隔离的显式长期记忆完成。
- B6.1 Gold 评测账本、semantic 主指标和运行指标完成。
- B6.2 请求 trace、SQL audit 关联、Human Review 和失败案例复盘完成。
- B7 Docker/本地部署、架构图、演示 GIF、面试讲稿和简历材料的作品集 MVP 已完成。
- B8.1 Bearer 认证、行列权限、sqlglot SQL 校验和审计脱敏完成。
- B8.2 分析缓存、只读数据库、主备 Planner 和 Circuit Breaker 已实现并通过
  验收。
- B8.3 每用户限流、运行指标、生产配置校验和 PostgreSQL/pgvector 迁移方案完成。
- B9.1 单个请求按顺序执行预测、异常和归因多个分析，支持部分成功、逐动作
  流式事件和后续跟进已完成。
- B9.2 MCP 工具白名单发现、多数据源注册表与源级权限完成。
- B9.3 多区域异常扫描、流失原因支持证据和可选 pgvector 适配器完成。

下一步：
- 按 docs/B10_PLAN.md 完成 B10 技术博客、架构演进、失败复盘、模拟面试、
  最终简历/作品集和可选开源发布。

学习方式：
- 先读对应的 OpenChatBI 参考模块。
- 只读接口、节点函数、路由和测试，不逐行读全部算法。
- 在自建项目中实现简化版。
- 用 Gold/Analysis cases 验证。

不要：
- 重新生成数据。
- 重讲 LangGraph 基础。
- 把 strict 列名匹配作为主指标。
- 用 Gold SQL 作为生产降级方案。

请先用 5-8 句话复述当前架构和当前任务，然后开始实现。
```
