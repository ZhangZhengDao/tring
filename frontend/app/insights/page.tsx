"use client";

import { useState, useEffect, useCallback } from "react";
import {
  getInsights, scanInsights, clearInsights, markRead, markAdopted,
  DEMO_USER, Insight, DecisionOption,
} from "@/lib/api";
import { useRouter } from "next/navigation";

/* ── Urgency config ── */
const URGENCY_CFG: Record<string, { label: string; color: string; bg: string; border: string; icon: string }> = {
  urgent:      { label: "需立即决策", color: "var(--red)",   bg: "var(--red-bg)",   border: "var(--red)",   icon: "!!" },
  warn:        { label: "风险预警",   color: "var(--amber)",  bg: "var(--amber-bg)", border: "var(--amber)", icon: "!" },
  opportunity: { label: "投资机会",   color: "var(--green)",  bg: "var(--green-bg)", border: "var(--green)", icon: "+" },
  info:        { label: "分析建议",   color: "var(--blue)",   bg: "#eef4ff",         border: "var(--blue)",  icon: "i" },
};

/* Action type icons */
const ACTION_ICONS: Record<string, string> = {
  reduce: "\u2193",  // ↓
  sell: "\u2716",     // ✖
  buy: "\u2191",      // ↑
  add: "\u2191",      // ↑
  diversify: "\u2194",// ↔
  hedge: "\u26E8",    // ⛨
  rebalance: "\u21C4",// ⇄
  rebalance_smart: "\u2728",
  monitor: "\u23F1",  // ⏱
  stoploss: "\u26A0", // ⚠
};

