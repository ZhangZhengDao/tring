"use client";

import { useState, useEffect, useCallback } from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import {
  getWatchlist, addToWatchlist, removeFromWatchlist, scanWatchlist,
  DEMO_USER, WatchItem,
} from "@/lib/api";

const KLineChart = dynamic(() => import("@/components/KLineChart"), { ssr: false });

/* ── Signal configuration ── */
const SIGNAL_CFG = {
  buy:   { label: "可买入",   heldLabel: "建议加仓", badge: "badge-buy",   card: "card-buy",   scoreColor: "#2d8a4e" },
  wait:  { label: "等待时机", heldLabel: "持有观望", badge: "badge-wait",   card: "card-wait",  scoreColor: "#b8860b" },
  avoid: { label: "暂时回避", heldLabel: "建议减仓", badge: "badge-avoid",  card: "card-avoid", scoreColor: "#c0392b" },
};

const FILTERS = [
  { label: "全部", value: undefined },
  { label: "可买入", value: "buy" },
  { label: "等待时机", value: "wait" },
  { label: "暂时回避", value: "avoid" },
] as const;

/* ── Exchange helper ── */
function getExchange(code: string): string {
  if (code.startsWith("688")) return "科创板";
  if (code.startsWith("300")) return "创业板";
  if (code.startsWith("6")) return "沪主板";
  if (code.startsWith("0")) return "深主板";
  if (code.startsWith("8") || code.startsWith("4")) return "北交所";
  return "";
}

