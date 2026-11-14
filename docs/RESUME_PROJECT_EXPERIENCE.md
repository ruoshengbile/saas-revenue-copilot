# 简历项目经历

## SaaS Revenue & Retention Copilot

**个人项目｜Python、LangGraph、FastAPI、Streamlit、SQLite、DeepSeek**

面向订阅制 SaaS 场景，独立构建集自然语言取数、收入预测、流失异常检测和
MRR 下降归因于一体的分析 Agent。基于 8 张业务表、24 个月可复现数据和 5 个
核心指标，打通从问题路由、SQL 生成与安全执行，到分析结果、会话持久化和
质量评测的完整链路。

- 设计主 Agent 双路由架构，将普通取数任务分流至 Text2SQL 子图，将预测、
  异常和归因任务路由至统一的 `data_analysis` 工具；使用真实 DeepSeek 完成
  **30/30** Gold Question 执行与语义结果匹配。
- 构建只读 SQL 安全体系，拦截 DDL/DML、PRAGMA、多语句等危险操作，通过
  **12/12** 安全用例；实现错误分类、最多两次修复循环、置信度门控和请求级
  SQL 审计，避免在 Planner 不可用时降级执行 Gold SQL。
- 设计 Agent 故障兜底机制：Provider 瞬时故障采用有限重试与退避，认证或
  终止性故障直接返回结构化错误且不执行 SQL；可恢复 SQL 错误进入最多两次
  repair，超时、锁和安全错误立即终止；预测、异常和归因使用确定性本地计算，
  API/UI 异常保留可追踪错误，不自动切换备用模型或伪造结果。
- 增加生产安全意识与模型容灾：使用 Bearer 认证、sqlglot AST 行列及区域权限
  校验、SQLite `mode=ro` 只读连接和审计脱敏；为确定性分析增加 TTL/LRU 缓存，
  为主备 Planner 增加 Circuit Breaker，并在流事件中暴露实际模型路由。
- 完成三类可解释分析能力：MA6 MRR 预测回测 **MAPE 6.94%**，输出
  2026-10 至 2026-12 预测；识别 2026-07 APAC 流失异常（7 次、Critical）；
  对 2026-09 **30,020 美元** MRR 下降完成归因，其中 Enterprise 贡献
  **29,446 美元，占净下降 98.1%**。
- 使用 FastAPI NDJSON 流式返回 SQL、结果和 Agent 中间步骤，构建 Streamlit
  可视化界面；通过 SQLite Checkpointer 实现按 `thread_id` 的会话恢复，并设计
  约 3,000 tokens、最近 4 轮的上下文压缩机制，支持长对话与跟进问题。
- 建立用户级长期记忆、请求级 trace 和可复现评测体系：长期记忆按 `user_id`
  隔离；`request_id` 关联流事件、Graph、历史与 SQL audit；使用 semantic
  result match 作为主指标，记录延迟、重试、token、成本及失败类型，累计通过
  **135** 个自动化测试。
- 将单轮分析扩展为有序多动作工作流：每个动作独立授权、执行和记录错误，
  支持 `success`/`partial_success`/`error`、逐动作流式事件、结构化历史及
  失败动作续问；通过注册表约束 `source_id`，并为 MCP 和 pgvector 提供默认
  关闭、可测试但不声称已部署的扩展边界。
- 在工具执行与 Turn History 之间增加确定性运行时验证节点，检查 SQL 指标
  公式与时间过滤、预测周期连续性、异常证据和归因对账，通过独立的
  `verification` 流式事件暴露 `contract_consistent`/`needs_review`/
  `inconsistent` 状态；没有独立真值来源时不虚标 `verified`。

## 技术栈

Python · LangGraph · LangChain · DeepSeek · FastAPI · Streamlit · SQLite ·
SQLite Checkpointer · Plotly · YAML · unittest

## 使用说明

以上结果来自受控合成数据和可复现评测，不应表述为真实企业生产收益。
