"use client";

import { useState, useEffect, useCallback } from "react";
import {
  getTasks, getTaskSummary, executeTask, deleteTask, updateTask,
  DEMO_USER, DecisionTask, TaskSummary,
} from "@/lib/api";
import { useRouter } from "next/navigation";

const STATUS_CFG: Record<string, { label: string; color: string; bg: string }> = {
  pending:   { label: "监控中",   color: "var(--blue)",  bg: "#eef4ff" },
  triggered: { label: "已触发",   color: "var(--red)",   bg: "var(--red-bg)" },
  executed:  { label: "已执行",   color: "var(--green)", bg: "var(--green-bg)" },
  expired:   { label: "已过期",   color: "var(--text-muted)", bg: "var(--bg)" },
  cancelled: { label: "已取消",   color: "var(--text-muted)", bg: "var(--bg)" },
};

const ACTION_LABELS: Record<string, string> = {
  reduce: "减仓", sell: "卖出", buy: "买入", add: "加仓",
  stoploss: "止损", monitor: "监控", diversify: "分散", rebalance: "调仓",
};

const CONDITION_LABELS: Record<string, string> = {
  price_above: "价格突破", price_below: "价格跌破",
  pnl_reach: "盈亏达到", weight_exceed: "仓位超过",
};
const TRADABLE_ACTIONS = new Set(["buy", "add", "sell", "reduce", "stoploss"]);

function TaskCard({
  task,
  nowTs,
  onExecute,
  onCancel,
  onDelete,
}: {
  task: DecisionTask;
  nowTs: number;
  onExecute: (t: DecisionTask) => void;
  onCancel: (t: DecisionTask) => void;
  onDelete: (t: DecisionTask) => void;
}) {
  const cfg = STATUS_CFG[task.status] || STATUS_CFG.pending;
  const router = useRouter();
  const tradable = TRADABLE_ACTIONS.has(task.action_type);

  const daysLeft = task.expires_at
    ? Math.max(0, Math.ceil((new Date(task.expires_at.endsWith("Z") || task.expires_at.includes("+") ? task.expires_at : task.expires_at + "Z").getTime() - nowTs) / 86400000))
    : null;

  return (
    <div
      className="card overflow-hidden transition-all"
      style={{
        borderLeft: `4px solid ${cfg.color}`,
        opacity: task.status === "expired" || task.status === "cancelled" ? 0.6 : 1,
      }}
    >
      <div className="p-5">
        {/* Header */}
        <div className="flex items-start justify-between mb-3">
          <div className="flex items-center gap-2 flex-wrap">
            <span
              className="text-xs font-medium px-2.5 py-1 rounded-full"
              style={{ color: cfg.color, background: cfg.bg }}
            >
              {cfg.label}
            </span>
            <span
              className="text-xs font-medium px-2 py-0.5 rounded"
              style={{ background: "var(--accent-light)", color: "var(--accent)" }}
            >
              {ACTION_LABELS[task.action_type] || task.action_type}
            </span>
            <span
              className="text-xs font-mono px-2 py-0.5 rounded"
              style={{ background: "var(--bg)", color: "var(--text-secondary)" }}
            >
              {task.stock_name ? `${task.stock_name}(${task.stock_code})` : task.stock_code}
            </span>
          </div>
          <div className="flex items-center gap-2 flex-shrink-0">
            {daysLeft !== null && task.status === "pending" && (
              <span className="text-xs" style={{ color: daysLeft <= 3 ? "var(--red)" : "var(--text-muted)" }}>
                {daysLeft > 0 ? `${daysLeft}天后过期` : "即将过期"}
              </span>
            )}
          </div>
        </div>

        {/* Adopted label */}
        {task.adopted_label && (
          <h3 className="text-sm font-semibold mb-2" style={{ color: "var(--text-primary)" }}>
            {task.adopted_label}
          </h3>
        )}

        {/* Condition */}
        <div
          className="flex items-center gap-3 p-3 rounded-lg mb-3"
          style={{ background: "var(--bg)" }}
        >
          <div className="flex-1">
            <p className="text-xs font-medium mb-1" style={{ color: "var(--text-muted)" }}>
              {CONDITION_LABELS[task.condition_type] || task.condition_type}
            </p>
            <p className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
              {task.condition_description}
            </p>
          </div>
          <div className="text-right">
            <p className="text-xs" style={{ color: "var(--text-muted)" }}>创建时价格</p>
            <p className="text-sm font-mono font-medium" style={{ color: "var(--text-primary)" }}>
              {task.price_at_creation ? `¥${task.price_at_creation.toFixed(2)}` : "-"}
            </p>
          </div>
        </div>

        {/* Note */}
        {task.note && (
          <p className="text-xs mb-3" style={{ color: "var(--text-muted)" }}>
            备注：{task.note}
          </p>
        )}

        {/* Triggered info */}
        {task.status === "triggered" && (
          <div className="p-3 rounded-lg mb-3" style={{ background: "var(--red-bg)" }}>
            <p className="text-xs font-semibold" style={{ color: "var(--red)" }}>
              条件已满足！
              {task.triggered_at && (
                <span className="font-normal ml-2">
                  触发于 {new Date(task.triggered_at.endsWith("Z") || task.triggered_at.includes("+") ? task.triggered_at : task.triggered_at + "Z").toLocaleString("zh-CN", {
                    month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit",
                  })}
                </span>
              )}
            </p>
          </div>
        )}

        {/* Actions */}
        <div className="flex items-center gap-2 mt-2">
          {task.status === "triggered" && (
            <button
              onClick={() => onExecute(task)}
              className="btn-primary text-xs"
            >
              {tradable ? "生成执行单" : "标记完成"}
            </button>
          )}
          {task.status === "triggered" && (
            <button
              onClick={() => router.push(`/chat?prompt=${encodeURIComponent(`帮我执行${task.stock_name || task.stock_code}的${ACTION_LABELS[task.action_type] || task.action_type}操作`)}`)}
              className="btn-outline text-xs"
            >
              咨询 AI
            </button>
          )}
          {task.status === "pending" && (
            <button
              onClick={() => onCancel(task)}
              className="btn-outline text-xs"
              style={{ color: "var(--text-muted)" }}
            >
              取消监控
            </button>
          )}
          {(task.status === "executed" || task.status === "expired" || task.status === "cancelled") && (
            <button
              onClick={() => onDelete(task)}
              className="btn-outline text-xs"
              style={{ color: "var(--text-muted)" }}
            >
              删除
            </button>
          )}
          <span className="flex-1" />
          <span className="text-xs" style={{ color: "var(--text-muted)" }}>
            {task.created_at && new Date(task.created_at.endsWith("Z") || task.created_at.includes("+") ? task.created_at : task.created_at + "Z").toLocaleString("zh-CN", {
              month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit",
            })}
          </span>
        </div>
      </div>
    </div>
  );
}

