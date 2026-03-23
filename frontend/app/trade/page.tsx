"use client";

import { useState, useEffect, useCallback, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { placeTrade, getTradeHistory, DEMO_USER, TradeRecord } from "@/lib/api";

function TradeContent() {
  const searchParams = useSearchParams();
  const [stockCode, setStockCode] = useState(searchParams.get("code") || "");
  const [tradeType, setTradeType] = useState<"buy" | "sell">("buy");
  const [shares, setShares] = useState("");
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [trades, setTrades] = useState<TradeRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [showConfirm, setShowConfirm] = useState(false);
  const [lastResult, setLastResult] = useState<{ success: boolean; trade: TradeRecord; portfolio_value: number } | null>(null);

  const loadTrades = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getTradeHistory(DEMO_USER);
      setTrades(data);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadTrades(); }, [loadTrades]);

  const handleSubmit = async () => {
    if (!stockCode.trim() || !shares) return;
    setSubmitting(true);
    setShowConfirm(false);
    try {
      const result = await placeTrade(DEMO_USER, {
        stock_code: stockCode.trim(),
        trade_type: tradeType,
        shares: parseInt(shares),
        reason,
      });
      setLastResult(result);
      setStockCode("");
      setShares("");
      setReason("");
      loadTrades();
    } catch (e: unknown) {
      alert((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="p-6 max-w-5xl mx-auto">
      <div className="mb-6">
        <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>模拟交易</h1>
        <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
          模拟下单 · 以当前市价成交 · 自动更新持仓
        </p>
      </div>

      {/* Trade form */}
      <div className="card p-5 mb-6">
        <h3 className="text-sm font-semibold mb-4" style={{ color: "var(--text-primary)" }}>下单</h3>

        {/* Buy/Sell toggle */}
        <div className="flex gap-2 mb-4">
          <button
            onClick={() => setTradeType("buy")}
            className="flex-1 py-2 rounded-lg text-sm font-medium transition-colors"
            style={{
              background: tradeType === "buy" ? "var(--green-bg)" : "var(--bg)",
              color: tradeType === "buy" ? "var(--green)" : "var(--text-muted)",
              border: tradeType === "buy" ? "2px solid var(--green)" : "1px solid var(--border)",
            }}
          >
            买入
          </button>
          <button
            onClick={() => setTradeType("sell")}
            className="flex-1 py-2 rounded-lg text-sm font-medium transition-colors"
            style={{
              background: tradeType === "sell" ? "var(--red-bg)" : "var(--bg)",
              color: tradeType === "sell" ? "var(--red)" : "var(--text-muted)",
              border: tradeType === "sell" ? "2px solid var(--red)" : "1px solid var(--border)",
            }}
          >
            卖出
          </button>
        </div>

        <div className="grid grid-cols-2 gap-4 mb-4">
          <div>
            <label className="text-xs mb-1 block" style={{ color: "var(--text-muted)" }}>股票代码</label>
            <input
              value={stockCode}
              onChange={(e) => setStockCode(e.target.value)}
              placeholder="如 300750"
              className="input-field"
            />
          </div>
          <div>
            <label className="text-xs mb-1 block" style={{ color: "var(--text-muted)" }}>数量（股）</label>
            <input
              value={shares}
              onChange={(e) => setShares(e.target.value.replace(/\D/g, ""))}
              placeholder="如 100"
              className="input-field"
              type="number"
              min="100"
              step="100"
            />
          </div>
        </div>

        <div className="mb-4">
          <label className="text-xs mb-1 block" style={{ color: "var(--text-muted)" }}>交易理由（可选）</label>
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="如：MACD金叉，技术面看多"
            className="input-field"
          />
        </div>

        <button
          onClick={() => setShowConfirm(true)}
          disabled={!stockCode.trim() || !shares || submitting}
          className="btn-primary w-full"
          style={{ opacity: !stockCode.trim() || !shares ? 0.5 : 1 }}
        >
          {submitting ? "下单中..." : `确认${tradeType === "buy" ? "买入" : "卖出"}`}
        </button>
      </div>

      {/* Last trade result */}
      {lastResult && (
        <div className="card p-4 mb-6" style={{ borderLeft: "3px solid var(--green)" }}>
          <p className="text-sm" style={{ color: "var(--green)" }}>
            &#10003; 成交：{lastResult.trade.trade_type === "buy" ? "买入" : "卖出"}
            {lastResult.trade.stock_name} {lastResult.trade.shares}股，
            成交价 ¥{lastResult.trade.price.toFixed(2)}，
            金额 ¥{lastResult.trade.amount.toFixed(2)}
          </p>
        </div>
      )}

      {/* Trade history */}
      <div className="card overflow-hidden">
        <div className="p-4 border-b" style={{ borderColor: "var(--border)" }}>
          <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>
            交易记录 ({trades.length})
          </h3>
        </div>
        {loading ? (
          <div className="flex items-center justify-center py-12">
            <div className="w-6 h-6 border-2 rounded-full animate-spin"
              style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
          </div>
        ) : trades.length === 0 ? (
          <div className="p-8 text-center" style={{ color: "var(--text-muted)" }}>
            <p className="text-sm">暂无交易记录</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr style={{ background: "var(--bg)" }}>
                  <th className="text-left px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>日期</th>
                  <th className="text-left px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>股票</th>
                  <th className="text-center px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>方向</th>
                  <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>数量</th>
                  <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>价格</th>
                  <th className="text-right px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>金额</th>
                  <th className="text-left px-4 py-2 font-medium" style={{ color: "var(--text-muted)" }}>理由</th>
                </tr>
              </thead>
              <tbody>
                {trades.map((t) => (
                  <tr key={t.trade_id} className="border-t" style={{ borderColor: "var(--border-light, #eee)" }}>
                    <td className="px-4 py-2.5 text-xs" style={{ color: "var(--text-muted)" }}>{t.trade_date}</td>
                    <td className="px-4 py-2.5">
                      <span className="font-medium" style={{ color: "var(--text-primary)" }}>{t.stock_name}</span>
                      <span className="text-xs ml-1" style={{ color: "var(--text-muted)" }}>{t.stock_code}</span>
                    </td>
                    <td className="px-4 py-2.5 text-center">
                      <span style={{ color: t.trade_type === "buy" ? "var(--red)" : "var(--green)" }}>
                        {t.trade_type === "buy" ? "买入" : "卖出"}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right" style={{ color: "var(--text-primary)" }}>{t.shares}</td>
                    <td className="px-4 py-2.5 text-right" style={{ color: "var(--text-primary)" }}>¥{t.price.toFixed(2)}</td>
                    <td className="px-4 py-2.5 text-right" style={{ color: "var(--text-primary)" }}>¥{t.amount.toFixed(2)}</td>
                    <td className="px-4 py-2.5 text-xs" style={{ color: "var(--text-muted)" }}>{t.trade_reason || "--"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Confirm modal */}
      {showConfirm && (
        <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50 p-4"
          onClick={() => setShowConfirm(false)}>
          <div className="card p-6 w-full max-w-sm" onClick={(e) => e.stopPropagation()}>
            <h2 className="text-lg font-semibold mb-4" style={{ color: "var(--text-primary)" }}>确认下单</h2>
            <div className="space-y-2 mb-4 text-sm" style={{ color: "var(--text-secondary)" }}>
              <p>方向：<span className="font-medium" style={{ color: tradeType === "buy" ? "var(--red)" : "var(--green)" }}>{tradeType === "buy" ? "买入" : "卖出"}</span></p>
              <p>股票：<span className="font-medium">{stockCode}</span></p>
              <p>数量：<span className="font-medium">{shares} 股</span></p>
              <p className="text-xs" style={{ color: "var(--text-muted)" }}>将以当前市价成交</p>
            </div>
            <div className="flex gap-3">
              <button className="btn-outline flex-1" onClick={() => setShowConfirm(false)}>取消</button>
              <button className="btn-primary flex-1" onClick={handleSubmit} disabled={submitting}>
                {submitting ? "下单中..." : "确认"}
              </button>
            </div>
          </div>
        </div>
      )}

      <p className="text-xs text-center mt-8" style={{ color: "var(--text-muted)" }}>
        模拟交易仅供学习参考，不涉及真实资金。
      </p>
    </div>
  );
}

export default function TradePage() {
  return (
    <Suspense fallback={
      <div className="flex items-center justify-center h-full">
        <div className="w-8 h-8 border-2 rounded-full animate-spin"
             style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
      </div>
    }>
      <TradeContent />
    </Suspense>
  );
}
