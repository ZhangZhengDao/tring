"use client";

import { useState, useEffect, useRef } from "react";
import { getInsights, DEMO_USER, Insight } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function NotificationBell() {
  const [insights, setInsights] = useState<Insight[]>([]);
  const [showDropdown, setShowDropdown] = useState(false);
  const [lastCount, setLastCount] = useState(0);
  const [flash, setFlash] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const router = useRouter();

  useEffect(() => {
    const load = async () => {
      try {
        const data = await getInsights(DEMO_USER);
        const unread = data.filter((i) => !i.is_read && i.is_adopted !== false);
        if (unread.length > lastCount && lastCount > 0) {
          setFlash(true);
          setTimeout(() => setFlash(false), 2000);
        }
        setLastCount(unread.length);
        setInsights(unread.slice(0, 5));
      } catch { /* ignore */ }
    };

    load();
    const interval = setInterval(load, 30000);
    return () => clearInterval(interval);
  }, [lastCount]);

  // Close dropdown on outside click
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setShowDropdown(false);
      }
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  const urgencyColor: Record<string, string> = {
    urgent: "var(--red)",
    warn: "var(--amber)",
    opportunity: "var(--green)",
    info: "var(--blue)",
  };

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setShowDropdown(!showDropdown)}
        className="relative w-8 h-8 rounded-lg flex items-center justify-center transition-colors hover:bg-gray-100"
        style={{ color: "var(--text-secondary)" }}
      >
        <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
            d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9" />
        </svg>
        {lastCount > 0 && (
          <span
            className={`absolute -top-0.5 -right-0.5 w-4 h-4 rounded-full text-white text-[10px] flex items-center justify-center font-bold ${flash ? "animate-pulse" : ""}`}
            style={{ background: "var(--red)" }}
          >
            {lastCount > 9 ? "9+" : lastCount}
          </span>
        )}
      </button>

      {showDropdown && (
        <div
          className="absolute left-0 top-10 w-72 card shadow-lg z-50 overflow-hidden"
          style={{ border: "1px solid var(--border)" }}
        >
          <div className="p-3 border-b flex justify-between items-center" style={{ borderColor: "var(--border)" }}>
            <span className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
              未读通知 ({lastCount})
            </span>
            <button
              className="text-xs"
              style={{ color: "var(--accent)" }}
              onClick={() => { setShowDropdown(false); router.push("/insights"); }}
            >
              查看全部
            </button>
          </div>
          {insights.length === 0 ? (
            <div className="p-4 text-center text-xs" style={{ color: "var(--text-muted)" }}>
              暂无新通知
            </div>
          ) : (
            <div className="max-h-64 overflow-y-auto">
              {insights.map((ins) => (
                <button
                  key={ins.insight_id}
                  className="w-full text-left p-3 hover:bg-gray-50 transition-colors border-b"
                  style={{ borderColor: "var(--border-light, #eee)" }}
                  onClick={() => { setShowDropdown(false); router.push("/insights"); }}
                >
                  <div className="flex items-start gap-2">
                    <span
                      className="w-2 h-2 rounded-full flex-shrink-0 mt-1.5"
                      style={{ background: urgencyColor[ins.urgency] || "var(--blue)" }}
                    />
                    <div>
                      <p className="text-xs font-medium line-clamp-1" style={{ color: "var(--text-primary)" }}>
                        {ins.title}
                      </p>
                      <p className="text-[11px] mt-0.5 line-clamp-1" style={{ color: "var(--text-muted)" }}>
                        {ins.body}
                      </p>
                    </div>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
