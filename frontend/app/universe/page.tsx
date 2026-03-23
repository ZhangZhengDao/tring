"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { DEMO_USER, UniverseData, getUniverse } from "@/lib/api";

function badgeColor(status: string) {
  if (status === "held") return { bg: "#eef4ff", color: "#3667c8" };
  if (status === "watched") return { bg: "#fff5e8", color: "#b8860b" };
  if (status === "case") return { bg: "#eef8ef", color: "#2d8a4e" };
  if (status === "task") return { bg: "#fdecea", color: "#c0392b" };
  return { bg: "var(--bg)", color: "var(--text-secondary)" };
}

export default function UniversePage() {
  const [data, setData] = useState<UniverseData | null>(null);
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try {
      setData(await getUniverse(DEMO_USER));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Unified Universe</h1>
          <p className="text-sm mt-1 max-w-3xl" style={{ color: "var(--text-muted)" }}>
            不再分“持仓”和“自选”两套心智模型。这里每只股票都是同一 universe 里的节点，只是状态不同，并叠加当前 case、task 和 twin 风险。
          </p>
        </div>
        <button className="btn-primary" onClick={load}>刷新</button>
      </div>

      <div className="grid sm:grid-cols-4 gap-4">
        <div className="card p-4">
          <div className="stat-label">股票总数</div>
          <div className="stat-value">{data?.summary.total_stocks || 0}</div>
        </div>
        <div className="card p-4">
          <div className="stat-label">持仓 / 观察</div>
          <div className="stat-value">{data ? `${data.summary.held_count} / ${data.summary.watched_count}` : "0 / 0"}</div>
        </div>
        <div className="card p-4">
          <div className="stat-label">开放案例</div>
          <div className="stat-value">{data?.summary.open_case_count || 0}</div>
        </div>
        <div className="card p-4">
          <div className="stat-label">组合 crowding</div>
          <div className="stat-value">{Number(data?.summary.crowding_score || 0).toFixed(1)}</div>
        </div>
      </div>

      {data?.shared_exposures?.length ? (
        <div className="card p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>共享暴露</h2>
            <span className="text-xs" style={{ color: "var(--text-muted)" }}>来自孪生图谱的聚合关系</span>
          </div>
          <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-3">
            {data.shared_exposures.slice(0, 6).map((item) => (
              <div key={`${item.entity_type}-${item.name}`} className="rounded-xl px-4 py-3" style={{ background: "var(--bg)" }}>
                <div className="text-xs" style={{ color: "var(--text-muted)" }}>{item.entity_type}</div>
                <div className="text-sm font-medium mt-1" style={{ color: "var(--text-primary)" }}>{item.name}</div>
                <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                  组合暴露 {item.total_weight.toFixed(1)}% · {item.member_count} 只股票
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {loading ? (
        <div className="flex items-center justify-center py-24">
          <div className="w-8 h-8 border-2 rounded-full animate-spin" style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
        </div>
      ) : (
        <div className="space-y-3">
          {data?.items.map((item) => {
            const relatedCaseId = item.cases[0]?.case_id;
            return (
            <div key={item.stock_code} className="card p-4">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div className="space-y-2">
                  <div className="flex items-center gap-2 flex-wrap">
                    <h2 className="text-lg font-semibold" style={{ color: "var(--text-primary)" }}>
                      {item.stock_name} <span className="text-sm font-normal" style={{ color: "var(--text-muted)" }}>{item.stock_code}</span>
                    </h2>
                    {item.statuses.map((status) => {
                      const style = badgeColor(status);
                      return (
                        <span key={status} className="text-[11px] px-2 py-1 rounded-full" style={{ background: style.bg, color: style.color }}>
                          {status}
                        </span>
                      );
                    })}
                  </div>

                  <div className="grid md:grid-cols-2 gap-2 text-sm">
                    <div style={{ color: "var(--text-secondary)" }}>
                      {item.holding
                        ? `持仓 ${item.holding.weight.toFixed(1)}% · 浮盈亏 ${item.holding.pnl_pct >= 0 ? "+" : ""}${item.holding.pnl_pct.toFixed(2)}% · ${item.holding.industry}`
                        : "当前未持有"}
                    </div>
                    <div style={{ color: "var(--text-secondary)" }}>
                      {item.watch
                        ? `观察信号 ${item.watch.signal} · AI评分 ${item.watch.ai_score}`
                        : "当前不在观察列表"}
                    </div>
                  </div>

                  {item.latest_insight ? (
                    <div className="rounded-xl px-3 py-3 text-sm" style={{ background: "var(--bg)", color: "var(--text-secondary)" }}>
                      最新洞察：{item.latest_insight.title} · {item.latest_insight.urgency} · 置信度 {item.latest_insight.confidence || 0}
                    </div>
                  ) : null}
                </div>

                <div className="grid grid-cols-2 gap-3 min-w-[280px]">
                  <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                    <div className="text-xs" style={{ color: "var(--text-muted)" }}>Criticality</div>
                    <div className="text-sm font-medium mt-1" style={{ color: "var(--text-primary)" }}>{Number(item.twin?.criticality_score || 0).toFixed(1)}</div>
                  </div>
                  <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                    <div className="text-xs" style={{ color: "var(--text-muted)" }}>Crowding</div>
                    <div className="text-sm font-medium mt-1" style={{ color: Number(item.twin?.crowding_risk || 0) > 60 ? "var(--red)" : "var(--text-primary)" }}>
                      {Number(item.twin?.crowding_risk || 0).toFixed(1)}
                    </div>
                  </div>
                  <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                    <div className="text-xs" style={{ color: "var(--text-muted)" }}>建议上限仓位</div>
                    <div className="text-sm font-medium mt-1" style={{ color: "var(--text-primary)" }}>{Number(item.twin?.size_cap_pct || 0).toFixed(1)}%</div>
                  </div>
                  <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                    <div className="text-xs" style={{ color: "var(--text-muted)" }}>Bias</div>
                    <div className="text-sm font-medium mt-1" style={{ color: "var(--text-primary)" }}>{item.twin?.signal_bias || "-"}</div>
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 mt-4">
                <Link className="btn-outline" href={relatedCaseId
                  ? `/chat?case_id=${relatedCaseId}&prompt=${encodeURIComponent(`请分析 ${item.stock_name}(${item.stock_code}) 在当前组合里的角色、共享暴露和下一步动作`)}`
                  : `/chat?prompt=${encodeURIComponent(`请分析 ${item.stock_name}(${item.stock_code}) 在当前组合里的角色、共享暴露和下一步动作`)}`}>
                  进入聊天分析
                </Link>
                <Link className="btn-outline" href="/cases">查看相关案例</Link>
                <Link className="btn-outline" href={relatedCaseId
                  ? `/chat?case_id=${relatedCaseId}&prompt=${encodeURIComponent(`根据数字孪生和当前持仓，评估 ${item.stock_name} 的合理仓位上限`)}`
                  : `/chat?prompt=${encodeURIComponent(`根据数字孪生和当前持仓，评估 ${item.stock_name} 的合理仓位上限`)}`}>
                  问合理仓位
                </Link>
              </div>
            </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
