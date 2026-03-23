"""Scenario simulation API — what-if portfolio analysis."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import get_db, Portfolio, Holding

router = APIRouter(prefix="/api/scenario", tags=["scenario"])


class ScenarioRequest(BaseModel):
    """Simulate changes: adjust stock weights, add/remove positions, or simulate market moves."""
    adjustments: list[dict]  # [{"stock_code": "600519", "action": "reduce_to", "value": 15}]
    market_change_pct: float = 0  # Simulate overall market move


@router.post("/{user_id}")
async def simulate_scenario(user_id: str, req: ScenarioRequest, db: AsyncSession = Depends(get_db)):
    """Simulate portfolio changes and return projected state."""
    port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
    portfolio = port_result.scalars().first()
    if not portfolio:
        return {"error": "Portfolio not found"}

    hold_result = await db.execute(select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id))
    holdings = hold_result.scalars().all()

    if not holdings:
        return {"error": "No holdings"}

    # Build current state
    total_value = sum(h.market_value or 0 for h in holdings)
    current_state = []
    for h in holdings:
        current_state.append({
            "stock_code": h.stock_code,
            "stock_name": h.stock_name or h.stock_code,
            "shares": h.shares,
            "cost_price": h.cost_price,
            "current_price": h.current_price or h.cost_price,
            "market_value": h.market_value or 0,
            "weight": (h.market_value or 0) / total_value * 100 if total_value > 0 else 0,
            "pnl_pct": h.pnl_pct or 0,
            "industry": h.industry or "其他",
        })

    # Apply market change
    if req.market_change_pct != 0:
        for s in current_state:
            s["current_price"] *= (1 + req.market_change_pct / 100)
            s["market_value"] = s["current_price"] * s["shares"]
            s["pnl_pct"] = (s["current_price"] - s["cost_price"]) / s["cost_price"] * 100 if s["cost_price"] > 0 else 0

    # Apply adjustments
    simulated = list(current_state)
    removed = []
    for adj in req.adjustments:
        code = adj.get("stock_code")
        action = adj.get("action")
        value = adj.get("value", 0)

        idx = next((i for i, s in enumerate(simulated) if s["stock_code"] == code), None)

        if action == "reduce_to" and idx is not None:
            # Reduce weight to target %
            target_weight = value
            current_weight = simulated[idx]["weight"]
            if target_weight < current_weight:
                ratio = target_weight / current_weight if current_weight > 0 else 1
                simulated[idx]["shares"] = int(simulated[idx]["shares"] * ratio)
                simulated[idx]["market_value"] = simulated[idx]["current_price"] * simulated[idx]["shares"]

        elif action == "sell_all" and idx is not None:
            removed.append(simulated[idx])
            simulated.pop(idx)

        elif action == "add" and idx is None:
            # Add new position with target weight
            target_value = total_value * value / 100
            price = adj.get("price", 10)
            shares = int(target_value / price) if price > 0 else 0
            simulated.append({
                "stock_code": code,
                "stock_name": adj.get("stock_name", code),
                "shares": shares,
                "cost_price": price,
                "current_price": price,
                "market_value": price * shares,
                "weight": 0,
                "pnl_pct": 0,
                "industry": adj.get("industry", "其他"),
            })

    # Recalculate weights
    new_total = sum(s["market_value"] for s in simulated)
    for s in simulated:
        s["weight"] = round(s["market_value"] / new_total * 100, 1) if new_total > 0 else 0
        s["pnl_pct"] = round(s["pnl_pct"], 2)
        s["market_value"] = round(s["market_value"], 0)

    # Industry distribution
    industries_before = {}
    for s in current_state:
        industries_before[s["industry"]] = industries_before.get(s["industry"], 0) + s["weight"]
    industries_after = {}
    for s in simulated:
        industries_after[s["industry"]] = industries_after.get(s["industry"], 0) + s["weight"]

    # Risk metrics comparison
    before_max_weight = max((s["weight"] for s in current_state), default=0)
    after_max_weight = max((s["weight"] for s in simulated), default=0)
    before_max_industry = max(industries_before.values(), default=0)
    after_max_industry = max(industries_after.values(), default=0)

    # Simple risk score
    def calc_risk(max_w, max_ind, holdings_list):
        score = 30
        if max_w > 30: score += 15
        if max_w > 50: score += 15
        loss_count = sum(1 for s in holdings_list if s["pnl_pct"] < -10)
        if loss_count > len(holdings_list) / 2: score += 20
        if max_ind > 40: score += 10
        return min(100, score)

    return {
        "before": {
            "total_value": round(total_value, 0),
            "holdings": current_state,
            "risk_score": calc_risk(before_max_weight, before_max_industry, current_state),
            "max_single_weight": round(before_max_weight, 1),
            "industry_distribution": {k: round(v, 1) for k, v in industries_before.items()},
            "position_count": len(current_state),
        },
        "after": {
            "total_value": round(new_total, 0),
            "holdings": simulated,
            "risk_score": calc_risk(after_max_weight, after_max_industry, simulated),
            "max_single_weight": round(after_max_weight, 1),
            "industry_distribution": {k: round(v, 1) for k, v in industries_after.items()},
            "position_count": len(simulated),
        },
        "changes": {
            "value_change": round(new_total - total_value, 0),
            "risk_change": calc_risk(after_max_weight, after_max_industry, simulated) - calc_risk(before_max_weight, before_max_industry, current_state),
            "removed": [r["stock_name"] for r in removed],
        },
    }
