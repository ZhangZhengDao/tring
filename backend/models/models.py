import uuid
import json
from datetime import date
from sqlalchemy import (
    Column, String, Integer, Float, Boolean, Text, Date,
    ForeignKey, UniqueConstraint, event
)
from sqlalchemy.types import TypeDecorator, TEXT
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from sqlalchemy import DateTime
from backend.models.database import Base


# ── Portable column types (SQLite + PostgreSQL) ───────────────────────────────

class GUID(TypeDecorator):
    """Store UUID as TEXT in SQLite, native UUID in PostgreSQL."""
    impl = TEXT
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return str(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return str(value)


class JSONType(TypeDecorator):
    """Store JSON as TEXT in SQLite, native JSONB in PostgreSQL."""
    impl = TEXT
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return json.dumps(value, ensure_ascii=False)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, (dict, list)):
            return value
        try:
            return json.loads(value)
        except Exception:
            return value


def new_uuid() -> str:
    return str(uuid.uuid4())


# ── Models ────────────────────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"

    user_id = Column(GUID, primary_key=True, default=new_uuid)
    email = Column(Text, unique=True, nullable=False)
    password_hash = Column(Text, nullable=True)  # nullable for demo user
    risk_profile = Column(Text, default="balanced")
    wechat_openid = Column(Text)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    portfolios = relationship("Portfolio", back_populates="user", cascade="all, delete-orphan")
    watchlist = relationship("Watchlist", back_populates="user", cascade="all, delete-orphan")
    insights = relationship("Insight", back_populates="user", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="user", cascade="all, delete-orphan")
    conversations = relationship("Conversation", back_populates="user", cascade="all, delete-orphan")
    memory = relationship("UserMemory", back_populates="user", uselist=False, cascade="all, delete-orphan")
    signal_history = relationship("SignalHistory", back_populates="user", cascade="all, delete-orphan")
    decision_tasks = relationship("DecisionTask", back_populates="user", cascade="all, delete-orphan")
    decision_cases = relationship("DecisionCase", back_populates="user", cascade="all, delete-orphan")


class Portfolio(Base):
    __tablename__ = "portfolios"

    portfolio_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"))
    name = Column(Text, default="我的持仓")
    total_value = Column(Float, default=0)
    total_cost = Column(Float, default=0)
    risk_score = Column(Integer, default=50)
    health_score = Column(Integer, default=50)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="portfolios")
    holdings = relationship("Holding", back_populates="portfolio", cascade="all, delete-orphan")
    trades = relationship("Trade", back_populates="portfolio", cascade="all, delete-orphan")


class Holding(Base):
    __tablename__ = "holdings"
    __table_args__ = (UniqueConstraint("portfolio_id", "stock_code"),)

    holding_id = Column(GUID, primary_key=True, default=new_uuid)
    portfolio_id = Column(GUID, ForeignKey("portfolios.portfolio_id"))
    stock_code = Column(Text, nullable=False)
    stock_name = Column(Text)
    shares = Column(Integer, nullable=False)
    cost_price = Column(Float, nullable=False)
    current_price = Column(Float, default=0)
    market_value = Column(Float, default=0)
    pnl_pct = Column(Float, default=0)
    weight = Column(Float, default=0)
    industry = Column(Text)
    ai_signal = Column(Text, default="hold")
    ai_reason = Column(Text)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    portfolio = relationship("Portfolio", back_populates="holdings")


class Trade(Base):
    __tablename__ = "trades"

    trade_id = Column(GUID, primary_key=True, default=new_uuid)
    portfolio_id = Column(GUID, ForeignKey("portfolios.portfolio_id"))
    stock_code = Column(Text, nullable=False)
    stock_name = Column(Text)
    trade_type = Column(Text, nullable=False)
    shares = Column(Integer, nullable=False)
    price = Column(Float, nullable=False)
    amount = Column(Float, nullable=False)
    trade_date = Column(Date, default=date.today)
    trade_reason = Column(Text)
    reason_type = Column(Text)
    insight_id = Column(GUID, nullable=True)  # 关联的决策ID，用于血缘追踪
    created_at = Column(DateTime, server_default=func.now())

    portfolio = relationship("Portfolio", back_populates="trades")


