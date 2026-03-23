"""WebSocket endpoint for real-time portfolio price updates + task monitoring."""
import asyncio
import json
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from backend.services.market_data import get_stock_price
from backend.models.database import AsyncSessionLocal
from backend.models import Portfolio, Holding
from sqlalchemy import select

router = APIRouter()


@router.websocket("/ws/portfolio/{user_id}")
async def portfolio_ws(websocket: WebSocket, user_id: str):
    await websocket.accept()
    try:
        while True:
            # Get holdings — session scoped tightly to avoid holding it during sleep
            updates = []
            total_value_snap = 0
            price_map: dict[str, float] = {}
            async with AsyncSessionLocal() as db:
                port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
                portfolio = port_result.scalars().first()
                if not portfolio:
                    pass  # no portfolio yet, will sleep below
                else:
                    hold_result = await db.execute(select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id))
                    holdings = hold_result.scalars().all()

                    total_value = 0
                    for h in holdings:
                        price = await get_stock_price(h.stock_code)
                        if price:
                            price_map[h.stock_code] = price
                        if price and price != h.current_price:
                            pnl_pct = (price - h.cost_price) / h.cost_price * 100 if h.cost_price > 0 else 0
                            mv = price * h.shares
                            updates.append({
                                "stock_code": h.stock_code,
                                "current_price": price,
                                "pnl_pct": round(pnl_pct, 2),
                                "market_value": round(mv, 2),
                                "change": round(price - h.current_price, 2),
                            })
                            # Update DB
                            h.current_price = price
                            h.pnl_pct = round(pnl_pct, 2)
                            h.market_value = round(mv, 2)
                            total_value += mv
                        else:
                            total_value += h.market_value or 0

                    if updates:
                        # Recalculate weights
                        for h in holdings:
                            h.weight = round((h.market_value or 0) / total_value * 100, 2) if total_value > 0 else 0
                        portfolio.total_value = round(total_value, 2)
                        await db.commit()
                    total_value_snap = total_value

            # Send price update outside db session
            if updates:
                await websocket.send_json({
                    "type": "price_update",
                    "updates": updates,
                    "total_value": round(total_value_snap, 2),
                    "timestamp": asyncio.get_running_loop().time(),
                })

            # Check decision task conditions using the prices we already fetched
            try:
                async with AsyncSessionLocal() as db:
                    from backend.services.task_monitor import check_pending_tasks, create_trigger_insight
                    triggered = await check_pending_tasks(user_id, db, price_map)
                    for t in triggered:
                        await create_trigger_insight(user_id, t, db)
                        # Push task_triggered event to frontend
                        await websocket.send_json({
                            "type": "task_triggered",
                            "task": t,
                        })
            except Exception as e:
                print(f"[ws] Task monitor error: {e}")

            await asyncio.sleep(30)  # Update every 30 seconds
    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"[ws] Error: {e}")
