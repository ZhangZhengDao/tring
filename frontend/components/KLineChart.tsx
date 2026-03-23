"use client";

import ReactECharts from "echarts-for-react";
import useSWR from "swr";
import { getKLineData, KLineData } from "@/lib/api";

interface KLineChartProps {
  stockCode: string;
  height?: number;
  showMA?: boolean;
  showMACD?: boolean;
  showVolume?: boolean;
}

export default function KLineChart({
  stockCode,
  height = 500,
  showMA = true,
  showMACD = true,
  showVolume = true,
}: KLineChartProps) {
  const { data, error, isLoading } = useSWR<KLineData>(
    stockCode ? `kline:${stockCode}` : null,
    () => getKLineData(stockCode, 120),
    { revalidateOnFocus: false }
  );

  if (isLoading) {
    return (
      <div
        style={{ height, display: "flex", alignItems: "center", justifyContent: "center" }}
      >
        <div
          className="w-6 h-6 border-2 rounded-full animate-spin"
          style={{ borderColor: "var(--accent)", borderTopColor: "transparent" }}
        />
      </div>
    );
  }

  if (error) {
    return (
      <div
        style={{
          height: 80,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "var(--text-muted)",
          fontSize: 13,
        }}
      >
        加载K线失败: {error.message}
      </div>
    );
  }

  if (!data || data.klines.length === 0) {
    return (
      <div
        style={{
          height: 80,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "var(--text-muted)",
          fontSize: 13,
        }}
      >
        暂无K线数据
      </div>
    );
  }

  const dates = data.klines.map((k) => k.date);
  const ohlc = data.klines.map((k) => [k.open, k.close, k.low, k.high]);
  const volumes = data.indicators.volumes;

  // Determine up/down for volume coloring
  const volumeColors = data.klines.map((k) =>
    k.close >= k.open ? "#c0392b" : "#27ae60"
  );

  // Grid layout percentages
  const hasVolume = showVolume;
  const hasMacd = showMACD;

  // Calculate grid heights
  let candleHeight = "100%";
  let volumeTop = "0%";
  let volumeHeight = "0%";
  let macdTop = "0%";
  let macdHeight = "0%";
  if (hasVolume && hasMacd) {
    candleHeight = "52%";
    volumeTop = "57%";
    volumeHeight = "13%";
    macdTop = "74%";
    macdHeight = "18%";
  } else if (hasVolume) {
    candleHeight = "70%";
    volumeTop = "75%";
    volumeHeight = "18%";
  } else if (hasMacd) {
    candleHeight = "68%";
    macdTop = "73%";
    macdHeight = "20%";
  }

  const grids: object[] = [
    {
      left: "8%",
      right: "3%",
      top: "8%",
      height: candleHeight,
    },
  ];

  const xAxes: object[] = [
    {
      type: "category",
      data: dates,
      gridIndex: 0,
      axisLine: { lineStyle: { color: "#ddd" } },
      axisLabel: { show: false },
      axisTick: { show: false },
      splitLine: { show: true, lineStyle: { color: "#f0ede6", type: "dashed" } },
    },
  ];

  const yAxes: object[] = [
    {
      type: "value",
      gridIndex: 0,
      scale: true,
      splitLine: { lineStyle: { color: "#f0ede6", type: "dashed" } },
      axisLabel: { fontSize: 10, color: "#999" },
      axisLine: { show: false },
    },
  ];

  const series: object[] = [
    {
      name: "K线",
      type: "candlestick",
      data: ohlc,
      xAxisIndex: 0,
      yAxisIndex: 0,
      itemStyle: {
        color: "#c0392b", // up (close > open) fill
        color0: "#27ae60", // down fill
        borderColor: "#c0392b",
        borderColor0: "#27ae60",
      },
    },
  ];

  // MA lines
  if (showMA) {
    const maConfigs = [
      { key: "ma5" as const, color: "#3b82f6", name: "MA5" },
      { key: "ma10" as const, color: "#f59e0b", name: "MA10" },
      { key: "ma20" as const, color: "#8b5cf6", name: "MA20" },
      { key: "ma60" as const, color: "#10b981", name: "MA60" },
    ];
    for (const ma of maConfigs) {
      series.push({
        name: ma.name,
        type: "line",
        data: data.indicators[ma.key],
        xAxisIndex: 0,
        yAxisIndex: 0,
        smooth: true,
        symbol: "none",
        lineStyle: { width: 1, color: ma.color },
      });
    }
  }

  let gridIdx = 1;

  // Volume
  if (hasVolume) {
    grids.push({
      left: "8%",
      right: "3%",
      top: volumeTop,
      height: volumeHeight,
    });
    xAxes.push({
      type: "category",
      data: dates,
      gridIndex: gridIdx,
      axisLine: { lineStyle: { color: "#ddd" } },
      axisLabel: { show: false },
      axisTick: { show: false },
      splitLine: { show: false },
    });
    yAxes.push({
      type: "value",
      gridIndex: gridIdx,
      scale: true,
      axisLabel: { show: false },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { show: false },
    });
    series.push({
      name: "成交量",
      type: "bar",
      data: volumes.map((v, i) => ({
        value: v,
        itemStyle: { color: volumeColors[i] },
      })),
      xAxisIndex: gridIdx,
      yAxisIndex: gridIdx,
    });
    gridIdx++;
  }

  // MACD
  if (hasMacd && data.indicators.macd) {
    const macd = data.indicators.macd;
    grids.push({
      left: "8%",
      right: "3%",
      top: macdTop,
      height: macdHeight,
    });
    xAxes.push({
      type: "category",
      data: dates,
      gridIndex: gridIdx,
      axisLine: { lineStyle: { color: "#ddd" } },
      axisLabel: { fontSize: 10, color: "#999" },
      axisTick: { show: false },
      splitLine: { show: false },
    });
    yAxes.push({
      type: "value",
      gridIndex: gridIdx,
      scale: true,
      axisLabel: { fontSize: 10, color: "#999" },
      axisLine: { show: false },
      splitLine: { lineStyle: { color: "#f0ede6", type: "dashed" } },
    });
    series.push(
      {
        name: "DIF",
        type: "line",
        data: macd.dif,
        xAxisIndex: gridIdx,
        yAxisIndex: gridIdx,
        symbol: "none",
        lineStyle: { width: 1, color: "#3b82f6" },
      },
      {
        name: "DEA",
        type: "line",
        data: macd.dea,
        xAxisIndex: gridIdx,
        yAxisIndex: gridIdx,
        symbol: "none",
        lineStyle: { width: 1, color: "#f59e0b" },
      },
      {
        name: "MACD",
        type: "bar",
        data: (macd.histogram || []).map((v) => ({
          value: v,
          itemStyle: {
            color: v != null && v >= 0 ? "#c0392b" : "#27ae60",
          },
        })),
        xAxisIndex: gridIdx,
        yAxisIndex: gridIdx,
      }
    );
  }

  const option = {
    animation: false,
    tooltip: {
      trigger: "axis" as const,
      axisPointer: { type: "cross" as const },
      backgroundColor: "rgba(255,255,255,0.95)",
      borderColor: "#eee",
      textStyle: { color: "#333", fontSize: 12 },
      formatter: (params: { seriesName: string; value: number | number[] | { value: number }; dataIndex: number }[]) => {
        if (!params || params.length === 0) return "";
        const idx = params[0].dataIndex;
        const k = data.klines[idx];
        if (!k) return "";
        let html = `<div style="font-size:12px"><b>${k.date}</b><br/>`;
        html += `开盘: ${k.open}<br/>`;
        html += `收盘: ${k.close}<br/>`;
        html += `最高: ${k.high}<br/>`;
        html += `最低: ${k.low}<br/>`;
        html += `成交量: ${(k.volume / 10000).toFixed(0)}万<br/>`;
        if (showMA) {
          const ma5 = data.indicators.ma5[idx];
          const ma10 = data.indicators.ma10[idx];
          const ma20 = data.indicators.ma20[idx];
          if (ma5 != null) html += `<span style="color:#3b82f6">MA5: ${ma5}</span><br/>`;
          if (ma10 != null) html += `<span style="color:#f59e0b">MA10: ${ma10}</span><br/>`;
          if (ma20 != null) html += `<span style="color:#8b5cf6">MA20: ${ma20}</span><br/>`;
        }
        html += "</div>";
        return html;
      },
    },
    axisPointer: {
      link: [{ xAxisIndex: "all" }],
    },
    dataZoom: [
      {
        type: "slider" as const,
        xAxisIndex: xAxes.map((_, i) => i),
        bottom: 5,
        height: 20,
        borderColor: "#ddd",
        fillerColor: "rgba(167, 139, 93, 0.1)",
        handleStyle: { color: "#a78b5d" },
        start: 60,
        end: 100,
      },
      {
        type: "inside" as const,
        xAxisIndex: xAxes.map((_, i) => i),
        start: 60,
        end: 100,
      },
    ],
    grid: grids,
    xAxis: xAxes,
    yAxis: yAxes,
    series,
  };

  return (
    <ReactECharts
      option={option}
      style={{ height, width: "100%" }}
      notMerge
      lazyUpdate
    />
  );
}
