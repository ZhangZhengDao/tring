"""Simulated trading — paper trading with virtual capital."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import get_db, Portfolio, Trade
from backend.services.execution_service import plan_execution

router = APIRouter(prefix="/api/simtrade", tags=["simtrade"])


class TradeOrder(BaseModel):
    stock_code: str
    trade_type: str  # buy or sell
    shares: int
    reason: str = ""
    insight_id: str = ""


@router.post("/{user_id}/order")
async def place_order(user_id: str, order: TradeOrder, db: AsyncSession = Depends(get_db)):
    """Place a simulated trade order through the audited execution pipeline."""
    try:
        execution = await plan_execution(
            user_id,
            order.stock_code,
            order.trade_type,
            db,
            quantity=order.shares,
            insight_id=order.insight_id or None,
            notes=order.reason,
            source_type="simtrade",
            auto_execute=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    action_run = execution.get("action_run") or {}
    portfolio_value = ((action_run.get("after_state") or {}).get("total_value") or
                       ((action_run.get("applied_changes") or {}).get("portfolio") or {}).get("total_value") or 0)

    return {
        "success": True,
        "trade": {
            "stock_code": execution.get("stock_code"),
            "stock_name": execution.get("stock_name"),
            "trade_type": execution.get("action"),
            "shares": execution.get("quantity"),
            "price": execution.get("price"),
            "amount": ((action_run.get("applied_changes") or {}).get("trade_amount") or 0),
        },
        "portfolio_value": portfolio_value,
        "execution": execution,
    }


@router.get("/{user_id}/trades")
async def get_trades(user_id: str, db: AsyncSession = Depends(get_db)):
    """Get trade history."""
    port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
    portfolio = port_result.scalars().first()
    if not portfolio:
        return []
    result = await db.execute(
        select(Trade).where(Trade.portfolio_id == portfolio.portfolio_id)
        .order_by(Trade.created_at.desc()).limit(50)
    )
    return [{
        "trade_id": str(t.trade_id), "stock_code": t.stock_code, "stock_name": t.stock_name,
        "trade_type": t.trade_type, "shares": t.shares, "price": t.price, "amount": t.amount,
        "trade_date": t.trade_date.isoformat() if t.trade_date else None,
        "trade_reason": t.trade_reason, "reason_type": t.reason_type,
    } for t in result.scalars().all()]
