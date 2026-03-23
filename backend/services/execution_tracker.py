"""
Trade Execution Tracker — closed-loop from insight → execution → P&L tracking.
"""
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models import ActionRun, TradeExecution
from backend.services.execution_service import apply_execution, cancel_execution, plan_execution


async def create_execution(
    user_id: str, stock_code: str, action: str,
    quantity: int, price: float,
    insight_id: str | None = None, notes: str | None = None,
    db: AsyncSession = None,
) -> dict:
    """Create a new audited trade execution plan."""
    return await plan_execution(
        user_id,
        stock_code,
        action,
        db,
        quantity=quantity,
        price=price,
        insight_id=insight_id,
        notes=notes,
        source_type="manual",
    )


async def update_execution_status(
    execution_id: str, status: str, db: AsyncSession,
) -> dict | None:
    """Update execution status and apply audited portfolio mutations."""
    result = await db.execute(
        select(TradeExecution).where(TradeExecution.execution_id == execution_id)
    )
    execution = result.scalars().first()
    if not execution:
        return None

    if status == "executed":
        return await apply_execution(execution_id, db)
    if status == "cancelled":
        return await cancel_execution(execution_id, db)
    return None


async def get_execution_history(
    user_id: str, db: AsyncSession, limit: int = 50,
) -> list[dict]:
    """Get execution history with action-plan context and P&L annotations."""
    result = await db.execute(
        select(TradeExecution).where(
            TradeExecution.user_id == user_id
        ).order_by(TradeExecution.created_at.desc()).limit(limit)
    )
    executions = result.scalars().all()

    action_result = await db.execute(
        select(ActionRun).where(ActionRun.user_id == user_id)
    )
    actions = {
        str(item.execution_id): item
        for item in action_result.scalars().all()
        if item.execution_id
    }

    from backend.services.execution_service import _serialize_execution

    items = []
    for execution in executions:
        items.append(await _serialize_execution(execution, actions.get(str(execution.execution_id))))
    return items
