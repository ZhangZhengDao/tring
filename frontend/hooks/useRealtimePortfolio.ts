"use client";
import { useState, useEffect, useRef } from "react";

interface PriceUpdate {
  stock_code: string;
  current_price: number;
  pnl_pct: number;
  market_value: number;
  change: number;
}

interface RealtimeData {
  updates: PriceUpdate[];
  total_value: number;
  timestamp: number;
}

export function useRealtimePortfolio(userId: string) {
  const [lastUpdate, setLastUpdate] = useState<RealtimeData | null>(null);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    let unmounted = false;

    function connect() {
      if (unmounted) return;
      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      const ws = new WebSocket(`${protocol}//${window.location.host}/ws/portfolio/${userId}`);
      wsRef.current = ws;

      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        // Reconnect after 5 seconds
        if (!unmounted) {
          reconnectTimer.current = setTimeout(() => {
            connect();
          }, 5000);
        }
      };
      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.type === "price_update") {
            setLastUpdate(data);
          }
        } catch {}
      };
    }

    connect();

    return () => {
      unmounted = true;
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current);
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [userId]);

  return { lastUpdate, connected };
}