/* ── Watch Card ── */
function WatchCard({ item, onRemove, onBuyPlan, onCorrelation }: {
  item: WatchItem; onRemove: () => void;
  onBuyPlan: () => void; onCorrelation: () => void;
}) {
  const sig = SIGNAL_CFG[item.signal] || SIGNAL_CFG.wait;
  const [expanded, setExpanded] = useState(false);
  const [showChart, setShowChart] = useState(false);

  // Parse technical metrics from signal_reason for display
  const rsi = item.signal_reason?.match(/RSI[=:：]?\s*(\d+\.?\d*)/)?.[1];
  const macdSignal = item.signal_reason?.match(/(金叉|死叉|多头|空头)/)?.[1];
  const atrMatch = item.signal_reason?.match(/ATR[波动率=:：]*\s*(\d+\.?\d*)%?/)?.[1];

  return (
    <div className={`card ${sig.card} overflow-hidden`}>
      <div className="p-5">
        {/* Top: code · exchange ... price */}
        <div className="flex items-start justify-between mb-1">
          <div className="text-xs" style={{ color: "var(--text-muted)" }}>
            {item.stock_code} · {getExchange(item.stock_code)}
          </div>
          <button onClick={onRemove} className="text-xs hover:opacity-70" style={{ color: "var(--text-muted)" }}>
            移除
          </button>
        </div>

        {/* Stock name + badge */}
        <div className="flex items-center gap-2 mb-4">
          <h3 className="text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
            {item.stock_name || item.stock_code}
          </h3>
          <span className={sig.badge}>{item.is_held ? sig.heldLabel : sig.label}</span>
          {item.is_held && <span className="text-xs px-1.5 py-0.5 rounded" style={{ background: "var(--accent-light)", color: "var(--accent)" }}>已持有</span>}
        </div>

        {/* Metrics row */}
        <div className="grid grid-cols-4 gap-3 mb-4 pb-4" style={{ borderBottom: "1px solid var(--border-light, #eee)" }}>
          <div className="metric-item">
            <span className="metric-label">AI 综合评分</span>
            <span className="metric-value" style={{ color: sig.scoreColor }}>{item.ai_score ?? "--"} 分</span>
          </div>
          {rsi && (
            <div className="metric-item">
              <span className="metric-label">RSI(14)</span>
              <span className="metric-value" style={{ color: Number(rsi) > 70 ? "var(--red)" : Number(rsi) < 30 ? "var(--green)" : "var(--text-primary)" }}>{rsi}</span>
            </div>
          )}
          {macdSignal && (
            <div className="metric-item">
              <span className="metric-label">MACD</span>
              <span className="metric-value" style={{ color: macdSignal === "金叉" || macdSignal === "多头" ? "var(--green)" : "var(--red)" }}>{macdSignal}</span>
            </div>
          )}
          {atrMatch && (
            <div className="metric-item">
              <span className="metric-label">ATR波动</span>
              <span className="metric-value" style={{ color: Number(atrMatch) > 3 ? "var(--red)" : "var(--text-primary)" }}>{atrMatch}%</span>
            </div>
          )}
          {item.reference_price && (
            <div className="metric-item">
              <span className="metric-label">参考买入价</span>
              <span className="metric-value text-sm">{item.reference_price}</span>
            </div>
          )}
        </div>

        {/* AI Judgment */}
        {item.signal_reason && (
          <div className="ai-judgment mb-4">
            <span className="font-semibold" style={{ color: "var(--text-primary)" }}>AI 判断：</span>
            {item.signal_reason}
          </div>
        )}

        {/* Stop loss display */}
        {item.stop_loss && (
          <div className="flex items-center gap-4 mb-4 text-xs" style={{ color: "var(--text-secondary)" }}>
            <span>🛡️ ATR止损参考: <strong style={{ color: "var(--red)" }}>{item.stop_loss}</strong></span>
            {item.reference_price && <span>📍 Fib/VWAP参考价: <strong style={{ color: "var(--green)" }}>{item.reference_price}</strong></span>}
          </div>
        )}

        {/* Action buttons */}
        <div className="flex items-center gap-2 flex-wrap">
          {item.signal === "buy" && (
            <button className="btn-outline" onClick={onBuyPlan}>买入方案 ↗</button>
          )}
          <button className="btn-outline" onClick={() => setShowChart(!showChart)}>
            K线图 {showChart ? "▲" : "▼"}
          </button>
          <button className="btn-outline" onClick={() => setExpanded(!expanded)}>
            风险提示 {expanded ? "▲" : "▼"}
          </button>
          <button className="btn-outline" onClick={onCorrelation}>与持仓关联</button>
        </div>

        {/* Expanded risks */}
        {expanded && item.key_risks && item.key_risks.length > 0 && (
          <div className="mt-3 p-3 rounded-lg" style={{ background: "#fafaf7" }}>
            <p className="text-xs font-medium mb-2" style={{ color: "var(--text-secondary)" }}>
              主要风险 ({item.key_risks.length})
            </p>
            <ul className="space-y-1.5">
              {item.key_risks.map((r, i) => (
                <li key={i} className="text-xs flex gap-1.5" style={{ color: "var(--text-secondary)" }}>
                  <span style={{ color: "var(--red)" }}>&#8226;</span> {r}
                </li>
              ))}
            </ul>
          </div>
        )}

        {showChart && (
          <div className="mt-3">
            <KLineChart stockCode={item.stock_code} height={400} />
          </div>
        )}
      </div>
    </div>
  );
}

