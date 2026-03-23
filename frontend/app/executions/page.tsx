"use client";

import { useEffect, useState } from "react";
import {
  DEMO_USER,
  getExecutions,
  updateExecution,
  type TradeExecution,
} from "@/lib/api";

export default function ExecutionsPage() {
  const [executions, setExecutions] = useState<TradeExecution[]>([]);
  const [loading, setLoading] = useState(true);

  const load = () => {
    getExecutions(DEMO_USER)
      .then(setExecutions)
      .catch(() => setExecutions([]))
      .finally(() => setLoading(false));
  };

  useEffect(load, []);

  const handleStatus = async (id: string, status: string) => {
    try {
      await updateExecution(id, status);
      load();
    } catch (e) {
      console.error(e);
    }
  };

  const actionLabel: Record<string, string> = { buy: "买入", sell: "卖出", hold: "持有" };
  const statusLabel: Record<string, string> = { pending: "待执行", executed: "已执行", cancelled: "已取消" };
  const statusColor: Record<string, string> = { pending: "#f59e0b", executed: "#22c55e", cancelled: "#6b7280" };

  // Summary stats
  const totalPnl = executions.filter((e) => e.status === "executed").reduce((sum, e) => sum + (e.pnl || 0), 0);
  const executed = executions.filter((e) => e.status === "executed").length;
  const pending = executions.filter((e) => e.status === "pending").length;

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2" style={{ borderColor: "var(--accent)" }} />
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6 max-w-6xl mx-auto">
      <h1 className="text-2xl font-bold" style={{ color: "var(--text-primary)" }}>交易记录</h1>

      {/* Summary cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="rounded-xl p-4 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
          <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>总交易数</p>
          <p className="text-xl font-bold" style={{ color: "var(--text-primary)" }}>{executions.length}</p>
        </div>
        <div className="rounded-xl p-4 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
          <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>已执行</p>
          <p className="text-xl font-bold" style={{ color: "#22c55e" }}>{executed}</p>
        </div>
        <div className="rounded-xl p-4 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
          <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>待执行</p>
          <p className="text-xl font-bold" style={{ color: "#f59e0b" }}>{pending}</p>
        </div>
        <div className="rounded-xl p-4 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
          <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>总盈亏</p>
          <p className="text-xl font-bold" style={{ color: totalPnl >= 0 ? "#22c55e" : "#ef4444" }}>
            {totalPnl >= 0 ? "+" : ""}¥{totalPnl.toFixed(2)}
          </p>
        </div>
      </div>

      {/* Execution list */}
      <div className="rounded-xl border overflow-hidden" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
        {executions.length > 0 ? (
          <table className="w-full">
            <thead>
              <tr style={{ background: "var(--bg)" }}>
                {["股票", "来源", "操作", "数量", "价格", "当前价", "盈亏", "状态", "时间", ""].map((h) => (
                  <th key={h} className="text-xs font-medium text-left px-4 py-3" style={{ color: "var(--text-muted)" }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {executions.map((e) => (
                <tr key={e.execution_id} className="border-t" style={{ borderColor: "var(--border)" }}>
                  <td className="px-4 py-3">
                    <div className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
                      {e.stock_name || e.stock_code}
                    </div>
                    <div className="text-xs" style={{ color: "var(--text-muted)" }}>{e.stock_code}</div>
                  </td>
                  <td className="px-4 py-3 text-xs" style={{ color: "var(--text-secondary)" }}>
                    {e.action_run?.source_type === "task" ? "任务触发" : e.action_run?.source_type === "simtrade" ? "手动下单" : "执行中心"}
                  </td>
                  <td className="px-4 py-3">
                    <span className="text-xs font-medium px-2 py-0.5 rounded"
                          style={{ color: e.action === "buy" ? "#22c55e" : "#ef4444", background: (e.action === "buy" ? "#22c55e" : "#ef4444") + "15" }}>
                      {actionLabel[e.action] || e.action}
                    </span>
                    {e.requested_action !== e.action && (
                      <div className="text-[11px] mt-1" style={{ color: "var(--text-muted)" }}>
                        原始动作: {e.requested_action}
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3 text-sm" style={{ color: "var(--text-secondary)" }}>{e.quantity || "-"}</td>
                  <td className="px-4 py-3 text-sm" style={{ color: "var(--text-secondary)" }}>¥{e.price?.toFixed(2) || "-"}</td>
                  <td className="px-4 py-3 text-sm" style={{ color: "var(--text-secondary)" }}>¥{e.current_price?.toFixed(2) || "-"}</td>
                  <td className="px-4 py-3 text-sm font-medium" style={{ color: (e.pnl_pct || 0) >= 0 ? "#22c55e" : "#ef4444" }}>
                    {e.pnl_pct ? `${e.pnl_pct >= 0 ? "+" : ""}${e.pnl_pct.toFixed(2)}%` : "-"}
                  </td>
                  <td className="px-4 py-3">
                    <span className="text-xs font-medium" style={{ color: statusColor[e.status] || "#6b7280" }}>
                      {statusLabel[e.status] || e.status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-xs" style={{ color: "var(--text-muted)" }}>
                    {e.created_at ? new Date(e.created_at).toLocaleDateString("zh-CN") : ""}
                  </td>
                  <td className="px-4 py-3">
                    {e.status === "pending" && (
                      <div className="flex gap-1">
                        <button onClick={() => handleStatus(e.execution_id, "executed")}
                                className="text-xs px-2 py-1 rounded" style={{ color: "#22c55e", background: "#22c55e15" }}>
                          确认
                        </button>
                        <button onClick={() => handleStatus(e.execution_id, "cancelled")}
                                className="text-xs px-2 py-1 rounded" style={{ color: "#6b7280", background: "#6b728015" }}>
                          取消
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <div className="text-center py-12" style={{ color: "var(--text-muted)" }}>
            <p className="text-lg mb-2">暂无交易记录</p>
            <p className="text-sm">从决策中心采纳建议后，可在此跟踪执行状态和盈亏</p>
          </div>
        )}
      </div>

      {executions.some((e) => e.action_run) && (
        <div className="rounded-xl border p-4" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
          <h2 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>最近执行说明</h2>
          <div className="space-y-3">
            {executions.slice(0, 3).map((e) => {
              const run = e.action_run;
              if (!run) return null;
              const warnings = Array.isArray(run.validation?.warnings) ? run.validation.warnings as string[] : [];
              const applied = run.applied_changes || {};
              return (
                <div key={run.action_run_id} className="rounded-lg p-3" style={{ background: "var(--bg)" }}>
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
                      {run.stock_name} · {run.requested_action}
                    </span>
                    <span className="text-xs" style={{ color: "var(--text-muted)" }}>{run.status}</span>
                  </div>
                  <div className="text-xs" style={{ color: "var(--text-secondary)" }}>
                    计划数量 {run.requested_quantity || 0} 股，参考价 ¥{run.reference_price || run.requested_price || 0}
                  </div>
                  {warnings.length > 0 && (
                    <div className="text-xs mt-1" style={{ color: "#b45309" }}>
                      注意: {warnings.join("；")}
                    </div>
                  )}
                  {typeof applied.trade_amount === "number" && (
                    <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                      实际成交额 ¥{Number(applied.trade_amount).toFixed(2)}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
