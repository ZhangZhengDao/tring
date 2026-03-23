"use client";

import { useCallback, useEffect, useState } from "react";
import {
  DEMO_USER,
  getDigitalTwin,
  getTwinStockImpact,
  refreshDigitalTwin,
  TwinEdgeRecord,
  TwinGraph,
  TwinNodeRecord,
  TwinStockImpact,
} from "@/lib/api";

const ENTITY_LABELS: Record<string, string> = {
  portfolio: "组合",
  stock: "股票",
  case: "案例",
  task: "任务",
  insight: "洞察",
  sector: "行业",
  theme: "主题",
  index: "指数",
  macro: "宏观",
  market: "市场",
};

const RELATION_LABELS: Record<string, string> = {
  holds: "持有",
  watches: "观察",
  monitors: "监控",
  targets: "作用于",
  advises: "建议",
  alerts: "提醒",
  belongs_to: "归属",
  exposed_to: "暴露于",
  peer_of: "同行",
  prices: "受市场定价",
  context_for: "环境上下文",
  tracks: "跟踪",
  focuses_on: "聚焦",
};

function SummaryCard({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="bg-white rounded-2xl border p-4" style={{ borderColor: "var(--border)" }}>
      <div className="text-xs" style={{ color: "var(--text-muted)" }}>{label}</div>
      <div className="text-2xl font-semibold mt-2" style={{ color: "var(--text-primary)" }}>{value}</div>
      <div className="text-xs mt-2" style={{ color: "var(--text-secondary)" }}>{hint}</div>
    </div>
  );
}

function formatPct(value: number | null | undefined) {
  return `${Number(value || 0).toFixed(1)}%`;
}

