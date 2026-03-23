"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { DEMO_USER, DecisionCaseRecord, getCases, planCaseExecution, runCaseReviews } from "@/lib/api";

function toneColor(stage: string) {
  if (stage === "closed") return { bg: "#eef8ef", color: "#2d8a4e" };
  if (stage === "executed" || stage === "reviewing") return { bg: "#eef4ff", color: "#3667c8" };
  if (stage === "adopted" || stage === "planned") return { bg: "#fff5e8", color: "#b8860b" };
  if (stage === "cancelled") return { bg: "#fdecea", color: "#c0392b" };
  return { bg: "var(--bg)", color: "var(--text-secondary)" };
}

export default function CasesPage() {
  const [items, setItems] = useState<DecisionCaseRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyCase, setBusyCase] = useState<string | null>(null);
  const [message, setMessage] = useState<string>("");

  async function load() {
    setLoading(true);
    try {
      const result = await getCases(DEMO_USER, 40);
      setItems(result.items || []);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleReviewRun() {
    await runCaseReviews(DEMO_USER);
    await load();
    setMessage("已刷新到期复盘");
  }

  async function handlePlan(caseId: string) {
    setBusyCase(caseId);
    setMessage("");
    try {
      const result = await planCaseExecution(caseId, { auto_execute: false });
      setMessage(`已为 ${result.stock_name} 生成执行单`);
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "生成执行单失败");
    } finally {
      setBusyCase(null);
    }
  }

  const openCount = items.filter((item) => item.status !== "closed" && item.status !== "cancelled").length;
  const executedCount = items.filter((item) => item.lifecycle_stage === "executed" || item.lifecycle_stage === "reviewing" || item.lifecycle_stage === "closed").length;

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Decision Cases</h1>
          <p className="text-sm mt-1 max-w-3xl" style={{ color: "var(--text-muted)" }}>
            把 insight、evidence、task、execution、twin、risk 和 review 串成一个决策对象。这里看到的是从发现到复盘的完整生命周期。
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button className="btn-outline" onClick={handleReviewRun}>跑一次复盘</button>
          <button className="btn-primary" onClick={load}>刷新</button>
        </div>
      </div>

      <div className="grid sm:grid-cols-3 gap-4">
        <div className="card p-4">
          <div className="stat-label">案例总数</div>
          <div className="stat-value">{items.length}</div>
          <div className="stat-sub">统一 thesis 对象</div>
        </div>
        <div className="card p-4">
          <div className="stat-label">活跃案例</div>
          <div className="stat-value">{openCount}</div>
          <div className="stat-sub">待执行 / 待复盘</div>
        </div>
        <div className="card p-4">
          <div className="stat-label">已进入执行/复盘</div>
          <div className="stat-value">{executedCount}</div>
          <div className="stat-sub">形成闭环的 case</div>
        </div>
      </div>

      {message ? (
        <div className="rounded-xl px-4 py-3 text-sm" style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
          {message}
        </div>
      ) : null}

      {loading ? (
        <div className="flex items-center justify-center py-24">
          <div className="w-8 h-8 border-2 rounded-full animate-spin" style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
        </div>
      ) : (
        <div className="space-y-4">
          {items.map((item) => {
            const stageStyle = toneColor(item.lifecycle_stage);
            const latestReturn = Number(item.outcome_summary.latest_return_pct || 0);
            const crowding = Number(item.twin_snapshot.crowding_risk || 0);
            const regime = String(item.regime_snapshot.state || "-");
            return (
              <div key={item.case_id} className="card p-5 space-y-4">
                <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                  <div className="space-y-2">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-[11px] px-2 py-1 rounded-full" style={{ background: stageStyle.bg, color: stageStyle.color }}>
                        {item.lifecycle_stage}
                      </span>
                      <span className="text-[11px] px-2 py-1 rounded-full" style={{ background: "var(--bg)", color: "var(--text-secondary)" }}>
                        {item.case_type}
                      </span>
                      <span className="text-[11px] px-2 py-1 rounded-full" style={{ background: "#eef4ff", color: "#3667c8" }}>
                        置信度 {item.confidence}
                      </span>
                    </div>
                    <div>
                      <h2 className="text-lg font-semibold" style={{ color: "var(--text-primary)" }}>{item.title}</h2>
                      <p className="text-sm mt-1" style={{ color: "var(--text-secondary)" }}>
                        {item.primary_stock_name || item.primary_stock_code || "组合级案例"} · 推荐动作 {item.recommendation || item.primary_action}
                      </p>
                    </div>
                    <p className="text-sm leading-7 max-w-4xl" style={{ color: "var(--text-secondary)" }}>{item.thesis}</p>
                  </div>

                  <div className="grid grid-cols-2 gap-3 min-w-[260px]">
                    <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                      <div className="text-xs" style={{ color: "var(--text-muted)" }}>Regime</div>
                      <div className="text-sm font-medium mt-1" style={{ color: "var(--text-primary)" }}>
                        {regime} / {String(item.regime_snapshot.tone || "-")}
                      </div>
                    </div>
                    <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                      <div className="text-xs" style={{ color: "var(--text-muted)" }}>Twin 风险</div>
                      <div className="text-sm font-medium mt-1" style={{ color: crowding > 60 ? "var(--red)" : "var(--text-primary)" }}>
                        {crowding.toFixed(1)}
                      </div>
                    </div>
                    <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                      <div className="text-xs" style={{ color: "var(--text-muted)" }}>风险分</div>
                      <div className="text-sm font-medium mt-1" style={{ color: "var(--text-primary)" }}>
                        {Number(item.risk_snapshot.risk_score || 0)}
                      </div>
                    </div>
                    <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                      <div className="text-xs" style={{ color: "var(--text-muted)" }}>最近复盘</div>
                      <div className="text-sm font-medium mt-1" style={{ color: latestReturn >= 0 ? "var(--green)" : "var(--red)" }}>
                        {item.latest_review ? `${latestReturn >= 0 ? "+" : ""}${latestReturn.toFixed(2)}%` : "未到期"}
                      </div>
                    </div>
                  </div>
                </div>

                <div className="grid lg:grid-cols-[1.3fr_0.7fr] gap-4">
                  <div className="rounded-2xl p-4" style={{ background: "var(--bg)" }}>
                    <div className="text-xs mb-2" style={{ color: "var(--text-muted)" }}>关键证据</div>
                    <div className="space-y-2">
                      {item.evidence_summary.slice(0, 3).map((evidence, index) => (
                        <div key={index} className="rounded-xl px-3 py-3" style={{ background: "#fff" }}>
                          <div className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
                            {String(evidence.source || "unknown")}
                          </div>
                          <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                            {JSON.stringify(evidence).slice(0, 180)}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="rounded-2xl p-4" style={{ background: "var(--bg)" }}>
                    <div className="text-xs mb-2" style={{ color: "var(--text-muted)" }}>复盘窗口</div>
                    <div className="space-y-2">
                      {item.reviews.length ? item.reviews.map((review) => (
                        <div key={review.review_id} className="rounded-xl px-3 py-3" style={{ background: "#fff" }}>
                          <div className="flex items-center justify-between">
                            <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{review.review_window}</span>
                            <span className="text-xs" style={{ color: "var(--text-muted)" }}>{review.status}</span>
                          </div>
                          <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                            {review.return_pct === null ? "待观测" : `${review.return_pct >= 0 ? "+" : ""}${review.return_pct.toFixed(2)}%`}
                          </div>
                        </div>
                      )) : (
                        <div className="text-sm" style={{ color: "var(--text-muted)" }}>尚未生成复盘窗口</div>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button className="btn-primary" disabled={busyCase === item.case_id || !item.primary_stock_code} onClick={() => handlePlan(item.case_id)}>
                    {busyCase === item.case_id ? "生成中..." : "生成执行单"}
                  </button>
                  <Link className="btn-outline" href={`/chat?case_id=${item.case_id}&prompt=${encodeURIComponent(`请解释决策案例《${item.title}》的 thesis、证据、regime 和执行建议`)}`}>
                    解释这次建议
                  </Link>
                  {item.primary_stock_code ? (
                    <Link className="btn-outline" href={`/chat?case_id=${item.case_id}&prompt=${encodeURIComponent(`基于案例《${item.title}》，为 ${item.primary_stock_code} 给出分批执行和止损方案`)}`}>
                      进入聊天推演
                    </Link>
                  ) : null}
                  <Link className="btn-outline" href="/executions">查看执行记录</Link>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
