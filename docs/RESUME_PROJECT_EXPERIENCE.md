# 简历项目经历

## SaaS Revenue & Retention Copilot

**个人项目｜Python、LangGraph、FastAPI、Streamlit、SQLite、DeepSeek**

面向订阅制 SaaS 场景，独立构建集自然语言取数、MRR 预测、流失异常检测和
收入归因于一体的分析 Agent。基于 8 张业务表、24 个月合成数据和 5 个语义
指标，打通问题路由、Text2SQL、安全授权、确定性分析、流式交付和可复现评测
的完整链路。

- 设计 Streamlit → FastAPI NDJSON → Main Agent 的分层架构，通过确定性路由
  将普通取数任务分流至 Text2SQL 子图，将 forecast、anomaly、
  anomaly_scan 和 attribution 分发至统一的 `data_analysis` 工具；支持
  `thread_id` 会话恢复、上下文压缩和 `user_id` 隔离的长期记忆。
- 构建可审计的 Text2SQL 链路，使用 catalog 和指标定义进行语义 grounding，
  实现单语句只读校验、`sqlglot` 表/列/区域权限、最多两次错误修复、规则
  置信度门控和脱敏审计；真实 DeepSeek 完成 **30/30** Gold Question 语义
  匹配，SQL Guard 通过 **12/12** 用例，Planner 故障时不执行 Gold SQL。
- 完成四类确定性分析：MA6 MRR 预测回测 **MAPE 6.94%**；识别 APAC
  2026-07 流失异常 **7 events、Critical**；对 2026-09 **-30,020 美元**
  MRR 变化完成归因，其中 Enterprise 贡献 **-29,446 美元，覆盖率 98.1%**；
  支持多区域异常扫描并保留数据窗口与来源 SQL。
- 将单轮分析扩展为有序多动作工作流，支持 `success`、
  `partial_success`、`error`、逐动作流式事件、结构化历史和失败动作续问；
  成功证据不会因其他动作失败而被丢弃。
- 增加确定性运行时验证节点，在工具结果写入历史前检查 SQL 指标公式与时间
  窗口、预测周期连续性、异常证据和归因对账，通过独立 `verification` 事件
  输出 `contract_consistent`/`needs_review`/`inconsistent`；没有独立真值
  来源时不虚标 `verified`。
- 建立生产意识与评测闭环：通过 Bearer 身份、数据源注册表、只读 SQLite、
  TTL/LRU 缓存、Provider 重试与 Circuit Breaker 控制安全和可用性；使用
  semantic result match 作为主指标，补充 RunLedger、请求 trace、SQL audit
  和 Human Review；累计通过 **135/135** 测试、5/5 分析、6/6 路由和 6/6
  流式案例。

## 技术栈

Python · LangGraph · LangChain · DeepSeek · FastAPI · Streamlit · SQLite ·
SQLite Checkpointer · sqlglot · Pydantic · Plotly · YAML · unittest

## 使用说明

以上结果来自受控合成数据和可复现评测，不代表真实企业生产收益。MCP 工具发现
和 pgvector 适配器已实现但默认关闭，未实机部署生产 MCP Server、PostgreSQL
或真实嵌入服务。
