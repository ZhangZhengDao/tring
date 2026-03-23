"use client";

import { useState, useEffect, useCallback } from "react";
import { getRiskAnalysis, getCorrelations, getAdvancedRisk, getPortfolioOptimization, DEMO_USER, RiskAnalysis, CorrelationData, AdvancedRisk, OptimizationResult } from "@/lib/api";

function RiskGauge({ score }: { score: number }) {
  const color = score < 40 ? "var(--green)" : score < 70 ? "var(--amber)" : "var(--red)";
  const label = score < 40 ? "低风险" : score < 70 ? "中等风险" : "高风险";
  return (
    <div className="flex flex-col items-center">
      <div className="relative w-32 h-32">
        <svg viewBox="0 0 100 100" className="w-full h-full">
          <circle cx="50" cy="50" r="42" fill="none" stroke="#f0ede6" strokeWidth="8" />
          <circle cx="50" cy="50" r="42" fill="none" stroke={color} strokeWidth="8"
            strokeDasharray={`${score * 2.64} 264`} strokeLinecap="round"
            transform="rotate(-90 50 50)" />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-3xl font-bold" style={{ color }}>{score}</span>
          <span className="text-xs" style={{ color: "var(--text-muted)" }}>/ 100</span>
        </div>
      </div>
      <span className="text-sm font-medium mt-2" style={{ color }}>{label}</span>
    </div>
  );
}

