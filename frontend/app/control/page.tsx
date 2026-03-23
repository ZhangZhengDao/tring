"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ControlConsoleData, DEMO_USER, getControlConsole, planCaseExecution } from "@/lib/api";

export default function ControlPage() {
  const [data, setData] = useState<ControlConsoleData | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyCase, setBusyCase] = useState<string | null>(null);
  const [message, setMessage] = useState("");

  async function load() {
    setLoading(true);
    try {
      setData(await getControlConsole(DEMO_USER));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handlePlan(caseId: string) {
    setBusyCase(caseId);
    setMessage("");
    try {
      const execution = await planCaseExecution(caseId, { auto_execute: false });
      setMessage(`已生成 ${execution.stock_name} 的执行单`);
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "生成执行单失败");
    } finally {
      setBusyCase(null);
    }
  }

  const marketState = data?.market_state;

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>Control Console</h1>
          <p className="text-sm mt-1 max-w-3xl" style={{ color: "var(--text-muted)" }}>
            把 chat、lineage、action 放进一个统一控制台。你可以先解释建议，再直接生成模拟执行单，并结合当前 market/twin 上下文判断优先级。
          </p>
        </div>
        <button className="btn-primary" onClick={load}>刷新</button>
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
      ) : null}

      {!loading ? <div className="grid lg:grid-cols-[1.1fr_0.9fr] gap-4">
        <div className="card p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>当前运行环境</h2>
            <span className="text-xs" style={{ color: "var(--text-muted)" }}>regime + twin</span>
          </div>
          <div className="grid grid-cols-2 gap-3 mt-4">
            <div className="rounded-xl px-4 py-3" style={{ background: "var(--bg)" }}>
              <div className="text-xs" style={{ color: "var(--text-muted)" }}>市场状态</div>
              <div className="text-lg font-semibold mt-1" style={{ color: "var(--text-primary)" }}>
                {marketState ? `${marketState.state} / ${marketState.confidence}%` : "-"}
              </div>
            </div>
            <div className="rounded-xl px-4 py-3" style={{ background: "var(--bg)" }}>
              <div className="text-xs" style={{ color: "var(--text-muted)" }}>组合 crowding</div>
              <div className="text-lg font-semibold mt-1" style={{ color: "var(--text-primary)" }}>
                {Number(data?.twin_context?.crowding_score || 0).toFixed(1)}
              </div>
            </div>
          </div>

          <div className="mt-4 space-y-2">
            {(data?.twin_context?.shared_exposures || []).slice(0, 4).map((item) => (
              <div key={`${item.entity_type}-${item.name}`} className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{item.name}</span>
                  <span className="text-xs" style={{ color: "var(--text-muted)" }}>{item.entity_type}</span>
                </div>
                <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>暴露 {Number(item.total_weight || 0).toFixed(1)}%</div>
              </div>
            ))}
          </div>
        </div>

        <div className="card p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>快捷对话入口</h2>
            <Link href="/chat" className="text-xs" style={{ color: "var(--accent)" }}>打开助手 →</Link>
          </div>
          <div className="space-y-2 mt-4">
            {(data?.chat_prompts || []).map((item) => (
              <Link
                key={`${item.case_id}-${item.label}`}
                href={`/chat?case_id=${item.case_id}&prompt=${encodeURIComponent(item.prompt)}`}
                className="block rounded-xl px-4 py-3"
                style={{ background: "var(--bg)" }}
              >
                <div className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{item.label}</div>
                <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>{item.prompt.slice(0, 72)}...</div>
              </Link>
            ))}
          </div>
        </div>
      </div> : null}

      {!loading ? <div className="grid lg:grid-cols-[1.1fr_0.9fr] gap-4">
        <div className="card p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>活跃案例</h2>
            <Link href="/cases" className="text-xs" style={{ color: "var(--accent)" }}>全部案例 →</Link>
          </div>
          <div className="space-y-3">
            {(data?.cases || []).slice(0, 6).map((item) => (
              <div key={item.case_id} className="rounded-2xl border p-4" style={{ borderColor: "var(--border)" }}>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{item.title}</div>
                    <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                      {item.primary_stock_code || "组合级"} · {item.lifecycle_stage} · 置信度 {item.confidence}
                    </div>
                  </div>
                  <button className="btn-outline" disabled={busyCase === item.case_id || !item.primary_stock_code} onClick={() => handlePlan(item.case_id)}>
                    {busyCase === item.case_id ? "生成中..." : "生成执行单"}
                  </button>
                </div>
                <div className="text-sm mt-3" style={{ color: "var(--text-secondary)" }}>{item.thesis}</div>
                <div className="flex flex-wrap items-center gap-2 mt-3">
                  <Link className="btn-outline" href={`/chat?case_id=${item.case_id}&prompt=${encodeURIComponent(`请解释决策案例《${item.title}》的依据和执行条件`)}`}>
                    解释建议
                  </Link>
                  <Link className="btn-outline" href="/lineage">看溯源</Link>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="space-y-4">
          <div className="card p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>最近动作</h2>
              <Link href="/executions" className="text-xs" style={{ color: "var(--accent)" }}>全部执行 →</Link>
            </div>
            <div className="space-y-2">
              {(data?.actions || []).slice(0, 6).map((item) => (
                <div key={item.action_run_id} className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{item.stock_name}</span>
                    <span className="text-xs" style={{ color: "var(--text-muted)" }}>{item.status}</span>
                  </div>
                  <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                    {item.requested_action} / {item.requested_quantity || 0} 股 / case {item.decision_case_id ? "已关联" : "未关联"}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="card p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>最近分析链路</h2>
              <Link href="/lineage" className="text-xs" style={{ color: "var(--accent)" }}>全部链路 →</Link>
            </div>
            <div className="space-y-2">
              {(data?.runs || []).slice(0, 5).map((item) => (
                <div key={item.run_id} className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{item.trigger}</span>
                    <span className="text-xs" style={{ color: "var(--text-muted)" }}>{item.status}</span>
                  </div>
                  <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                    {item.summary ? JSON.stringify(item.summary).slice(0, 70) : "无摘要"}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div> : null}
    </div>
  );
}
