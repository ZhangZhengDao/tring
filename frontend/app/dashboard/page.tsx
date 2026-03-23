"use client";

import { useEffect, useState } from "react";
import {
  DEMO_USER,
  getPortfolio,
  getMarketState,
  getInsights,
  getWatchlist,
  getPipelineRuns,
  type PortfolioData,
  type MarketState,
  type Insight,
  type WatchItem,
  type PipelineRunRecord,
} from "@/lib/api";
import Link from "next/link";

export default function DashboardPage() {
  const [portfolio, setPortfolio] = useState<PortfolioData | null>(null);
  const [marketState, setMarketState] = useState<MarketState | null>(null);
  const [insights, setInsights] = useState<Insight[]>([]);
  const [watchlist, setWatchlist] = useState<WatchItem[]>([]);
  const [runs, setRuns] = useState<PipelineRunRecord[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.allSettled([
      getPortfolio(DEMO_USER).then(setPortfolio),
      getMarketState().then(setMarketState),
      getInsights(DEMO_USER).then(setInsights),
      getWatchlist(DEMO_USER).then(setWatchlist),
      getPipelineRuns(DEMO_USER, 5).then((r) => setRuns(r.runs)),
    ]).finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2" style={{ borderColor: "var(--accent)" }} />
      </div>
    );
  }

  const stateLabel: Record<string, string> = { bull: "牛市", bear: "熊市", sideways: "震荡" };
  const stateColor: Record<string, string> = { bull: "#22c55e", bear: "#ef4444", sideways: "#f59e0b" };
  const urgencyColor: Record<string, string> = { urgent: "#ef4444", warn: "#f59e0b", opportunity: "#22c55e", info: "#6b7280" };

  return (
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      <h1 className="text-2xl font-bold" style={{ color: "var(--text-primary)" }}>仪表盘</h1>

      {/* Top row: Portfolio + Market State */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* Portfolio Summary */}
        <div className="col-span-2 rounded-xl p-5 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-semibold" style={{ color: "var(--text-primary)" }}>持仓概览</h2>
            <Link href="/portfolio" className="text-xs" style={{ color: "var(--accent)" }}>查看详情 →</Link>
          </div>
          {portfolio ? (
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <div>
                <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>总市值</p>
                <p className="text-xl font-bold" style={{ color: "var(--text-primary)" }}>
                  ¥{portfolio.total_value?.toLocaleString() || "0"}
                </p>
              </div>
              <div>
                <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>总盈亏</p>
                <p className="text-xl font-bold" style={{ color: (portfolio.pnl_pct || 0) >= 0 ? "#22c55e" : "#ef4444" }}>
                  {(portfolio.pnl_pct || 0) >= 0 ? "+" : ""}{portfolio.pnl_pct?.toFixed(2) || "0"}%
                </p>
              </div>
              <div>
                <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>持仓数</p>
                <p className="text-xl font-bold" style={{ color: "var(--text-primary)" }}>{portfolio.holdings?.length || 0}</p>
              </div>
              <div>
                <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>风险评分</p>
                <p className="text-xl font-bold" style={{ color: (portfolio.risk_score || 0) > 70 ? "#ef4444" : "#22c55e" }}>
                  {portfolio.risk_score || 0}
                </p>
              </div>
            </div>
          ) : (
            <p className="text-sm" style={{ color: "var(--text-muted)" }}>暂无持仓数据</p>
          )}

          {/* Holdings mini list */}
          {portfolio?.holdings && portfolio.holdings.length > 0 && (
            <div className="mt-4 space-y-2">
              {portfolio.holdings.slice(0, 5).map((h) => (
                <div key={h.holding_id} className="flex items-center justify-between py-1.5 px-2 rounded"
                     style={{ background: "var(--bg)" }}>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{h.stock_name}</span>
                    <span className="text-xs" style={{ color: "var(--text-muted)" }}>{h.stock_code}</span>
                  </div>
                  <div className="flex items-center gap-4">
                    <span className="text-sm" style={{ color: "var(--text-secondary)" }}>{h.weight?.toFixed(1)}%</span>
                    <span className="text-sm font-medium" style={{ color: h.pnl_pct >= 0 ? "#22c55e" : "#ef4444" }}>
                      {h.pnl_pct >= 0 ? "+" : ""}{h.pnl_pct?.toFixed(2)}%
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Market State */}
        <div className="rounded-xl p-5 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-semibold" style={{ color: "var(--text-primary)" }}>大盘环境</h2>
            <Link href="/lineage" className="text-xs" style={{ color: "var(--accent)" }}>历史 →</Link>
          </div>
          {marketState ? (
            <div className="space-y-3">
              <div className="text-center">
                <span className="inline-block px-4 py-2 rounded-full text-lg font-bold text-white"
                      style={{ background: stateColor[marketState.state] || "#6b7280" }}>
                  {stateLabel[marketState.state] || marketState.state}
                </span>
                <p className="text-xs mt-2" style={{ color: "var(--text-muted)" }}>
                  置信度 {marketState.confidence}%
                </p>
              </div>
              <div className="space-y-1.5 text-xs" style={{ color: "var(--text-secondary)" }}>
                <div className="flex justify-between">
                  <span>上证指数</span>
                  <span className="font-medium">{marketState.current}</span>
                </div>
                <div className="flex justify-between">
                  <span>MA20</span>
                  <span>{marketState.ma20}</span>
                </div>
                <div className="flex justify-between">
                  <span>MA60</span>
                  <span>{marketState.ma60}</span>
                </div>
                <div className="flex justify-between">
                  <span>波动率</span>
                  <span>{marketState.volatility_pct}%</span>
                </div>
                <div className="flex justify-between">
                  <span>10日斜率</span>
                  <span style={{ color: marketState.slope_10d >= 0 ? "#22c55e" : "#ef4444" }}>
                    {marketState.slope_10d >= 0 ? "+" : ""}{marketState.slope_10d}%
                  </span>
                </div>
              </div>
            </div>
          ) : (
            <p className="text-sm" style={{ color: "var(--text-muted)" }}>加载中...</p>
          )}
        </div>
      </div>

      {/* Second row: Insights + Watchlist */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Recent Insights */}
        <div className="rounded-xl p-5 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-semibold" style={{ color: "var(--text-primary)" }}>最新决策</h2>
            <Link href="/insights" className="text-xs" style={{ color: "var(--accent)" }}>全部 →</Link>
          </div>
          {insights.length > 0 ? (
            <div className="space-y-2">
              {insights.slice(0, 5).map((i) => (
                <div key={i.insight_id} className="flex items-start gap-2 py-2 px-2 rounded"
                     style={{ background: "var(--bg)" }}>
                  <span className="inline-block w-2 h-2 rounded-full mt-1.5 flex-shrink-0"
                        style={{ background: urgencyColor[i.urgency] || "#6b7280" }} />
                  <div className="min-w-0">
                    <p className="text-sm font-medium truncate" style={{ color: "var(--text-primary)" }}>{i.title}</p>
                    <p className="text-xs truncate" style={{ color: "var(--text-muted)" }}>{i.body}</p>
                  </div>
                  {i.confidence && (
                    <span className="text-xs px-1.5 py-0.5 rounded flex-shrink-0"
                          style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                      {i.confidence}%
                    </span>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm py-4 text-center" style={{ color: "var(--text-muted)" }}>暂无决策建议</p>
          )}
        </div>

        {/* Watchlist Quick View */}
        <div className="rounded-xl p-5 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-semibold" style={{ color: "var(--text-primary)" }}>自选股</h2>
            <Link href="/watchlist" className="text-xs" style={{ color: "var(--accent)" }}>全部 →</Link>
          </div>
          {watchlist.length > 0 ? (
            <div className="space-y-2">
              {watchlist.slice(0, 6).map((w) => {
                const signalColor = w.signal === "buy" ? "#22c55e" : w.signal === "avoid" ? "#ef4444" : "#f59e0b";
                return (
                  <div key={w.watch_id} className="flex items-center justify-between py-2 px-2 rounded"
                       style={{ background: "var(--bg)" }}>
                    <div>
                      <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{w.stock_name}</span>
                      <span className="text-xs ml-1.5" style={{ color: "var(--text-muted)" }}>{w.stock_code}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      {w.ai_score > 0 && (
                        <span className="text-xs font-medium px-1.5 py-0.5 rounded"
                              style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                          {w.ai_score}分
                        </span>
                      )}
                      <span className="text-xs font-medium px-1.5 py-0.5 rounded" style={{ color: signalColor }}>
                        {w.signal === "buy" ? "买入" : w.signal === "avoid" ? "回避" : "观望"}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-sm py-4 text-center" style={{ color: "var(--text-muted)" }}>暂无自选股</p>
          )}
        </div>
      </div>

      {/* Third row: Pipeline Activity */}
      <div className="rounded-xl p-5 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
        <div className="flex items-center justify-between mb-3">
          <h2 className="font-semibold" style={{ color: "var(--text-primary)" }}>分析管道</h2>
          <Link href="/lineage" className="text-xs" style={{ color: "var(--accent)" }}>溯源详情 →</Link>
        </div>
        {runs.length > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {runs.slice(0, 3).map((r) => {
              const statusColor = r.status === "completed" ? "#22c55e" : r.status === "failed" ? "#ef4444" : "#f59e0b";
              return (
                <div key={r.run_id} className="p-3 rounded-lg" style={{ background: "var(--bg)" }}>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="w-2 h-2 rounded-full" style={{ background: statusColor }} />
                    <span className="text-xs font-medium" style={{ color: "var(--text-primary)" }}>
                      {r.trigger === "manual_scan" ? "手动扫描" : r.trigger === "scheduled_scan" ? "定时扫描" : r.trigger || "扫描"}
                    </span>
                  </div>
                  <div className="text-xs" style={{ color: "var(--text-muted)" }}>
                    {r.steps?.length || 0} 步骤 · {r.duration_ms ? `${(r.duration_ms / 1000).toFixed(1)}s` : "进行中"}
                  </div>
                  <div className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
                    {r.started_at ? new Date(r.started_at).toLocaleString("zh-CN") : ""}
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <p className="text-sm py-2 text-center" style={{ color: "var(--text-muted)" }}>暂无分析记录</p>
        )}
      </div>
    </div>
  );
}
