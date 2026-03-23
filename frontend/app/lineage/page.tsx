"use client";

import { useState, useEffect, useCallback } from "react";
import { DEMO_USER, getActionRuns, getDecisionEvidence, getPipelineRuns, getMarketState, getMarketStateHistory } from "@/lib/api";
import type { ActionRunRecord, DecisionEvidenceRecord, PipelineRunRecord, PipelineStep, MarketState, MarketStateHistory } from "@/lib/api";

const STATUS_COLORS: Record<string, string> = {
  completed: "bg-green-100 text-green-700",
  running: "bg-blue-100 text-blue-700",
  failed: "bg-red-100 text-red-700",
  skipped: "bg-gray-100 text-gray-500",
};

const STATUS_LABELS: Record<string, string> = {
  completed: "完成",
  running: "运行中",
  failed: "失败",
  skipped: "跳过",
};

const TRIGGER_LABELS: Record<string, string> = {
  manual_scan: "手动扫描",
  scheduled_scan: "定时扫描",
  chat: "对话触发",
};

function StepRow({ step }: { step: PipelineStep }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="border-l-2 ml-4 pl-3 py-1" style={{ borderColor: step.status === "completed" ? "var(--accent)" : step.status === "failed" ? "#ef4444" : "#d1d5db" }}>
      <div className="flex items-center gap-2 cursor-pointer" onClick={() => setOpen(!open)}>
        <span className={`text-[10px] px-1.5 py-0.5 rounded font-medium ${STATUS_COLORS[step.status] || "bg-gray-100"}`}>
          {STATUS_LABELS[step.status] || step.status}
        </span>
        <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{step.step_name}</span>
        {step.duration_ms !== null && (
          <span className="text-xs" style={{ color: "var(--text-muted)" }}>
            {step.duration_ms < 1000 ? `${step.duration_ms}ms` : `${(step.duration_ms / 1000).toFixed(1)}s`}
          </span>
        )}
        <svg className={`w-3 h-3 transition-transform ${open ? "rotate-90" : ""}`} style={{ color: "var(--text-muted)" }} fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
        </svg>
      </div>
      {open && (
        <div className="mt-1 text-xs space-y-1" style={{ color: "var(--text-secondary)" }}>
          {step.input_summary && (
            <div><span className="font-medium">Input:</span> {JSON.stringify(step.input_summary)}</div>
          )}
          {step.output_summary && (
            <div><span className="font-medium">Output:</span> {JSON.stringify(step.output_summary)}</div>
          )}
          {step.error && (
            <div className="text-red-600"><span className="font-medium">Error:</span> {step.error}</div>
          )}
        </div>
      )}
    </div>
  );
}

function RunCard({ run }: { run: PipelineRunRecord }) {
  const [expanded, setExpanded] = useState(false);
  const startedAt = run.started_at ? new Date(run.started_at) : null;

  return (
    <div className="bg-white rounded-xl border p-4" style={{ borderColor: "var(--border)" }}>
      <div className="flex items-center justify-between cursor-pointer" onClick={() => setExpanded(!expanded)}>
        <div className="flex items-center gap-3">
          <span className={`text-xs px-2 py-0.5 rounded font-medium ${STATUS_COLORS[run.status] || "bg-gray-100"}`}>
            {STATUS_LABELS[run.status] || run.status}
          </span>
          <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
            {TRIGGER_LABELS[run.trigger] || run.trigger}
          </span>
          <span className="text-xs" style={{ color: "var(--text-muted)" }}>
            {startedAt ? startedAt.toLocaleString("zh-CN") : ""}
          </span>
        </div>
        <div className="flex items-center gap-3">
          {run.duration_ms !== null && (
            <span className="text-xs" style={{ color: "var(--text-muted)" }}>
              耗时 {run.duration_ms < 1000 ? `${run.duration_ms}ms` : `${(run.duration_ms / 1000).toFixed(1)}s`}
            </span>
          )}
          <span className="text-xs" style={{ color: "var(--text-muted)" }}>
            {run.steps.length} 步骤
          </span>
          {run.summary && (
            <span className="text-xs px-1.5 py-0.5 rounded" style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
              {String((run.summary as Record<string, unknown>).total_decisions ?? 0)} 决策
            </span>
          )}
          <svg className={`w-4 h-4 transition-transform ${expanded ? "rotate-90" : ""}`} style={{ color: "var(--text-muted)" }} fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
          </svg>
        </div>
      </div>

      {expanded && run.steps.length > 0 && (
        <div className="mt-3 space-y-1">
          {run.steps.map((step) => (
            <StepRow key={step.step_id} step={step} />
          ))}
        </div>
      )}
    </div>
  );
}