class Watchlist(Base):
    __tablename__ = "watchlist"
    __table_args__ = (UniqueConstraint("user_id", "stock_code"),)

    watch_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"))
    stock_code = Column(Text, nullable=False)
    stock_name = Column(Text)
    ai_score = Column(Integer, default=0)
    signal = Column(Text, default="wait")
    signal_title = Column(Text)
    signal_reason = Column(Text)
    suggested_weight = Column(Text)
    reference_price = Column(Text)
    stop_loss = Column(Text)
    key_risks = Column(JSONType, default=list)
    alert_condition = Column(JSONType, default=dict)
    last_scanned_at = Column(DateTime)
    created_at = Column(DateTime, server_default=func.now())

    user = relationship("User", back_populates="watchlist")


class StockAnalysis(Base):
    __tablename__ = "stock_analysis"

    stock_code = Column(Text, primary_key=True)
    stock_name = Column(Text)
    current_price = Column(Float)
    pe_ttm = Column(Float)
    pb = Column(Float)
    pe_percentile = Column(Float)
    pb_percentile = Column(Float)
    profit_trend = Column(JSONType, default=dict)
    north_flow_5d = Column(Float)
    risk_flags = Column(JSONType, default=list)
    ai_summary = Column(Text)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class Insight(Base):
    __tablename__ = "insights"

    insight_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"))
    decision_case_id = Column(GUID, ForeignKey("decision_cases.case_id"), nullable=True)
    urgency = Column(Text, nullable=False)
    title = Column(Text, nullable=False)
    body = Column(Text, nullable=False)
    actions = Column(JSONType, default=list)
    related_stock = Column(Text)
    triggered_at = Column(DateTime, server_default=func.now())
    is_read = Column(Boolean, default=False)
    is_adopted = Column(Boolean)
    outcome_pct = Column(Float)
    adopted_option = Column(Text)       # 用户选择的方案标签
    ai_response = Column(Text)          # AI 给出的详细建议
    confidence = Column(Integer)        # 置信度 0-100
    source_analyzer = Column(Text, nullable=True)  # e.g., "risk_analyzer", "fund_flow", "sentiment"

    user = relationship("User", back_populates="insights")
    decision_task = relationship("DecisionTask", back_populates="insight", uselist=False)


class Alert(Base):
    __tablename__ = "alerts"

    alert_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"))
    stock_code = Column(Text, nullable=False)
    condition_type = Column(Text, nullable=False)
    threshold = Column(Float)
    triggered = Column(Boolean, default=False)
    triggered_at = Column(DateTime)
    created_at = Column(DateTime, server_default=func.now())

    user = relationship("User", back_populates="alerts")


class Conversation(Base):
    __tablename__ = "conversations"

    conv_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"))
    messages = Column(JSONType, default=list)
    portfolio_snapshot = Column(JSONType, default=dict)
    summary = Column(Text)  # AI-generated summary injected into future sessions
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="conversations")


class UserMemory(Base):
    """PLTR-style operational memory — persists across all sessions."""
    __tablename__ = "user_memory"

    user_id = Column(GUID, ForeignKey("users.user_id"), primary_key=True)

    # Key facts the AI has learned about this user
    key_facts = Column(JSONType, default=list)
    # e.g. ["偏好低PE蓝筹股", "止损线设93元", "2024-03重仓中国移动"]

    # Decision history with outcomes
    adopted_decisions = Column(JSONType, default=list)
    # e.g. [{"title": "减仓中国移动", "adopted": True, "outcome_pct": 3.2, "date": "2024-03-01"}]

    # Behavioral risk profile inferred from actual actions
    inferred_risk = Column(Text, default="balanced")

    # Preference patterns learned from accept/reject behavior
    preference_summary = Column(Text, default="")

    # Playbook snippets distilled from post-execution reviews
    playbook_patterns = Column(JSONType, default=list)

    # Model calibration profile distilled from outcome attribution
    calibration_profile = Column(JSONType, default=dict)

    # Recent conversation summaries for quick context injection
    recent_summaries = Column(JSONType, default=list)

    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="memory")


