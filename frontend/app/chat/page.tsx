"use client";

import Link from "next/link";
import { useState, useEffect, useRef, useCallback, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import {
  DEMO_USER,
  DecisionCaseRecord,
  TradeExecution,
  getCaseDetail,
  getMemory,
  planCaseExecution,
  saveInsightResponse,
  UserMemory,
} from "@/lib/api";
import ReactMarkdown from "react-markdown";

const API_BASE = "";

interface Message {
  role: "user" | "assistant";
  content: string;
}

const QUICK_PROMPTS = [
  "帮我分析持仓股的均线和MACD走势",
  "哪只持仓股RSI超买需要减仓？",
  "帮我找技术面适合建仓的股票",
  "我的持仓有没有MACD死叉预警？",
];

function MessageBubble({ msg }: { msg: Message }) {
  const isUser = msg.role === "user";
  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"} mb-4`}>
      {!isUser && (
        <div className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold text-white mr-2 flex-shrink-0 mt-0.5"
             style={{ background: "var(--accent)" }}>
          AI
        </div>
      )}
      <div
        className={`max-w-[80%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${isUser ? "whitespace-pre-wrap" : "ai-markdown"}`}
        style={isUser
          ? { background: "var(--accent)", color: "white", borderBottomRightRadius: 4 }
          : { background: "var(--bg)", color: "var(--text-primary)", borderBottomLeftRadius: 4, border: "1px solid var(--border)" }
        }
      >
        {isUser ? msg.content : <ReactMarkdown>{msg.content}</ReactMarkdown>}
      </div>
    </div>
  );
}

