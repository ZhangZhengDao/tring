from typing import Optional
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import get_db, Insight, Holding, Portfolio, Watchlist, DecisionTask
from backend.services.memory_service import record_insight_decision
from backend.services.decision_case_service import link_task_to_case, mark_case_adopted

router = APIRouter(prefix="/api/insights", tags=["insights"])


def insight_to_dict(i: Insight, stock_names: dict[str, str] | None = None) -> dict:
    code = i.related_stock
    name = (stock_names or {}).get(code, "") if code else ""
    display = f"{name}({code})" if name else (code or "")
    return {
        "insight_id": str(i.insight_id),
        "user_id": str(i.user_id),
        "decision_case_id": str(i.decision_case_id) if i.decision_case_id else None,
        "urgency": i.urgency,
        "title": i.title,
        "body": i.body,
        "actions": i.actions or [],
        "related_stock": display,
        "related_stock_code": code,
        "triggered_at": i.triggered_at.isoformat() if i.triggered_at else None,
        "is_read": i.is_read,
        "is_adopted": i.is_adopted,
        "outcome_pct": i.outcome_pct,
        "adopted_option": i.adopted_option,
        "ai_response": i.ai_response,
        "confidence": i.confidence,
    }


@router.get("/{user_id}")
async def get_insights(
    user_id: str,
    unread_only: bool = False,
    urgency: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    """获取主动洞察列表。"""
    # Build stock code → name map from holdings + watchlist
    stock_names: dict[str, str] = {}
    try:
        port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
        portfolio = port_result.scalars().first()
        if portfolio:
            hold_result = await db.execute(select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id))
            for h in hold_result.scalars().all():
                stock_names[h.stock_code] = h.stock_name or ""
        watch_result = await db.execute(select(Watchlist).where(Watchlist.user_id == user_id))
        for w in watch_result.scalars().all():
            if w.stock_code not in stock_names:
                stock_names[w.stock_code] = w.stock_name or ""
    except Exception:
        pass

    query = select(Insight).where(Insight.user_id == user_id)
    if unread_only:
        query = query.where(Insight.is_read == False)
    if urgency:
        query = query.where(Insight.urgency == urgency)
    query = query.order_by(Insight.triggered_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    items = result.scalars().all()
    return [insight_to_dict(i, stock_names) for i in items]


@router.post("/{user_id}/scan")
async def trigger_proactive_scan(
    user_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """触发主动分析引擎扫描，生成决策卡片。"""
    background_tasks.add_task(_run_scan_bg, user_id)
    return {"message": "Proactive scan started", "status": "scanning"}


async def _run_scan_bg(user_id: str):
    """Background task for proactive scan with its own DB session."""
    from backend.models.database import AsyncSessionLocal
    from backend.services.proactive_engine import run_proactive_scan
    try:
        async with AsyncSessionLocal() as db:
            results = await run_proactive_scan(user_id, db, trigger="manual_scan")
            print(f"[proactive] Generated {len(results)} decisions for {user_id}")
    except Exception as e:
        print(f"[proactive] Scan error: {e}")


@router.patch("/{insight_id}/read")
async def mark_read(insight_id: str, db: AsyncSession = Depends(get_db)):
    """标记洞察已读。"""
    result = await db.execute(
        select(Insight).where(Insight.insight_id == insight_id)
    )
    insight = result.scalars().first()
    if not insight:
        raise HTTPException(status_code=404, detail="Not found")
    insight.is_read = True
    await db.commit()
    return {"success": True}


@router.patch("/{insight_id}/adopt")
async def mark_adopted(insight_id: str, adopted: bool = True, option_label: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    """标记采纳/忽略，并将决策写入操作记忆。采纳时自动创建决策任务。"""
    result = await db.execute(
        select(Insight).where(Insight.insight_id == insight_id)
    )
    insight = result.scalars().first()
    if not insight:
        raise HTTPException(status_code=404, detail="Not found")
    insight.is_adopted = adopted
    if option_label:
        insight.adopted_option = option_label
    # Record into operational memory
    await record_insight_decision(str(insight.user_id), insight, adopted, db)
    if adopted and insight.decision_case_id:
        await mark_case_adopted(str(insight.decision_case_id), db, selected_option=option_label)

    # Auto-create DecisionTask when user adopts an option
    task_data = None
    if adopted and option_label and insight.actions:
        selected = next((a for a in insight.actions if a.get("label") == option_label), None)
        if selected:
            task = await _create_task_from_option(
                user_id=str(insight.user_id),
                insight=insight,
                option=selected,
                db=db,
            )
            if task:
                task_data = {
                    "task_id": str(task.task_id),
                    "condition_type": task.condition_type,
                    "condition_value": task.condition_value,
                    "condition_description": task.condition_description,
                }

    await db.commit()
    return {"success": True, "task": task_data}


async def _create_task_from_option(
    user_id: str, insight: Insight, option: dict, db: AsyncSession
) -> Optional[DecisionTask]:
    """Infer monitoring condition from the adopted option and create a task."""
    from backend.services.market_data import get_stock_price

    action = option.get("action", "monitor")
    stock_code = option.get("target_stock") or insight.related_stock
    if not stock_code:
        return None

    # Get current price
    price = await get_stock_price(stock_code)
    if not price:
        price = 0

    # Infer condition based on action type
    condition_type, condition_value, description = _infer_condition(action, price, option, insight)

    # Get stock name from holdings or watchlist
    stock_name = ""
    port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
    portfolio = port_result.scalars().first()
    if portfolio:
        h_result = await db.execute(
            select(Holding).where(
                Holding.portfolio_id == portfolio.portfolio_id,
                Holding.stock_code == stock_code,
            )
        )
        holding = h_result.scalars().first()
        if holding:
            stock_name = holding.stock_name or ""

    task = DecisionTask(
        user_id=user_id,
        insight_id=str(insight.insight_id),
        decision_case_id=str(insight.decision_case_id) if insight.decision_case_id else None,
        stock_code=stock_code,
        stock_name=stock_name,
        action_type=action,
        adopted_label=option.get("label", ""),
        condition_type=condition_type,
        condition_value=condition_value,
        condition_description=description,
        price_at_creation=price,
        expires_at=datetime.now(timezone.utc) + timedelta(days=30),
    )
    db.add(task)
    await db.flush()
    await link_task_to_case(task, db, case_id=str(task.decision_case_id) if task.decision_case_id else None)
    return task


def _infer_condition(action: str, price: float, option: dict, insight: Insight) -> tuple[str, float, str]:
    """Infer condition_type, condition_value, description from action and context.
    Thresholds are adjusted based on current market state.
    """
    # Get market state multipliers for adaptive thresholds
    try:
        from backend.services.market_state import _market_state_cache, get_state_multipliers
        state = _market_state_cache.get("state", "sideways")
        mults = get_state_multipliers(state)
    except Exception:
        mults = {"stop_loss_mult": 0.85, "buy_threshold_mult": 1.0, "sell_threshold_mult": 1.03}

    if action in ("sell", "reduce"):
        sell_mult = mults.get("sell_threshold_mult", 1.03)
        target = round(price * sell_mult, 2) if price else 0
        return "price_above", target, f"价格回升至 ¥{target}，可执行减仓"

    if action == "buy" or action == "add":
        buy_mult = 2 - mults.get("buy_threshold_mult", 1.0)  # invert: higher bar → lower dip target
        target = round(price * min(0.98, buy_mult), 2) if price else 0
        return "price_below", target, f"价格回落至 ¥{target}，可考虑买入"

    if action == "stoploss":
        stop_mult = mults.get("stop_loss_mult", 0.85)
        target = round(price * stop_mult, 2) if price else 0
        return "price_below", target, f"价格跌破止损线 ¥{target}"

    if action == "monitor":
        target = round(price * 1.05, 2) if price else 0
        return "price_above", target, f"价格突破 ¥{target}，需要重新评估"

    if action == "diversify" or action == "rebalance":
        return "weight_exceed", 35.0, "行业集中度超过 35%，需要分散"

    # Default: price monitor
    target = round(price * 1.05, 2) if price else 0
    return "price_above", target, f"价格变动超过 5%，请关注"


class SaveResponseBody(BaseModel):
    ai_response: str


@router.patch("/{insight_id}/response")
async def save_ai_response(insight_id: str, body: SaveResponseBody, db: AsyncSession = Depends(get_db)):
    """保存 AI 对决策的详细建议回复。"""
    result = await db.execute(
        select(Insight).where(Insight.insight_id == insight_id)
    )
    insight = result.scalars().first()
    if not insight:
        raise HTTPException(status_code=404, detail="Not found")
    # Truncate to first 500 chars to keep it concise
    insight.ai_response = body.ai_response[:500] if len(body.ai_response) > 500 else body.ai_response
    await db.commit()
    return {"success": True}


@router.delete("/{user_id}/clear")
async def clear_insights(user_id: str, db: AsyncSession = Depends(get_db)):
    """清除所有已读洞察（保留未读）。"""
    result = await db.execute(
        select(Insight).where(
            Insight.user_id == user_id,
            Insight.is_read == True,
        )
    )
    items = result.scalars().all()
    for item in items:
        await db.delete(item)
    await db.commit()
    return {"deleted": len(items)}


@router.get("/{user_id}/analyzer-stats")
async def get_analyzer_stats(user_id: str, db: AsyncSession = Depends(get_db)):
    """Get per-analyzer accuracy metrics."""
    from backend.services.quality_feedback import get_all_analyzer_stats
    stats = await get_all_analyzer_stats(user_id, db)
    return stats