function MarketStateCard({ state }: { state: MarketState | null }) {
  if (!state) return null;
  const labels: Record<string, string> = { bull: "牛市", bear: "熊市", sideways: "震荡市" };
  const colors: Record<string, string> = { bull: "text-green-600 bg-green-50", bear: "text-red-600 bg-red-50", sideways: "text-yellow-600 bg-yellow-50" };

  return (
    <div className="bg-white rounded-xl border p-4 flex items-center gap-4" style={{ borderColor: "var(--border)" }}>
      <div className={`text-lg font-bold px-3 py-1 rounded-lg ${colors[state.state] || ""}`}>
        {labels[state.state] || state.state}
      </div>
      <div className="flex-1 grid grid-cols-4 gap-4 text-sm">
        <div>
          <div className="text-xs" style={{ color: "var(--text-muted)" }}>置信度</div>
          <div className="font-medium" style={{ color: "var(--text-primary)" }}>{state.confidence}%</div>
        </div>
        <div>
          <div className="text-xs" style={{ color: "var(--text-muted)" }}>上证指数</div>
          <div className="font-medium" style={{ color: "var(--text-primary)" }}>{state.current}</div>
        </div>
        <div>
          <div className="text-xs" style={{ color: "var(--text-muted)" }}>MA20 / MA60</div>
          <div className="font-medium" style={{ color: "var(--text-primary)" }}>{state.ma20} / {state.ma60}</div>
        </div>
        <div>
          <div className="text-xs" style={{ color: "var(--text-muted)" }}>10日趋势</div>
          <div className={`font-medium ${state.slope_10d > 0 ? "text-green-600" : state.slope_10d < 0 ? "text-red-600" : ""}`}>
            {state.slope_10d > 0 ? "+" : ""}{state.slope_10d}%
          </div>
        </div>
      </div>
    </div>
  );
}

