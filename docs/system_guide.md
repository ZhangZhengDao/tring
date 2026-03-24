# StockMind 系统功能说明

## 1. 项目定位

StockMind 是一个面向 A 股投资场景的 AI 决策系统，不只做问答或打分，而是把：

- 数据采集
- 证据融合
- 推理建模
- 决策推荐
- 人工确认
- 执行记录
- 结果复盘
- 学习校准

串成一个持续运行的闭环。

现在系统的核心对象已经不是单条 `insight`，而是完整的 `DecisionCase`。每个 case 会串起：

- `MarketEvent`
- `EvidenceAtom`
- `Hypothesis`
- `DecisionCase`
- `DecisionTask`
- `ActionRun`
- `TradeExecution`
- `CaseReview`
- `OutcomeAttribution`

## 2. 整体架构

```mermaid
flowchart LR
    A["Market Data / Fundamental / Sentiment / Ontology"] --> B["MarketEvent Fabric"]
    B --> C["Detector Layer (EvidenceAtom)"]
    C --> D["Inference Engine (Hypothesis)"]
    D --> E["Decision Engine (Utility Ranking)"]
    E --> F["DecisionCase"]
    F --> G["Task / ActionRun / TradeExecution"]
    G --> H["T+1 / T+5 / T+20 Review"]
    H --> I["Outcome Attribution / Calibration"]
    I --> J["UserMemory / Quality Feedback / Regime Bias"]
    J --> C
    J --> D
    J --> E
```

## 3. 前端功能地图

系统前端基于 Next.js 16 + React 19，主要页面如下。

### 仪表与决策

- `/dashboard`：全局总览，集中展示关键状态、任务和风险信号。
- `/control`：控制台，把 case、lineage、chat、action 组合成操作入口。
- `/cases`：案例闭环中心，查看每个决策案例从发现到复盘的生命周期。
- `/insights`：决策中心，展示主动扫描生成的建议卡片。
- `/lineage`：决策溯源页，查看运行链路、证据和执行关联。

### 资产与研究

- `/portfolio`：持仓总览、持仓结构、盈亏和权重。
- `/watchlist`：自选股管理和 AI 分析入口。
- `/universe`：统一宇宙视图，把持仓、自选、任务、洞察放在一个股票宇宙里看。
- `/twin`：数字孪生视图，查看 focus stocks、共享暴露、宏观因子和关系图谱。
- `/sentiment`：新闻情绪分析与聚合结果。
- `/risk`：风控中心，集中度、回撤、VaR、压力测试等结果展示。
- `/backtest`：AI 回测与信号质量评估。

### 执行与协同

- `/tasks`：决策任务列表，管理条件触发型动作。
- `/executions`：执行记录与 action 审计。
- `/trade`：模拟交易入口。
- `/chat`：AI 助手，对话已支持 case-native 上下文。

## 4. 后端 API 模块

后端基于 FastAPI，主要 API 分组如下。

### 核心业务

- `/api/portfolio`：持仓与组合管理。
- `/api/watchlist`：自选股管理。
- `/api/stock`：个股分析与缓存查询。
- `/api/insights`：主动洞察扫描、采纳与任务衍生。
- `/api/cases`：决策案例列表、详情、case 执行计划。
- `/api/tasks`：决策任务管理与触发。
- `/api/simtrade`：模拟交易与执行应用。
- `/api/control`：控制台聚合视图。
- `/api/universe`：统一股票宇宙聚合接口。

### 分析与理解

- `/api/twin`：数字孪生图谱、实体详情、个股影响分析。
- `/api/ontology`：股票 ontology 关系查询。
- `/api/sentiment`：新闻情绪分析与摘要。
- `/api/risk`：风控分析、组合高级风险指标。
- `/api/backtest`：历史信号和策略回测。
- `/api/kline`：K 线与技术指标相关接口。
- `/api/scenario`：情景分析。

### 运行与协作

- `/api/chat`：AI 对话接口，支持带 `case_id` 的上下文对话。
- `/api/lineage`：运行血缘、证据、ActionRun 等链路接口。
- `/api/memory`：用户记忆与学习结果。
- `/api/scheduler`：定时调度查看与触发。
- `/api/ws`：实时通信入口。
- `/api/auth`：登录与用户身份接口。

