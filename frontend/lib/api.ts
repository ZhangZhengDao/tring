const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");
export const DEMO_USER = process.env.NEXT_PUBLIC_DEMO_USER || "00000000-0000-0000-0000-000000000001";

export async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "API error");
  }
  return res.json();
}

// ── Portfolio ──────────────────────────────────────────────────────────────────
export interface Holding {
  holding_id: string;
  stock_code: string;
  stock_name: string;
  shares: number;
  cost_price: number;
  current_price: number;
  market_value: number;
  pnl_pct: number;
  weight: number;
  industry: string;
  ai_signal: "buy" | "hold" | "reduce" | "sell";
  ai_reason: string;
}

export interface PortfolioData {
  portfolio_id: string;
  name: string;
  total_value: number;
  total_cost: number;
  pnl_amount: number;
  pnl_pct: number;
  risk_score: number;
  health_score: number;
  holdings: Holding[];
  industry_distribution: { industry: string; value: number; pct: number }[];
  pending_insights: number;
}

export const getPortfolio = (userId: string) =>
  apiFetch<PortfolioData>(`/api/portfolio/${userId}`);

export const addHolding = (userId: string, data: Partial<Holding>) =>
  apiFetch<Holding>(`/api/portfolio/${userId}/holdings`, {
    method: "POST",
    body: JSON.stringify(data),
  });

export const deleteHolding = (userId: string, holdingId: string) =>
  apiFetch(`/api/portfolio/${userId}/holdings/${holdingId}`, { method: "DELETE" });

// ── Watchlist ──────────────────────────────────────────────────────────────────
export interface WatchItem {
  watch_id: string;
  stock_code: string;
  stock_name: string;
  ai_score: number;
  signal: "buy" | "wait" | "avoid";
  signal_title: string;
  signal_reason: string;
  suggested_weight: string | null;
  reference_price: string | null;
  stop_loss: string | null;
  key_risks: string[];
  last_scanned_at: string | null;
  is_held: boolean;
}

export const getWatchlist = (userId: string, signal?: string) =>
  apiFetch<WatchItem[]>(`/api/watchlist/${userId}${signal ? `?signal=${signal}` : ""}`);

export const addToWatchlist = (userId: string, stock_code: string, stock_name?: string) =>
  apiFetch<WatchItem>(`/api/watchlist/${userId}`, {
    method: "POST",
    body: JSON.stringify({ stock_code, stock_name }),
  });

export const removeFromWatchlist = (userId: string, code: string) =>
  apiFetch(`/api/watchlist/${userId}/${code}`, { method: "DELETE" });

export const scanWatchlist = (userId: string) =>
  apiFetch(`/api/watchlist/${userId}/scan`, { method: "POST" });

// ── Insights / Decisions ─────────────────────────────────────────────────────
export interface DecisionOption {
  label: string;
  action?: string;
  target_stock?: string;
  impact: string;
  prompt: string;
}

export interface Insight {
  insight_id: string;
  decision_case_id?: string | null;
  urgency: "urgent" | "warn" | "opportunity" | "info";
  title: string;
  body: string;
  actions: DecisionOption[];
  related_stock: string | null;
  triggered_at: string;
  is_read: boolean;
  is_adopted: boolean | null;
  adopted_option: string | null;
  ai_response: string | null;
  confidence: number | null;
}

export const getInsights = (userId: string) =>
  apiFetch<Insight[]>(`/api/insights/${userId}`);

export const scanInsights = (userId: string) =>
  apiFetch(`/api/insights/${userId}/scan`, { method: "POST" });

export const clearInsights = (userId: string) =>
  apiFetch(`/api/insights/${userId}/clear`, { method: "DELETE" });

export const markRead = (insightId: string) =>
  apiFetch(`/api/insights/${insightId}/read`, { method: "PATCH" });

export const markAdopted = (insightId: string, adopted: boolean, optionLabel?: string) =>
  apiFetch(`/api/insights/${insightId}/adopt?adopted=${adopted}${optionLabel ? `&option_label=${encodeURIComponent(optionLabel)}` : ''}`, { method: "PATCH" });