function MemoryPanel({ memory, onClose }: { memory: UserMemory; onClose: () => void }) {
  return (
    <div className="absolute right-4 top-16 w-72 z-20 rounded-xl shadow-lg p-4"
         style={{ background: "var(--card)", border: "1px solid var(--border)" }}>
      <div className="flex items-center justify-between mb-3">
        <span className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>操作记忆</span>
        <button onClick={onClose} className="text-xs" style={{ color: "var(--text-muted)" }}>关闭</button>
      </div>

      <div className="space-y-3 text-xs" style={{ color: "var(--text-secondary)" }}>
        <div>
          <p className="font-medium mb-1" style={{ color: "var(--text-primary)" }}>AI 归纳的偏好</p>
          <p>{memory.preference_summary || "对话后自动归纳"}</p>
        </div>

        {memory.key_facts.length > 0 && (
          <div>
            <p className="font-medium mb-1" style={{ color: "var(--text-primary)" }}>已知事实</p>
            <ul className="space-y-1">
              {memory.key_facts.slice(-5).map((f, i) => (
                <li key={i} className="flex gap-1"><span>•</span><span>{f}</span></li>
              ))}
            </ul>
          </div>
        )}

        {memory.recent_summaries.length > 0 && (
          <div>
            <p className="font-medium mb-1" style={{ color: "var(--text-primary)" }}>近期对话</p>
            <ul className="space-y-1">
              {memory.recent_summaries.slice(-3).map((s, i) => (
                <li key={i}><span style={{ color: "var(--text-muted)" }}>{s.date}</span> {s.summary}</li>
              ))}
            </ul>
          </div>
        )}

        {memory.playbook_patterns && memory.playbook_patterns.length > 0 && (
          <div>
            <p className="font-medium mb-1" style={{ color: "var(--text-primary)" }}>已学习到的复盘</p>
            <ul className="space-y-1">
              {memory.playbook_patterns.slice(-3).map((item, i) => (
                <li key={`${item.case_id}-${item.review_window}-${i}`}>
                  <span style={{ color: "var(--text-muted)" }}>{item.review_window}</span> {item.title} · {item.verdict} · {item.return_pct >= 0 ? "+" : ""}{item.return_pct.toFixed(2)}%
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="pt-2" style={{ borderTop: "1px solid var(--border)" }}>
          <div className="flex justify-between">
            <span>决策记录</span>
            <span>{memory.adopted_count} / {memory.decision_count} 条采纳</span>
          </div>
          <div className="flex justify-between mt-1">
            <span>推断风险偏好</span>
            <span style={{ color: "var(--accent)" }}>{
              memory.inferred_risk === "conservative" ? "保守" :
              memory.inferred_risk === "aggressive" ? "激进" : "均衡"
            }</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function CaseContextPanel({
  caseItem,
  busyAction,
  actionMessage,
  onPrompt,
  onPlan,
}: {
  caseItem: DecisionCaseRecord;
  busyAction: "plan" | "execute" | null;
  actionMessage: string;
  onPrompt: (prompt: string) => void;
  onPlan: (autoExecute: boolean) => void;
}) {
  const crowding = Number(caseItem.twin_snapshot?.crowding_risk || 0);
  const riskScore = Number(caseItem.risk_snapshot?.risk_score || 0);
  const sizeCap = Number(caseItem.twin_snapshot?.size_cap_pct || caseItem.risk_snapshot?.suggested_position_cap || 0);
  const regime = `${String(caseItem.regime_snapshot?.state || "-")} / ${String(caseItem.regime_snapshot?.tone || "-")}`;
  const stockLabel = caseItem.primary_stock_name || caseItem.primary_stock_code || "组合级案例";

  return (
    <div className="rounded-2xl p-4 mb-5" style={{ background: "var(--card)", border: "1px solid var(--border)" }}>
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="space-y-2">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-[11px] px-2 py-1 rounded-full" style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
              当前案例
            </span>
            <span className="text-[11px] px-2 py-1 rounded-full" style={{ background: "var(--bg)", color: "var(--text-secondary)" }}>
              {caseItem.lifecycle_stage} / {caseItem.status}
            </span>
            <span className="text-[11px] px-2 py-1 rounded-full" style={{ background: "#eef4ff", color: "#3667c8" }}>
              置信度 {caseItem.confidence}
            </span>
          </div>
          <div>
            <div className="text-lg font-semibold" style={{ color: "var(--text-primary)" }}>{caseItem.title}</div>
            <div className="text-sm mt-1" style={{ color: "var(--text-secondary)" }}>
              {stockLabel} · 推荐动作 {caseItem.recommendation || caseItem.primary_action}
            </div>
          </div>
          <div className="text-sm leading-7" style={{ color: "var(--text-secondary)" }}>
            {caseItem.thesis}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 min-w-[260px]">
          <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
            <div className="text-xs" style={{ color: "var(--text-muted)" }}>Regime</div>
            <div className="text-sm font-medium mt-1" style={{ color: "var(--text-primary)" }}>{regime}</div>
          </div>
          <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
            <div className="text-xs" style={{ color: "var(--text-muted)" }}>Twin crowding</div>
            <div className="text-sm font-medium mt-1" style={{ color: crowding > 60 ? "var(--red)" : "var(--text-primary)" }}>
              {crowding.toFixed(1)}
            </div>
          </div>
          <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
            <div className="text-xs" style={{ color: "var(--text-muted)" }}>风险分</div>
            <div className="text-sm font-medium mt-1" style={{ color: "var(--text-primary)" }}>{riskScore}</div>
          </div>
          <div className="rounded-xl px-3 py-3" style={{ background: "var(--bg)" }}>
            <div className="text-xs" style={{ color: "var(--text-muted)" }}>建议仓位上限</div>
            <div className="text-sm font-medium mt-1" style={{ color: "var(--text-primary)" }}>{sizeCap.toFixed(1)}%</div>
          </div>
        </div>
      </div>

      {actionMessage ? (
        <div className="rounded-xl px-3 py-3 mt-4 text-sm" style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
          {actionMessage}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-2 mt-4">
        <button className="btn-outline" onClick={() => onPrompt(`请解释决策案例《${caseItem.title}》的 thesis、关键证据、regime、twin 和执行条件`)}>
          解释案例
        </button>
        <button className="btn-outline" onClick={() => onPrompt(`基于案例《${caseItem.title}》，给出分批执行、止损和观察条件`)}>
          推演执行
        </button>
        <button className="btn-primary" disabled={busyAction !== null || !caseItem.primary_stock_code} onClick={() => onPlan(false)}>
          {busyAction === "plan" ? "生成中..." : "生成执行单"}
        </button>
        <button className="btn-outline" disabled={busyAction !== null || !caseItem.primary_stock_code} onClick={() => onPlan(true)}>
          {busyAction === "execute" ? "执行中..." : "直接模拟执行"}
        </button>
        <Link className="btn-outline" href="/cases">全部案例</Link>
        <Link className="btn-outline" href="/lineage">看溯源</Link>
      </div>

      {caseItem.action_options.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2 mt-3">
          {caseItem.action_options.slice(0, 3).map((option, index) => (
            <button
              key={`${option.label}-${index}`}
              className="filter-pill text-xs"
              onClick={() => onPrompt(`请评估案例《${caseItem.title}》里的动作「${option.label}」是否应该现在执行，并说明风险、仓位和触发条件`)}
            >
              {option.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function ChatPageInner() {
  const searchParams = useSearchParams();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [convId, setConvId] = useState<string | null>(null);
  const [hasMemory, setHasMemory] = useState(false);
  const [memory, setMemory] = useState<UserMemory | null>(null);
  const [showMemory, setShowMemory] = useState(false);
  const [caseItem, setCaseItem] = useState<DecisionCaseRecord | null>(null);
  const [caseLoading, setCaseLoading] = useState(false);
  const [caseActionBusy, setCaseActionBusy] = useState<"plan" | "execute" | null>(null);
  const [caseActionMessage, setCaseActionMessage] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const routeSeedRef = useRef("");
  const activeCaseId = searchParams.get("case_id");
  const promptParam = searchParams.get("prompt") || "";
  const insightIdParam = searchParams.get("insight_id");

  const scrollToBottom = () => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); };
  useEffect(() => { scrollToBottom(); }, [messages]);

  // Load memory on mount
  useEffect(() => {
    getMemory(DEMO_USER).then(m => {
      setMemory(m);
      setHasMemory(m.has_memory);
    }).catch(() => {});
  }, []);

  const insightIdRef = useRef<string | null>(null);

  useEffect(() => {
    const seed = `${activeCaseId || ""}|${insightIdParam || ""}|${promptParam}`;
    if (routeSeedRef.current === seed) return;
    routeSeedRef.current = seed;
    insightIdRef.current = insightIdParam || null;
    setMessages([]);
    setConvId(null);
    setCaseActionMessage("");
    setInput(promptParam || "");
  }, [activeCaseId, insightIdParam, promptParam]);

  useEffect(() => {
    let cancelled = false;

    if (!activeCaseId) {
      setCaseItem(null);
      setCaseLoading(false);
      return;
    }

    setCaseLoading(true);
    getCaseDetail(activeCaseId)
      .then((item) => {
        if (cancelled) return;
        setCaseItem(item);
        if (!promptParam) {
          setInput(`请解释决策案例《${item.title}》的 thesis、证据、regime 和执行建议`);
        }
      })
      .catch(() => {
        if (cancelled) return;
        setCaseItem(null);
        setCaseActionMessage("案例上下文加载失败");
      })
      .finally(() => {
        if (!cancelled) setCaseLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeCaseId, promptParam]);

  const appendAssistantMessage = useCallback((content: string) => {
    setMessages((prev) => [...prev, { role: "assistant", content }]);
  }, []);

  const sendMessage = useCallback(async (text: string) => {
    if (!text.trim() || streaming) return;
    const userMsg: Message = { role: "user", content: text };
    const newMessages = [...messages, userMsg];
    setMessages(newMessages);
    setInput("");
    setStreaming(true);

    const assistantMsg: Message = { role: "assistant", content: "" };
    setMessages(prev => [...prev, assistantMsg]);

    try {
      const response = await fetch(`${API_BASE}/api/chat/${DEMO_USER}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: newMessages, conv_id: convId, case_id: activeCaseId || undefined }),
      });

      if (!response.ok) throw new Error("API error");
      if (!response.body) throw new Error("No response body");

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let fullText = "";
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          try {
            const data = JSON.parse(line.slice(6));
            if (data.has_memory !== undefined) setHasMemory(data.has_memory);
            if (data.text) {
              fullText += data.text;
              setMessages(prev => {
                const updated = [...prev];
                updated[updated.length - 1] = { role: "assistant", content: fullText };
                return updated;
              });
            }
            if (data.conv_id && !convId) setConvId(data.conv_id);
            if (data.error) throw new Error(data.error);
          } catch (err) {
            if (err instanceof Error && err.message !== line.slice(6)) throw err;
          }
        }
      }

      // Save AI response back to insight if this chat was triggered from a decision
      if (insightIdRef.current && fullText) {
        saveInsightResponse(insightIdRef.current, fullText).catch(() => {});
        insightIdRef.current = null; // Only save for the first response
      }

      // Refresh memory after conversation
      getMemory(DEMO_USER).then(m => { setMemory(m); setHasMemory(m.has_memory); }).catch(() => {});
    } catch (e: unknown) {
      setMessages(prev => {
        const updated = [...prev];
        updated[updated.length - 1] = {
          role: "assistant",
          content: `抱歉，出现错误：${(e as Error).message}。请检查 API 连接。`,
        };
        return updated;
      });
    } finally {
      setStreaming(false);
      textareaRef.current?.focus();
    }
  }, [messages, streaming, convId, activeCaseId]);

  const handleCasePrompt = useCallback((prompt: string) => {
    setInput(prompt);
    void sendMessage(prompt);
  }, [sendMessage]);

  const handleCasePlan = useCallback(async (autoExecute: boolean) => {
    if (!activeCaseId || !caseItem?.primary_stock_code) return;
    setCaseActionBusy(autoExecute ? "execute" : "plan");
    setCaseActionMessage("");
    try {
      const result: TradeExecution = await planCaseExecution(activeCaseId, { auto_execute: autoExecute });
      const freshCase = await getCaseDetail(activeCaseId);
      setCaseItem(freshCase);
      const modeLabel = autoExecute ? "已完成模拟执行" : "已生成执行单";
      setCaseActionMessage(`${modeLabel}：${result.stock_name} ${result.requested_action} ${result.quantity} 股 @ ${result.price}`);
      appendAssistantMessage(
        `${modeLabel}：${result.stock_name} ${result.requested_action} ${result.quantity} 股，参考价 ${result.price}。` +
        `${autoExecute ? "本次案例已进入执行/复盘阶段。" : "你可以继续问我为什么是这个数量，或让我继续推演后续动作。"}`
      );
    } catch (error) {
      setCaseActionMessage(error instanceof Error ? error.message : "案例动作执行失败");
    } finally {
      setCaseActionBusy(null);
    }
  }, [activeCaseId, appendAssistantMessage, caseItem?.primary_stock_code]);

  const quickPrompts = caseItem ? [
    `请解释案例《${caseItem.title}》的核心 thesis 和证据`,
    `结合 twin 和 regime，评估现在执行 ${caseItem.primary_action} 是否合适`,
    `为 ${caseItem.primary_stock_name || caseItem.primary_stock_code || "该案例"} 设计分批执行和止损方案`,
    `如果案例《${caseItem.title}》失效，最先会出现什么信号？`,
  ] : QUICK_PROMPTS;

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(input); }
  };

  return (
    <div className="flex flex-col h-full max-w-3xl mx-auto relative">
      {/* Header */}
      <div className="p-6 flex items-center justify-between" style={{ borderBottom: "1px solid var(--border)" }}>
        <div>
          <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>
            {caseItem ? "AI Case Assistant" : "AI 技术分析助手"}
          </h1>
          <p className="text-xs mt-1" style={{ color: "var(--text-muted)" }}>
            {caseItem ? `围绕案例《${caseItem.title}》解释证据、推演执行，并直接下发动作` : "基于技术指标分析你的持仓，给出操作建议"}
          </p>
        </div>
        {/* Memory indicator */}
        <button
          onClick={() => setShowMemory(v => !v)}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs transition-all"
          style={{
            background: hasMemory ? "var(--accent-light)" : "var(--bg-secondary)",
            color: hasMemory ? "var(--accent)" : "var(--text-muted)",
            border: `1px solid ${hasMemory ? "var(--accent)" : "var(--border)"}`,
          }}
          title="操作记忆"
        >
          <span>{hasMemory ? "●" : "○"}</span>
          <span>{hasMemory ? "记忆已激活" : "无记忆"}</span>
        </button>
      </div>

      {/* Memory panel */}
      {showMemory && memory && (
        <MemoryPanel memory={memory} onClose={() => setShowMemory(false)} />
      )}

      {/* Messages */}
      <div className="flex-1 overflow-auto p-6">
        {caseLoading ? (
          <div className="rounded-2xl px-4 py-4 mb-5 flex items-center gap-3" style={{ background: "var(--bg)", border: "1px solid var(--border)" }}>
            <div className="w-5 h-5 border-2 rounded-full animate-spin" style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
            <span className="text-sm" style={{ color: "var(--text-secondary)" }}>正在加载案例上下文...</span>
          </div>
        ) : null}

        {caseItem ? (
          <CaseContextPanel
            caseItem={caseItem}
            busyAction={caseActionBusy}
            actionMessage={caseActionMessage}
            onPrompt={handleCasePrompt}
            onPlan={handleCasePlan}
          />
        ) : null}

        {messages.length === 0 && (
          <div className="text-center py-8">
            <div className="w-16 h-16 rounded-full flex items-center justify-center mx-auto mb-4"
                 style={{ background: "var(--accent-light)" }}>
              <span className="text-2xl font-bold" style={{ color: "var(--accent)" }}>AI</span>
            </div>
            <h2 className="text-lg font-semibold mb-2" style={{ color: "var(--text-primary)" }}>你好，我是 StockMind 技术分析 AI</h2>
            <p className="text-sm mb-2 max-w-md mx-auto" style={{ color: "var(--text-muted)" }}>
              我已加载你的持仓数据。{caseItem ? "当前还带着一个具体 decision case。" : hasMemory ? "我还记得我们之前的对话。" : "我们开始第一次对话吧。"}
            </p>
            {hasMemory && memory?.preference_summary && (
              <p className="text-xs mb-6 max-w-sm mx-auto px-3 py-2 rounded-lg"
                 style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
                记忆摘要：{memory.preference_summary}
              </p>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 max-w-lg mx-auto">
              {quickPrompts.map((prompt, i) => (
                <button key={i} onClick={() => sendMessage(prompt)} className="btn-outline text-sm text-left px-4 py-3">
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg, i) => <MessageBubble key={i} msg={msg} />)}

        {streaming && messages[messages.length - 1]?.content === "" && (
          <div className="flex justify-start mb-4">
            <div className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold text-white mr-2 flex-shrink-0"
                 style={{ background: "var(--accent)" }}>AI</div>
            <div className="rounded-2xl px-4 py-3" style={{ background: "var(--bg)", border: "1px solid var(--border)" }}>
              <div className="flex gap-1">
                {[0, 1, 2].map(i => (
                  <div key={i} className="w-1.5 h-1.5 rounded-full animate-bounce" style={{ background: "var(--text-muted)", animationDelay: `${i * 150}ms` }} />
                ))}
              </div>
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="p-4" style={{ borderTop: "1px solid var(--border)" }}>
        {messages.length > 0 && (
          <div className="flex gap-2 mb-3 overflow-x-auto pb-1">
            {quickPrompts.map((p, i) => (
              <button key={i} onClick={() => sendMessage(p)} disabled={streaming}
                className="filter-pill text-xs whitespace-nowrap flex-shrink-0 disabled:opacity-50">
                {p}
              </button>
            ))}
          </div>
        )}
        <div className="flex gap-3 items-end">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={caseItem ? "围绕当前案例继续追问，或让我直接推演执行..." : "问我技术面分析问题... (Enter 发送)"}
            rows={2}
            className="input-field flex-1 resize-none"
            style={{ minHeight: 48 }}
          />
          <button onClick={() => sendMessage(input)} disabled={!input.trim() || streaming}
            className="btn-primary px-4 py-3 disabled:opacity-40">
            {streaming ? (
              <div className="w-5 h-5 border-2 border-white border-t-transparent rounded-full animate-spin" />
            ) : (
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8" />
              </svg>
            )}
          </button>
        </div>
        <p className="text-xs text-center mt-2" style={{ color: "var(--text-muted)" }}>
          以上内容由 AI 生成，仅供参考，不构成投资建议。
        </p>
      </div>
    </div>
  );
}

export default function ChatPage() {
  return (
    <Suspense fallback={<div className="flex items-center justify-center h-full">
      <div className="w-8 h-8 border-2 rounded-full animate-spin" style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
    </div>}>
      <ChatPageInner />
    </Suspense>
  );
}
