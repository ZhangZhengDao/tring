"""Decision Task API — CRUD + condition monitoring + trade execution endpoints."""
from typing import Optional
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from backend.models import ActionRun, TradeExecution, get_db, DecisionTask, Holding, Portfolio
from backend.services.decision_case_service import link_task_to_case, resolve_case_id
from backend.services.execution_tracker import (
    create_execution, update_execution_status, get_execution_history,
)
from backend.services.execution_service import plan_execution_from_task, _serialize_execution

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class TaskCreate(BaseModel):
    insight_id: Optional[str] = None
    decision_case_id: Optional[str] = None
    stock_code: str
    stock_name: Optional[str] = None
    action_type: str  # reduce / sell / buy / add / stoploss / monitor
    adopted_label: Optional[str] = None
    condition_type: str  # price_above / price_below / pnl_reach / weight_exceed
    condition_value: float
    condition_description: Optional[str] = None
    note: Optional[str] = ""
    expires_days: int = 30  # default 30 days


class TaskUpdate(BaseModel):
    condition_type: Optional[str] = None
    condition_value: Optional[float] = None
    condition_description: Optional[str] = None
    note: Optional[str] = None
    status: Optional[str] = None


# ── Helpers ───────────────────────────────────────────────────────────────────

def task_to_dict(t: DecisionTask) -> dict:
    return {
        "task_id": str(t.task_id),
        "user_id": str(t.user_id),
        "insight_id": str(t.insight_id) if t.insight_id else None,
        "decision_case_id": str(t.decision_case_id) if t.decision_case_id else None,
        "stock_code": t.stock_code,
        "stock_name": t.stock_name or "",
        "action_type": t.action_type,
        "adopted_label": t.adopted_label,
        "condition_type": t.condition_type,
        "condition_value": t.condition_value,
        "condition_description": t.condition_description or "",
        "status": t.status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "triggered_at": t.triggered_at.isoformat() if t.triggered_at else None,
        "executed_at": t.executed_at.isoformat() if t.executed_at else None,
        "expires_at": t.expires_at.isoformat() if t.expires_at else None,
        "note": t.note or "",
        "price_at_creation": t.price_at_creation,
    }