function ImpactRelations({
  title,
  edges,
  neighborMap,
}: {
  title: string;
  edges: TwinEdgeRecord[];
  neighborMap: Record<string, TwinNodeRecord>;
}) {
  if (!edges.length) return null;
  return (
    <div className="bg-white rounded-2xl border p-4" style={{ borderColor: "var(--border)" }}>
      <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>{title}</h3>
      <div className="space-y-2">
        {edges.slice(0, 8).map((edge, index) => {
          const otherKey = title === "上游触发" ? edge.source_key : edge.target_key;
          const other = neighborMap[otherKey];
          return (
            <div key={`${edge.source_key}-${edge.target_key}-${index}`} className="rounded-xl px-3 py-2" style={{ background: "var(--bg)" }}>
              <div className="flex items-center justify-between gap-3">
                <span className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
                  {other?.name || otherKey}
                </span>
                <span className="text-[11px] px-2 py-0.5 rounded-full" style={{ background: "#eef4ff", color: "#3667c8" }}>
                  {RELATION_LABELS[edge.relation_type] || edge.relation_type}
                </span>
              </div>
              <div className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
                权重 {edge.weight.toFixed(2)}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function TwinPage() {
  const [graph, setGraph] = useState<TwinGraph | null>(null);
  const [impact, setImpact] = useState<TwinStockImpact | null>(null);
  const [selectedStock, setSelectedStock] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const loadImpact = useCallback(async (stockCode: string) => {
    try {
      const result = await getTwinStockImpact(DEMO_USER, stockCode);
      setImpact(result);
    } catch (e) {
      console.error(e);
      setImpact(null);
    }
  }, []);

  const loadGraph = useCallback(async (forceRefresh: boolean = false) => {
    if (forceRefresh) {
      setRefreshing(true);
    } else {
      setLoading(true);
    }

    try {
      const result = forceRefresh
        ? await refreshDigitalTwin(DEMO_USER)
        : await getDigitalTwin(DEMO_USER);
      setGraph(result);

      const defaultStock = selectedStock
        || result.summary.focus_stocks[0]?.stock_code
        || result.nodes.find((node) => node.entity_type === "stock" && Number(node.metrics.portfolio_weight || 0) > 0)?.entity_key.split(":")[1]
        || null;

      if (defaultStock) {
        setSelectedStock(defaultStock);
        await loadImpact(defaultStock);
      } else {
        setImpact(null);
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [loadImpact, selectedStock]);

  useEffect(() => {
    loadGraph(false);
  }, [loadGraph]);

  useEffect(() => {
    if (!selectedStock) return;
    loadImpact(selectedStock);
  }, [loadImpact, selectedStock]);

  if (loading && !graph) {
    return (
      <div className="flex items-center justify-center py-24">
        <div className="w-8 h-8 border-2 rounded-full animate-spin"
          style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }} />
      </div>
    );
  }

  const summary = graph?.summary;
  const marketState = summary?.market_state || null;
  const marketLabel = String(marketState?.state || "sideways");
  const marketLabelMap: Record<string, string> = { bull: "牛市", bear: "熊市", sideways: "震荡市" };
  const neighborMap: Record<string, TwinNodeRecord> = {};
  for (const node of impact?.neighbors || []) {
    neighborMap[node.entity_key] = node;
  }

  const incomingTaskEdges = (impact?.incoming || []).filter((edge) => edge.relation_type === "targets");
  const incomingInsightEdges = (impact?.incoming || []).filter((edge) => edge.relation_type === "advises");
  const outgoingThemeEdges = (impact?.outgoing || []).filter((edge) => edge.relation_type === "belongs_to");
  const outgoingMacroEdges = (impact?.outgoing || []).filter((edge) => edge.relation_type === "exposed_to");

  return (
    <div className="p-6 max-w-6xl mx-auto space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold" style={{ color: "var(--text-primary)" }}>数字孪生</h1>
          <p className="text-sm mt-1 max-w-2xl" style={{ color: "var(--text-muted)" }}>
            把持仓、自选、任务、洞察和行业/宏观暴露连成一张用户 operational graph，用来看重点股票、共享风险和动作影响半径。
          </p>
        </div>
        <button
          onClick={() => loadGraph(true)}
          disabled={refreshing}
          className="px-4 py-2 rounded-xl text-sm font-medium"
          style={{ background: "var(--accent)", color: "#fff", opacity: refreshing ? 0.7 : 1 }}
        >
          {refreshing ? "刷新中..." : "刷新图谱"}
        </button>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <SummaryCard label="节点数" value={String(summary?.node_count || 0)} hint="组合、股票、任务、行业、宏观因子等实体" />
        <SummaryCard label="连边数" value={String(summary?.edge_count || 0)} hint="持有、观察、归属、暴露、建议等关系" />
        <SummaryCard label="重点股票" value={String(summary?.focus_stocks.length || 0)} hint={`${summary?.held_stocks || 0} 只持仓 / ${summary?.watched_stocks || 0} 只观察`} />
        <SummaryCard
          label="市场上下文"
          value={marketLabelMap[marketLabel] || marketLabel}
          hint={`置信度 ${Number(marketState?.confidence || 0).toFixed(0)}%`}
        />
      </div>

      <div className="grid lg:grid-cols-[1.2fr_0.8fr] gap-4">
        <div className="bg-white rounded-2xl border p-5" style={{ borderColor: "var(--border)" }}>
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>图谱层级</h2>
            <span className="text-xs" style={{ color: "var(--text-muted)" }}>从市场到动作的实体分布</span>
          </div>
          <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-3">
            {Object.entries(summary?.entity_breakdown || {}).map(([type, count]) => (
              <div key={type} className="rounded-xl px-4 py-3" style={{ background: "var(--bg)" }}>
                <div className="text-xs" style={{ color: "var(--text-muted)" }}>
                  {ENTITY_LABELS[type] || type}
                </div>
                <div className="text-xl font-semibold mt-1" style={{ color: "var(--text-primary)" }}>
                  {count}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-white rounded-2xl border p-5" style={{ borderColor: "var(--border)" }}>
          <h2 className="text-sm font-semibold mb-4" style={{ color: "var(--text-primary)" }}>当前市场镜像</h2>
          <div className="rounded-2xl p-4" style={{ background: "linear-gradient(135deg, #f7f2e8 0%, #fffaf3 100%)" }}>
            <div className="flex items-center justify-between">
              <div className="text-2xl font-semibold" style={{ color: "var(--text-primary)" }}>
                {marketLabelMap[marketLabel] || marketLabel}
              </div>
              <div className="text-xs px-2 py-1 rounded-full" style={{ background: "#fff", color: "var(--text-secondary)" }}>
                置信度 {Number(marketState?.confidence || 0).toFixed(0)}%
              </div>
            </div>
            <div className="grid grid-cols-3 gap-3 mt-4 text-sm">
              <div>
                <div className="text-xs" style={{ color: "var(--text-muted)" }}>上证指数</div>
                <div className="font-medium" style={{ color: "var(--text-primary)" }}>{Number(marketState?.current || 0).toFixed(2)}</div>
              </div>
              <div>
                <div className="text-xs" style={{ color: "var(--text-muted)" }}>MA20 / MA60</div>
                <div className="font-medium" style={{ color: "var(--text-primary)" }}>
                  {Number(marketState?.ma20 || 0).toFixed(0)} / {Number(marketState?.ma60 || 0).toFixed(0)}
                </div>
              </div>
              <div>
                <div className="text-xs" style={{ color: "var(--text-muted)" }}>10日斜率</div>
                <div className="font-medium" style={{ color: Number(marketState?.slope_10d || 0) >= 0 ? "var(--green)" : "var(--red)" }}>
                  {Number(marketState?.slope_10d || 0) > 0 ? "+" : ""}{Number(marketState?.slope_10d || 0).toFixed(2)}%
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="bg-white rounded-2xl border p-5" style={{ borderColor: "var(--border)" }}>
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>重点股票</h2>
          <span className="text-xs" style={{ color: "var(--text-muted)" }}>按仓位、任务、洞察和观察强度排序</span>
        </div>
        {summary?.focus_stocks.length ? (
          <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-3">
            {summary.focus_stocks.map((item) => {
              const active = selectedStock === item.stock_code;
              return (
                <button
                  key={item.entity_key}
                  onClick={() => setSelectedStock(item.stock_code)}
                  className="text-left rounded-2xl border px-4 py-3 transition-colors"
                  style={{
                    borderColor: active ? "var(--accent)" : "var(--border)",
                    background: active ? "var(--accent-light)" : "white",
                  }}
                >
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>{item.stock_name}</div>
                      <div className="text-xs mt-1 font-mono" style={{ color: "var(--text-muted)" }}>{item.stock_code}</div>
                    </div>
                    <div className="text-right">
                      <div className="text-xs" style={{ color: "var(--text-muted)" }}>Focus</div>
                      <div className="text-lg font-semibold" style={{ color: "var(--text-primary)" }}>{item.focus_score}</div>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2 mt-3 text-[11px]">
                    <span className="px-2 py-0.5 rounded-full" style={{ background: "#f4efe2", color: "#8a6a28" }}>
                      仓位 {formatPct(item.portfolio_weight)}
                    </span>
                    {item.pending_tasks > 0 && (
                      <span className="px-2 py-0.5 rounded-full" style={{ background: "#eef4ff", color: "#3667c8" }}>
                        待触发 {item.pending_tasks}
                      </span>
                    )}
                    {item.triggered_tasks > 0 && (
                      <span className="px-2 py-0.5 rounded-full" style={{ background: "#fff0ed", color: "#c95d42" }}>
                        已触发 {item.triggered_tasks}
                      </span>
                    )}
                    {item.insight_count > 0 && (
                      <span className="px-2 py-0.5 rounded-full" style={{ background: "#ecf8f2", color: "#277a59" }}>
                        洞察 {item.insight_count}
                      </span>
                    )}
                    {item.watchlisted && (
                      <span className="px-2 py-0.5 rounded-full" style={{ background: "#f7f1ff", color: "#7252b5" }}>
                        已关注
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        ) : (
          <div className="text-sm py-10 text-center" style={{ color: "var(--text-muted)" }}>
            当前还没有足够的图谱实体，先添加持仓或自选股会更有信息量。
          </div>
        )}
      </div>

      {impact?.stock && (
        <div className="grid lg:grid-cols-[1.15fr_0.85fr] gap-4">
          <div className="space-y-4">
            <div className="bg-white rounded-2xl border p-5" style={{ borderColor: "var(--border)" }}>
              <div className="flex items-center justify-between gap-4">
                <div>
                  <h2 className="text-lg font-semibold" style={{ color: "var(--text-primary)" }}>{impact.stock.name}</h2>
                  <p className="text-xs font-mono mt-1" style={{ color: "var(--text-muted)" }}>
                    {String(impact.stock.state.stock_code || selectedStock || "")}
                  </p>
                </div>
                <div className="flex gap-2 flex-wrap justify-end">
                  {impact.summary.watchlisted && (
                    <span className="text-xs px-2 py-1 rounded-full" style={{ background: "#eef4ff", color: "#3667c8" }}>观察中</span>
                  )}
                  {impact.summary.pending_tasks > 0 && (
                    <span className="text-xs px-2 py-1 rounded-full" style={{ background: "#fff0ed", color: "#c95d42" }}>待触发任务 {impact.summary.pending_tasks}</span>
                  )}
                  {impact.summary.triggered_tasks > 0 && (
                    <span className="text-xs px-2 py-1 rounded-full" style={{ background: "#fef3c7", color: "#9a6700" }}>已触发任务 {impact.summary.triggered_tasks}</span>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-2 xl:grid-cols-4 gap-3 mt-5">
                <SummaryCard label="组合仓位" value={formatPct(impact.summary.portfolio_weight)} hint="当前股票在组合中的直接暴露" />
                <SummaryCard label="关联持仓" value={String(impact.summary.shared_theme_holdings)} hint={`共享暴露权重 ${formatPct(impact.summary.shared_theme_weight)}`} />
                <SummaryCard label="关联洞察" value={String(impact.summary.insight_count)} hint="最近生成并命中的洞察数量" />
                <SummaryCard label="关系边" value={String((impact.incoming?.length || 0) + (impact.outgoing?.length || 0))} hint="这只股票在图谱中的连接强度" />
              </div>
            </div>

            <div className="grid md:grid-cols-2 gap-4">
              <div className="bg-white rounded-2xl border p-4" style={{ borderColor: "var(--border)" }}>
                <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>顺风因子</h3>
                {impact.summary.macro_tailwinds.length ? (
                  <div className="flex flex-wrap gap-2">
                    {impact.summary.macro_tailwinds.map((item) => (
                      <span key={item} className="text-xs px-2 py-1 rounded-full" style={{ background: "#ecf8f2", color: "#277a59" }}>
                        {item}
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm" style={{ color: "var(--text-muted)" }}>当前没有明确顺风宏观暴露。</p>
                )}
              </div>

              <div className="bg-white rounded-2xl border p-4" style={{ borderColor: "var(--border)" }}>
                <h3 className="text-sm font-semibold mb-3" style={{ color: "var(--text-primary)" }}>逆风因子</h3>
                {impact.summary.macro_headwinds.length ? (
                  <div className="flex flex-wrap gap-2">
                    {impact.summary.macro_headwinds.map((item) => (
                      <span key={item} className="text-xs px-2 py-1 rounded-full" style={{ background: "#fff0ed", color: "#c95d42" }}>
                        {item}
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm" style={{ color: "var(--text-muted)" }}>当前没有明确逆风宏观暴露。</p>
                )}
              </div>
            </div>

            <div className="bg-white rounded-2xl border p-4" style={{ borderColor: "var(--border)" }}>
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-sm font-semibold" style={{ color: "var(--text-primary)" }}>共享暴露持仓</h3>
                <span className="text-xs" style={{ color: "var(--text-muted)" }}>同主题/同指数/同宏观链路</span>
              </div>
              {impact.related_positions.length ? (
                <div className="space-y-2">
                  {impact.related_positions.map((item) => (
                    <div key={item.entity_key} className="rounded-xl px-3 py-2" style={{ background: "var(--bg)" }}>
                      <div className="flex items-center justify-between gap-3">
                        <div>
                          <div className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>{item.stock_name}</div>
                          <div className="text-xs font-mono mt-1" style={{ color: "var(--text-muted)" }}>{item.stock_code}</div>
                        </div>
                        <div className="text-sm font-medium" style={{ color: "var(--text-primary)" }}>
                          {formatPct(item.portfolio_weight)}
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2 mt-2">
                        {item.shared_relations.map((relation) => (
                          <span key={relation} className="text-[11px] px-2 py-0.5 rounded-full" style={{ background: "#f4efe2", color: "#8a6a28" }}>
                            {relation}
                          </span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm" style={{ color: "var(--text-muted)" }}>这只股票目前没有明显的共享暴露持仓。</p>
              )}
            </div>
          </div>

          <div className="space-y-4">
            <ImpactRelations title="上游触发" edges={[...incomingTaskEdges, ...incomingInsightEdges]} neighborMap={neighborMap} />
            <ImpactRelations title="下游映射" edges={[...outgoingThemeEdges, ...outgoingMacroEdges]} neighborMap={neighborMap} />
          </div>
        </div>
      )}
    </div>
  );
}
