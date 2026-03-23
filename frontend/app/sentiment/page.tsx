"use client";

import { useState } from "react";
import { getSentiment, type SentimentSummary } from "@/lib/api";

export default function SentimentPage() {
  const [code, setCode] = useState("");
  const [data, setData] = useState<SentimentSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSearch = async () => {
    if (!code.trim()) return;
    setLoading(true);
    setError("");
    try {
      const result = await getSentiment(code.trim());
      setData(result);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "查询失败");
    } finally {
      setLoading(false);
    }
  };

  const scoreColor = (score: number) => score > 0.15 ? "#22c55e" : score < -0.15 ? "#ef4444" : "#f59e0b";
  const labelText: Record<string, string> = { positive: "利好", negative: "利空", neutral: "中性" };

  return (
    <div className="p-6 space-y-6 max-w-5xl mx-auto">
      <h1 className="text-2xl font-bold" style={{ color: "var(--text-primary)" }}>新闻情绪分析</h1>

      {/* Search bar */}
      <div className="flex gap-3">
        <input
          className="flex-1 px-4 py-2.5 rounded-lg border text-sm"
          style={{ background: "var(--card)", borderColor: "var(--border)", color: "var(--text-primary)" }}
          placeholder="输入股票代码，如 600519"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && handleSearch()}
        />
        <button
          className="px-5 py-2.5 rounded-lg text-white text-sm font-medium"
          style={{ background: "var(--accent)" }}
          onClick={handleSearch}
          disabled={loading}
        >
          {loading ? "分析中..." : "分析情绪"}
        </button>
      </div>

      {error && <p className="text-sm text-red-500">{error}</p>}

      {data && (
        <div className="space-y-4">
          {/* Summary card */}
          <div className="rounded-xl p-5 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-semibold" style={{ color: "var(--text-primary)" }}>
                {data.stock_code} 情绪概览
              </h2>
              <span className="text-xs" style={{ color: "var(--text-muted)" }}>{data.count} 条新闻</span>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              <div className="text-center">
                <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>综合情绪</p>
                <p className="text-2xl font-bold" style={{ color: scoreColor(data.avg_score) }}>
                  {labelText[data.label] || data.label}
                </p>
              </div>
              <div className="text-center">
                <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>平均分值</p>
                <p className="text-2xl font-bold" style={{ color: scoreColor(data.avg_score) }}>
                  {data.avg_score > 0 ? "+" : ""}{data.avg_score.toFixed(3)}
                </p>
              </div>
              <div className="text-center">
                <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>利好 / 利空</p>
                <p className="text-lg font-bold">
                  <span style={{ color: "#22c55e" }}>{data.positive_count}</span>
                  <span style={{ color: "var(--text-muted)" }}> / </span>
                  <span style={{ color: "#ef4444" }}>{data.negative_count}</span>
                </p>
              </div>
              <div className="text-center">
                <p className="text-xs mb-1" style={{ color: "var(--text-muted)" }}>中性</p>
                <p className="text-lg font-bold" style={{ color: "#f59e0b" }}>{data.neutral_count}</p>
              </div>
            </div>

            {/* Sentiment bar */}
            {data.count > 0 && (
              <div className="mt-4 flex rounded-full overflow-hidden h-3">
                <div style={{ width: `${(data.positive_count / data.count) * 100}%`, background: "#22c55e" }} />
                <div style={{ width: `${(data.neutral_count / data.count) * 100}%`, background: "#f59e0b" }} />
                <div style={{ width: `${(data.negative_count / data.count) * 100}%`, background: "#ef4444" }} />
              </div>
            )}
          </div>

          {/* News list */}
          <div className="rounded-xl p-5 border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
            <h2 className="font-semibold mb-3" style={{ color: "var(--text-primary)" }}>新闻详情</h2>
            <div className="space-y-2">
              {data.items.map((item, idx) => (
                <div key={idx} className="flex items-start gap-3 py-2.5 px-3 rounded-lg"
                     style={{ background: "var(--bg)" }}>
                  <span className="inline-flex items-center justify-center w-10 h-6 rounded text-xs font-bold flex-shrink-0"
                        style={{ background: scoreColor(item.score) + "20", color: scoreColor(item.score) }}>
                    {item.score > 0 ? "+" : ""}{item.score.toFixed(1)}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="text-sm" style={{ color: "var(--text-primary)" }}>{item.title}</p>
                    <div className="flex items-center gap-2 mt-1">
                      {item.source && (
                        <span className="text-xs" style={{ color: "var(--text-muted)" }}>{item.source}</span>
                      )}
                      {item.time && (
                        <span className="text-xs" style={{ color: "var(--text-muted)" }}>{item.time}</span>
                      )}
                    </div>
                  </div>
                  <span className="text-xs px-2 py-0.5 rounded-full flex-shrink-0"
                        style={{ background: scoreColor(item.score) + "20", color: scoreColor(item.score) }}>
                    {labelText[item.label] || item.label}
                  </span>
                </div>
              ))}
              {data.items.length === 0 && (
                <p className="text-sm text-center py-4" style={{ color: "var(--text-muted)" }}>暂无新闻数据</p>
              )}
            </div>
          </div>
        </div>
      )}

      {!data && !loading && (
        <div className="text-center py-16" style={{ color: "var(--text-muted)" }}>
          <p className="text-lg mb-2">输入股票代码查看新闻情绪分析</p>
          <p className="text-sm">支持 A 股代码（如 600519、000858）</p>
        </div>
      )}
    </div>
  );
}