/* ── Main Page ── */
export default function WatchlistPage() {
  const [items, setItems] = useState<WatchItem[]>([]);
  const [filter, setFilter] = useState<string | undefined>(undefined);
  const [sortByScore, setSortByScore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [showAddModal, setShowAddModal] = useState(false);
  const [newCode, setNewCode] = useState("");
  const [adding, setAdding] = useState(false);
  const router = useRouter();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getWatchlist(DEMO_USER, filter);
      setItems(data);
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => { load(); }, [load]);

  const handleScan = async () => {
    setScanning(true);
    try {
      await scanWatchlist(DEMO_USER);
      // Poll for results
      setTimeout(() => { load(); }, 5000);
      setTimeout(() => { load(); setScanning(false); }, 15000);
    } catch {
      setScanning(false);
    }
  };

  const handleAdd = async () => {
    if (!newCode.trim()) return;
    setAdding(true);
    try {
      await addToWatchlist(DEMO_USER, newCode.trim());
      setNewCode("");
      setShowAddModal(false);
      load();
    } catch (e: unknown) {
      alert((e as Error).message);
    } finally {
      setAdding(false);
    }
  };

  const handleRemove = async (code: string) => {
    if (!confirm(`确认移除 ${code}？`)) return;
    await removeFromWatchlist(DEMO_USER, code);
    load();
  };

  const lastScan = items.find(i => i.last_scanned_at)?.last_scanned_at;
  const lastScanStr = lastScan ? new Date(lastScan).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" }) : "--:--";

  return (
    <div className="p-6 max-w-5xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-1">
        <div>
          <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>自选股分析</h1>
          <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
            AI 每日扫描 · 上次更新 {lastScanStr}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button className="btn-outline" onClick={() => setShowAddModal(true)}>+ 添加股票</button>
          <button
            className="btn-outline"
            onClick={handleScan}
            disabled={scanning}
            style={{ opacity: scanning ? 0.6 : 1 }}
          >
            {scanning ? (
              <span className="flex items-center gap-1.5">
                <span className="w-3 h-3 border-2 border-current border-t-transparent rounded-full animate-spin" />
                扫描中...
              </span>
            ) : "立即扫描 ↻"}
          </button>
        </div>
      </div>

      {/* Filter pills */}
      <div className="flex items-center gap-2 mt-5 mb-6 flex-wrap">
        {FILTERS.map(f => (
          <button
            key={f.label}
            onClick={() => setFilter(f.value)}
            className={`filter-pill ${filter === f.value ? "active" : ""}`}
          >
            {f.label} {f.value === undefined && items.length > 0 ? `(${items.length})` : ""}
          </button>
        ))}
        <button
          className={`filter-pill ml-auto ${sortByScore ? "active" : ""}`}
          onClick={() => setSortByScore(v => !v)}
        >
          按评分排序 {sortByScore ? "↓" : ""}
        </button>
      </div>

      {/* Cards */}
      {loading ? (
        <div className="flex items-center justify-center py-24">
          <div className="w-8 h-8 border-2 rounded-full animate-spin"
               style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
        </div>
      ) : items.length === 0 ? (
        <div className="text-center py-24" style={{ color: "var(--text-muted)" }}>
          <p className="text-lg mb-2">暂无自选股</p>
          <p className="text-sm">点击「+ 添加股票」开始</p>
        </div>
      ) : (
        <div className="space-y-4">
          {(sortByScore ? [...items].sort((a, b) => (b.ai_score ?? 0) - (a.ai_score ?? 0)) : items).map(item => (
            <WatchCard
              key={item.watch_id}
              item={item}
              onRemove={() => handleRemove(item.stock_code)}
              onBuyPlan={() => router.push(`/trade?code=${item.stock_code}&name=${encodeURIComponent(item.stock_name || item.stock_code)}&price=${item.reference_price || ""}&stop_loss=${item.stop_loss || ""}`)}
              onCorrelation={() => router.push(`/chat?prompt=${encodeURIComponent(`分析${item.stock_name || item.stock_code}(${item.stock_code})与我当前持仓的关联性，包括行业相关性、技术面共振、风险分散效果`)}`)}
            />
          ))}
        </div>
      )}

      {/* Add more */}
      {!loading && items.length > 0 && (
        <button
          onClick={() => setShowAddModal(true)}
          className="w-full mt-6 py-4 rounded-xl text-sm font-medium transition-colors"
          style={{
            border: "2px dashed var(--border)",
            color: "var(--text-muted)",
            background: "transparent",
            cursor: "pointer",
          }}
        >
          + 添加更多股票到自选列表
        </button>
      )}

      {/* Disclaimer */}
      <p className="text-xs text-center mt-8" style={{ color: "var(--text-muted)" }}>
        以上内容由 AI 生成，仅供参考，不构成投资建议。投资有风险，入市须谨慎。
      </p>

      {/* Add Stock Modal */}
      {showAddModal && (
        <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50 p-4"
             onClick={() => setShowAddModal(false)}>
          <div className="card p-6 w-full max-w-sm" onClick={e => e.stopPropagation()}>
            <h2 className="text-lg font-semibold mb-4" style={{ color: "var(--text-primary)" }}>添加股票</h2>
            <input
              value={newCode}
              onChange={e => setNewCode(e.target.value)}
              onKeyDown={e => e.key === "Enter" && handleAdd()}
              placeholder="输入股票代码，如 300750"
              className="input-field mb-4"
              autoFocus
            />
            <div className="flex gap-3">
              <button className="btn-outline flex-1" onClick={() => setShowAddModal(false)}>取消</button>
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