class DecisionTask(Base):
    """A monitored task created when user adopts a decision option."""
    __tablename__ = "decision_tasks"

    task_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False)
    insight_id = Column(GUID, ForeignKey("insights.insight_id"), nullable=True)
    decision_case_id = Column(GUID, ForeignKey("decision_cases.case_id"), nullable=True)
    stock_code = Column(Text, nullable=False)
    stock_name = Column(Text)
    action_type = Column(Text, nullable=False)  # reduce / sell / buy / add / stoploss / monitor
    adopted_label = Column(Text)  # the option label user selected

    # Condition monitoring
    condition_type = Column(Text, nullable=False)  # price_above / price_below / pnl_reach / weight_exceed
    condition_value = Column(Float, nullable=False)  # threshold value
    condition_description = Column(Text)  # human-readable description

    # Status tracking
    status = Column(Text, default="pending")  # pending / triggered / executed / expired / cancelled
    created_at = Column(DateTime, server_default=func.now())
    triggered_at = Column(DateTime, nullable=True)
    executed_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    note = Column(Text, default="")

    # Price snapshot at creation
    price_at_creation = Column(Float)

    user = relationship("User", back_populates="decision_tasks")
    insight = relationship("Insight", back_populates="decision_task")


class DecisionCase(Base):
    """Unified thesis/case object linking discovery, evidence, action, and review."""
    __tablename__ = "decision_cases"

    case_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False)
    primary_stock_code = Column(Text, nullable=True, index=True)
    primary_stock_name = Column(Text, nullable=True)
    case_type = Column(Text, default="thesis")  # thesis / risk / opportunity / rebalance / manual
    lifecycle_stage = Column(Text, default="detected")  # detected / adopted / planned / executed / reviewing / closed / cancelled
    status = Column(Text, default="open")  # open / active / closed / cancelled
    source_trigger = Column(Text, default="manual_scan")
    urgency = Column(Text, default="info")
    title = Column(Text, nullable=False)
    thesis = Column(Text, default="")
    recommendation = Column(Text, default="")
    primary_action = Column(Text, default="monitor")
    primary_hypothesis_id = Column(GUID, ForeignKey("hypotheses.hypothesis_id"), nullable=True)
    case_archetype = Column(Text, default="general")
    confidence = Column(Integer, default=0)
    regime_snapshot = Column(JSONType, default=dict)
    twin_snapshot = Column(JSONType, default=dict)
    risk_snapshot = Column(JSONType, default=dict)
    evidence_summary = Column(JSONType, default=list)
    inference_summary = Column(JSONType, default=dict)
    action_options = Column(JSONType, default=list)
    utility_summary = Column(JSONType, default=dict)
    outcome_summary = Column(JSONType, default=dict)
    learning_summary = Column(JSONType, default=dict)
    opened_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    closed_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="decision_cases")


class StockOntology(Base):
    """Dynamic knowledge graph: stock → industry/concept/index relationships."""
    __tablename__ = "stock_ontology"

    id = Column(Integer, primary_key=True, autoincrement=True)
    stock_code = Column(Text, nullable=False, index=True)
    relation_type = Column(Text, nullable=False)  # industry / concept / index
    target = Column(Text, nullable=False)          # e.g., "半导体", "沪深300"
    relation_source = Column(Text, default="system")  # akshare / semantic_layer / inferred
    confidence = Column(Float, default=0.7)
    relation_metadata = Column("metadata", JSONType, default=dict)
    updated_at = Column(DateTime, server_default=func.now())