## 5. 核心能力分层

### 5.1 数据采集层

采集来源主要包括：

- 实时/准实时行情与技术面
- 财务指标与资金流
- 新闻与情绪
- ontology / semantic relation
- 用户持仓、自选、任务、执行数据

对应服务：

- `market_data.py`
- `fundamental_data.py`
- `news_sentiment.py`
- `ontology_service.py`
- `market_state.py`

### 5.2 MarketEvent 事件层

`market_event_service.py` 把上游观测统一落成 append-only `MarketEvent`。

当前事件类型包括：

- `market_state_snapshot`
- `regime_snapshot`
- `portfolio_twin_snapshot`
- `portfolio_risk_snapshot`
- `price_snapshot`
- `fundamental_snapshot`
- `sentiment_summary`
- `ontology_snapshot`
- `news_briefing`

每个事件都带有：

- `as_of`
- `valid_until`
- `provenance`
- `confidence`
- `payload`

这层的意义是让系统从“扫描时临时抓数据”升级成“可追踪的事件织物”。

### 5.3 Detector / Evidence 层

`proactive_engine.py` 中的 analyzer 不再直接等于结论。

现在它们先输出 detector 结果，再由 `inference_engine.py` 写入 `EvidenceAtom`：

- analyzer 负责发现什么发生了
- atom 负责记录具体证据
- atom 会注明 supporting / contradictory / context 分类

### 5.4 Inference 层

`inference_engine.py` 会把多个 `EvidenceAtom` 合成为一个 `Hypothesis`。

统一推理输出包括：

- `thesis`
- `thesis_score`
- `confidence`
- `supporting_evidence`
- `contradictory_evidence`
- `invalidation_conditions`
- `recommended_horizon`
- `archetype`

这一步让系统具备“推理对象”，而不仅是“结论对象”。

### 5.5 Decision Engine

`decision_engine.py` 把 action options 从文案选项升级成 utility ranking。

当前综合目标包括：

- `expected_upside`
- `downside_risk`
- `concentration_penalty`
- `regime_penalty`
- `liquidity_slippage_cost`
- `opportunity_cost`

输出结果：

- 重新排序后的 `action_options`
- 每个 option 的 `utility_breakdown`
- case 级别的 `utility_summary`

### 5.6 DecisionCase 闭环层

`decision_case_service.py` 是整个系统的生命周期中枢。

现在一个 `DecisionCase` 会统一承载：

- 主题股票与标题
- thesis / recommendation / primary action
- twin / risk / regime snapshot
- evidence summary
- inference summary
- utility summary
- task / action / execution / review
- learning summary

`DecisionCase` 已经成为前后端共同的主对象。

### 5.7 时间化数字孪生

`digital_twin.py` 已从静态组合图谱升级为带时间和来源的 twin。

节点和边现在都有：

- `as_of`
- `valid_until`
- `provenance`
- `confidence`

数字孪生不只是可视化，而是会参与：

- proactive contextual override
- risk snapshot
- regime profile
- execution sizing

### 5.8 执行层

`execution_service.py` 负责把 case/insight/task 转成可执行动作。

主要对象：

- `DecisionTask`：条件驱动任务
- `ActionRun`：动作审计与计划对象
- `TradeExecution`：模拟执行对象

当前执行能力包括：

- 生成执行计划
- 基于 utility 结果读取建议动作和数量
- 持仓应用与组合重算
- case 生命周期推进

### 5.9 反馈与学习层

系统现在不是只写 review 记录，而是继续做 outcome attribution。

`outcome_attribution.py` 会在复盘阶段生成：

- `analyzer_breakdown`
- `twin_exposure_breakdown`
- `action_effectiveness`
- `confidence_calibration`
- `recommended_weight_updates`

这些结果会进入：

- `UserMemory.calibration_profile`
- `quality_feedback.py`
- `regime_engine.py`
- case 的 `learning_summary`

### 5.10 Memory 与自适应

`memory_service.py` 管理长期用户记忆，包括：

