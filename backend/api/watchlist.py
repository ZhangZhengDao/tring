from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import get_db, Watchlist, Portfolio, Holding
from backend.services.scoring import score_stock
from backend.services.market_data import get_stock_price, get_stock_info

router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


class WatchlistAdd(BaseModel):
    stock_code: str
    stock_name: Optional[str] = None


class AlertCondition(BaseModel):
    price_above: Optional[float] = None
    price_below: Optional[float] = None
    signal_change: Optional[bool] = False


def watch_to_dict(w: Watchlist, is_held: bool = False) -> dict:
    return {
        "watch_id": str(w.watch_id),
        "user_id": str(w.user_id),
        "stock_code": w.stock_code,
        "stock_name": w.stock_name,
        "ai_score": w.ai_score,
        "signal": w.signal,
        "signal_title": w.signal_title,
        "signal_reason": w.signal_reason,
        "suggested_weight": w.suggested_weight,
        "reference_price": w.reference_price,
        "stop_loss": w.stop_loss,
        "key_risks": w.key_risks or [],
        "alert_condition": w.alert_condition or {},
        "last_scanned_at": w.last_scanned_at.isoformat() if w.last_scanned_at else None,
        "is_held": is_held,
    }


@router.get("/{user_id}")
async def get_watchlist(
    user_id: str,
    signal: Optional[str] = None,  # filter: buy / wait / avoid
    sort: Optional[str] = "score",
    db: AsyncSession = Depends(get_db),
):
    """获取自选股列表（含评分）。"""
    query = select(Watchlist).where(Watchlist.user_id == user_id)
    if signal:
        query = query.where(Watchlist.signal == signal)
    result = await db.execute(query)
    items = result.scalars().all()

    if sort == "score":
        items = sorted(items, key=lambda x: x.ai_score or 0, reverse=True)

    # Check which stocks are held in portfolio
    held_codes: set[str] = set()
    port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
    portfolio = port_result.scalars().first()
    if portfolio:
        hold_result = await db.execute(select(Holding.stock_code).where(Holding.portfolio_id == portfolio.portfolio_id))
        held_codes = {row[0] for row in hold_result.all()}

    return [watch_to_dict(w, is_held=w.stock_code in held_codes) for w in items]


@router.post("/{user_id}")
async def add_to_watchlist(
    user_id: str,
    body: WatchlistAdd,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """添加自选股。"""
    # Check if already exists
    result = await db.execute(
        select(Watchlist).where(
            Watchlist.user_id == user_id,
            Watchlist.stock_code == body.stock_code,
        )
    )
    if result.scalars().first():
        raise HTTPException(status_code=409, detail="Stock already in watchlist")

    stock_name = body.stock_name
    if not stock_name:
        info = await get_stock_info(body.stock_code)
        stock_name = info.get("name", body.stock_code)

    watch = Watchlist(
        user_id=user_id,
        stock_code=body.stock_code,
        stock_name=stock_name,
    )
    db.add(watch)
    await db.commit()
    await db.refresh(watch)

    # Trigger async scoring
    background_tasks.add_task(run_stock_scan, str(watch.watch_id), user_id, body.stock_code)
    return watch_to_dict(watch)


@router.delete("/{user_id}/{code}")
async def remove_from_watchlist(user_id: str, code: str, db: AsyncSession = Depends(get_db)):
    """移除自选股。"""
    result = await db.execute(
        select(Watchlist).where(
            Watchlist.user_id == user_id,
            Watchlist.stock_code == code,
        )
    )
    watch = result.scalars().first()
    if not watch:
        raise HTTPException(status_code=404, detail="Not found")
    await db.delete(watch)
    await db.commit()
    return {"success": True}


@router.post("/{user_id}/scan")
async def scan_all(user_id: str, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    """手动触发全量扫描。"""
    result = await db.execute(
        select(Watchlist).where(Watchlist.user_id == user_id)
    )
    items = result.scalars().all()
    for w in items:
        background_tasks.add_task(run_stock_scan, str(w.watch_id), user_id, w.stock_code)
    return {"message": f"Scanning {len(items)} stocks...", "count": len(items)}


@router.put("/{user_id}/{code}/alert")
async def set_alert(user_id: str, code: str, body: AlertCondition, db: AsyncSession = Depends(get_db)):
    """设置自定义提醒条件。"""
    result = await db.execute(
        select(Watchlist).where(
            Watchlist.user_id == user_id,
            Watchlist.stock_code == code,
        )
    )
    watch = result.scalars().first()
    if not watch:
        raise HTTPException(status_code=404, detail="Not found")

    watch.alert_condition = body.model_dump(exclude_none=True)
    await db.commit()
    return watch_to_dict(watch)


async def run_stock_scan(watch_id: str, user_id: str, stock_code: str):
    """Background task: score a single stock and update watchlist."""
    from datetime import datetime, timezone
    from backend.models.database import AsyncSessionLocal
    try:
        async with AsyncSessionLocal() as db:
            result = await score_stock(stock_code, user_id, db)
            watch_result = await db.execute(
                select(Watchlist).where(Watchlist.watch_id == watch_id)
            )
            watch = watch_result.scalars().first()
            if watch and result:
                watch.ai_score = result.get("score", 0)
                watch.signal = result.get("signal", "wait")
                watch.signal_title = result.get("title")
                watch.signal_reason = result.get("reason")
                watch.suggested_weight = result.get("suggested_weight")
                watch.reference_price = result.get("reference_price")
                watch.stop_loss = result.get("stop_loss")
                watch.key_risks = result.get("key_risks", [])
                watch.last_scanned_at = datetime.now(timezone.utc)
                # Fix missing stock names
                if not watch.stock_name or watch.stock_name == watch.stock_code:
                    info = await get_stock_info(stock_code)
                    name = info.get("name", stock_code)
                    if name and name != stock_code:
                        watch.stock_name = name
                # Record signal history for backtesting
                from backend.models.models import SignalHistory
                from backend.services.market_data import get_stock_price
                price = await get_stock_price(stock_code)
                history = SignalHistory(
                    user_id=user_id,
                    stock_code=stock_code,
                    stock_name=watch.stock_name,
                    signal=result.get("signal", "wait"),
                    ai_score=result.get("score", 0),
                    price_at_signal=price,
                )
                db.add(history)
                await db.commit()
    except Exception as e:
        print(f"Error scanning {stock_code}: {e}")
