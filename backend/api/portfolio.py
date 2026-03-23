from typing import Optional
import csv
import io
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from backend.models import get_db, Portfolio, Holding, Trade, Insight, DecisionTask
from backend.services.market_data import get_stock_price, get_stock_info

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])


# ── Schemas ──────────────────────────────────────────────────────────────────

class HoldingCreate(BaseModel):
    stock_code: str
    stock_name: Optional[str] = None
    shares: int
    cost_price: float
    industry: Optional[str] = None


class HoldingUpdate(BaseModel):
    shares: Optional[int] = None
    cost_price: Optional[float] = None
    industry: Optional[str] = None


class TradeCreate(BaseModel):
    stock_code: str
    stock_name: Optional[str] = None
    trade_type: str  # buy / sell
    shares: int
    price: float
    trade_date: Optional[str] = None
    trade_reason: Optional[str] = None
    reason_type: Optional[str] = "manual"


# ── Helpers ───────────────────────────────────────────────────────────────────

async def recalculate_portfolio(portfolio: Portfolio, db: AsyncSession):
    """Recalculate portfolio totals after holdings change."""
    result = await db.execute(
        select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
    )
    holdings = result.scalars().all()

    total_value = sum(h.market_value for h in holdings)
    total_cost = sum(h.shares * h.cost_price for h in holdings)

    for h in holdings:
        h.weight = (h.market_value / total_value * 100) if total_value > 0 else 0

    portfolio.total_value = total_value
    portfolio.total_cost = total_cost
    await db.commit()


def holding_to_dict(h: Holding) -> dict:
    return {
        "holding_id": str(h.holding_id),
        "portfolio_id": str(h.portfolio_id),
        "stock_code": h.stock_code,
        "stock_name": h.stock_name,
        "shares": h.shares,
        "cost_price": h.cost_price,
        "current_price": h.current_price,
        "market_value": h.market_value,
        "pnl_pct": h.pnl_pct,
        "weight": round(h.weight or 0, 2),
        "industry": h.industry,
        "ai_signal": h.ai_signal,
        "ai_reason": h.ai_reason,
    }


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/{user_id}")
async def get_portfolio(user_id: str, db: AsyncSession = Depends(get_db)):
    """获取持仓列表和汇总。"""
    result = await db.execute(
        select(Portfolio).where(Portfolio.user_id == user_id)
    )
    portfolio = result.scalars().first()
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    holdings_result = await db.execute(
        select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
    )
    holdings = holdings_result.scalars().all()

    # Refresh prices from cache/market
    for h in holdings:
        price = await get_stock_price(h.stock_code)
        if price and price > 0:
            h.current_price = price
            h.market_value = h.shares * price
            h.pnl_pct = ((price - h.cost_price) / h.cost_price * 100) if h.cost_price > 0 else 0

    total_value = sum(h.market_value for h in holdings)
    total_cost = sum(h.shares * h.cost_price for h in holdings)

    # Recalculate weights
    for h in holdings:
        h.weight = (h.market_value / total_value * 100) if total_value > 0 else 0

    # Industry distribution
    industry_map: dict[str, float] = {}
    for h in holdings:
        ind = h.industry or "其他"
        industry_map[ind] = industry_map.get(ind, 0) + h.market_value

    industry_dist = [
        {"industry": k, "value": v, "pct": round(v / total_value * 100, 1) if total_value else 0}
        for k, v in industry_map.items()
    ]

    portfolio.total_value = total_value
    portfolio.total_cost = total_cost
    await db.commit()

    pnl_total = total_value - total_cost
    pnl_pct = (pnl_total / total_cost * 100) if total_cost > 0 else 0

    return {
        "portfolio_id": str(portfolio.portfolio_id),
        "name": portfolio.name,
        "total_value": round(total_value, 2),
        "total_cost": round(total_cost, 2),
        "pnl_amount": round(pnl_total, 2),
        "pnl_pct": round(pnl_pct, 2),
        "risk_score": portfolio.risk_score,
        "health_score": portfolio.health_score,
        "holdings": [holding_to_dict(h) for h in holdings],
        "industry_distribution": industry_dist,
        "pending_insights": 0,  # populated by insights service
    }


@router.post("/{user_id}/holdings")
async def add_holding(user_id: str, body: HoldingCreate, db: AsyncSession = Depends(get_db)):
    """添加持仓记录。"""
    result = await db.execute(
        select(Portfolio).where(Portfolio.user_id == user_id)
    )
    portfolio = result.scalars().first()
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    # Fetch stock info if name not provided
    stock_name = body.stock_name
    industry = body.industry
    if not stock_name:
        info = await get_stock_info(body.stock_code)
        stock_name = info.get("name", body.stock_code)
        industry = industry or info.get("industry")

    current_price = await get_stock_price(body.stock_code) or body.cost_price

    holding = Holding(
        portfolio_id=portfolio.portfolio_id,
        stock_code=body.stock_code,
        stock_name=stock_name,
        shares=body.shares,
        cost_price=body.cost_price,
        current_price=current_price,
        market_value=body.shares * current_price,
        pnl_pct=((current_price - body.cost_price) / body.cost_price * 100) if body.cost_price > 0 else 0,
        industry=industry,
    )
    db.add(holding)
    await db.flush()
    await recalculate_portfolio(portfolio, db)
    return holding_to_dict(holding)