class TwinNode(Base):
    """Persisted digital twin node for a user's operational graph."""
    __tablename__ = "twin_nodes"

    twin_node_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False)
    entity_key = Column(Text, nullable=False, index=True)
    entity_type = Column(Text, nullable=False, index=True)  # portfolio / stock / task / insight / theme / macro / market
    name = Column(Text, nullable=False)
    status = Column(Text, default="active")
    tags = Column(JSONType, default=list)
    state = Column(JSONType, default=dict)
    metrics = Column(JSONType, default=dict)
    as_of = Column(DateTime, nullable=True)
    valid_until = Column(DateTime, nullable=True)
    provenance = Column(JSONType, default=dict)
    confidence = Column(Float, default=0.8)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class TwinEdge(Base):
    """Persisted digital twin relation edge for a user's operational graph."""
    __tablename__ = "twin_edges"

    twin_edge_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False)
    source_key = Column(Text, nullable=False, index=True)
    target_key = Column(Text, nullable=False, index=True)
    relation_type = Column(Text, nullable=False, index=True)
    weight = Column(Float, default=1.0)
    edge_metadata = Column("metadata", JSONType, default=dict)
    as_of = Column(DateTime, nullable=True)
    valid_until = Column(DateTime, nullable=True)
    provenance = Column(JSONType, default=dict)
    confidence = Column(Float, default=0.75)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class MarketEvent(Base):
    """Append-only market/event fabric for all upstream observations."""
    __tablename__ = "market_events"

    event_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=True, index=True)
    run_id = Column(GUID, ForeignKey("pipeline_runs.run_id"), nullable=True)
    event_type = Column(Text, nullable=False, index=True)  # price_snapshot / sentiment_summary / ontology_snapshot / ...
    source = Column(Text, nullable=False)
    subject_key = Column(Text, nullable=False, index=True)
    stock_code = Column(Text, nullable=True, index=True)
    title = Column(Text, nullable=True)
    as_of = Column(DateTime, nullable=False)
    valid_until = Column(DateTime, nullable=True)
    confidence = Column(Float, default=0.8)
    provenance = Column(JSONType, default=dict)
    payload = Column(JSONType, default=dict)
    created_at = Column(DateTime, server_default=func.now())


class EvidenceAtom(Base):
    """Detector-level observation before inference synthesizes a thesis."""
    __tablename__ = "evidence_atoms"

    atom_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False, index=True)
    run_id = Column(GUID, ForeignKey("pipeline_runs.run_id"), nullable=True)
    event_id = Column(GUID, ForeignKey("market_events.event_id"), nullable=True)
    decision_case_id = Column(GUID, ForeignKey("decision_cases.case_id"), nullable=True)
    insight_id = Column(GUID, ForeignKey("insights.insight_id"), nullable=True)
    detector_name = Column(Text, nullable=False, index=True)
    stock_code = Column(Text, nullable=True, index=True)
    atom_type = Column(Text, nullable=False)  # signal / anomaly / context / contradiction
    direction = Column(Text, nullable=True)   # bullish / bearish / neutral / risk_on / risk_off
    statement = Column(Text, nullable=False)
    strength = Column(Float, default=0.5)
    confidence = Column(Float, default=0.7)
    payload = Column(JSONType, default=dict)
    created_at = Column(DateTime, server_default=func.now())


