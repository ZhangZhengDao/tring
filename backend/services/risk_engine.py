"""
Risk control engine — monitors portfolio for risk conditions.
- Position concentration alerts
- Loss position monitoring
- Industry concentration
- Position sizing recommendations
"""
from __future__ import annotations

from typing import Any


def _holdings_to_payload(holdings: list[Any]) -> list[dict[str, Any]]:
    payload = []
    for item in holdings:
        if isinstance(item, dict):
            payload.append({
                "stock_code": item.get("stock_code") or item.get("code"),
                "stock_name": item.get("stock_name") or item.get("name"),
                "weight": float(item.get("weight") or 0),
                "pnl_pct": float(item.get("pnl_pct") or 0),
                "market_value": float(item.get("market_value") or item.get("value") or 0),
                "industry": item.get("industry") or "未知",
            })
        else:
            payload.append({
                "stock_code": getattr(item, "stock_code", None),
                "stock_name": getattr(item, "stock_name", None),
                "weight": float(getattr(item, "weight", 0) or 0),
                "pnl_pct": float(getattr(item, "pnl_pct", 0) or 0),
                "market_value": float(getattr(item, "market_value", 0) or 0),
                "industry": getattr(item, "industry", None) or "未知",
            })
    return payload


def build_risk_snapshot(
    holdings: list[Any],
    *,
    twin_context: dict[str, Any] | None = None,
    regime_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    holdings_payload = _holdings_to_payload(holdings)
    if not holdings_payload:
        return {
            "risk_score": 0,
            "warnings": [],
            "metrics": {},
            "position_advice": [],
            "industry_distribution": {},
            "risk_drivers": [],
            "twin_context": twin_context or {},
            "regime": regime_profile or {},
            "suggested_position_cap": 10,
        }

    total_value = sum(h["market_value"] for h in holdings_payload)
    warnings = []

    max_weight = max(h["weight"] for h in holdings_payload)
    top_holding = max(holdings_payload, key=lambda item: item["weight"])
    if max_weight > 30:
        warnings.append({
            "type": "concentration",
            "level": "high" if max_weight > 50 else "medium",
            "message": f"{top_holding['stock_name'] or top_holding['stock_code']} 仓位占比 {max_weight:.1f}%，建议控制在 30% 以下",
            "stock": top_holding["stock_code"],
        })

    for item in holdings_payload:
        if item["pnl_pct"] < -10:
            warnings.append({
                "type": "drawdown",
                "level": "high" if item["pnl_pct"] < -20 else "medium",
                "message": f"{item['stock_name'] or item['stock_code']} 亏损 {item['pnl_pct']:.1f}%，建议设置止损",
                "stock": item["stock_code"],
            })

    industries: dict[str, float] = {}
    for item in holdings_payload:
        industry = item["industry"] or "未知"
        industries[industry] = industries.get(industry, 0) + item["weight"]

    for industry, weight in industries.items():
        if weight > 40:
            warnings.append({
                "type": "industry_concentration",
                "level": "medium",
                "message": f"{industry}行业占比 {weight:.1f}%，建议分散配置",
            })

    twin_context = twin_context or {}
    crowding_score = float(twin_context.get("crowding_score", 0) or 0)
    shared_exposures = twin_context.get("shared_exposures") or []
    if shared_exposures:
        top_exposure = shared_exposures[0]
        if float(top_exposure.get("total_weight", 0) or 0) > 45:
            warnings.append({
                "type": "shared_exposure",
                "level": "high" if float(top_exposure.get("total_weight", 0) or 0) > 60 else "medium",
                "message": f"组合在 {top_exposure.get('name')} 上共享暴露 {top_exposure.get('total_weight'):.1f}%，容易同向波动",
            })

    regime_profile = regime_profile or {}
    tone = regime_profile.get("tone", "neutral")

    loss_count = sum(1 for item in holdings_payload if item["pnl_pct"] < -10)
    risk_score = 30
    if max_weight > 30:
        risk_score += 15
    if max_weight > 50:
        risk_score += 15
    if loss_count > len(holdings_payload) / 2:
        risk_score += 20
    if any(weight > 40 for weight in industries.values()):
        risk_score += 10
    if crowding_score > 50:
        risk_score += 12
    if tone == "defensive":
        risk_score += 8
    risk_score = min(100, risk_score)

    size_multiplier = float(regime_profile.get("size_multiplier", 1.0) or 1.0)
    suggested = min(25, max(5, (100 / len(holdings_payload)) * size_multiplier))
    position_advice = []
    for item in holdings_payload:
        current_weight = item["weight"]
        if current_weight > suggested * 1.45:
            position_advice.append({
                "stock": item["stock_code"],
                "stock_name": item["stock_name"],
                "current_weight": round(current_weight, 1),
                "suggested_weight": round(suggested, 1),
                "action": "reduce",
            })
        elif current_weight < suggested * 0.5 and item["pnl_pct"] > 0 and tone != "defensive":
            position_advice.append({
                "stock": item["stock_code"],
                "stock_name": item["stock_name"],
                "current_weight": round(current_weight, 1),
                "suggested_weight": round(suggested, 1),
                "action": "add",
            })

    avg_pnl = sum(item["pnl_pct"] for item in holdings_payload) / len(holdings_payload)
    positive_count = sum(1 for item in holdings_payload if item["pnl_pct"] > 0)
    position_hhi = round(sum((item["weight"] / 100) ** 2 for item in holdings_payload) * 10000, 1)
    sector_hhi = round(sum((weight / 100) ** 2 for weight in industries.values()) * 10000, 1)
    suggested_cap = round(max(5, min(22, suggested * (0.85 if crowding_score > 50 else 1.0))), 1)

    return {
        "risk_score": risk_score,
        "warnings": warnings,
        "metrics": {
            "total_positions": len(holdings_payload),
            "profitable_positions": positive_count,
            "max_single_weight": round(max_weight, 1),
            "avg_pnl_pct": round(avg_pnl, 2),
            "industry_count": len(industries),
            "total_value": round(total_value, 2),
            "position_hhi": position_hhi,
            "sector_hhi": sector_hhi,
        },
        "position_advice": position_advice,
        "industry_distribution": {k: round(v, 1) for k, v in sorted(industries.items(), key=lambda x: -x[1])},
        "risk_drivers": [
            {"driver": "single_name_concentration", "value": round(max_weight, 1), "severity": "high" if max_weight > 50 else "medium" if max_weight > 30 else "low"},
            {"driver": "loss_positions", "value": loss_count, "severity": "high" if loss_count > len(holdings_payload) / 2 else "medium" if loss_count > 0 else "low"},
            {"driver": "shared_exposure_crowding", "value": round(crowding_score, 1), "severity": "high" if crowding_score > 60 else "medium" if crowding_score > 40 else "low"},
        ],
        "methodology": {
            "risk_score": "contextual_v2",
            "notes": [
                "风险分由单票集中度、亏损仓位、行业集中度、孪生共享暴露和 regime 防守程度共同决定",
                "建议仓位上限会随 crowding 和 regime 动态收缩",
            ],
        },
        "twin_context": {
            "crowding_score": round(crowding_score, 2),
            "critical_nodes": (twin_context.get("critical_nodes") or [])[:4],
            "shared_exposures": shared_exposures[:8],
        },
        "regime": regime_profile,
        "suggested_position_cap": suggested_cap,
    }


async def analyze_portfolio_risk(user_id: str) -> dict:
    from backend.models.database import AsyncSessionLocal
    from backend.models import Portfolio, Holding
    from sqlalchemy import select
    from backend.services.digital_twin import get_portfolio_twin_context
    from backend.services.regime_engine import build_regime_profile

    async with AsyncSessionLocal() as db:
        port_result = await db.execute(
            select(Portfolio).where(Portfolio.user_id == user_id)
        )
        portfolio = port_result.scalars().first()
        if not portfolio:
            return {"risk_score": 0, "warnings": [], "metrics": {}, "position_advice": [], "industry_distribution": {}}

        hold_result = await db.execute(
            select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
        )
        holdings = hold_result.scalars().all()

        if not holdings:
            return {"risk_score": 0, "warnings": [], "metrics": {}, "position_advice": [], "industry_distribution": {}}
        twin_context = await get_portfolio_twin_context(user_id, db, refresh=False)
        regime_profile = await build_regime_profile(
            user_id,
            db,
            holdings=holdings,
            twin_context=twin_context,
        )
        return build_risk_snapshot(
            holdings,
            twin_context=twin_context,
            regime_profile=regime_profile,
        )


async def calculate_advanced_risk(user_id: str) -> dict:
    """Calculate VaR, max drawdown, and stress test results."""
    from backend.models.database import AsyncSessionLocal
    from backend.models import Portfolio, Holding
    from backend.services.market_data import _fetch_tencent_klines
    from sqlalchemy import select
    import asyncio
    import math

    async with AsyncSessionLocal() as db:
        port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
        portfolio = port_result.scalars().first()
        if not portfolio:
            return {"var_95": 0, "var_99": 0, "max_drawdown": 0, "sharpe_ratio": 0, "stress_tests": [], "daily_returns": []}

        hold_result = await db.execute(select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id))
        holdings = hold_result.scalars().all()
        if not holdings:
            return {"var_95": 0, "var_99": 0, "max_drawdown": 0, "sharpe_ratio": 0, "stress_tests": [], "daily_returns": []}

    total_value = sum(h.market_value or 0 for h in holdings)
    if total_value <= 0:
        return {"var_95": 0, "var_99": 0, "max_drawdown": 0, "sharpe_ratio": 0, "stress_tests": [], "daily_returns": []}

    # Fetch historical data for each holding
    all_returns = {}
    for h in holdings:
        klines = await asyncio.get_event_loop().run_in_executor(None, _fetch_tencent_klines, h.stock_code, 120)
        if len(klines) >= 20:
            closes = [float(k[2]) for k in klines]
            daily_ret = [(closes[i] - closes[i-1]) / closes[i-1] for i in range(1, len(closes))]
            all_returns[h.stock_code] = {"returns": daily_ret, "weight": (h.weight or 0) / 100}

    if not all_returns:
        return {"var_95": 0, "var_99": 0, "max_drawdown": 0, "sharpe_ratio": 0, "stress_tests": [], "daily_returns": []}

    # Calculate weighted portfolio daily returns
    min_len = min(len(v["returns"]) for v in all_returns.values())
    portfolio_returns = []
    for i in range(min_len):
        day_ret = sum(all_returns[code]["returns"][i] * all_returns[code]["weight"] for code in all_returns)
        portfolio_returns.append(round(day_ret * 100, 4))  # as percentage

    # VaR (Historical method)
    sorted_returns = sorted(portfolio_returns)
    n = len(sorted_returns)
    var_95 = abs(sorted_returns[max(0, int(n * 0.05))]) if n > 0 else 0
    var_99 = abs(sorted_returns[max(0, int(n * 0.01))]) if n > 0 else 0

    # VaR in dollar terms
    var_95_amt = round(total_value * var_95 / 100, 2)
    var_99_amt = round(total_value * var_99 / 100, 2)

    # Maximum Drawdown
    cum_returns = [0]
    for r in portfolio_returns:
        cum_returns.append(cum_returns[-1] + r)
    peak = cum_returns[0]
    max_dd = 0
    max_dd_start = 0
    max_dd_end = 0
    dd_start = 0
    for i, val in enumerate(cum_returns):
        if val > peak:
            peak = val
            dd_start = i
        dd = peak - val
        if dd > max_dd:
            max_dd = dd
            max_dd_start = dd_start
            max_dd_end = i

    # Sharpe Ratio (annualized, risk-free = 2.5%)
    if portfolio_returns:
        avg_ret = sum(portfolio_returns) / len(portfolio_returns)
        std_ret = (sum((r - avg_ret) ** 2 for r in portfolio_returns) / len(portfolio_returns)) ** 0.5
        sharpe = round((avg_ret * 252 - 2.5) / (std_ret * math.sqrt(252)), 2) if std_ret > 0 else 0
    else:
        sharpe = 0

    # Volatility (annualized)
    if portfolio_returns:
        std_daily = (sum((r - sum(portfolio_returns)/len(portfolio_returns)) ** 2 for r in portfolio_returns) / len(portfolio_returns)) ** 0.5
        volatility = round(std_daily * math.sqrt(252), 2)
    else:
        volatility = 0

    # Stress tests
    stress_tests = [
        {"scenario": "大盘跌5%", "impact_pct": round(-5 * 1.1, 2), "impact_amt": round(total_value * 5 * 1.1 / 100, 2)},
        {"scenario": "大盘跌10%", "impact_pct": round(-10 * 1.2, 2), "impact_amt": round(total_value * 10 * 1.2 / 100, 2)},
        {"scenario": "行业利空", "impact_pct": round(-8, 2), "impact_amt": round(total_value * 8 / 100, 2)},
        {"scenario": "流动性危机", "impact_pct": round(-15, 2), "impact_amt": round(total_value * 15 / 100, 2)},
    ]

    # Recent N-day returns for chart
    recent_returns = portfolio_returns[-30:] if len(portfolio_returns) >= 30 else portfolio_returns

    return {
        "var_95": round(var_95, 2),
        "var_99": round(var_99, 2),
        "var_95_amt": var_95_amt,
        "var_99_amt": var_99_amt,
        "max_drawdown": round(max_dd, 2),
        "sharpe_ratio": sharpe,
        "volatility": volatility,
        "stress_tests": stress_tests,
        "daily_returns": recent_returns,
        "data_days": n,
        "coverage_ratio": round(len(all_returns) / len(holdings) * 100, 1) if holdings else 0,
        "assumptions": {
            "var_method": "historical",
            "risk_free_rate_pct": 2.5,
            "stress_method": "scenario_multipliers_v1",
        },
    }