@router.put("/{user_id}/holdings/{holding_id}")
async def update_holding(
    user_id: str, holding_id: str, body: HoldingUpdate, db: AsyncSession = Depends(get_db)
):
    """更新持仓。"""
    result = await db.execute(
        select(Holding).where(Holding.holding_id == holding_id)
    )
    holding = result.scalars().first()
    if not holding:
        raise HTTPException(status_code=404, detail="Holding not found")

    if body.shares is not None:
        holding.shares = body.shares
    if body.cost_price is not None:
        holding.cost_price = body.cost_price
    if body.industry is not None:
        holding.industry = body.industry

    holding.market_value = holding.shares * holding.current_price
    holding.pnl_pct = ((holding.current_price - holding.cost_price) / holding.cost_price * 100) if holding.cost_price > 0 else 0

    portfolio_result = await db.execute(
        select(Portfolio).where(Portfolio.portfolio_id == holding.portfolio_id)
    )
    portfolio = portfolio_result.scalars().first()
    await recalculate_portfolio(portfolio, db)
    return holding_to_dict(holding)


@router.delete("/{user_id}/holdings/{holding_id}")
async def delete_holding(user_id: str, holding_id: str, db: AsyncSession = Depends(get_db)):
    """删除持仓。"""
    result = await db.execute(
        select(Holding).where(Holding.holding_id == holding_id)
    )
    holding = result.scalars().first()
    if not holding:
        raise HTTPException(status_code=404, detail="Holding not found")

    portfolio_result = await db.execute(
        select(Portfolio).where(Portfolio.portfolio_id == holding.portfolio_id)
    )
    portfolio = portfolio_result.scalars().first()

    stock_code = holding.stock_code

    await db.delete(holding)
    await db.flush()
    await recalculate_portfolio(portfolio, db)

    # Clean up related insights and tasks for this stock
    ins_result = await db.execute(
        select(Insight).where(
            Insight.user_id == user_id,
            Insight.related_stock == stock_code,
        )
    )
    for ins in ins_result.scalars().all():
        await db.delete(ins)

    task_result = await db.execute(
        select(DecisionTask).where(
            DecisionTask.user_id == user_id,
            DecisionTask.stock_code == stock_code,
        )
    )
    for task in task_result.scalars().all():
        await db.delete(task)

    await db.commit()
    return {"success": True}


@router.post("/{user_id}/import")
async def import_csv(user_id: str, file: UploadFile = File(...), db: AsyncSession = Depends(get_db)):
    """CSV 批量导入持仓。格式: stock_code,stock_name,shares,cost_price,industry"""
    result = await db.execute(
        select(Portfolio).where(Portfolio.user_id == user_id)
    )
    portfolio = result.scalars().first()
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    content = await file.read()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))

    added, errors = [], []
    for i, row in enumerate(reader, 1):
        try:
            stock_code = row.get("stock_code", "").strip()
            shares = int(row.get("shares", 0))
            cost_price = float(row.get("cost_price", 0))
            if not stock_code or shares <= 0 or cost_price <= 0:
                errors.append(f"Row {i}: invalid data")
                continue

            current_price = await get_stock_price(stock_code) or cost_price
            holding = Holding(
                portfolio_id=portfolio.portfolio_id,
                stock_code=stock_code,
                stock_name=row.get("stock_name", stock_code),
                shares=shares,
                cost_price=cost_price,
                current_price=current_price,
                market_value=shares * current_price,
                pnl_pct=(current_price - cost_price) / cost_price * 100,
                industry=row.get("industry"),
            )
            db.add(holding)
            added.append(stock_code)
        except Exception as e:
            errors.append(f"Row {i}: {str(e)}")

    await db.flush()
    await recalculate_portfolio(portfolio, db)
    return {"added": added, "errors": errors}


@router.get("/{user_id}/optimize")
async def optimize_portfolio_endpoint(user_id: str, db: AsyncSession = Depends(get_db)):
    """Run Markowitz portfolio optimization on current holdings."""
    from backend.services.portfolio_optimizer import optimize_portfolio

    port_result = await db.execute(
        select(Portfolio).where(Portfolio.user_id == user_id)
    )
    portfolio = port_result.scalars().first()
    if not portfolio:
        return {"error": "No portfolio found"}

    hold_result = await db.execute(
        select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
    )
    holdings = hold_result.scalars().all()
    if len(holdings) < 2:
        return {"error": "Need at least 2 holdings for optimization"}

    stock_codes = [h.stock_code for h in holdings]
    current_weights = {h.stock_code: h.weight or 0 for h in holdings}

    result = await optimize_portfolio(stock_codes, current_weights)
    return result