/* ── Decision Card ── */
function DecisionCard({
  insight,
  onExecute,
  onDismiss,
}: {
  insight: Insight;
  onExecute: (prompt: string, insightId: string) => void;
  onDismiss: () => void;
}) {
  const cfg = URGENCY_CFG[insight.urgency] || URGENCY_CFG.info;
  const [selectedOption, setSelectedOption] = useState<number | null>(null);
  const [dismissed, setDismissed] = useState(insight.is_adopted === false);
  const [adopted, setAdopted] = useState(insight.is_adopted === true);
  const options = (insight.actions || []) as DecisionOption[];

  const handleRead = async () => {
    if (!insight.is_read) {
      try { await markRead(insight.insight_id); } catch { /* insight may have been deleted */ }
    }
  };

  const handleExecute = async (opt: DecisionOption, idx: number) => {
    setSelectedOption(idx);
    try { await markAdopted(insight.insight_id, true, opt.label); } catch { /* insight may have been deleted */ }
    setAdopted(true);
    onExecute(opt.prompt, insight.insight_id);
  };

  const handleDismiss = async () => {
    try { await markAdopted(insight.insight_id, false); } catch { /* insight may have been deleted */ }
    setDismissed(true);
    onDismiss();
  };

  if (dismissed) return null;

  return (
    <div
      className="card overflow-hidden"
      style={{ borderLeft: `4px solid ${cfg.border}`, opacity: adopted ? 0.7 : 1 }}
      onClick={handleRead}
    >
      <div className="p-5">
        {/* Header */}
        <div className="flex items-start justify-between mb-3">
          <div className="flex items-center gap-2">
            <span
              className="w-7 h-7 rounded-lg flex items-center justify-center text-xs font-bold"
              style={{ background: cfg.bg, color: cfg.color }}
            >
              {cfg.icon}
            </span>
            <span className="text-xs font-medium px-2.5 py-1 rounded-full"
                  style={{ color: cfg.color, background: cfg.bg }}>
              {cfg.label}
            </span>
            {insight.related_stock && (
              <span className="text-xs font-mono px-2 py-0.5 rounded"
                    style={{ background: "var(--bg)", color: "var(--text-secondary)" }}>
                {insight.related_stock}
              </span>
            )}
            {insight.confidence != null && (
              <span className="text-xs px-2 py-0.5 rounded-full font-medium"
                    style={{
                      background: insight.confidence >= 75 ? "var(--green-bg)" : insight.confidence >= 50 ? "var(--amber-bg)" : "var(--bg)",
                      color: insight.confidence >= 75 ? "var(--green)" : insight.confidence >= 50 ? "var(--amber)" : "var(--text-muted)",
                    }}>
                置信度 {insight.confidence}%
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {insight.triggered_at && (
              <span className="text-xs" style={{ color: "var(--text-muted)" }}>
                {new Date(insight.triggered_at.endsWith("Z") || insight.triggered_at.includes("+") ? insight.triggered_at : insight.triggered_at + "Z").toLocaleString("zh-CN", {
                  month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit",
                })}
              </span>
            )}
            {!adopted && (
              <button
                onClick={(e) => { e.stopPropagation(); handleDismiss(); }}
                className="text-xs px-2 py-0.5 rounded hover:bg-gray-100 transition-colors"
                style={{ color: "var(--text-muted)" }}
              >
                忽略
              </button>
            )}
          </div>
        </div>

        {/* Title + Body */}
        <h3 className="text-base font-semibold mb-2" style={{ color: "var(--text-primary)" }}>
          {insight.title}
        </h3>
        <p className="text-sm leading-relaxed mb-4" style={{ color: "var(--text-secondary)" }}>
          {insight.body}
        </p>

        {/* Decision Options */}
        {options.length > 0 && (
          <div className="space-y-2">
            <p className="text-xs font-medium mb-2" style={{ color: "var(--text-muted)" }}>
              {adopted ? "已选择方案：" : "请选择行动方案："}
            </p>
            {options.map((opt, i) => {
              const isSelected = selectedOption === i;
              const actionIcon = ACTION_ICONS[opt.action || "monitor"] || "\u2192";

              return (
                <div
                  key={i}
                  className="rounded-xl overflow-hidden transition-all"
                  style={{
                    border: isSelected
                      ? `2px solid ${cfg.border}`
                      : "1px solid var(--border)",
                    background: isSelected ? cfg.bg : "var(--bg-card)",
                  }}
                >
                  <button
                    className="w-full text-left p-3.5 transition-colors"
                    style={{
                      cursor: adopted && !isSelected ? "default" : "pointer",
                      opacity: adopted && !isSelected ? 0.5 : 1,
                    }}
                    onClick={(e) => {
                      e.stopPropagation();
                      if (!adopted) handleExecute(opt, i);
                    }}
                    disabled={adopted}
                  >
                    <div className="flex items-start gap-3">
                      {/* Option icon */}
                      <span
                        className="w-8 h-8 rounded-lg flex items-center justify-center text-sm flex-shrink-0 mt-0.5"
                        style={{
                          background: isSelected ? cfg.border : "var(--bg)",
                          color: isSelected ? "white" : "var(--text-secondary)",
                        }}
                      >
                        {isSelected ? "\u2713" : actionIcon}
                      </span>

                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
                            {opt.label}
                          </span>
                          {isSelected && (
                            <span className="text-xs px-2 py-0.5 rounded-full"
                                  style={{ background: cfg.border, color: "white" }}>
                              已选择
                            </span>
                          )}
                        </div>
                        {/* Impact projection */}
                        {opt.impact && (
                          <p className="text-xs mt-1 leading-relaxed" style={{ color: "var(--text-muted)" }}>
                            预估影响：{opt.impact}
                          </p>
                        )}
                      </div>

                      {/* Arrow */}
                      {!adopted && (
                        <span className="text-sm flex-shrink-0 mt-1" style={{ color: "var(--text-muted)" }}>
                          &rarr;
                        </span>
                      )}
                    </div>
                  </button>
                </div>
              );
            })}
          </div>
        )}

        {/* Adopted state */}
        {adopted && (
          <div className="mt-3 p-3 rounded-lg" style={{ background: "var(--green-bg)" }}>
            <p className="text-xs font-medium" style={{ color: "var(--green)" }}>
              &#10003; {insight.adopted_option || options[selectedOption ?? 0]?.label
                ? `已选择「${insight.adopted_option || options[selectedOption ?? 0]?.label}」`
                : "已采纳此建议"}
            </p>
            {insight.ai_response ? (
              <p className="text-xs mt-2 leading-relaxed whitespace-pre-wrap" style={{ color: "var(--text-secondary)" }}>
                {insight.ai_response}
              </p>
            ) : selectedOption !== null ? (
              <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
                已跳转 AI 助手生成详细方案，稍后返回可查看记录
              </p>
            ) : null}
          </div>
        )}
      </div>
    </div>
  );
}

/* ── Main Page ── */
export default function InsightsPage() {
  const [insights, setInsights] = useState<Insight[]>([]);
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [filter, setFilter] = useState<string>("all");
  const router = useRouter();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getInsights(DEMO_USER);
      setInsights(data);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Refresh when tab becomes visible (returning from chat)
  useEffect(() => {
    const onFocus = () => { load(); };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [load]);

  const handleScan = async () => {
    setScanning(true);
    try {
      await scanInsights(DEMO_USER);
      // Poll for results
      setTimeout(() => load(), 5000);
      setTimeout(() => { load(); setScanning(false); }, 15000);
    } catch (e) {
      console.error(e);
      setScanning(false);
    }
  };

  const handleExecute = (prompt: string, insightId: string) => {
    router.push(`/chat?prompt=${encodeURIComponent(prompt)}&insight_id=${insightId}`);
  };

  const handleClear = async () => {
    await clearInsights(DEMO_USER);
    load();
  };

  // Exclude dismissed insights (is_adopted === false) from counts and display
  const activeInsights = insights.filter(i => i.is_adopted !== false);
  const filtered = filter === "all" ? activeInsights : activeInsights.filter(i => i.urgency === filter);
  const urgentCount = activeInsights.filter(i => i.urgency === "urgent" && i.is_adopted === null).length;
  const counts = {
    urgent: activeInsights.filter(i => i.urgency === "urgent").length,
    warn: activeInsights.filter(i => i.urgency === "warn").length,
    opportunity: activeInsights.filter(i => i.urgency === "opportunity").length,
    info: activeInsights.filter(i => i.urgency === "info").length,
  };

  return (
    <div className="p-6 max-w-4xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-2">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>
              决策中心
            </h1>
            {urgentCount > 0 && (
              <span className="text-xs text-white px-2.5 py-1 rounded-full animate-pulse"
                    style={{ background: "var(--red)" }}>
                {urgentCount} 项需立即决策
              </span>
            )}
          </div>
          <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
            AI 主动分析你的持仓风险和机会，每个问题给出可执行的决策选项
          </p>
        </div>
        <div className="flex items-center gap-2">
          {insights.length > 0 && (
            <button onClick={handleClear} className="btn-outline text-xs"
                    style={{ color: "var(--text-muted)" }}>
              清除已读
            </button>
          )}
          <button
            onClick={handleScan}
            disabled={scanning}
            className="btn-primary"
            style={{ opacity: scanning ? 0.7 : 1 }}
          >
            {scanning ? (
              <span className="flex items-center gap-1.5">
                <span className="w-3 h-3 border-2 border-white border-t-transparent rounded-full animate-spin" />
                分析中...
              </span>
            ) : (
              "立即分析 ↻"
            )}
          </button>
        </div>
      </div>

      {/* Stats summary */}
      {insights.length > 0 && (
        <div className="grid grid-cols-4 gap-3 mt-4 mb-5">
          {[
            { key: "urgent", label: "紧急决策", count: counts.urgent, color: "var(--red)", bg: "var(--red-bg)" },
            { key: "warn", label: "风险预警", count: counts.warn, color: "var(--amber)", bg: "var(--amber-bg)" },
            { key: "opportunity", label: "投资机会", count: counts.opportunity, color: "var(--green)", bg: "var(--green-bg)" },
            { key: "info", label: "分析建议", count: counts.info, color: "var(--blue)", bg: "#eef4ff" },
          ].map(s => (
            <button
              key={s.key}
              onClick={() => setFilter(filter === s.key ? "all" : s.key)}
              className="card p-3 text-center transition-all"
              style={{
                borderColor: filter === s.key ? s.color : "var(--border)",
                borderWidth: filter === s.key ? 2 : 1,
                background: filter === s.key ? s.bg : "var(--bg-card)",
              }}
            >
              <p className="text-2xl font-bold" style={{ color: s.count > 0 ? s.color : "var(--text-muted)" }}>
                {s.count}
              </p>
              <p className="text-xs mt-0.5" style={{ color: "var(--text-secondary)" }}>{s.label}</p>
            </button>
          ))}
        </div>
      )}

      {/* Filter pills */}
      <div className="flex gap-2 mb-5">
        {[
          { key: "all", label: `全部 (${activeInsights.length})` },
          { key: "urgent", label: "紧急决策" },
          { key: "warn", label: "风险预警" },
          { key: "opportunity", label: "投资机会" },
          { key: "info", label: "分析建议" },
        ].map(f => (
          <button key={f.key} onClick={() => setFilter(f.key)}
            className={`filter-pill ${filter === f.key ? "active" : ""}`}>
            {f.label}
          </button>
        ))}
      </div>

      {/* Decision Cards */}
      {loading ? (
        <div className="flex items-center justify-center py-24">
          <div className="w-8 h-8 border-2 rounded-full animate-spin"
               style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
        </div>
      ) : filtered.length === 0 ? (
        <div className="text-center py-20">
          <div className="w-20 h-20 rounded-2xl flex items-center justify-center mx-auto mb-4"
               style={{ background: "var(--accent-light)" }}>
            <span className="text-3xl" style={{ color: "var(--accent)" }}>AI</span>
          </div>
          <h2 className="text-lg font-semibold mb-2" style={{ color: "var(--text-primary)" }}>
            暂无待决策事项
          </h2>
          <p className="text-sm mb-6" style={{ color: "var(--text-muted)" }}>
            点击「立即分析」让 AI 扫描你的持仓和自选股，发现需要你决策的问题
          </p>
          <button onClick={handleScan} disabled={scanning} className="btn-primary text-sm">
            {scanning ? "分析中..." : "开始 AI 分析"}
          </button>
        </div>
      ) : (
        <div className="space-y-4">
          {filtered.map(insight => (
            <DecisionCard
              key={insight.insight_id}
              insight={insight}
              onExecute={handleExecute}
              onDismiss={() => {}}
            />
          ))}
        </div>
      )}

      {/* Disclaimer */}
      <p className="text-xs text-center mt-8" style={{ color: "var(--text-muted)" }}>
        以上决策建议由 AI 生成，仅供参考，不构成投资建议。投资有风险，入市须谨慎。
      </p>
    </div>
  );
}