export default function LineagePage() {
  const [runs, setRuns] = useState<PipelineRunRecord[]>([]);
  const [actions, setActions] = useState<ActionRunRecord[]>([]);
  const [evidence, setEvidence] = useState<DecisionEvidenceRecord[]>([]);
  const [marketState, setMarketState] = useState<MarketState | null>(null);
  const [stateHistory, setStateHistory] = useState<MarketStateHistory[]>([]);
  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [runsData, actionsData, evidenceData, stateData, historyData] = await Promise.all([
        getPipelineRuns(DEMO_USER),
        getActionRuns(DEMO_USER, 8).catch(() => ({ actions: [] })),
        getDecisionEvidence(DEMO_USER, 8).catch(() => ({ items: [] })),
        getMarketState().catch(() => null),
        getMarketStateHistory(30).catch(() => ({ history: [] })),
      ]);
      setRuns(runsData.runs);
      setActions(actionsData.actions || []);
      setEvidence(evidenceData.items || []);
      setMarketState(stateData);
      setStateHistory(historyData.history || []);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadData(); }, [loadData]);

  return (
    <div className="p-6 space-y-6 max-w-4xl">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold" style={{ color: "var(--text-primary)" }}>决策溯源</h1>
          <p className="text-sm mt-1" style={{ color: "var(--text-muted)" }}>
            追踪每次分析的完整执行链路：数据获取 → 分析 → 决策生成
          </p>
        </div>
        <button onClick={loadData} className="text-sm px-3 py-1.5 rounded-lg" style={{ background: "var(--accent)", color: "#fff" }}>
          刷新
        </button>
      </div>

      {/* Market State */}
      <MarketStateCard state={marketState} />

      {/* Market State History */}
      {stateHistory.length > 0 && (
        <div className="bg-white rounded-xl border p-4" style={{ borderColor: "var(--border)" }}>
          <h2 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>市场状态历史</h2>
          <div className="space-y-1.5 max-h-48 overflow-y-auto">
            {stateHistory.slice(0, 20).map((h, i) => {
              const stateColor: Record<string, string> = { bull: "#22c55e", bear: "#ef4444", sideways: "#f59e0b" };
              const stateLabel: Record<string, string> = { bull: "牛市", bear: "熊市", sideways: "震荡" };
              return (
                <div key={i} className="flex items-center gap-3 text-xs py-1.5 px-2 rounded" style={{ background: "var(--bg)" }}>
                  <span className="w-2 h-2 rounded-full flex-shrink-0" style={{ background: stateColor[h.state] || "#6b7280" }} />
                  <span className="font-medium w-10" style={{ color: stateColor[h.state] || "#6b7280" }}>
                    {stateLabel[h.state] || h.state}
                  </span>
                  <span style={{ color: "var(--text-muted)" }}>置信度 {h.confidence}%</span>
                  <span style={{ color: "var(--text-secondary)" }}>上证 {h.current_price}</span>
                  <span className="ml-auto" style={{ color: "var(--text-muted)" }}>
                    {h.detected_at ? new Date(h.detected_at).toLocaleString("zh-CN") : ""}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Pipeline Runs */}
      {actions.length > 0 && (
        <div className="bg-white rounded-xl border p-4" style={{ borderColor: "var(--border)" }}>
          <h2 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>最近动作</h2>
          <div className="space-y-2">
            {actions.map((action) => (
              <div key={action.action_run_id} className="rounded-lg px-3 py-2" style={{ background: "var(--bg)" }}>
                <div className="flex items-center justify-between text-sm">
                  <span style={{ color: "var(--text-primary)" }}>
                    {action.stock_name} · {action.requested_action}
                  </span>
                  <span style={{ color: "var(--text-muted)" }}>{action.status}</span>
                </div>
                <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                  {action.source_type} · 计划 {action.requested_quantity || 0} 股 · 参考价 ¥{action.reference_price || action.requested_price || 0}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {evidence.length > 0 && (
        <div className="bg-white rounded-xl border p-4" style={{ borderColor: "var(--border)" }}>
          <h2 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>最近证据</h2>
          <div className="space-y-2">
            {evidence.map((item) => {
              const tech = (item.evidence.technical_snapshot || {}) as Record<string, unknown>;
              return (
                <div key={item.evidence_id} className="rounded-lg px-3 py-2" style={{ background: "var(--bg)" }}>
                  <div className="flex items-center justify-between text-sm">
                    <span style={{ color: "var(--text-primary)" }}>{item.title || item.source_analyzer}</span>
                    <span style={{ color: "var(--text-muted)" }}>{item.source_analyzer}</span>
                  </div>
                  <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                    {item.related_stock || "组合级"} · RSI {String(tech.rsi ?? "--")} · MACD {String(tech.macd_signal ?? "--")}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {loading ? (
        <div className="text-center py-12 text-sm" style={{ color: "var(--text-muted)" }}>加载中...</div>
      ) : runs.length === 0 ? (
        <div className="text-center py-12">
          <p className="text-sm" style={{ color: "var(--text-muted)" }}>暂无分析记录</p>
          <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>在决策中心触发扫描后，执行链路将记录在此</p>
        </div>
      ) : (
        <div className="space-y-3">
          {runs.map((run) => (
            <RunCard key={run.run_id} run={run} />
          ))}
        </div>
      )}
    </div>
  );
}