class Hypothesis(Base):
    """Inference-layer synthesized thesis backed by evidence atoms."""
    __tablename__ = "hypotheses"

    hypothesis_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False, index=True)
    run_id = Column(GUID, ForeignKey("pipeline_runs.run_id"), nullable=True)
    decision_case_id = Column(GUID, ForeignKey("decision_cases.case_id"), nullable=True)
    primary_stock_code = Column(Text, nullable=True, index=True)
    hypothesis_type = Column(Text, nullable=False, default="thesis")
    archetype = Column(Text, default="general")
    thesis = Column(Text, nullable=False)
    thesis_score = Column(Float, default=0.0)
    confidence = Column(Float, default=0.0)
    supporting_evidence = Column(JSONType, default=list)
    contradictory_evidence = Column(JSONType, default=list)
    invalidation_conditions = Column(JSONType, default=list)
    recommended_horizon = Column(Text, default="swing")
    payload = Column(JSONType, default=dict)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class OutcomeAttribution(Base):
    """Outcome attribution + calibration record for a reviewed case."""
    __tablename__ = "outcome_attributions"

    attribution_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False, index=True)
    case_id = Column(GUID, ForeignKey("decision_cases.case_id"), nullable=False, index=True)
    hypothesis_id = Column(GUID, ForeignKey("hypotheses.hypothesis_id"), nullable=True)
    review_window = Column(Text, nullable=False)
    analyzer_breakdown = Column(JSONType, default=list)
    twin_exposure_breakdown = Column(JSONType, default=list)
    action_effectiveness = Column(JSONType, default=dict)
    confidence_calibration = Column(JSONType, default=dict)
    recommended_weight_updates = Column(JSONType, default=dict)
    payload = Column(JSONType, default=dict)
    created_at = Column(DateTime, server_default=func.now())


class PipelineRun(Base):
    """Tracks a full analysis pipeline execution for decision lineage."""
    __tablename__ = "pipeline_runs"

    run_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False)
    trigger = Column(Text)           # "scheduled_scan", "manual_scan", "chat"
    status = Column(Text, default="running")  # running / completed / failed
    started_at = Column(DateTime, server_default=func.now())
    completed_at = Column(DateTime, nullable=True)
    summary = Column(JSONType, nullable=True)

    steps = relationship("PipelineStep", back_populates="run", cascade="all, delete-orphan")


class PipelineStep(Base):
    """Individual step within a pipeline run."""
    __tablename__ = "pipeline_steps"

    step_id = Column(GUID, primary_key=True, default=new_uuid)
    run_id = Column(GUID, ForeignKey("pipeline_runs.run_id"), nullable=False)
    step_name = Column(Text, nullable=False)
    status = Column(Text, default="running")  # running / completed / failed / skipped
    input_summary = Column(JSONType, nullable=True)
    output_summary = Column(JSONType, nullable=True)
    started_at = Column(DateTime, server_default=func.now())
    duration_ms = Column(Integer, nullable=True)
    error = Column(Text, nullable=True)

    run = relationship("PipelineRun", back_populates="steps")


class NewsSentiment(Base):
    """News sentiment analysis records."""
    __tablename__ = "news_sentiment"

    id = Column(Integer, primary_key=True, autoincrement=True)
    stock_code = Column(Text, nullable=False, index=True)
    title = Column(Text, nullable=False)
    source = Column(Text)
    url = Column(Text)
    sentiment_score = Column(Float)   # -1.0 to 1.0
    sentiment_label = Column(Text)    # positive / negative / neutral
    published_at = Column(DateTime)
    analyzed_at = Column(DateTime, server_default=func.now())


class TradeExecution(Base):
    """Trade execution records for closed-loop tracking."""
    __tablename__ = "trade_executions"

    execution_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False)
    insight_id = Column(GUID, ForeignKey("insights.insight_id"), nullable=True)
    decision_case_id = Column(GUID, ForeignKey("decision_cases.case_id"), nullable=True)
    stock_code = Column(Text, nullable=False)
    action = Column(Text, nullable=False)       # buy / sell / hold
    quantity = Column(Integer)
    price = Column(Float)                       # execution price
    status = Column(Text, default="pending")    # pending / executed / cancelled
    created_at = Column(DateTime, server_default=func.now())
    executed_at = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)