- `key_facts`
- `recent_summaries`
- `adopted_decisions`
- `playbook_patterns`
- `calibration_profile`

`quality_feedback.py` 会把信号历史与 calibration profile 结合起来，反哺：

- confidence 权重
- analyzer bias
- regime bias
- twin exposure bias

## 6. 决策主流程

一次典型主动扫描的链路如下：

1. 读取组合和自选股。
2. 获取价格、技术面、市场状态、基本面、情绪、ontology。
3. 写入 `MarketEvent`。
4. analyzer 生成候选 decision。
5. twin / regime / risk 对 decision 做上下文修正。
6. 生成 `EvidenceAtom`。
7. 聚合为 `Hypothesis`。
8. 用 utility ranking 排序 `action_options`。
9. 落库 `Insight + DecisionCase + DecisionEvidence`。
10. 用户在前端采纳、计划执行或转成任务。
11. 执行后进入 `T+1 / T+5 / T+20` 复盘。
12. 复盘结果写入 `OutcomeAttribution` 和 `UserMemory`。

## 7. 主要数据模型

### 用户与资产

- `User`
- `Portfolio`
- `Holding`
- `Trade`
- `Watchlist`

### 决策闭环

- `Insight`
- `DecisionTask`
- `DecisionCase`
- `DecisionEvidence`
- `CaseReview`
- `ActionRun`
- `TradeExecution`

### 推理与世界模型

- `MarketEvent`
- `EvidenceAtom`
- `Hypothesis`
- `StockOntology`
- `TwinNode`
- `TwinEdge`

### 学习与历史

- `OutcomeAttribution`
- `UserMemory`
- `SignalHistory`
- `PipelineRun`
- `PipelineStep`
- `MarketStateLog`

## 8. 后台服务清单

### 决策与推理

- `proactive_engine.py`
- `inference_engine.py`
- `decision_engine.py`
- `decision_case_service.py`

### 世界模型与风险

- `digital_twin.py`
- `ontology_service.py`
- `regime_engine.py`
- `risk_engine.py`
- `semantic_layer.py`

### 执行与运营

- `execution_service.py`
- `execution_tracker.py`
- `task_monitor.py`
- `scheduler.py`

### 数据与 AI

- `market_data.py`
- `fundamental_data.py`
- `news_sentiment.py`
- `claude_service.py`
- `scoring.py`

### 学习与质量

- `outcome_attribution.py`
- `memory_service.py`
- `quality_feedback.py`
- `lineage_service.py`
- `dag_engine.py`

## 9. 运行方式

### 开发模式

```bash
cp .env.example .env
cp frontend/.env.local.example frontend/.env.local
docker-compose up -d

uvicorn backend.main:app --reload --port 8000

cd frontend
npm install
npm run dev
```

访问：

- 前端：[http://localhost:3000](http://localhost:3000)
- 后端文档：[http://localhost:8000/docs](http://localhost:8000/docs)

### 调度与异步

默认开发模式会启动内置 APScheduler。  
如需独立 worker，可额外启动 Celery。

```bash
cd backend
celery -A backend.workers.celery_app.celery_app worker -l info
```

## 10. 技术栈

### 前端

- Next.js 16
- React 19
- TypeScript
- Tailwind CSS 4
- ECharts
- SWR

### 后端

- FastAPI
- SQLAlchemy 2
- PostgreSQL / SQLite
- Redis
- APScheduler
- Celery
- Anthropic SDK
- Tushare / AKShare

## 11. 当前适合继续扩展的方向

如果继续往下做，最自然的下一步是：

- 把前端 `cases / control / chat` 做成真正的 case-native 控制台
- 给 `MarketEvent / Hypothesis / OutcomeAttribution` 增加更强的可视化页面
- 把 execution adapter 从模拟执行扩到真实券商/OMS 接口
- 增加更系统化的 scenario engine 和 portfolio optimizer 联动

---

这份文档的目标是帮助新接手的人快速理解系统边界、关键对象和主流程。  
如果后续模块继续扩展，建议优先更新本文件中的：

- 前端功能地图
- 后端 API 模块
- 核心能力分层
- 主要数据模型