def build_condition_description(condition_type: str, condition_value: float, stock_code: str) -> str:
    desc_map = {
        "price_above": f"{stock_code} 价格突破 {condition_value:.2f} 元",
        "price_below": f"{stock_code} 价格跌破 {condition_value:.2f} 元",
        "pnl_reach": f"{stock_code} 盈亏达到 {condition_value:+.1f}%",
        "weight_exceed": f"{stock_code} 仓位超过 {condition_value:.1f}%",
    }
    return desc_map.get(condition_type, f"{condition_type}: {condition_value}")


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/{user_id}")
async def get_tasks(
    user_id: str,
    status: Optional[str] = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """获取用户的决策任务列表。"""
    query = select(DecisionTask).where(DecisionTask.user_id == user_id)
    if status:
        query = query.where(DecisionTask.status == status)
    query = query.order_by(DecisionTask.created_at.desc()).limit(limit)
    result = await db.execute(query)
    items = result.scalars().all()
    return [task_to_dict(t) for t in items]


@router.post("/{user_id}")
async def create_task(
    user_id: str,
    body: TaskCreate,
    db: AsyncSession = Depends(get_db),
):
    """创建决策任务（手动或由采纳流程自动创建）。"""
    from backend.services.market_data import get_stock_price

    # Get current price for snapshot
    price = await get_stock_price(body.stock_code)

    desc = body.condition_description or build_condition_description(
        body.condition_type, body.condition_value, body.stock_code
    )

    task = DecisionTask(
        user_id=user_id,
        insight_id=body.insight_id,
        decision_case_id=body.decision_case_id or await resolve_case_id(db, insight_id=body.insight_id),
        stock_code=body.stock_code,
        stock_name=body.stock_name,
        action_type=body.action_type,
        adopted_label=body.adopted_label,
        condition_type=body.condition_type,
        condition_value=body.condition_value,
        condition_description=desc,
        note=body.note or "",
        price_at_creation=price,
        expires_at=datetime.now(timezone.utc) + timedelta(days=body.expires_days),
    )
    db.add(task)
    await db.flush()
    await link_task_to_case(task, db, case_id=str(task.decision_case_id) if task.decision_case_id else None)
    await db.commit()
    await db.refresh(task)
    return task_to_dict(task)


@router.patch("/{task_id}")
async def update_task(
    task_id: str,
    body: TaskUpdate,
    db: AsyncSession = Depends(get_db),
):
    """更新任务条件或状态。"""
    result = await db.execute(
        select(DecisionTask).where(DecisionTask.task_id == task_id)
    )
    task = result.scalars().first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if body.condition_type is not None:
        task.condition_type = body.condition_type
    if body.condition_value is not None:
        task.condition_value = body.condition_value
    if body.condition_description is not None:
        task.condition_description = body.condition_description
    if body.note is not None:
        task.note = body.note
    if body.status is not None:
        task.status = body.status
        if body.status == "executed":
            task.executed_at = datetime.now(timezone.utc)
        elif body.status == "cancelled":
            pass

    await db.commit()
    await db.refresh(task)
    return task_to_dict(task)


@router.patch("/{task_id}/execute")
async def mark_executed(task_id: str, db: AsyncSession = Depends(get_db)):
    """Create an audited execution plan for a triggered task, or close info-only tasks."""
    result = await db.execute(
        select(DecisionTask).where(DecisionTask.task_id == task_id)
    )
    task = result.scalars().first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    existing_result = await db.execute(
        select(ActionRun)
        .where(ActionRun.task_id == task_id)
        .order_by(ActionRun.created_at.desc())
    )
    existing = existing_result.scalars().first()
    if existing and existing.execution_id:
        exec_result = await db.execute(
            select(TradeExecution).where(TradeExecution.execution_id == existing.execution_id)
        )
        execution = exec_result.scalars().first()
        return {
            "success": True,
            "mode": "existing_execution",
            "execution": await _serialize_execution(execution, existing),
        }

    try:
        planned = await plan_execution_from_task(task_id, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not planned.get("execution_id"):
        task.status = "executed"
        task.executed_at = datetime.now(timezone.utc)
        await db.commit()
        return {
            "success": True,
            "mode": "info_only",
            "action_run": planned.get("action_run"),
        }

    return {
        "success": True,
        "mode": "execution_planned",
        "execution": planned,
    }


@router.delete("/{task_id}")
async def delete_task(task_id: str, db: AsyncSession = Depends(get_db)):
    """删除任务。"""
    result = await db.execute(
        select(DecisionTask).where(DecisionTask.task_id == task_id)
    )
    task = result.scalars().first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    await db.delete(task)
    await db.commit()
    return {"success": True}


@router.get("/{user_id}/summary")
async def get_task_summary(user_id: str, db: AsyncSession = Depends(get_db)):
    """获取任务统计概览。"""
    result = await db.execute(
        select(DecisionTask).where(DecisionTask.user_id == user_id)
    )
    tasks = result.scalars().all()

    pending = sum(1 for t in tasks if t.status == "pending")
    triggered = sum(1 for t in tasks if t.status == "triggered")
    executed = sum(1 for t in tasks if t.status == "executed")
    expired = sum(1 for t in tasks if t.status == "expired")

    return {
        "total": len(tasks),
        "pending": pending,
        "triggered": triggered,
        "executed": executed,
        "expired": expired,
    }


# ── Trade Execution Endpoints ────────────────────────────────────────────────

class ExecutionCreate(BaseModel):
    stock_code: str
    action: str          # buy / sell / hold
    quantity: int = 0
    price: float = 0
    insight_id: Optional[str] = None
    notes: Optional[str] = None


class ExecutionUpdate(BaseModel):
    status: str  # executed / cancelled


@router.post("/execute/{user_id}")
async def create_trade_execution(
    user_id: str,
    body: ExecutionCreate,
    db: AsyncSession = Depends(get_db),
):
    """Create a trade execution record (from insight or manual)."""
    result = await create_execution(
        user_id=user_id,
        stock_code=body.stock_code,
        action=body.action,
        quantity=body.quantity,
        price=body.price,
        insight_id=body.insight_id,
        notes=body.notes,
        db=db,
    )
    return result


@router.put("/execute/{execution_id}")
async def update_trade_execution(
    execution_id: str,
    body: ExecutionUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update execution status (executed / cancelled)."""
    result = await update_execution_status(execution_id, body.status, db)
    if not result:
        raise HTTPException(status_code=404, detail="Execution not found")
    return result


@router.get("/executions/{user_id}")
async def get_trade_executions(
    user_id: str,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """Get trade execution history with P&L tracking."""
    return await get_execution_history(user_id, db, limit=limit)