class ActionRun(Base):
    """Auditable action workflow from plan creation to portfolio mutation."""
    __tablename__ = "action_runs"

    action_run_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False)
    task_id = Column(GUID, ForeignKey("decision_tasks.task_id"), nullable=True)
    insight_id = Column(GUID, ForeignKey("insights.insight_id"), nullable=True)
    execution_id = Column(GUID, ForeignKey("trade_executions.execution_id"), nullable=True)
    decision_case_id = Column(GUID, ForeignKey("decision_cases.case_id"), nullable=True)
    source_type = Column(Text, default="manual")  # manual / task / insight / simtrade
    requested_action = Column(Text, nullable=False)
    normalized_action = Column(Text, nullable=False)  # buy / sell / hold
    stock_code = Column(Text, nullable=False)
    stock_name = Column(Text)
    requested_quantity = Column(Integer, nullable=True)
    requested_price = Column(Float, nullable=True)
    reference_price = Column(Float, nullable=True)
    status = Column(Text, default="planned")  # planned / ready / executed / cancelled / failed / info_only
    validation = Column(JSONType, default=dict)
    plan = Column(JSONType, default=dict)
    before_state = Column(JSONType, default=dict)
    after_state = Column(JSONType, default=dict)
    applied_changes = Column(JSONType, default=dict)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class DecisionEvidence(Base):
    """Structured evidence behind each generated decision."""
    __tablename__ = "decision_evidence"

    evidence_id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False)
    run_id = Column(GUID, ForeignKey("pipeline_runs.run_id"), nullable=True)
    insight_id = Column(GUID, ForeignKey("insights.insight_id"), nullable=True)
    decision_case_id = Column(GUID, ForeignKey("decision_cases.case_id"), nullable=True)
    source_analyzer = Column(Text, nullable=False)
    related_stock = Column(Text, nullable=True)
    title = Column(Text, nullable=True)
    urgency = Column(Text, nullable=True)
    evidence = Column(JSONType, default=dict)
    impact = Column(JSONType, default=dict)
    created_at = Column(DateTime, server_default=func.now())


class CaseReview(Base):
    """Scheduled outcome review checkpoints for a decision case."""
    __tablename__ = "case_reviews"

    review_id = Column(GUID, primary_key=True, default=new_uuid)
    case_id = Column(GUID, ForeignKey("decision_cases.case_id"), nullable=False, index=True)
    user_id = Column(GUID, ForeignKey("users.user_id"), nullable=False)
    review_window = Column(Text, nullable=False)  # T+1 / T+5 / T+20
    due_at = Column(DateTime, nullable=False)
    status = Column(Text, default="pending")  # pending / completed / skipped
    base_price = Column(Float, nullable=True)
    observed_price = Column(Float, nullable=True)
    return_pct = Column(Float, nullable=True)
    outcome = Column(Text, nullable=True)  # positive / negative / mixed / flat
    regime_snapshot = Column(JSONType, default=dict)
    twin_snapshot = Column(JSONType, default=dict)
    review_notes = Column(JSONType, default=dict)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())


class MarketStateLog(Base):
    """Historical market state detections."""
    __tablename__ = "market_state_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    state = Column(Text, nullable=False)        # bull / bear / sideways
    confidence = Column(Integer)
    ma20 = Column(Float)
    ma60 = Column(Float)
    current_price = Column(Float)
    volatility_pct = Column(Float)
    slope_10d = Column(Float)
    detected_at = Column(DateTime, server_default=func.now())


class SignalHistory(Base):
    """Records every AI signal for backtesting accuracy."""
    __tablename__ = "signal_history"

    id = Column(GUID, primary_key=True, default=new_uuid)
    user_id = Column(GUID, ForeignKey("users.user_id"))
    stock_code = Column(Text, nullable=False)
    stock_name = Column(Text)
    signal = Column(Text, nullable=False)
    ai_score = Column(Integer)
    price_at_signal = Column(Float)
    price_after_5d = Column(Float)
    price_after_10d = Column(Float)
    price_after_20d = Column(Float)
    return_5d = Column(Float)
    return_10d = Column(Float)
    return_20d = Column(Float)
    is_correct = Column(Boolean)
    created_at = Column(DateTime, server_default=func.now())

    user = relationship("User", back_populates="signal_history")
