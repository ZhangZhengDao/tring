"use client";

import { useState, useEffect, useCallback } from "react";
import { getPortfolio, addHolding, deleteHolding, simulateScenario, DEMO_USER, PortfolioData, ScenarioResult } from "@/lib/api";
import { useRouter } from "next/navigation";
import { useRealtimePortfolio } from "@/hooks/useRealtimePortfolio";

const SIGNAL_LABELS: Record<string, { label: string; icon: string; color: string }> = {
  buy:    { label: "加仓", icon: "!", color: "var(--amber)" },
  hold:   { label: "正常", icon: "\u2713", color: "var(--green)" },
  reduce: { label: "减仓", icon: "!", color: "var(--amber)" },
  sell:   { label: "卖出", icon: "!", color: "var(--red)" },
};

/* Risk bar colors */
const RISK_COLORS = ["#b8860b", "#2d8a4e", "#2563eb", "#999"];

export default function PortfolioPage() {
  const [data, setData] = useState<PortfolioData | null>(null);
  const [loading, setLoading] = useState(true);
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState({ stock_code: "", stock_name: "", shares: "", cost_price: "", industry: "" });
  const [adding, setAdding] = useState(false);
  const [activeTab, setActiveTab] = useState(0);
  const [scenario, setScenario] = useState<ScenarioResult | null>(null);
  const [simMarketPct, setSimMarketPct] = useState("0");
  const [simulating, setSimulating] = useState(false);
  const router = useRouter();
  const { lastUpdate, connected } = useRealtimePortfolio(DEMO_USER);
  const [flashCodes, setFlashCodes] = useState<Set<string>>(new Set());

  // Merge real-time price updates into state
  useEffect(() => {
    if (!lastUpdate) return;
    setData(prev => {
      if (!prev) return prev;
      const updatedHoldings = prev.holdings.map(h => {
        const upd = lastUpdate.updates.find(u => u.stock_code === h.stock_code);
        if (upd) {
          return { ...h, current_price: upd.current_price, pnl_pct: upd.pnl_pct, market_value: upd.market_value };
        }
        return h;
      });
      return { ...prev, holdings: updatedHoldings, total_value: lastUpdate.total_value };
    });
    // Flash animation for changed codes
    const codes = new Set(lastUpdate.updates.map(u => u.stock_code));
    setFlashCodes(codes);
    const timer = setTimeout(() => setFlashCodes(new Set()), 1500);
    return () => clearTimeout(timer);
  }, [lastUpdate]);

  const load = useCallback(async () => {
    try {
      const d = await getPortfolio(DEMO_USER);
      setData(d);
    } catch (e) { console.error(e); } finally { setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleAdd = async () => {
    if (!form.stock_code || !form.shares || !form.cost_price) return;
    setAdding(true);
    try {
      await addHolding(DEMO_USER, {
        stock_code: form.stock_code,
        stock_name: form.stock_name || undefined,
        shares: parseInt(form.shares),
        cost_price: parseFloat(form.cost_price),
        industry: form.industry || undefined,
      } as Parameters<typeof addHolding>[1]);
      setShowAdd(false);
      setForm({ stock_code: "", stock_name: "", shares: "", cost_price: "", industry: "" });
      load();
    } catch (e: unknown) { alert((e as Error).message); } finally { setAdding(false); }
  };

  const handleDelete = async (holdingId: string) => {
    if (!confirm("确认删除此持仓？")) return;
    await deleteHolding(DEMO_USER, holdingId);
    load();
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <div className="w-8 h-8 border-2 rounded-full animate-spin"
             style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
      </div>
    );
  }

  // Calculate derived data
  const totalValue = data?.total_value || 0;
  const pnlAmount = data?.pnl_amount || 0;
  const pnlPct = data?.pnl_pct || 0;
  const riskScore = data?.risk_score || 50;
  const pendingInsights = data?.pending_insights || 0;

  // Group for risk exposure
  const industryDist = data?.industry_distribution || [];

  // AI suggestions based on holdings
  const holdings = data?.holdings || [];
  const maxWeightHolding = [...holdings].sort((a, b) => b.weight - a.weight)[0];
  const lossHoldings = holdings.filter(h => h.pnl_pct < -3);

  return (
    <div className="p-6 max-w-5xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>StockMind</h1>
          <span className="text-xs px-2 py-0.5 rounded" style={{ background: "var(--accent-light)", color: "var(--accent)" }}>Beta</span>
          <span className="flex items-center gap-1 text-xs" style={{ color: connected ? "var(--green)" : "var(--text-muted)" }}>
            <span className="w-1.5 h-1.5 rounded-full" style={{ background: connected ? "var(--green)" : "var(--text-muted)" }} />
            {connected ? "实时" : "离线"}
          </span>
        </div>
        <div className="flex items-center gap-1">
          {["持仓总览", "操作分析", "风险预警", "个股动态"].map((tab, i) => (
            <button key={tab} className="btn-outline"
              onClick={() => setActiveTab(i)}
              style={activeTab === i ? { background: "var(--text-primary)", color: "white", borderColor: "var(--text-primary)" } : {}}>
              {tab}
            </button>
          ))}
        </div>
      </div>

      {/* ── Tab 0: 持仓总览 ── */}
      {activeTab === 0 && <>
      {/* Summary Stats */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <div className="card p-4">
          <p className="stat-label">总市值</p>
          <p className="stat-value" style={{ color: "var(--text-primary)" }}>
            &yen;{totalValue.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}
          </p>
          <p className="stat-sub">本月 {pnlPct >= 0 ? "+" : ""}{pnlPct.toFixed(1)}%</p>
        </div>
        <div className="card p-4">
          <p className="stat-label">持仓收益</p>
          <p className="stat-value" style={{ color: pnlAmount >= 0 ? "var(--green)" : "var(--red)" }}>
            {pnlAmount >= 0 ? "+" : ""}&yen;{pnlAmount.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}
          </p>
          <p className="stat-sub">持仓盈亏 {pnlPct >= 0 ? "+" : ""}{pnlPct.toFixed(1)}%</p>
        </div>
        <div className="card p-4">
          <p className="stat-label">AI 风险评分</p>
          <p className="stat-value" style={{ color: riskScore > 70 ? "var(--red)" : riskScore > 40 ? "var(--amber)" : "var(--green)" }}>
            {riskScore} / 100
          </p>
          <p className="stat-sub">{riskScore > 70 ? "风险偏高" : riskScore > 40 ? "行业集中度偏高" : "风险较低"}</p>
        </div>
        <div className="card p-4">
          <p className="stat-label">待处理建议</p>
          <p className="stat-value" style={{ color: "var(--text-primary)" }}>
            {pendingInsights} 条
          </p>
          {pendingInsights > 0 && (
            <p className="stat-sub" style={{ color: "var(--red)", cursor: "pointer" }}
               onClick={() => router.push("/insights")}>
              {pendingInsights} 条需立即关注
            </p>
          )}
        </div>
      </div>

      {/* AI Decision Assistant */}
      <div className="card p-5 mb-6">
        <div className="flex items-center gap-2 mb-3">
          <span className="w-2.5 h-2.5 rounded-full" style={{ background: "var(--green)" }} />
          <span className="font-semibold text-sm" style={{ color: "var(--text-primary)" }}>AI 决策助手</span>
        </div>

        <div className="ai-judgment mb-4">
          {industryDist.length > 0 && (
            <>
              你的持仓中{" "}
              <strong>{industryDist[0]?.industry || "消费"}</strong>行业占比{" "}
              <strong>{industryDist[0]?.pct.toFixed(0)}%</strong>
              {industryDist[0]?.pct > 30 && "，建议关注集中度风险"}。
              {maxWeightHolding && (
                <>
                  另外，{maxWeightHolding.stock_name} 当前持仓比例{" "}
                  <strong>{maxWeightHolding.weight.toFixed(0)}%</strong> 偏高，
                  可考虑适当减仓至 15-20%。
                </>
              )}
            </>
          )}
          {industryDist.length === 0 && "暂无持仓数据，添加持仓后将获得 AI 分析。"}
        </div>

        {/* Quick action buttons */}
        <div className="flex items-center gap-2 flex-wrap mb-4">
          {maxWeightHolding && (
            <button className="btn-outline"
                    onClick={() => router.push(`/chat?prompt=${encodeURIComponent(maxWeightHolding.stock_name + "减仓分析")}`)}>
              {maxWeightHolding.stock_name}减仓分析 ↗
            </button>
          )}
          <button className="btn-outline" onClick={() => router.push("/chat?prompt=" + encodeURIComponent("分散建议"))}>
            分散建议 ↗
          </button>
          <button className="btn-outline"
                  onClick={() => setShowAdd(true)}>
            + 添加持仓
          </button>
        </div>

        {/* Quick question */}
        <div className="flex items-center gap-2">
          <div className="flex-1 relative">
            <input
              className="input-field"
              placeholder="问 AI：如果明天大盘跌 3%，我的持仓会怎样？"
              onKeyDown={e => {
                if (e.key === "Enter" && (e.target as HTMLInputElement).value) {
                  router.push(`/chat?prompt=${encodeURIComponent((e.target as HTMLInputElement).value)}`);
                }
              }}
            />
          </div>
          <button className="btn-outline"
                  onClick={() => {
                    const input = document.querySelector<HTMLInputElement>(".input-field");
                    if (input?.value) router.push(`/chat?prompt=${encodeURIComponent(input.value)}`);
                  }}>
            提问 ↗
          </button>
        </div>
      </div>

      {/* Bottom two columns */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
        {/* Current Holdings */}
        <div className="card p-5">
          <h2 className="font-semibold text-sm mb-4" style={{ color: "var(--text-primary)" }}>当前持仓</h2>
          <div className="space-y-3">
            {holdings.map(h => {
              const sig = SIGNAL_LABELS[h.ai_signal] || SIGNAL_LABELS.hold;
              return (
                <div key={h.holding_id}
                     className="flex items-center justify-between py-1 group">
                  <div className="flex items-center gap-3" style={{ minWidth: 180 }}>
                    <div>
                      <span className="text-xs font-mono" style={{ color: "var(--text-muted)" }}>{h.stock_code}</span>
                      <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{h.stock_name || h.stock_code}</p>
                    </div>
                  </div>
                  <div className="text-right flex items-center gap-4">
                    <span className="text-sm" style={{ color: "var(--text-secondary)", minWidth: 36 }}>{h.weight.toFixed(0)}%</span>
                    <span className="text-sm font-medium" style={{
                      color: h.pnl_pct >= 0 ? "var(--green)" : "var(--red)",
                      minWidth: 56,
                      textAlign: "right",
                      transition: "background 0.3s",
                      background: flashCodes.has(h.stock_code) ? (h.pnl_pct >= 0 ? "rgba(34,197,94,0.15)" : "rgba(239,68,68,0.15)") : "transparent",
                      borderRadius: 4,
                      padding: "0 4px",
                    }}>
                      {h.pnl_pct >= 0 ? "+" : ""}{h.pnl_pct.toFixed(1)}%
                    </span>
                    <span className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold"
                          style={{
                            background: sig.color === "var(--green)" ? "var(--green-bg)" :
                                       sig.color === "var(--red)" ? "var(--red-bg)" : "var(--amber-bg)",
                            color: sig.color,
                          }}>
                      {sig.icon}
                    </span>
                    <button onClick={() => handleDelete(h.holding_id)}
                            className="text-xs opacity-0 group-hover:opacity-100 transition-opacity"
                            style={{ color: "var(--text-muted)" }}>
                      删除
                    </button>
                  </div>
                </div>
              );
            })}
            {holdings.length === 0 && (
              <p className="text-sm py-8 text-center" style={{ color: "var(--text-muted)" }}>
                暂无持仓，点击右上角添加
              </p>
            )}
          </div>
        </div>

        {/* Risk Exposure */}
        <div className="card p-5">
          <h2 className="font-semibold text-sm mb-4" style={{ color: "var(--text-primary)" }}>风险暴露分析</h2>

          {/* Horizontal bars */}
          <div className="space-y-3 mb-6">
            {industryDist.map((ind, i) => (
              <div key={ind.industry}>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-sm" style={{ color: "var(--text-secondary)" }}>{ind.industry}</span>
                  <span className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{ind.pct.toFixed(0)}%</span>
                </div>
                <div className="risk-bar-track">
                  <div className="risk-bar-fill" style={{
                    width: `${ind.pct}%`,
                    background: RISK_COLORS[i % RISK_COLORS.length],
                  }} />
                </div>
              </div>
            ))}
            {industryDist.length === 0 && (
              <p className="text-sm text-center py-4" style={{ color: "var(--text-muted)" }}>暂无数据</p>
            )}
          </div>

          {/* Recommended actions */}
          <h3 className="font-semibold text-sm mb-3" style={{ color: "var(--text-primary)" }}>推荐操作</h3>
          <div className="space-y-2">
            {maxWeightHolding && maxWeightHolding.weight > 25 && (
              <div className="action-card" onClick={() => router.push(`/chat?prompt=${encodeURIComponent(`减仓${maxWeightHolding.stock_name}至20%`)}`)}>
                <span className="text-sm" style={{ color: "var(--text-primary)" }}>
                  减仓{maxWeightHolding.stock_name}至 20%
                </span>
                <span style={{ color: "var(--text-muted)" }}>&rarr;</span>
              </div>
            )}
            {industryDist.length > 0 && industryDist[0].pct > 40 && (
              <div className="action-card" onClick={() => router.push("/chat?prompt=" + encodeURIComponent("用现金买科技股分散"))}>
                <span className="text-sm" style={{ color: "var(--text-primary)" }}>用现金买科技股分散</span>
                <span style={{ color: "var(--text-muted)" }}>&rarr;</span>
              </div>
            )}
            {lossHoldings.map(h => (
              <div key={h.holding_id} className="action-card"
                   onClick={() => router.push(`/chat?prompt=${encodeURIComponent(`为${h.stock_name}设置止损位`)}`)}>
                <span className="text-sm" style={{ color: "var(--text-primary)" }}>
                  为{h.stock_name}设置止损位
                </span>
                <span style={{ color: "var(--text-muted)" }}>&rarr;</span>
              </div>
            ))}
            {holdings.length > 0 && !maxWeightHolding?.weight && lossHoldings.length === 0 && (
              <p className="text-sm text-center py-2" style={{ color: "var(--text-muted)" }}>当前持仓状态良好，无特别建议</p>
            )}
          </div>
        </div>
      </div>

      </>}

      {/* ── Tab 1: 操作分析 + 情景推演 ── */}
      {activeTab === 1 && (
        <div className="space-y-4">
          {/* Scenario Simulation */}
          <div className="card p-5">
            <h2 className="font-semibold text-sm mb-3" style={{ color: "var(--text-primary)" }}>情景推演</h2>
            <p className="text-xs mb-4" style={{ color: "var(--text-muted)" }}>模拟市场波动或仓位调整，预览对组合的影响</p>

            <div className="flex items-center gap-3 mb-4 flex-wrap">
              {[-5, -3, -1, 0, 1, 3, 5].map(pct => (
                <button key={pct} className="btn-outline text-xs"
                  style={simMarketPct === String(pct) ? { background: "var(--text-primary)", color: "white", borderColor: "var(--text-primary)" } : {}}
                  onClick={async () => {
                    setSimMarketPct(String(pct));
                    setSimulating(true);
                    try {
                      const result = await simulateScenario(DEMO_USER, [], pct);
                      setScenario(result);
                    } finally { setSimulating(false); }
                  }}>
                  {pct > 0 ? "+" : ""}{pct}%
                </button>
              ))}
              <span className="text-xs" style={{ color: "var(--text-muted)" }}>← 模拟大盘涨跌</span>
            </div>

            {/* Quick scenario buttons */}
            <div className="flex items-center gap-2 flex-wrap mb-4">
              {maxWeightHolding && maxWeightHolding.weight > 20 && (
                <button className="btn-outline text-xs" onClick={async () => {
                  setSimulating(true);
                  try {
                    const result = await simulateScenario(DEMO_USER, [{stock_code: maxWeightHolding.stock_code, action: "reduce_to", value: 15}]);
                    setScenario(result);
                  } finally { setSimulating(false); }
                }}>
                  减仓{maxWeightHolding.stock_name}至15%
                </button>
              )}
              {holdings.length > 0 && (
                <button className="btn-outline text-xs" onClick={async () => {
                  setSimulating(true);
                  try {
                    const sorted = [...holdings].sort((a,b) => b.weight - a.weight);
                    const adjs = sorted.filter(h => h.weight > 100/holdings.length * 1.5).map(h => ({stock_code: h.stock_code, action: "reduce_to", value: Math.round(100/holdings.length)}));
                    const result = await simulateScenario(DEMO_USER, adjs);
                    setScenario(result);
                  } finally { setSimulating(false); }
                }}>
                  模拟等权重再平衡
                </button>
              )}
            </div>

            {simulating && (
              <div className="flex items-center justify-center py-8">
                <div className="w-6 h-6 border-2 rounded-full animate-spin" style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
              </div>
            )}

            {scenario && !simulating && (
              <div className="grid grid-cols-3 gap-4 mt-2">
                <div className="p-3 rounded-lg" style={{ background: "var(--bg)" }}>
                  <p className="text-xs" style={{ color: "var(--text-muted)" }}>市值变化</p>
                  <p className="text-lg font-bold" style={{ color: scenario.changes.value_change >= 0 ? "var(--green)" : "var(--red)" }}>
                    {scenario.changes.value_change >= 0 ? "+" : ""}&yen;{scenario.changes.value_change.toLocaleString("zh-CN", {maximumFractionDigits: 0})}
                  </p>
                </div>
                <div className="p-3 rounded-lg" style={{ background: "var(--bg)" }}>
                  <p className="text-xs" style={{ color: "var(--text-muted)" }}>风险评分变化</p>
                  <p className="text-lg font-bold" style={{ color: scenario.changes.risk_change <= 0 ? "var(--green)" : "var(--red)" }}>
                    {scenario.after.risk_score} <span className="text-sm font-normal">({scenario.changes.risk_change > 0 ? "+" : ""}{scenario.changes.risk_change})</span>
                  </p>
                </div>
                <div className="p-3 rounded-lg" style={{ background: "var(--bg)" }}>
                  <p className="text-xs" style={{ color: "var(--text-muted)" }}>最大仓位</p>
                  <p className="text-lg font-bold" style={{ color: scenario.after.max_single_weight > 30 ? "var(--red)" : "var(--text-primary)" }}>
                    {scenario.after.max_single_weight}% <span className="text-sm font-normal">(原 {scenario.before.max_single_weight}%)</span>
                  </p>
                </div>
              </div>
            )}
          </div>

          {/* Operation suggestions */}
          <div className="card p-5">
            <h2 className="font-semibold text-sm mb-4" style={{ color: "var(--text-primary)" }}>AI 操作建议</h2>
            {holdings.length === 0 ? (
              <p className="text-sm text-center py-8" style={{ color: "var(--text-muted)" }}>暂无持仓，添加后获取操作建议</p>
            ) : (
              <div className="space-y-3">
                {holdings.map(h => {
                  const sig = SIGNAL_LABELS[h.ai_signal] || SIGNAL_LABELS.hold;
                  return (
                    <div key={h.holding_id} className="p-4 rounded-lg" style={{ background: "var(--bg-secondary, #f9f9f6)" }}>
                      <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                          <span className="font-medium" style={{ color: "var(--text-primary)" }}>{h.stock_name || h.stock_code}</span>
                          <span className="text-xs px-2 py-0.5 rounded-full" style={{
                            background: sig.color === "var(--green)" ? "var(--green-bg)" : sig.color === "var(--red)" ? "var(--red-bg)" : "var(--amber-bg)",
                            color: sig.color,
                          }}>{sig.label}</span>
                        </div>
                        <span className="text-sm font-medium" style={{ color: h.pnl_pct >= 0 ? "var(--green)" : "var(--red)" }}>
                          {h.pnl_pct >= 0 ? "+" : ""}{h.pnl_pct.toFixed(1)}%
                        </span>
                      </div>
                      <p className="text-xs mb-2" style={{ color: "var(--text-secondary)" }}>
                        仓位 {h.weight.toFixed(0)}% · 成本 ¥{h.cost_price.toFixed(2)} · 现价 ¥{h.current_price?.toFixed(2) || "--"}
                      </p>
                      <div className="flex items-center gap-2">
                        {h.pnl_pct < -5 && (
                          <button className="btn-outline text-xs" onClick={() => router.push(`/chat?prompt=${encodeURIComponent(`${h.stock_name}已亏损${Math.abs(h.pnl_pct).toFixed(1)}%，是否应该止损？请从技术面分析`)}`)}>
                            止损分析 ↗
                          </button>
                        )}
                        {h.pnl_pct > 10 && (
                          <button className="btn-outline text-xs" onClick={() => router.push(`/chat?prompt=${encodeURIComponent(`${h.stock_name}已盈利${h.pnl_pct.toFixed(1)}%，是否应该止盈？请分析技术面压力位`)}`)}>
                            止盈分析 ↗
                          </button>
                        )}
                        {h.weight > 25 && (
                          <button className="btn-outline text-xs" onClick={() => router.push(`/chat?prompt=${encodeURIComponent(`${h.stock_name}占仓位${h.weight.toFixed(0)}%偏高，请给出减仓方案`)}`)}>
                            减仓方案 ↗
                          </button>
                        )}
                        <button className="btn-outline text-xs" onClick={() => router.push(`/trade?code=${h.stock_code}&name=${encodeURIComponent(h.stock_name || h.stock_code)}`)}>
                          模拟交易 ↗
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ── Tab 2: 风险预警 ── */}
      {activeTab === 2 && (
        <div className="space-y-4">
          <div className="card p-5">
            <h2 className="font-semibold text-sm mb-4" style={{ color: "var(--text-primary)" }}>风险预警</h2>
            <div className="grid grid-cols-2 gap-4 mb-6">
              <div className="p-4 rounded-lg" style={{ background: riskScore > 70 ? "var(--red-bg)" : riskScore > 40 ? "var(--amber-bg)" : "var(--green-bg)" }}>
                <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>综合风险评分</p>
                <p className="text-2xl font-bold" style={{ color: riskScore > 70 ? "var(--red)" : riskScore > 40 ? "var(--amber)" : "var(--green)" }}>
                  {riskScore}
                </p>
              </div>
              <div className="p-4 rounded-lg" style={{ background: "var(--bg-secondary, #f9f9f6)" }}>
                <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>持仓集中度</p>
                <p className="text-2xl font-bold" style={{ color: maxWeightHolding && maxWeightHolding.weight > 30 ? "var(--red)" : "var(--text-primary)" }}>
                  {maxWeightHolding ? `${maxWeightHolding.weight.toFixed(0)}%` : "--"}
                </p>
                <p className="text-xs" style={{ color: "var(--text-muted)" }}>最大单股占比</p>
              </div>
            </div>

            {/* Risk items */}
            <div className="space-y-3">
              {maxWeightHolding && maxWeightHolding.weight > 25 && (
                <div className="flex items-start gap-3 p-3 rounded-lg" style={{ background: "var(--amber-bg)" }}>
                  <span className="text-amber-600 text-lg">⚠️</span>
                  <div>
                    <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>仓位集中风险</p>
                    <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                      {maxWeightHolding.stock_name} 占比 {maxWeightHolding.weight.toFixed(0)}%，超过 25% 安全线
                    </p>
                  </div>
                </div>
              )}
              {lossHoldings.length > 0 && (
                <div className="flex items-start gap-3 p-3 rounded-lg" style={{ background: "var(--red-bg)" }}>
                  <span className="text-red-600 text-lg">🔴</span>
                  <div>
                    <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>亏损持仓预警</p>
                    <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                      {lossHoldings.map(h => `${h.stock_name}(${h.pnl_pct.toFixed(1)}%)`).join("、")} 亏损超过 3%
                    </p>
                  </div>
                </div>
              )}
              {industryDist.length > 0 && industryDist[0].pct > 40 && (
                <div className="flex items-start gap-3 p-3 rounded-lg" style={{ background: "var(--amber-bg)" }}>
                  <span className="text-amber-600 text-lg">⚠️</span>
                  <div>
                    <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>行业集中风险</p>
                    <p className="text-xs" style={{ color: "var(--text-secondary)" }}>
                      {industryDist[0].industry} 占比 {industryDist[0].pct.toFixed(0)}%，建议分散到其他行业
                    </p>
                  </div>
                </div>
              )}
              {holdings.length > 0 && lossHoldings.length === 0 && (!maxWeightHolding || maxWeightHolding.weight <= 25) && (
                <div className="flex items-start gap-3 p-3 rounded-lg" style={{ background: "var(--green-bg)" }}>
                  <span className="text-green-600 text-lg">✅</span>
                  <div>
                    <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>风险状态良好</p>
                    <p className="text-xs" style={{ color: "var(--text-secondary)" }}>当前持仓分散度合理，无明显风险预警</p>
                  </div>
                </div>
              )}
              {holdings.length === 0 && (
                <p className="text-sm text-center py-8" style={{ color: "var(--text-muted)" }}>暂无持仓数据</p>
              )}
            </div>
          </div>
        </div>
      )}

      {/* ── Tab 3: 个股动态 ── */}
      {activeTab === 3 && (
        <div className="space-y-4">
          {holdings.length === 0 ? (
            <div className="card p-5">
              <p className="text-sm text-center py-8" style={{ color: "var(--text-muted)" }}>暂无持仓，添加后查看个股动态</p>
            </div>
          ) : (
            holdings.map(h => {
              const sig = SIGNAL_LABELS[h.ai_signal] || SIGNAL_LABELS.hold;
              return (
                <div key={h.holding_id} className="card p-5">
                  <div className="flex items-center justify-between mb-3">
                    <div>
                      <span className="text-xs font-mono" style={{ color: "var(--text-muted)" }}>{h.stock_code}</span>
                      <h3 className="text-base font-semibold" style={{ color: "var(--text-primary)" }}>{h.stock_name || h.stock_code}</h3>
                    </div>
                    <div className="text-right">
                      <p className="text-lg font-bold" style={{ color: h.pnl_pct >= 0 ? "var(--green)" : "var(--red)" }}>
                        {h.pnl_pct >= 0 ? "+" : ""}{h.pnl_pct.toFixed(2)}%
                      </p>
                      <p className="text-xs" style={{ color: "var(--text-muted)" }}>现价 ¥{h.current_price?.toFixed(2) || "--"}</p>
                    </div>
                  </div>
                  <div className="grid grid-cols-4 gap-3 mb-3 pb-3" style={{ borderBottom: "1px solid var(--border-light, #eee)" }}>
                    <div>
                      <p className="text-xs" style={{ color: "var(--text-muted)" }}>持股</p>
                      <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{h.shares} 股</p>
                    </div>
                    <div>
                      <p className="text-xs" style={{ color: "var(--text-muted)" }}>成本价</p>
                      <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>¥{h.cost_price.toFixed(2)}</p>
                    </div>
                    <div>
                      <p className="text-xs" style={{ color: "var(--text-muted)" }}>仓位</p>
                      <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{h.weight.toFixed(1)}%</p>
                    </div>
                    <div>
                      <p className="text-xs" style={{ color: "var(--text-muted)" }}>AI 信号</p>
                      <p className="text-sm font-medium" style={{ color: sig.color }}>{sig.label}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button className="btn-outline text-xs" onClick={() => router.push(`/chat?prompt=${encodeURIComponent(`详细分析${h.stock_name}的技术面，包括均线、MACD、RSI、布林带、ATR止损位和Fibonacci支撑/阻力位`)}`)}>
                      技术分析 ↗
                    </button>
                    <button className="btn-outline text-xs" onClick={() => router.push(`/trade?code=${h.stock_code}&name=${encodeURIComponent(h.stock_name || h.stock_code)}`)}>
                      模拟交易 ↗
                    </button>
                    <button className="btn-outline text-xs" onClick={() => router.push(`/watchlist`)}>
                      查看自选 ↗
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}

      {/* Disclaimer */}
      <p className="text-xs text-center mt-6" style={{ color: "var(--text-muted)" }}>
        以上内容由 AI 生成，仅供参考，不构成投资建议。投资有风险，入市须谨慎。
      </p>

      {/* Add Modal */}
      {showAdd && (
        <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50 p-4"
             onClick={() => setShowAdd(false)}>
          <div className="card p-6 w-full max-w-md" onClick={e => e.stopPropagation()}>
            <h2 className="text-lg font-semibold mb-4" style={{ color: "var(--text-primary)" }}>添加持仓</h2>
            <div className="space-y-3">
              {[
                { key: "stock_code", label: "股票代码 *", placeholder: "如 000001" },
                { key: "stock_name", label: "股票名称", placeholder: "如 平安银行（选填）" },
                { key: "shares", label: "持股数量 *", placeholder: "如 1000", type: "number" },
                { key: "cost_price", label: "成本价 *", placeholder: "如 12.50", type: "number" },
                { key: "industry", label: "行业", placeholder: "如 金融（选填）" },
              ].map(({ key, label, placeholder, type }) => (
                <div key={key}>
                  <label className="block text-xs mb-1" style={{ color: "var(--text-muted)" }}>{label}</label>
                  <input
                    type={type || "text"}
                    value={form[key as keyof typeof form]}
                    onChange={e => setForm(f => ({ ...f, [key]: e.target.value }))}
                    placeholder={placeholder}
                    className="input-field"
                  />
                </div>
              ))}
            </div>
            <div className="flex gap-3 mt-5">
              <button className="btn-outline flex-1" onClick={() => setShowAdd(false)}>取消</button>
              <button className="btn-primary flex-1" onClick={handleAdd} disabled={adding}>
                {adding ? "添加中..." : "确认添加"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