export const saveInsightResponse = (insightId: string, aiResponse: string) =>
  apiFetch(`/api/insights/${insightId}/response`, {
    method: "PATCH",
    body: JSON.stringify({ ai_response: aiResponse }),
  });

// ── Decision Tasks ──────────────────────────────────────────────────────────
export interface DecisionTask {
  task_id: string;
  user_id: string;
  insight_id: string | null;
  stock_code: string;
  stock_name: string;
  action_type: string;
  adopted_label: string;
  condition_type: string;
  condition_value: number;
  condition_description: string;
  status: "pending" | "triggered" | "executed" | "expired" | "cancelled";
  created_at: string;
  triggered_at: string | null;
  executed_at: string | null;
  expires_at: string | null;
  note: string;
  price_at_creation: number | null;
}

export interface ActionRunRecord {
  action_run_id: string;
  decision_case_id?: string | null;
  source_type: string;
  requested_action: string;
  normalized_action: string;
  stock_code: string;
  stock_name: string;
  requested_quantity: number | null;
  requested_price: number | null;
  reference_price: number | null;
  status: string;
  validation: Record<string, unknown>;
  plan: Record<string, unknown>;
  before_state: Record<string, unknown>;
  after_state: Record<string, unknown>;
  applied_changes: Record<string, unknown>;
  error: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface TaskExecuteResult {
  success: boolean;
  mode: "existing_execution" | "execution_planned" | "info_only";
  execution?: TradeExecution;
  action_run?: ActionRunRecord;
}

export interface TaskSummary {
  total: number;
  pending: number;
  triggered: number;
  executed: number;
  expired: number;
}

export const getTasks = (userId: string, status?: string) =>
  apiFetch<DecisionTask[]>(`/api/tasks/${userId}${status ? `?status=${status}` : ""}`);

export const getTaskSummary = (userId: string) =>
  apiFetch<TaskSummary>(`/api/tasks/${userId}/summary`);

export const createTask = (userId: string, data: {
  insight_id?: string;
  stock_code: string;
  stock_name?: string;
  action_type: string;
  adopted_label?: string;
  condition_type: string;
  condition_value: number;
  condition_description?: string;
  note?: string;
  expires_days?: number;
}) =>
  apiFetch<DecisionTask>(`/api/tasks/${userId}`, {
    method: "POST",
    body: JSON.stringify(data),
  });

export const updateTask = (taskId: string, data: {
  condition_type?: string;
  condition_value?: number;
  condition_description?: string;
  note?: string;
  status?: string;
}) =>
  apiFetch<DecisionTask>(`/api/tasks/${taskId}`, {
    method: "PATCH",
    body: JSON.stringify(data),
  });

export const executeTask = (taskId: string) =>
  apiFetch<TaskExecuteResult>(`/api/tasks/${taskId}/execute`, { method: "PATCH" });

export const deleteTask = (taskId: string) =>
  apiFetch(`/api/tasks/${taskId}`, { method: "DELETE" });

// ── Memory ────────────────────────────────────────────────────────────────────
export interface UserMemory {
  has_memory: boolean;
  key_facts: string[];
  recent_summaries: { date: string; summary: string }[];
  preference_summary: string;
  playbook_patterns?: { case_id: string; title: string; review_window: string; return_pct: number; verdict: string; regime?: string; action?: string }[];
  inferred_risk: string;
  decision_count: number;
  adopted_count: number;
  updated_at: string | null;
}

export const getMemory = (userId: string) =>
  apiFetch<UserMemory>(`/api/memory/${userId}`);

export const clearMemory = (userId: string) =>
  apiFetch(`/api/memory/${userId}`, { method: "DELETE" });

// ── K-Line ───────────────────────────────────────────────────────────────────
export interface KLineData {
  klines: { date: string; open: number; close: number; high: number; low: number; volume: number }[];
  indicators: {
    ma5: (number | null)[];
    ma10: (number | null)[];
    ma20: (number | null)[];
    ma60: (number | null)[];
    macd: { dif: (number | null)[]; dea: (number | null)[]; histogram: (number | null)[] };
    volumes: number[];
  };
}

export const getKLineData = (stockCode: string, count: number = 120) =>
  apiFetch<KLineData>(`/api/kline/${stockCode}?count=${count}`);

// ── Backtest ──────────────────────────────────────────────────────────────────
export interface BacktestStats {
  total_signals: number;
  win_rate: number;
  avg_return_5d: number;
  avg_return_10d: number;
  avg_return_20d: number;
  buy_signals: number;
  wait_signals: number;
  avoid_signals: number;
  buy_win_rate: number;
  avoid_win_rate: number;
  quality_grade: string;
  decision_accuracy: { signal: string; total: number; correct: number; accuracy: number; avg_return_5d: number; avg_return_10d: number }[];
  recent_signals: {
    id: string;
    stock_code: string;
    stock_name: string;
    signal: string;
    ai_score: number;
    price_at_signal: number;
    return_5d: number | null;
    return_10d: number | null;
    return_20d: number | null;
    is_correct: boolean | null;
    created_at: string;
  }[];
}

export const getBacktestStats = (userId: string) =>
  apiFetch<BacktestStats>(`/api/backtest/${userId}`);

// ── AI Quality Feedback ─────────────────────────────────────────────────────
export interface AIQuality {
  signal_strength_w: number;
  indicator_agreement_w: number;
  urgency_w: number;
  confidence_adjustment: number;
  data_quality: string;
  total_evaluated: number;
  overall_accuracy?: number;
  signal_accuracy?: Record<string, { accuracy: number; total: number; avg_return: number }>;
}

export const getAIQuality = (userId: string) =>
  apiFetch<AIQuality>(`/api/backtest/${userId}/quality`);

// ── Lineage ──────────────────────────────────────────────────────────────────
export interface LineageRecord {
  insight_title: string;
  insight_urgency: string;
  insight_confidence: number | null;
  trade_type: string;
  stock_code: string;
  stock_name: string;
  trade_price: number;
  trade_date: string;
  current_price: number | null;
  return_pct: number | null;
  trade_amount: number;
}

export const getLineage = (userId: string) =>
  apiFetch<LineageRecord[]>(`/api/backtest/${userId}/lineage`);

// ── Pipeline Lineage ─────────────────────────────────────────────────────────
export interface PipelineStep {
  step_id: string;
  step_name: string;
  status: "running" | "completed" | "failed" | "skipped";
  duration_ms: number | null;
  input_summary: Record<string, unknown> | null;
  output_summary: Record<string, unknown> | null;
  error: string | null;
}

export interface PipelineRunRecord {
  run_id: string;
  trigger: string;
  status: "running" | "completed" | "failed";
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  summary: Record<string, unknown> | null;
  steps: PipelineStep[];
}

export const getPipelineRuns = (userId: string, limit: number = 20) =>
  apiFetch<{ runs: PipelineRunRecord[]; total: number }>(`/api/lineage/${userId}?limit=${limit}`);

export interface DecisionEvidenceRecord {
  evidence_id: string;
  run_id: string | null;
  insight_id: string | null;
  decision_case_id?: string | null;
  source_analyzer: string;
  related_stock: string | null;
  title: string | null;
  urgency: string | null;
  evidence: Record<string, unknown>;
  impact: Record<string, unknown>;
  created_at: string | null;
}

export const getActionRuns = (userId: string, limit: number = 30) =>
  apiFetch<{ actions: ActionRunRecord[]; total: number }>(`/api/lineage/${userId}/actions?limit=${limit}`);

export const getDecisionEvidence = (userId: string, limit: number = 30) =>
  apiFetch<{ items: DecisionEvidenceRecord[]; total: number }>(`/api/lineage/${userId}/evidence?limit=${limit}`);

export interface MarketState {
  state: "bull" | "bear" | "sideways";
  confidence: number;
  ma20: number;
  ma60: number;
  current: number;
  volatility_pct: number;
  slope_10d: number;
}

export const getMarketState = () =>
  apiFetch<MarketState>(`/api/lineage/market-state/current`);

// ── Ontology ─────────────────────────────────────────────────────────────────
export interface OntologyRelation {
  relation_type: string;
  target: string;
  relation_source: string;
  confidence: number;
  metadata: Record<string, unknown>;
}

export interface OntologyGroupItem {
  target: string;
  confidence: number;
  source: string;
  metadata: Record<string, unknown>;
}

export interface OntologyResult {
  stock_code: string;
  relations: OntologyRelation[];
  tags: string[];
  groups: {
    industry: OntologyGroupItem[];
    concept: OntologyGroupItem[];
    index: OntologyGroupItem[];
    macro_positive: OntologyGroupItem[];
    macro_negative: OntologyGroupItem[];
    peer: OntologyGroupItem[];
  };
}

export const getOntology = (stockCode: string) =>
  apiFetch<OntologyResult>(`/api/ontology/${stockCode}`);

export const getOntologyPeers = (stockCode: string) =>
  apiFetch<{ stock_code: string; peers: { stock_code: string; shared_tags: string[]; relevance: number }[] }>(`/api/ontology/${stockCode}/peers`);

// ── Digital Twin ─────────────────────────────────────────────────────────────
export interface TwinNodeRecord {
  entity_key: string;
  entity_type: string;
  name: string;
  status: string;
  tags: string[];
  state: Record<string, unknown>;
  metrics: Record<string, unknown>;
  updated_at: string | null;
}

export interface TwinEdgeRecord {
  source_key: string;
  target_key: string;
  relation_type: string;
  weight: number;
  metadata: Record<string, unknown>;
  updated_at: string | null;
}

export interface TwinFocusStock {
  entity_key: string;
  stock_code: string;
  stock_name: string;
  focus_score: number;
  portfolio_weight: number;
  pending_tasks: number;
  triggered_tasks: number;
  insight_count: number;
  watchlisted: boolean;
}

export interface TwinSummary {
  node_count: number;
  edge_count: number;
  entity_breakdown: Record<string, number>;
  held_stocks: number;
  watched_stocks: number;
  active_tasks: number;
  open_insights: number;
  market_state: Record<string, unknown> | null;
  focus_stocks: TwinFocusStock[];
}

export interface TwinGraph {
  user_id: string;
  summary: TwinSummary;
  nodes: TwinNodeRecord[];
  edges: TwinEdgeRecord[];
}

export interface TwinEntityRecord {
  entity: TwinNodeRecord | null;
  outgoing: TwinEdgeRecord[];
  incoming: TwinEdgeRecord[];
  neighbors: TwinNodeRecord[];
}

export interface TwinRelatedPosition {
  entity_key: string;
  stock_code: string;
  stock_name: string;
  portfolio_weight: number;
  shared_relations: string[];
}

export interface TwinStockImpact {
  stock: TwinNodeRecord | null;
  summary: {
    portfolio_weight: number;
    watchlisted: boolean;
    pending_tasks: number;
    triggered_tasks: number;
    insight_count: number;
    shared_theme_holdings: number;
    shared_theme_weight: number;
    macro_tailwinds: string[];
    macro_headwinds: string[];
  };
  incoming: TwinEdgeRecord[];
  outgoing: TwinEdgeRecord[];
  neighbors: TwinNodeRecord[];
  related_positions: TwinRelatedPosition[];
  linked_tasks: TwinEdgeRecord[];
  linked_insights: TwinEdgeRecord[];
}

export const getDigitalTwin = (userId: string, refresh: boolean = false) =>
  apiFetch<TwinGraph>(`/api/twin/${userId}${refresh ? "?refresh=true" : ""}`);

export const refreshDigitalTwin = (userId: string) =>
  apiFetch<TwinGraph>(`/api/twin/${userId}/refresh`, { method: "POST" });

export const getTwinEntity = (userId: string, entityKey: string) =>
  apiFetch<TwinEntityRecord>(`/api/twin/${userId}/entity/${encodeURIComponent(entityKey)}`);

export const getTwinStockImpact = (userId: string, stockCode: string) =>
  apiFetch<TwinStockImpact>(`/api/twin/${userId}/stock/${stockCode}/impact`);

// ── Risk ──────────────────────────────────────────────────────────────────────
export interface RiskAnalysis {
  risk_score: number;
  warnings: { type: string; level: string; message: string; stock?: string }[];
  metrics: {
    total_positions: number;
    profitable_positions: number;
    max_single_weight: number;
    avg_pnl_pct: number;
    industry_count: number;
    total_value: number;
  };
  position_advice: { stock: string; stock_name: string; current_weight: number; suggested_weight: number; action: string }[];
  industry_distribution: Record<string, number>;
}

export const getRiskAnalysis = (userId: string) =>
  apiFetch<RiskAnalysis>(`/api/risk/${userId}`);

export interface AdvancedRisk {
  var_95: number;
  var_99: number;
  var_95_amt: number;
  var_99_amt: number;
  max_drawdown: number;
  sharpe_ratio: number;
  volatility: number;
  stress_tests: { scenario: string; impact_pct: number; impact_amt: number }[];
  daily_returns: number[];
  data_days: number;
}

export const getAdvancedRisk = (userId: string) =>
  apiFetch<AdvancedRisk>(`/api/risk/${userId}/advanced`);

export interface CorrelationData {
  sector_exposure: { sector: string; weight: number }[];
  macro_factors: { factor: string; exposed_weight: number; affected_sectors: string[]; risk_level: string }[];
  correlations: { stocks: string[]; sector: string; combined_weight: number; message: string }[];
  diversification_score: number;
  sector_count: number;
  max_sector_weight: number;
}

export const getCorrelations = (userId: string) =>
  apiFetch<CorrelationData>(`/api/risk/${userId}/correlations`);

// ── SimTrade ──────────────────────────────────────────────────────────────────
export interface TradeRecord {
  trade_id: string;
  stock_code: string;
  stock_name: string;
  trade_type: string;
  shares: number;
  price: number;
  amount: number;
  trade_date: string;
  trade_reason: string;
  reason_type: string;
  insight_id: string | null;
}

export const placeTrade = (userId: string, order: { stock_code: string; trade_type: string; shares: number; reason?: string; insight_id?: string }) =>
  apiFetch<{ success: boolean; trade: TradeRecord; portfolio_value: number }>(`/api/simtrade/${userId}/order`, {
    method: "POST",
    body: JSON.stringify(order),
  });

export const getTradeHistory = (userId: string) =>
  apiFetch<TradeRecord[]>(`/api/simtrade/${userId}/trades`);

// ── Scenario Simulation ─────────────────────────────────────────────────────
export interface ScenarioResult {
  before: { total_value: number; holdings: ScenarioHolding[]; risk_score: number; max_single_weight: number; industry_distribution: Record<string, number>; position_count: number };
  after: { total_value: number; holdings: ScenarioHolding[]; risk_score: number; max_single_weight: number; industry_distribution: Record<string, number>; position_count: number };
  changes: { value_change: number; risk_change: number; removed: string[] };
}

export interface ScenarioHolding {
  stock_code: string; stock_name: string; shares: number; cost_price: number;
  current_price: number; market_value: number; weight: number; pnl_pct: number; industry: string;
}

export const simulateScenario = (userId: string, adjustments: object[], marketChangePct: number = 0) =>
  apiFetch<ScenarioResult>(`/api/scenario/${userId}`, {
    method: "POST",
    body: JSON.stringify({ adjustments, market_change_pct: marketChangePct }),
  });

// ── Sentiment ─────────────────────────────────────────────────────────────────
export interface SentimentItem {
  title: string;
  source: string;
  score: number;
  label: "positive" | "negative" | "neutral";
  time: string | null;
}

export interface SentimentSummary {
  stock_code: string;
  count: number;
  avg_score: number;
  label: string;
  positive_count: number;
  negative_count: number;
  neutral_count: number;
  items: SentimentItem[];
}

export const getSentiment = (stockCode: string, days: number = 7) =>
  apiFetch<SentimentSummary>(`/api/sentiment/${stockCode}?days=${days}`);

// ── Trade Execution ─────────────────────────────────────────────────────────
export interface TradeExecution {
  execution_id: string;
  insight_id: string | null;
  decision_case_id?: string | null;
  stock_code: string;
  stock_name: string;
  action: string;
  requested_action: string;
  quantity: number;
  price: number;
  status: "pending" | "executed" | "cancelled";
  created_at: string | null;
  executed_at: string | null;
  notes: string | null;
  pnl: number;
  pnl_pct: number;
  current_price: number;
  action_run: ActionRunRecord | null;
}

export const createExecution = (userId: string, data: {
  stock_code: string; action: string; quantity: number; price: number;
  insight_id?: string; notes?: string;
}) =>
  apiFetch(`/api/tasks/execute/${userId}`, {
    method: "POST",
    body: JSON.stringify(data),
  });

export const updateExecution = (executionId: string, status: string) =>
  apiFetch(`/api/tasks/execute/${executionId}`, {
    method: "PUT",
    body: JSON.stringify({ status }),
  });

export const getExecutions = (userId: string) =>
  apiFetch<TradeExecution[]>(`/api/tasks/executions/${userId}`);

// ── Market State History ────────────────────────────────────────────────────
export interface MarketStateHistory {
  state: string;
  confidence: number;
  ma20: number;
  ma60: number;
  current_price: number;
  volatility_pct: number;
  slope_10d: number;
  detected_at: string;
}

export const getMarketStateHistory = (days: number = 30) =>
  apiFetch<{ history: MarketStateHistory[]; total: number }>(`/api/lineage/market-state/history?days=${days}`);

// ── Portfolio Optimizer ─────────────────────────────────────────────────────
export interface OptimizationResult {
  stocks: string[];
  optimal: { weights: Record<string, number>; return_pct: number; risk_pct: number; sharpe: number };
  min_variance: { weights: Record<string, number>; return_pct: number; risk_pct: number; sharpe: number };
  current: { return_pct: number; risk_pct: number; sharpe: number } | null;
  efficient_frontier: { return: number; risk: number }[];
  suggestions: { stock_code: string; current_weight: number; optimal_weight: number; change: number; action: string }[];
  error?: string;
}

export const getPortfolioOptimization = (userId: string) =>
  apiFetch<OptimizationResult>(`/api/portfolio/${userId}/optimize`);

// ── Analyzer Stats ──────────────────────────────────────────────────────────
export interface AnalyzerStats {
  analyzers: Record<string, { analyzer: string; total: number; adopted: number; with_outcome: number; correct: number; accuracy: number; avg_confidence: number }>;
  overall: { total_with_outcome: number; correct: number; accuracy: number };
}

export const getAnalyzerStats = (userId: string) =>
  apiFetch<AnalyzerStats>(`/api/insights/${userId}/analyzer-stats`);

// ── Decision Cases ──────────────────────────────────────────────────────────
export interface DecisionCaseReview {
  review_id: string;
  review_window: string;
  due_at: string | null;
  status: string;
  base_price: number | null;
  observed_price: number | null;
  return_pct: number | null;
  outcome: string | null;
  completed_at: string | null;
  review_notes: Record<string, unknown>;
}

export interface DecisionCaseRecord {
  case_id: string;
  user_id: string;
  title: string;
  primary_stock_code: string | null;
  primary_stock_name: string | null;
  case_type: string;
  lifecycle_stage: string;
  status: string;
  source_trigger: string;
  urgency: string;
  thesis: string;
  recommendation: string;
  primary_action: string;
  confidence: number;
  regime_snapshot: Record<string, unknown>;
  twin_snapshot: Record<string, unknown>;
  risk_snapshot: Record<string, unknown>;
  evidence_summary: Record<string, unknown>[];
  action_options: DecisionOption[];
  outcome_summary: Record<string, unknown>;
  learning_summary: Record<string, unknown>;
  opened_at: string | null;
  updated_at: string | null;
  closed_at: string | null;
  counts: Record<string, number>;
  latest_action: { requested_action: string; status: string; created_at: string | null } | null;
  latest_review: { review_window: string; status: string; return_pct: number | null; completed_at: string | null } | null;
  insights: { insight_id: string; title: string; urgency: string; is_adopted: boolean | null; confidence: number | null; triggered_at: string | null }[];
  tasks: { task_id: string; action_type: string; status: string; condition_description: string; created_at: string | null }[];
  actions: { action_run_id: string; requested_action: string; normalized_action: string; status: string; requested_quantity: number | null; reference_price: number | null; created_at: string | null }[];
  executions: { execution_id: string; action: string; status: string; quantity: number | null; price: number | null; executed_at: string | null }[];
  evidence: { evidence_id: string; source_analyzer: string; title: string | null; evidence: Record<string, unknown>; created_at: string | null }[];
  reviews: DecisionCaseReview[];
}

export const getCases = (userId: string, limit: number = 30) =>
  apiFetch<{ items: DecisionCaseRecord[] }>(`/api/cases/${userId}?limit=${limit}`);

export const getCaseDetail = (caseId: string) =>
  apiFetch<DecisionCaseRecord>(`/api/cases/detail/${caseId}`);

export const planCaseExecution = (caseId: string, data?: { action_label?: string; auto_execute?: boolean; notes?: string }) =>
  apiFetch<TradeExecution>(`/api/cases/detail/${caseId}/plan`, {
    method: "POST",
    body: JSON.stringify(data || {}),
  });

export const runCaseReviews = (userId: string) =>
  apiFetch<{ completed: DecisionCaseReview[]; count: number }>(`/api/cases/${userId}/reviews/run`, { method: "POST" });

// ── Universe ────────────────────────────────────────────────────────────────
export interface UniverseItem {
  stock_code: string;
  stock_name: string;
  statuses: string[];
  holding: null | {
    shares: number;
    weight: number;
    market_value: number;
    pnl_pct: number;
    industry: string;
  };
  watch: null | {
    signal: string;
    ai_score: number;
    signal_title: string | null;
    reference_price: string | null;
  };
  latest_insight: null | {
    insight_id: string;
    decision_case_id: string | null;
    title: string;
    urgency: string;
    is_adopted: boolean | null;
    confidence: number | null;
    triggered_at: string | null;
  };
  open_tasks: {
    task_id: string;
    decision_case_id: string | null;
    action_type: string;
    status: string;
    condition_description: string;
  }[];
  cases: {
    case_id: string;
    title: string;
    case_type: string;
    status: string;
    lifecycle_stage: string;
    confidence: number;
    updated_at: string | null;
  }[];
  twin: {
    portfolio_weight: number;
    shared_theme_weight: number;
    criticality_score: number;
    crowding_risk: number;
    size_cap_pct: number;
    signal_bias: string;
    shared_relations: string[];
    macro_tailwinds: string[];
    macro_headwinds: string[];
  } | null;
}

export interface UniverseData {
  summary: {
    total_stocks: number;
    held_count: number;
    watched_count: number;
    open_case_count: number;
    open_task_count: number;
    crowding_score: number;
  };
  items: UniverseItem[];
  shared_exposures: {
    entity_type: string;
    name: string;
    total_weight: number;
    member_count: number;
    members: { stock_code: string; stock_name: string; portfolio_weight: number }[];
  }[];
}

export const getUniverse = (userId: string) =>
  apiFetch<UniverseData>(`/api/universe/${userId}`);

// ── Control Console ─────────────────────────────────────────────────────────
export interface ControlConsoleData {
  market_state: MarketState | null;
  twin_context: {
    crowding_score: number;
    critical_nodes: { stock_code: string; stock_name: string; portfolio_weight: number }[];
    shared_exposures: { name: string; total_weight: number; entity_type: string }[];
  };
  cases: DecisionCaseRecord[];
  actions: ActionRunRecord[];
  runs: PipelineRunRecord[];
  chat_prompts: { case_id: string; label: string; prompt: string }[];
}

export const getControlConsole = (userId: string) =>
  apiFetch<ControlConsoleData>(`/api/control/${userId}`);
