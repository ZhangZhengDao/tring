"use client";

import { useState, useEffect, useCallback } from "react";
import { getBacktestStats, getLineage, getAIQuality, DEMO_USER, BacktestStats, LineageRecord, AIQuality } from "@/lib/api";

const SIGNAL_BADGE: Record<string, { label: string; cls: string }> = {
  buy: { label: "买入", cls: "badge-buy" },
  wait: { label: "等待", cls: "badge-wait" },
  avoid: { label: "回避", cls: "badge-avoid" },
};

export default function BacktestPage() {
  const [stats, setStats] = useState<BacktestStats | null>(null);
  const [lineage, setLineage] = useState<LineageRecord[]>([]);
  const [quality, setQuality] = useState<AIQuality | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [data, lineageData, qualityData] = await Promise.all([
        getBacktestStats(DEMO_USER),
        getLineage(DEMO_USER).catch(() => []),
        getAIQuality(DEMO_USER).catch(() => null),
      ]);
      setStats(data);
      setLineage(lineageData);
      setQuality(qualityData);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-24">
        <div className="w-8 h-8 border-2 rounded-full animate-spin"
          style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
      </div>
    );
  }

  if (!stats) return null;

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <div className="mb-6">
        <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>AI 回测</h1>
        <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
          追踪 AI 信号的历史准确率，验证技术分析的有效性
        </p>
      </div>

      {/* Summary cards */}
      <div className="grid grid-cols-5 gap-4 mb-6">
        {[
          { label: "AI 质量评级", value: stats.quality_grade, color: stats.quality_grade === "A" ? "var(--green)" : stats.quality_grade === "B" ? "var(--accent)" : stats.quality_grade === "C" ? "var(--amber)" : "var(--red)" },
          { label: "总信号数", value: stats.total_signals, color: "var(--text-primary)" },
          { label: "总体胜率", value: `${stats.win_rate}%`, color: stats.win_rate >= 50 ? "var(--green)" : "var(--red)" },
          { label: "5日均收益", value: `${stats.avg_return_5d > 0 ? "+" : ""}${stats.avg_return_5d}%`, color: stats.avg_return_5d >= 0 ? "var(--green)" : "var(--red)" },
          { label: "买入信号胜率", value: `${stats.buy_win_rate}%`, color: stats.buy_win_rate >= 50 ? "var(--green)" : "var(--red)" },
        ].map((s, i) => (
          <div key={i} className="card p-4 text-center">
            <p className={`font-bold ${i === 0 ? "text-3xl" : "text-2xl"}`} style={{ color: s.color }}>{s.value}</p>
            <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>{s.label}</p>
          </div>
        ))}
      </div>

      {/* Decision accuracy by signal type */}
      {stats.decision_accuracy.length > 0 && (
        <div className="card p-4 mb-6">
          <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>各信号类型准确率</h3>
          <div className="grid grid-cols-3 gap-4">
            {stats.decision_accuracy.map((d) => {
              const colors: Record<string, string> = { buy: "var(--green)", wait: "var(--amber)", avoid: "var(--red)" };
              const labels: Record<string, string> = { buy: "买入", wait: "等待", avoid: "回避" };
              return (
                <div key={d.signal} className="p-3 rounded-lg" style={{ background: "var(--bg)" }}>
                  <div className="flex items-center justify-between mb-2">
                    <span className="text-sm font-medium" style={{ color: colors[d.signal] || "var(--text-primary)" }}>
                      {labels[d.signal] || d.signal}信号
                    </span>
                    <span className="text-xs" style={{ color: "var(--text-muted)" }}>{d.total} 次</span>
                  </div>
                  <p className="text-xl font-bold" style={{ color: d.accuracy >= 50 ? "var(--green)" : "var(--red)" }}>
                    {d.accuracy}%
                  </p>
                  <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
                    5日均收益 {d.avg_return_5d > 0 ? "+" : ""}{d.avg_return_5d}%
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* AI Adaptive Quality Feedback */}
      {quality && (
        <div className="card p-4 mb-6">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>AI 自适应质量</h3>
            <div className="flex items-center gap-2">
              <span className="text-xs px-2 py-0.5 rounded-full" style={{
                background: quality.data_quality === "good" ? "#e8f5e9" : quality.data_quality === "moderate" ? "#fff8e1" : "#f3e8ff",
                color: quality.data_quality === "good" ? "#2d8a4e" : quality.data_quality === "moderate" ? "#b8860b" : "#7c3aed",
              }}>
                {quality.data_quality === "good" ? "数据充足" : quality.data_quality === "moderate" ? "数据适中" : quality.data_quality === "insufficient" ? "数据不足" : quality.data_quality === "limited" ? "数据有限" : "数据不足"}
              </span>
              <span className="text-xs" style={{ color: "var(--text-muted)" }}>
                已评估 {quality.total_evaluated} 条信号
              </span>
            </div>
          </div>

          {/* Overall accuracy */}
          {quality.overall_accuracy != null && (
            <div className="flex items-center gap-3 mb-4 p-3 rounded-lg" style={{ background: "var(--bg)" }}>
              <span className="text-sm" style={{ color: "var(--text-secondary)" }}>整体准确率</span>
              <span className="text-xl font-bold" style={{
                color: quality.overall_accuracy >= 0.55 ? "var(--green)" : quality.overall_accuracy >= 0.45 ? "var(--amber)" : "var(--red)",
              }}>
                {(quality.overall_accuracy * 100).toFixed(1)}%
              </span>
              {quality.confidence_adjustment !== 0 && (
                <span className="text-xs px-2 py-0.5 rounded-full ml-auto" style={{
                  background: quality.confidence_adjustment > 0 ? "#e8f5e9" : "#fce4ec",
                  color: quality.confidence_adjustment > 0 ? "#2d8a4e" : "#c0392b",
                }}>
                  置信度 {quality.confidence_adjustment > 0 ? "+" : ""}{quality.confidence_adjustment} 分
                </span>
              )}
            </div>
          )}

          {/* Learned weights bar */}
          <div className="mb-3">
            <p className="text-xs mb-2" style={{ color: "var(--text-muted)" }}>自适应权重分配</p>
            <div className="flex rounded-lg overflow-hidden h-7">
              <div className="flex items-center justify-center text-xs font-medium"
                style={{ width: `${quality.signal_strength_w * 100}%`, background: "#3b82f6", color: "#fff" }}>
                信号 {(quality.signal_strength_w * 100).toFixed(0)}%
              </div>
              <div className="flex items-center justify-center text-xs font-medium"
                style={{ width: `${quality.indicator_agreement_w * 100}%`, background: "#8b5cf6", color: "#fff" }}>
                指标 {(quality.indicator_agreement_w * 100).toFixed(0)}%
              </div>
              <div className="flex items-center justify-center text-xs font-medium"
                style={{ width: `${quality.urgency_w * 100}%`, background: "#06b6d4", color: "#fff" }}>
                紧急度 {(quality.urgency_w * 100).toFixed(0)}%
              </div>
            </div>
            <div className="flex justify-between mt-1">
              <span className="text-xs" style={{ color: "var(--text-muted)" }}>默认: 40% / 30% / 30%</span>
              {(quality.signal_strength_w !== 0.4 || quality.indicator_agreement_w !== 0.3) && (
                <span className="text-xs" style={{ color: "var(--accent)" }}>已自适应调整</span>
              )}
            </div>
          </div>

          {/* Per-signal accuracy breakdown */}
          {quality.signal_accuracy && Object.keys(quality.signal_accuracy).length > 0 && (
            <div>
              <p className="text-xs mb-2" style={{ color: "var(--text-muted)" }}>各信号学习效果</p>
              <div className="grid grid-cols-3 gap-3">
                {Object.entries(quality.signal_accuracy).map(([signal, data]) => {
                  const labels: Record<string, string> = { buy: "买入", wait: "等待", avoid: "回避" };
                  const colors: Record<string, string> = { buy: "var(--green)", wait: "var(--amber)", avoid: "var(--red)" };
                  return (
                    <div key={signal} className="p-2 rounded-lg" style={{ background: "var(--bg)" }}>
                      <div className="flex items-center justify-between mb-1">
                        <span className="text-xs font-medium" style={{ color: colors[signal] || "var(--text-primary)" }}>
                          {labels[signal] || signal}
                        </span>
                        <span className="text-xs" style={{ color: "var(--text-muted)" }}>{data.total} 次</span>
                      </div>
                      <p className="text-sm font-bold" style={{ color: data.accuracy >= 0.5 ? "var(--green)" : "var(--red)" }}>
                        {(data.accuracy * 100).toFixed(1)}%
                      </p>
                      <p className="text-xs" style={{ color: "var(--text-muted)" }}>
                        均收益 {data.avg_return > 0 ? "+" : ""}{data.avg_return}%
                      </p>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Signal distribution */}
      <div className="grid grid-cols-3 gap-4 mb-6">
        {[
          { label: "买入信号", count: stats.buy_signals, color: "#2d8a4e", bg: "#e8f5e9" },
          { label: "等待信号", count: stats.wait_signals, color: "#b8860b", bg: "#fff8e1" },
          { label: "回避信号", count: stats.avoid_signals, color: "#c0392b", bg: "#fce4ec" },
        ].map((s, i) => (
          <div key={i} className="card p-3 flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg flex items-center justify-center text-lg font-bold"
              style={{ background: s.bg, color: s.color }}>{s.count}</div>
            <span className="text-sm" style={{ color: "var(--text-secondary)" }}>{s.label}</span>
          </div>
        ))}
      </div>

      {/* Return metrics */}
      <div className="card p-4 mb-6">
        <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>平均收益率</h3>
        <div className="grid grid-cols-3 gap-4">
          {[
            { label: "5 个交易日", value: stats.avg_return_5d },
            { label: "10 个交易日", value: stats.avg_return_10d },
            { label: "20 个交易日", value: stats.avg_return_20d },
          ].map((r, i) => (
            <div key={i} className="text-center p-3 rounded-lg" style={{ background: "var(--bg)" }}>
              <p className="text-lg font-bold" style={{ color: r.value >= 0 ? "var(--green)" : "var(--red)" }}>
                {r.value > 0 ? "+" : ""}{r.value}%
              </p>
              <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>{r.label}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Recent signals table */}
      <div className="card overflow-hidden">
        <div className="p-4 border-b" style={{ borderColor: "var(--border)" }}>
          <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            最近信号记录 ({stats.recent_signals.length})
          </h3>
        </div>
        {stats.recent_signals.length === 0 ? (
          <div className="p-8 text-center" style={{ color: "var(--text-muted)" }}>
            <p className="text-sm">暂无信号记录</p>
            <p className="text-xs mt-1">在自选股页面扫描后，信号会自动记录到这里</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr style={{ background: "var(--bg)" }}>
                  <th className="text-left px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>股票</th>
                  <th className="text-center px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>信号</th>
                  <th className="text-center px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>评分</th>
                  <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>信号价</th>
                  <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>5日</th>
                  <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>10日</th>
                  <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>20日</th>
                  <th className="text-center px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>结果</th>
                </tr>
              </thead>
              <tbody>
                {stats.recent_signals.map((s) => {
                  const badge = SIGNAL_BADGE[s.signal] || SIGNAL_BADGE.wait;
                  return (
                    <tr key={s.id} className="border-t" style={{ borderColor: "var(--border-light, #eee)" }}>
                      <td className="px-4 py-2.5">
                        <span className="font-medium" style={{ color: "var(--text-primary)" }}>{s.stock_name || s.stock_code}</span>
                        <span className="text-xs ml-1.5" style={{ color: "var(--text-muted)" }}>{s.stock_code}</span>
                      </td>
                      <td className="px-4 py-2.5 text-center"><span className={badge.cls}>{badge.label}</span></td>
                      <td className="px-4 py-2.5 text-center" style={{ color: "var(--text-primary)" }}>{s.ai_score}</td>
                      <td className="px-4 py-2.5 text-right" style={{ color: "var(--text-secondary)" }}>
                        {s.price_at_signal?.toFixed(2) ?? "--"}
                      </td>
                      <td className="px-4 py-2.5 text-right" style={{ color: s.return_5d != null ? (s.return_5d >= 0 ? "var(--green)" : "var(--red)") : "var(--text-muted)" }}>
                        {s.return_5d != null ? `${s.return_5d > 0 ? "+" : ""}${s.return_5d}%` : "--"}
                      </td>
                      <td className="px-4 py-2.5 text-right" style={{ color: s.return_10d != null ? (s.return_10d >= 0 ? "var(--green)" : "var(--red)") : "var(--text-muted)" }}>
                        {s.return_10d != null ? `${s.return_10d > 0 ? "+" : ""}${s.return_10d}%` : "--"}
                      </td>
                      <td className="px-4 py-2.5 text-right" style={{ color: s.return_20d != null ? (s.return_20d >= 0 ? "var(--green)" : "var(--red)") : "var(--text-muted)" }}>
                        {s.return_20d != null ? `${s.return_20d > 0 ? "+" : ""}${s.return_20d}%` : "--"}
                      </td>
                      <td className="px-4 py-2.5 text-center">
                        {s.is_correct === null ? (
                          <span style={{ color: "var(--text-muted)" }}>待验证</span>
                        ) : s.is_correct ? (
                          <span style={{ color: "var(--green)" }}>&#10003;</span>
                        ) : (
                          <span style={{ color: "var(--red)" }}>&#10007;</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Decision lineage tracking */}
      <div className="card overflow-hidden mt-6">
        <div className="p-4 border-b" style={{ borderColor: "var(--border)" }}>
          <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            决策血缘追踪
          </h3>
          <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
            追踪从 AI 决策到实际交易的完整链路：决策 → 交易 → 收益
          </p>
        </div>
        {lineage.length === 0 ? (
          <div className="p-8 text-center" style={{ color: "var(--text-muted)" }}>
            <p className="text-sm">暂无决策关联交易</p>
            <p className="text-xs mt-1">当您从决策页面采纳建议并执行交易后，血缘数据会自动记录</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr style={{ background: "var(--bg)" }}>
                  <th className="text-left px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>决策来源</th>
                  <th className="text-left px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>股票</th>
                  <th className="text-center px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>交易方向</th>
                  <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>交易价格</th>
                  <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>当前价</th>
                  <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>收益率</th>
                  <th className="text-center px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>置信度</th>
                </tr>
              </thead>
              <tbody>
                {lineage.map((r, i) => {
                  const urgencyColors: Record<string, string> = {
                    urgent: "var(--red)", warn: "var(--amber)", opportunity: "var(--green)", info: "var(--accent)",
                  };
                  return (
                    <tr key={i} className="border-t" style={{ borderColor: "var(--border-light, #eee)" }}>
                      <td className="px-4 py-2.5">
                        <span className="font-medium" style={{ color: urgencyColors[r.insight_urgency] || "var(--text-primary)" }}>
                          {r.insight_title}
                        </span>
                      </td>
                      <td className="px-4 py-2.5">
                        <span className="font-medium" style={{ color: "var(--text-primary)" }}>{r.stock_name}</span>
                        <span className="text-xs ml-1.5" style={{ color: "var(--text-muted)" }}>{r.stock_code}</span>
                      </td>
                      <td className="px-4 py-2.5 text-center">
                        <span style={{ color: r.trade_type === "buy" ? "var(--green)" : "var(--red)" }}>
                          {r.trade_type === "buy" ? "买入" : "卖出"}
                        </span>
                      </td>
                      <td className="px-4 py-2.5 text-right" style={{ color: "var(--text-secondary)" }}>
                        {r.trade_price?.toFixed(2) ?? "--"}
                      </td>
                      <td className="px-4 py-2.5 text-right" style={{ color: "var(--text-secondary)" }}>
                        {r.current_price?.toFixed(2) ?? "--"}
                      </td>
                      <td className="px-4 py-2.5 text-right" style={{
                        color: r.return_pct != null ? (r.return_pct >= 0 ? "var(--green)" : "var(--red)") : "var(--text-muted)",
                      }}>
                        {r.return_pct != null ? `${r.return_pct > 0 ? "+" : ""}${r.return_pct}%` : "--"}
                      </td>
                      <td className="px-4 py-2.5 text-center" style={{ color: "var(--text-primary)" }}>
                        {r.insight_confidence != null ? `${r.insight_confidence}%` : "--"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <p className="text-xs text-center mt-8" style={{ color: "var(--text-muted)" }}>
        回测数据基于历史信号记录，过去表现不代表未来收益。
      </p>
    </div>
  );
}
