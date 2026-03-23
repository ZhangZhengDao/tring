"""
Additional Data Sources — fundamental financials, fund flow, analyst ratings.
Uses AKShare for data, with in-memory TTL cache.
"""
import asyncio
from datetime import datetime

# In-memory cache with TTL
_fund_cache: dict[str, dict] = {}
_CACHE_TTL = 60 * 60 * 4  # 4 hours


def _cache_get(key: str) -> dict | None:
    cached = _fund_cache.get(key)
    if cached and (datetime.now().timestamp() - cached.get("_ts", 0)) < _CACHE_TTL:
        return cached.get("data")
    return None


def _cache_set(key: str, data: dict):
    _fund_cache[key] = {"data": data, "_ts": datetime.now().timestamp()}


def _fetch_financials_sync(stock_code: str) -> dict:
    """Fetch key financial indicators: PE, PB, ROE, revenue growth."""
    import akshare as ak

    code = stock_code.split(".")[0]
    result = {}

    try:
        df = ak.stock_financial_analysis_indicator(symbol=code)
        if df is not None and not df.empty:
            latest = df.iloc[0]
            result = {
                "roe": _safe_float(latest.get("净资产收益率(%)")),
                "gross_margin": _safe_float(latest.get("销售毛利率(%)")),
                "net_margin": _safe_float(latest.get("销售净利率(%)")),
                "debt_ratio": _safe_float(latest.get("资产负债率(%)")),
                "current_ratio": _safe_float(latest.get("流动比率")),
                "report_date": str(latest.get("日期", "")),
            }
    except Exception as e:
        print(f"[fundamental] Financial indicators error for {code}: {e}")

    return result


def _fetch_fund_flow_sync(stock_code: str) -> dict:
    """Fetch individual stock fund flow (主力/散户资金流向)."""
    import akshare as ak

    code = stock_code.split(".")[0]
    result = {}

    try:
        df = ak.stock_individual_fund_flow(stock=code, market="sh" if code.startswith(("6", "9")) else "sz")
        if df is not None and not df.empty:
            # Last 5 days
            recent = df.tail(5)
            net_flows = []
            for _, row in recent.iterrows():
                net = _safe_float(row.get("主力净流入-净额"))
                net_flows.append(net)

            total_net = sum(net_flows)
            latest = df.iloc[-1] if not df.empty else {}

            result = {
                "net_flow_5d": round(total_net / 10000, 2),  # 万元 → 亿元
                "net_flow_today": round(_safe_float(latest.get("主力净流入-净额")) / 10000, 2),
                "main_pct_today": _safe_float(latest.get("主力净流入-净占比(%)")),
                "retail_pct_today": _safe_float(latest.get("散户净流入-净占比(%)")),
                "trend": "inflow" if total_net > 0 else "outflow",
                "days_counted": len(net_flows),
            }
    except Exception as e:
        print(f"[fundamental] Fund flow error for {code}: {e}")

    return result


def _fetch_sector_flow_sync(sector_name: str) -> dict:
    """Fetch sector-level fund flow ranking."""
    import akshare as ak

    try:
        df = ak.stock_sector_fund_flow_rank(indicator="今日", sector_type="行业资金流")
        if df is not None and not df.empty:
            row = df[df["名称"] == sector_name]
            if not row.empty:
                r = row.iloc[0]
                return {
                    "sector": sector_name,
                    "net_flow": _safe_float(r.get("今日主力净流入-净额")),
                    "net_pct": _safe_float(r.get("今日主力净流入-净占比(%)")),
                    "rank": int(r.name) + 1 if hasattr(r, 'name') else 0,
                }
    except Exception as e:
        print(f"[fundamental] Sector flow error for {sector_name}: {e}")

    return {}


def _fetch_analyst_ratings_sync(stock_code: str) -> dict:
    """Fetch analyst consensus estimates."""
    import akshare as ak

    code = stock_code.split(".")[0]
    try:
        df = ak.stock_profit_forecast_em(symbol=code)
        if df is not None and not df.empty:
            return {
                "forecasts": len(df),
                "data_available": True,
            }
    except Exception as e:
        print(f"[fundamental] Analyst ratings error for {code}: {e}")

    return {"forecasts": 0, "data_available": False}


def _safe_float(val, default=0.0) -> float:
    try:
        if val is None:
            return default
        return float(val)
    except (ValueError, TypeError):
        return default


# ── Async public API ─────────────────────────────────────────────────────────

async def get_financials(stock_code: str) -> dict:
    """Get financial indicators for a stock (cached 4h)."""
    key = f"fin:{stock_code}"
    cached = _cache_get(key)
    if cached:
        return cached

    data = await asyncio.get_event_loop().run_in_executor(None, _fetch_financials_sync, stock_code)
    if data:
        _cache_set(key, data)
    return data


async def get_fund_flow(stock_code: str) -> dict:
    """Get fund flow data for a stock (cached 4h)."""
    key = f"flow:{stock_code}"
    cached = _cache_get(key)
    if cached:
        return cached

    data = await asyncio.get_event_loop().run_in_executor(None, _fetch_fund_flow_sync, stock_code)
    if data:
        _cache_set(key, data)
    return data


async def get_sector_flow(sector_name: str) -> dict:
    """Get sector-level fund flow (cached 4h)."""
    key = f"sflow:{sector_name}"
    cached = _cache_get(key)
    if cached:
        return cached

    data = await asyncio.get_event_loop().run_in_executor(None, _fetch_sector_flow_sync, sector_name)
    if data:
        _cache_set(key, data)
    return data


async def get_analyst_ratings(stock_code: str) -> dict:
    """Get analyst consensus estimates (cached 4h)."""
    key = f"analyst:{stock_code}"
    cached = _cache_get(key)
    if cached:
        return cached

    data = await asyncio.get_event_loop().run_in_executor(None, _fetch_analyst_ratings_sync, stock_code)
    if data:
        _cache_set(key, data)
    return data


async def get_fundamental_snapshot(stock_code: str) -> dict:
    """Get a combined fundamental snapshot for enriching AI analysis."""
    financials = await get_financials(stock_code)
    fund_flow = await get_fund_flow(stock_code)

    return {
        "stock_code": stock_code,
        "financials": financials,
        "fund_flow": fund_flow,
    }