export default function TasksPage() {
  const [tasks, setTasks] = useState<DecisionTask[]>([]);
  const [summary, setSummary] = useState<TaskSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<string>("all");
  const [nowTs, setNowTs] = useState(() => Date.now());
  const router = useRouter();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [taskList, taskSummary] = await Promise.all([
        getTasks(DEMO_USER),
        getTaskSummary(DEMO_USER),
      ]);
      setTasks(taskList);
      setSummary(taskSummary);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    const timer = window.setInterval(() => setNowTs(Date.now()), 60_000);
    return () => window.clearInterval(timer);
  }, []);

  const handleExecute = async (task: DecisionTask) => {
    const result = await executeTask(task.task_id);
    if (result.mode === "execution_planned" || result.mode === "existing_execution") {
      router.push("/executions");
      return;
    }
    load();
  };

  const handleCancel = async (task: DecisionTask) => {
    await updateTask(task.task_id, { status: "cancelled" });
    load();
  };

  const handleDelete = async (task: DecisionTask) => {
    await deleteTask(task.task_id);
    load();
  };

  const filtered = filter === "all"
    ? tasks
    : tasks.filter(t => t.status === filter);

  const triggeredCount = tasks.filter(t => t.status === "triggered").length;

  return (
    <div className="p-6 max-w-4xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-2">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>
              决策任务
            </h1>
            {triggeredCount > 0 && (
              <span className="text-xs text-white px-2.5 py-1 rounded-full animate-pulse"
                    style={{ background: "var(--red)" }}>
                {triggeredCount} 项已触发
              </span>
            )}
          </div>
          <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
            采纳决策后自动生成监控任务，条件满足时提醒你执行
          </p>
        </div>
      </div>

      {/* Summary cards */}
      {summary && summary.total > 0 && (
        <div className="grid grid-cols-4 gap-3 mt-4 mb-5">
          {[
            { key: "pending", label: "监控中", count: summary.pending, color: "var(--blue)", bg: "#eef4ff" },
            { key: "triggered", label: "已触发", count: summary.triggered, color: "var(--red)", bg: "var(--red-bg)" },
            { key: "executed", label: "已执行", count: summary.executed, color: "var(--green)", bg: "var(--green-bg)" },
            { key: "expired", label: "已过期", count: summary.expired, color: "var(--text-muted)", bg: "var(--bg)" },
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
          { key: "all", label: `全部 (${tasks.length})` },
          { key: "pending", label: "监控中" },
          { key: "triggered", label: "已触发" },
          { key: "executed", label: "已执行" },
        ].map(f => (
          <button key={f.key} onClick={() => setFilter(f.key)}
            className={`filter-pill ${filter === f.key ? "active" : ""}`}>
            {f.label}
          </button>
        ))}
      </div>

      {/* Task list */}
      {loading ? (
        <div className="flex items-center justify-center py-24">
          <div className="w-8 h-8 border-2 rounded-full animate-spin"
               style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
        </div>
      ) : filtered.length === 0 ? (
        <div className="text-center py-20">
          <div className="w-20 h-20 rounded-2xl flex items-center justify-center mx-auto mb-4"
               style={{ background: "#eef4ff" }}>
            <svg className="w-10 h-10" fill="none" stroke="var(--blue)" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
                d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" />
            </svg>
          </div>
          <h2 className="text-lg font-semibold mb-2" style={{ color: "var(--text-primary)" }}>
            暂无决策任务
          </h2>
          <p className="text-sm mb-6" style={{ color: "var(--text-muted)" }}>
            在决策中心采纳建议后，系统会自动生成监控任务
          </p>
          <button
            onClick={() => router.push("/insights")}
            className="btn-primary text-sm"
          >
            前往决策中心
          </button>
        </div>
      ) : (
        <div className="space-y-4">
          {filtered.map(task => (
            <TaskCard
              key={task.task_id}
              task={task}
              nowTs={nowTs}
              onExecute={handleExecute}
              onCancel={handleCancel}
              onDelete={handleDelete}
            />
          ))}
        </div>
      )}

      <p className="text-xs text-center mt-8" style={{ color: "var(--text-muted)" }}>
        任务条件每 30 秒自动检查一次（WebSocket 连接时），每 10 分钟定时检查（交易时段）
      </p>
    </div>
  );
}