export default function RiskPage() {
  const [data, setData] = useState<RiskAnalysis | null>(null);
  const [corrData, setCorrData] = useState<CorrelationData | null>(null);
  const [advData, setAdvData] = useState<AdvancedRisk | null>(null);
  const [optData, setOptData] = useState<OptimizationResult | null>(null);
  const [optLoading, setOptLoading] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [result, corr, adv] = await Promise.all([
        getRiskAnalysis(DEMO_USER),
        getCorrelations(DEMO_USER).catch(() => null),
        getAdvancedRisk(DEMO_USER).catch(() => null),
      ]);
      setData(result);
      setCorrData(corr);
      setAdvData(adv);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadOptimizer = async () => {
    setOptLoading(true);
    try {
      const result = await getPortfolioOptimization(DEMO_USER);
      setOptData(result);
    } catch (e) {
      console.error(e);
    } finally {
      setOptLoading(false);
    }
  };

  useEffect(() => { load(); }, [load]);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-24">
        <div className="w-8 h-8 border-2 rounded-full animate-spin"
          style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
      </div>
    );
  }

  if (!data) return null;

  const levelColor: Record<string, string> = { high: "var(--red)", medium: "var(--amber)", low: "var(--green)" };
  const levelBg: Record<string, string> = { high: "var(--red-bg)", medium: "var(--amber-bg)", low: "var(--green-bg)" };

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <div className="mb-6">
        <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>风控中心</h1>
        <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
          持仓风险分析 · 仓位管理建议 · 行业集中度监控
        </p>
      </div>

      {/* Top: Risk gauge + metrics */}
      <div className="grid grid-cols-2 gap-4 mb-6">
        <div className="card p-6 flex items-center justify-center">
          <RiskGauge score={data.risk_score} />
        </div>
        <div className="card p-4">
          <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>持仓概况</h3>
          <div className="space-y-2.5">
            {[
              { label: "持仓数量", value: `${data.metrics.total_positions} 只` },
              { label: "盈利个数", value: `${data.metrics.profitable_positions} / ${data.metrics.total_positions}`, color: data.metrics.profitable_positions > data.metrics.total_positions / 2 ? "var(--green)" : "var(--red)" },
              { label: "最大仓位", value: `${data.metrics.max_single_weight}%`, color: data.metrics.max_single_weight > 30 ? "var(--red)" : "var(--text-primary)" },
              { label: "平均盈亏", value: `${data.metrics.avg_pnl_pct > 0 ? "+" : ""}${data.metrics.avg_pnl_pct}%`, color: data.metrics.avg_pnl_pct >= 0 ? "var(--green)" : "var(--red)" },
              { label: "行业分散度", value: `${data.metrics.industry_count} 个行业` },
              { label: "总市值", value: `¥${(data.metrics.total_value / 10000).toFixed(1)}万` },
            ].map((m, i) => (
              <div key={i} className="flex justify-between text-sm">
                <span style={{ color: "var(--text-muted)" }}>{m.label}</span>
                <span className="font-medium" style={{ color: m.color || "var(--text-primary)" }}>{m.value}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Risk warnings */}
      {data.warnings.length > 0 && (
        <div className="mb-6">
          <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>
            风险预警 ({data.warnings.length})
          </h3>
          <div className="space-y-2">
            {data.warnings.map((w, i) => (
              <div key={i} className="card p-3 flex items-start gap-3"
                style={{ borderLeft: `3px solid ${levelColor[w.level] || "var(--amber)"}` }}>
                <span className="w-6 h-6 rounded flex items-center justify-center text-xs font-bold flex-shrink-0"
                  style={{ background: levelBg[w.level], color: levelColor[w.level] }}>
                  {w.level === "high" ? "!!" : "!"}
                </span>
                <div>
                  <p className="text-sm" style={{ color: "var(--text-primary)" }}>{w.message}</p>
                  {w.stock && <span className="text-xs font-mono" style={{ color: "var(--text-muted)" }}>{w.stock}</span>}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Advanced Risk Metrics */}
      {advData && advData.data_days > 0 && (
        <div className="mb-6">
          <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>
            量化风险指标
            <span className="text-xs font-normal ml-2" style={{ color: "var(--text-muted)" }}>
              基于近{advData.data_days}个交易日数据
            </span>
          </h3>

          {/* VaR Cards */}
          <div className="grid grid-cols-2 gap-4 mb-4">
            <div className="card p-4">
              <div className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>VaR (95%)</div>
              <div className="text-2xl font-bold" style={{ color: "var(--amber)" }}>{advData.var_95}%</div>
              <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                单日最大损失 ¥{advData.var_95_amt.toLocaleString()}
              </div>
            </div>
            <div className="card p-4">
              <div className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>VaR (99%)</div>
              <div className="text-2xl font-bold" style={{ color: "var(--red)" }}>{advData.var_99}%</div>
              <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                极端损失 ¥{advData.var_99_amt.toLocaleString()}
              </div>
            </div>
          </div>

          {/* Key Metrics Row */}
          <div className="grid grid-cols-3 gap-4 mb-4">
            <div className="card p-4 text-center">
              <div className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>最大回撤</div>
              <div className="text-xl font-bold" style={{ color: advData.max_drawdown > 10 ? "var(--red)" : "var(--amber)" }}>
                {advData.max_drawdown}%
              </div>
            </div>
            <div className="card p-4 text-center">
              <div className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>夏普比率</div>
              <div className="text-xl font-bold" style={{ color: advData.sharpe_ratio >= 1 ? "var(--green)" : advData.sharpe_ratio >= 0 ? "var(--amber)" : "var(--red)" }}>
                {advData.sharpe_ratio}
              </div>
            </div>
            <div className="card p-4 text-center">
              <div className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>年化波动率</div>
              <div className="text-xl font-bold" style={{ color: advData.volatility > 30 ? "var(--red)" : "var(--text-primary)" }}>
                {advData.volatility}%
              </div>
            </div>
          </div>

          {/* Stress Test Table */}
          {advData.stress_tests.length > 0 && (
            <div className="card overflow-hidden mb-4">
              <div className="px-4 py-2.5" style={{ background: "var(--bg)" }}>
                <h4 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>压力测试</h4>
              </div>
              <table className="w-full text-sm">
                <thead>
                  <tr style={{ background: "var(--bg)" }}>
                    <th className="text-left px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>情景</th>
                    <th className="text-center px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>预估跌幅</th>
                    <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>预估损失</th>
                  </tr>
                </thead>
                <tbody>
                  {advData.stress_tests.map((st, i) => (
                    <tr key={i} className="border-t" style={{ borderColor: "var(--border-light, #eee)" }}>
                      <td className="px-4 py-2.5 font-medium" style={{ color: "var(--text-primary)" }}>{st.scenario}</td>
                      <td className="px-4 py-2.5 text-center" style={{ color: "var(--red)" }}>{st.impact_pct}%</td>
                      <td className="px-4 py-2.5 text-right" style={{ color: "var(--red)" }}>
                        -¥{st.impact_amt.toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Daily Returns Sparkline */}
          {advData.daily_returns.length > 0 && (
            <div className="card p-4">
              <h4 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>
                近期每日收益率 (%)
              </h4>
              <div className="flex items-end gap-px" style={{ height: 80 }}>
                {(() => {
                  const maxAbs = Math.max(...advData.daily_returns.map(r => Math.abs(r)), 0.01);
                  return advData.daily_returns.map((r, i) => (
                    <div key={i} className="flex-1 flex flex-col justify-center" style={{ height: "100%" }}>
                      <div className="relative w-full" style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center" }}>
                        {r >= 0 ? (
                          <div style={{
                            width: "100%",
                            height: `${Math.max((r / maxAbs) * 40, 1)}px`,
                            background: "var(--green)",
                            borderRadius: "1px 1px 0 0",
                            marginTop: "auto",
                            marginBottom: "50%",
                          }} title={`${r.toFixed(2)}%`} />
                        ) : (
                          <div style={{
                            width: "100%",
                            height: `${Math.max((Math.abs(r) / maxAbs) * 40, 1)}px`,
                            background: "var(--red)",
                            borderRadius: "0 0 1px 1px",
                            marginTop: "50%",
                          }} title={`${r.toFixed(2)}%`} />
                        )}
                      </div>
                    </div>
                  ));
                })()}
              </div>
              <div className="flex justify-between text-xs mt-1" style={{ color: "var(--text-muted)" }}>
                <span>{advData.daily_returns.length}日前</span>
                <span>今日</span>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Position advice */}
      {data.position_advice.length > 0 && (
        <div className="mb-6">
          <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>仓位调整建议</h3>
          <div className="card overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr style={{ background: "var(--bg)" }}>
                  <th className="text-left px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>股票</th>
                  <th className="text-center px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>当前仓位</th>
                  <th className="text-center px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>建议仓位</th>
                  <th className="text-center px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>操作</th>
                </tr>
              </thead>
              <tbody>
                {data.position_advice.map((a, i) => (
                  <tr key={i} className="border-t" style={{ borderColor: "var(--border-light, #eee)" }}>
                    <td className="px-4 py-2.5 font-medium" style={{ color: "var(--text-primary)" }}>{a.stock_name}</td>
                    <td className="px-4 py-2.5 text-center" style={{ color: "var(--text-secondary)" }}>{a.current_weight}%</td>
                    <td className="px-4 py-2.5 text-center" style={{ color: "var(--accent)" }}>{a.suggested_weight}%</td>
                    <td className="px-4 py-2.5 text-center">
                      <span style={{ color: a.action === "reduce" ? "var(--red)" : "var(--green)" }}>
                        {a.action === "reduce" ? "减仓" : "加仓"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Industry distribution */}
      {Object.keys(data.industry_distribution).length > 0 && (
        <div className="card p-4">
          <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>行业分布</h3>
          <div className="space-y-2">
            {Object.entries(data.industry_distribution).map(([industry, weight]) => (
              <div key={industry}>
                <div className="flex justify-between text-xs mb-1">
                  <span style={{ color: "var(--text-secondary)" }}>{industry}</span>
                  <span style={{ color: weight > 40 ? "var(--red)" : "var(--text-primary)" }}>{weight}%</span>
                </div>
                <div className="risk-bar-track">
                  <div className="risk-bar-fill"
                    style={{
                      width: `${Math.min(weight, 100)}%`,
                      background: weight > 40 ? "var(--red)" : "var(--accent)",
                    }} />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Correlation & Macro Analysis ── */}
      {corrData && (corrData.sector_exposure.length > 0 || corrData.macro_factors.length > 0) && (
        <>
          {/* Diversification Score + Sector Exposure */}
          <div className="grid grid-cols-3 gap-4 mt-6 mb-6">
            {/* Diversification Score */}
            <div className="card p-4 flex flex-col items-center justify-center">
              <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>分散度评分</h3>
              <div className="relative w-24 h-24">
                <svg viewBox="0 0 100 100" className="w-full h-full">
                  <circle cx="50" cy="50" r="42" fill="none" stroke="#f0ede6" strokeWidth="8" />
                  <circle cx="50" cy="50" r="42" fill="none"
                    stroke={corrData.diversification_score >= 60 ? "var(--green)" : corrData.diversification_score >= 30 ? "var(--amber)" : "var(--red)"}
                    strokeWidth="8"
                    strokeDasharray={`${corrData.diversification_score * 2.64} 264`}
                    strokeLinecap="round"
                    transform="rotate(-90 50 50)" />
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className="text-2xl font-bold" style={{
                    color: corrData.diversification_score >= 60 ? "var(--green)" : corrData.diversification_score >= 30 ? "var(--amber)" : "var(--red)"
                  }}>{corrData.diversification_score}</span>
                </div>
              </div>
              <div className="mt-2 text-xs space-y-1 text-center" style={{ color: "var(--text-muted)" }}>
                <div>{corrData.sector_count} 个板块</div>
                <div>最大板块 {corrData.max_sector_weight}%</div>
              </div>
            </div>

            {/* Sector Exposure Bar Chart */}
            <div className="card p-4 col-span-2">
              <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>板块仓位分布</h3>
              <div className="space-y-2">
                {corrData.sector_exposure.map((s) => {
                  const barColor = s.weight > 40 ? "var(--red)" : s.weight > 25 ? "var(--amber)" : "var(--accent)";
                  return (
                    <div key={s.sector}>
                      <div className="flex justify-between text-xs mb-1">
                        <span style={{ color: "var(--text-secondary)" }}>{s.sector}</span>
                        <span className="font-medium" style={{ color: s.weight > 40 ? "var(--red)" : "var(--text-primary)" }}>{s.weight}%</span>
                      </div>
                      <div style={{ height: 6, borderRadius: 3, background: "#f0ede6", overflow: "hidden" }}>
                        <div style={{
                          height: "100%",
                          width: `${Math.min(s.weight, 100)}%`,
                          borderRadius: 3,
                          background: barColor,
                          transition: "width 0.5s ease",
                        }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Macro Factor Sensitivity */}
          {corrData.macro_factors.length > 0 && (
            <div className="mb-6">
              <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>
                宏观因子敏感度
              </h3>
              <div className="grid grid-cols-2 gap-3">
                {corrData.macro_factors.map((mf) => (
                  <div key={mf.factor} className="card p-3"
                    style={{ borderLeft: `3px solid ${levelColor[mf.risk_level] || "var(--green)"}` }}>
                    <div className="flex justify-between items-start mb-2">
                      <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{mf.factor}</span>
                      <span className="text-xs px-2 py-0.5 rounded-full font-medium" style={{
                        background: levelBg[mf.risk_level],
                        color: levelColor[mf.risk_level],
                      }}>
                        {mf.risk_level === "high" ? "高敞口" : mf.risk_level === "medium" ? "中敞口" : "低敞口"}
                      </span>
                    </div>
                    <div className="text-xs mb-1.5" style={{ color: "var(--text-muted)" }}>
                      暴露仓位: <span className="font-medium" style={{ color: levelColor[mf.risk_level] }}>{mf.exposed_weight}%</span>
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {mf.affected_sectors.map((sec) => (
                        <span key={sec} className="text-xs px-1.5 py-0.5 rounded" style={{
                          background: "var(--bg)",
                          color: "var(--text-secondary)",
                        }}>{sec}</span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Correlation Warnings */}
          {corrData.correlations.length > 0 && (
            <div className="mb-6">
              <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>
                持仓相关性预警 ({corrData.correlations.length})
              </h3>
              <div className="space-y-2">
                {corrData.correlations.map((c, i) => (
                  <div key={i} className="card p-3 flex items-start gap-3"
                    style={{ borderLeft: `3px solid ${c.combined_weight > 40 ? "var(--red)" : "var(--amber)"}` }}>
                    <span className="w-6 h-6 rounded flex items-center justify-center text-xs font-bold flex-shrink-0"
                      style={{
                        background: c.combined_weight > 40 ? "var(--red-bg)" : "var(--amber-bg)",
                        color: c.combined_weight > 40 ? "var(--red)" : "var(--amber)",
                      }}>
                      {c.combined_weight > 40 ? "!!" : "!"}
                    </span>
                    <div>
                      <p className="text-sm" style={{ color: "var(--text-primary)" }}>{c.message}</p>
                      <div className="flex gap-1 mt-1">
                        {c.stocks.map((s, j) => (
                          <span key={j} className="text-xs px-1.5 py-0.5 rounded font-mono" style={{
                            background: "var(--bg)",
                            color: "var(--text-muted)",
                          }}>{s}</span>
                        ))}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}

      {/* Portfolio Optimizer (Markowitz) */}
      <div className="card p-5 mt-6">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h2 className="font-semibold text-sm" style={{ color: "var(--text-primary)" }}>组合优化器</h2>
            <p className="text-xs" style={{ color: "var(--text-muted)" }}>Markowitz 均值-方差优化</p>
          </div>
          <button
            onClick={loadOptimizer}
            disabled={optLoading}
            className="px-4 py-2 rounded-lg text-white text-xs font-medium"
            style={{ background: "var(--accent)" }}
          >
            {optLoading ? "计算中..." : "运行优化"}
          </button>
        </div>

        {optData && !optData.error && (
          <div className="space-y-4">
            {/* Stats comparison */}
            <div className="grid grid-cols-3 gap-3">
              {[
                { label: "当前组合", data: optData.current, color: "var(--text-secondary)" },
                { label: "最优夏普", data: optData.optimal, color: "#22c55e" },
                { label: "最小波动", data: optData.min_variance, color: "#3b82f6" },
              ].map((p) => (
                <div key={p.label} className="p-3 rounded-lg" style={{ background: "var(--bg)" }}>
                  <p className="text-xs mb-2 font-medium" style={{ color: p.color }}>{p.label}</p>
                  {p.data ? (
                    <div className="space-y-1 text-xs" style={{ color: "var(--text-secondary)" }}>
                      <div className="flex justify-between">
                        <span>年化收益</span>
                        <span className="font-medium" style={{ color: p.data.return_pct >= 0 ? "#22c55e" : "#ef4444" }}>
                          {p.data.return_pct >= 0 ? "+" : ""}{p.data.return_pct}%
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span>年化风险</span>
                        <span className="font-medium">{p.data.risk_pct}%</span>
                      </div>
                      <div className="flex justify-between">
                        <span>夏普比率</span>
                        <span className="font-medium">{p.data.sharpe}</span>
                      </div>
                    </div>
                  ) : (
                    <p className="text-xs" style={{ color: "var(--text-muted)" }}>无数据</p>
                  )}
                </div>
              ))}
            </div>

            {/* Weight comparison */}
            {optData.optimal?.weights && (
              <div>
                <h3 className="text-xs font-medium mb-2" style={{ color: "var(--text-primary)" }}>权重对比</h3>
                <div className="space-y-2">
                  {optData.stocks.map((code) => {
                    const cur = optData.suggestions.find((s) => s.stock_code === code);
                    const optW = optData.optimal.weights[code] || 0;
                    return (
                      <div key={code} className="flex items-center gap-2 text-xs">
                        <span className="w-16 font-medium" style={{ color: "var(--text-primary)" }}>{code}</span>
                        <div className="flex-1 flex items-center gap-1">
                          <div className="h-4 rounded" style={{ width: `${Math.min(optW, 50)}%`, background: "#22c55e80" }} />
                          <span style={{ color: "var(--text-secondary)" }}>{optW.toFixed(1)}%</span>
                        </div>
                        {cur && Math.abs(cur.change) > 2 && (
                          <span className="text-xs px-1.5 py-0.5 rounded"
                                style={{ color: cur.change > 0 ? "#22c55e" : "#ef4444", background: (cur.change > 0 ? "#22c55e" : "#ef4444") + "15" }}>
                            {cur.change > 0 ? "+" : ""}{cur.change.toFixed(1)}%
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Rebalance suggestions */}
            {optData.suggestions.length > 0 && (
              <div>
                <h3 className="text-xs font-medium mb-2" style={{ color: "var(--text-primary)" }}>调仓建议</h3>
                <div className="space-y-1">
                  {optData.suggestions.map((s) => (
                    <div key={s.stock_code} className="flex items-center gap-2 text-xs py-1.5 px-2 rounded"
                         style={{ background: "var(--bg)" }}>
                      <span className="font-medium" style={{ color: "var(--text-primary)" }}>{s.stock_code}</span>
                      <span style={{ color: "var(--text-muted)" }}>{s.current_weight.toFixed(1)}%</span>
                      <span style={{ color: "var(--text-muted)" }}>→</span>
                      <span className="font-medium" style={{ color: s.change > 0 ? "#22c55e" : "#ef4444" }}>
                        {s.optimal_weight.toFixed(1)}%
                      </span>
                      <span className="ml-auto text-xs px-1.5 py-0.5 rounded"
                            style={{ color: s.action === "increase" ? "#22c55e" : "#ef4444", background: (s.action === "increase" ? "#22c55e" : "#ef4444") + "15" }}>
                        {s.action === "increase" ? "加仓" : "减仓"} {Math.abs(s.change).toFixed(1)}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {optData?.error && (
          <p className="text-sm py-4 text-center" style={{ color: "var(--text-muted)" }}>{optData.error}</p>
        )}
      </div>

      <p className="text-xs text-center mt-8" style={{ color: "var(--text-muted)" }}>
        风控分析仅供参考，不构成投资建议。投资有风险，入市须谨慎。
      </p>
    </div>
  );
}
