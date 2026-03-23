"""
Decision Task condition monitor — checks pending tasks against live market data.
Can be called from WebSocket price loop or scheduler.
"""
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import DecisionTask, Holding, Portfolio, Insight
from backend.models.models import new_uuid


async def check_pending_tasks(user_id: str, db: AsyncSession, price_map: dict[str, float] | None = None) -> list[dict]:
    """
    Check all pending tasks for a user. Returns list of newly triggered tasks.
    price_map: optional {stock_code: current_price} to avoid redundant API calls.
    """
    result = await db.execute(
        select(DecisionTask).where(
            DecisionTask.user_id == user_id,
            DecisionTask.status == "pending",
        )
    )
    tasks = result.scalars().all()
    if not tasks:
        return []

    # Build price map if not provided
    if price_map is None:
        from backend.services.market_data import get_stock_price
        price_map = {}
        codes = {t.stock_code for t in tasks}
        for code in codes:
            p = await get_stock_price(code)
            if p:
                price_map[code] = p

    # Get holding weights for weight-based conditions
    weight_map: dict[str, float] = {}
    port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
    portfolio = port_result.scalars().first()
    if portfolio:
        hold_result = await db.execute(
            select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
        )
        for h in hold_result.scalars().all():
            weight_map[h.stock_code] = h.weight or 0

    now = datetime.now(timezone.utc)
    triggered = []

    for task in tasks:
        # Check expiry (handle naive datetimes from SQLite)
        expires = task.expires_at
        if expires and expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires and now > expires:
            task.status = "expired"
            continue

        price = price_map.get(task.stock_code)
        is_triggered = False

        if task.condition_type == "price_above" and price:
            is_triggered = price >= task.condition_value

        elif task.condition_type == "price_below" and price:
            is_triggered = price <= task.condition_value

        elif task.condition_type == "pnl_reach" and price and task.price_at_creation:
            pnl = (price - task.price_at_creation) / task.price_at_creation * 100
            is_triggered = pnl >= task.condition_value if task.condition_value > 0 else pnl <= task.condition_value

        elif task.condition_type == "weight_exceed":
            weight = weight_map.get(task.stock_code, 0)
            is_triggered = weight >= task.condition_value

        if is_triggered:
            task.status = "triggered"
            task.triggered_at = now
            triggered.append({
                "task_id": str(task.task_id),
                "stock_code": task.stock_code,
                "stock_name": task.stock_name or task.stock_code,
                "action_type": task.action_type,
                "adopted_label": task.adopted_label,
                "condition_description": task.condition_description,
                "current_price": price,
            })

    if triggered:
        await db.commit()

    return triggered


async def create_trigger_insight(user_id: str, triggered_task: dict, db: AsyncSession) -> None:
    """Create a new urgent insight when a task condition is triggered."""
    stock_name = triggered_task["stock_name"]
    stock_code = triggered_task["stock_code"]
    action = triggered_task["action_type"]
    condition = triggered_task["condition_description"]
    current_price = triggered_task.get("current_price")

    price_str = f"，当前价 ¥{current_price:.2f}" if current_price else ""

    action_labels = {
        "sell": "卖出",
        "reduce": "减仓",
        "buy": "买入",
        "add": "加仓",
        "stoploss": "止损",
        "monitor": "关注",
        "diversify": "分散",
        "rebalance": "调仓",
    }
    action_label = action_labels.get(action, action)

    insight = Insight(
        user_id=user_id,
        urgency="urgent",
        title=f"任务触发：{stock_name} 达到{action_label}条件",
        body=f"你设定的监控条件已满足：{condition}{price_str}。"
             f"原始决策「{triggered_task.get('adopted_label', '')}」建议你立即执行。",
        actions=[
            {
                "label": f"立即执行{action_label}",
                "action": action,
                "target_stock": stock_code,
                "impact": f"按照原定计划执行{action_label}操作",
                "prompt": f"帮我执行{stock_name}的{action_label}操作，当前价格{price_str}",
            },
            {
                "label": "暂不操作，继续监控",
                "action": "monitor",
                "target_stock": stock_code,
                "impact": "保持现状，条件可能继续变化",
                "prompt": f"分析{stock_name}当前是否应该执行{action_label}，还是继续等待",
            },
        ],
        related_stock=stock_code,
        confidence=85,
    )
    db.add(insight)
    await db.commit()
