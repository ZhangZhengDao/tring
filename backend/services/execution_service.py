"""Execution planning and application service."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import (
    ActionRun,
    DecisionTask,
    Holding,
    Insight,
    Portfolio,
    Trade,
    TradeExecution,
)
from backend.services.decision_case_service import (
    ensure_manual_case,
    get_case,
    resolve_case_id,
    update_case_from_execution,
    update_case_from_plan,
)
from backend.services.digital_twin import get_portfolio_twin_context, get_stock_decision_context
from backend.services.market_data import get_stock_info, get_stock_price
from backend.services.regime_engine import build_regime_profile
from backend.services.risk_engine import build_risk_snapshot


_BUY_ACTIONS = {"buy", "add"}
_SELL_ACTIONS = {"sell", "reduce", "stoploss"}
_INFO_ACTIONS = {"hold", "monitor", "rebalance", "rebalance_smart", "diversify", "hedge"}


def normalize_action(action: str) -> str:
    action = (action or "").strip().lower()
    if action in _BUY_ACTIONS:
        return "buy"
    if action in _SELL_ACTIONS:
        return "sell"
    return "hold"


def is_tradable_action(action: str) -> bool:
    return (action or "").strip().lower() in _BUY_ACTIONS | _SELL_ACTIONS | {"hold"}


def _round_lot(quantity: float | int) -> int:
    qty = int(quantity or 0)
    if qty <= 0:
        return 0
    if qty < 100:
        return qty
    return (qty // 100) * 100


def _match_case_option(case_options: list[dict[str, Any]] | None, requested_action: str, normalized_action: str) -> dict[str, Any] | None:
    options = list(case_options or [])
    if not options:
        return None
    requested = str(requested_action or "").strip().lower()
    normalized = str(normalized_action or "").strip().lower()
    for option in options:
        label = str(option.get("label") or "").strip().lower()
        action = str(option.get("action") or "").strip().lower()
        if requested and requested == label:
            return option
        if requested and requested == action:
            return option
    for option in options:
        if str(option.get("action") or "").strip().lower() == normalized:
            return option
    return options[0]


def _serialize_dt(value: datetime | None) -> str | None:
    if not value:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


async def _get_portfolio(user_id: str, db: AsyncSession) -> Portfolio | None:
    result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
    return result.scalars().first()


async def _get_holding(portfolio_id: str, stock_code: str, db: AsyncSession) -> Holding | None:
    result = await db.execute(
        select(Holding).where(
            Holding.portfolio_id == portfolio_id,
            Holding.stock_code == stock_code,
        )
    )
    return result.scalars().first()


async def _get_holdings(portfolio_id: str, db: AsyncSession) -> list[Holding]:
    result = await db.execute(
        select(Holding).where(Holding.portfolio_id == portfolio_id)
    )
    return result.scalars().all()


async def _build_portfolio_snapshot(portfolio: Portfolio, db: AsyncSession) -> dict[str, Any]:
    holdings = await _get_holdings(str(portfolio.portfolio_id), db)
    return {
        "portfolio_id": str(portfolio.portfolio_id),
        "total_value": round(portfolio.total_value or 0, 2),
        "total_cost": round(portfolio.total_cost or 0, 2),
        "holdings": [
            {
                "stock_code": h.stock_code,
                "stock_name": h.stock_name or h.stock_code,
                "shares": h.shares,
                "cost_price": round(h.cost_price or 0, 4),
                "current_price": round(h.current_price or 0, 4),
                "market_value": round(h.market_value or 0, 2),
                "weight": round(h.weight or 0, 2),
                "pnl_pct": round(h.pnl_pct or 0, 2),
            }
            for h in holdings
        ],
    }


async def _recalculate_portfolio(portfolio: Portfolio, db: AsyncSession) -> dict[str, Any]:
    holdings = await _get_holdings(str(portfolio.portfolio_id), db)
    total_value = 0.0
    total_cost = 0.0
    for holding in holdings:
        holding.market_value = (holding.current_price or 0) * (holding.shares or 0)
        holding.pnl_pct = (
            ((holding.current_price or 0) - (holding.cost_price or 0)) / holding.cost_price * 100
            if holding.cost_price
            else 0
        )
        total_value += holding.market_value or 0
        total_cost += (holding.cost_price or 0) * (holding.shares or 0)

    for holding in holdings:
        holding.weight = round((holding.market_value or 0) / total_value * 100, 2) if total_value > 0 else 0

    portfolio.total_value = round(total_value, 2)
    portfolio.total_cost = round(total_cost, 2)
    return {
        "total_value": portfolio.total_value,
        "total_cost": portfolio.total_cost,
        "holding_count": len(holdings),
    }


def _infer_quantity(
    requested_action: str,
    normalized_action: str,
    requested_quantity: int | None,
    market_price: float,
    portfolio: Portfolio | None,
    holding: Holding | None,
) -> int:
    if requested_quantity and requested_quantity > 0:
        return _round_lot(requested_quantity)

    action = (requested_action or "").lower()

    if normalized_action == "sell":
        if not holding:
            return 0
        if action in {"sell", "stoploss"}:
            return holding.shares
        return min(holding.shares, max(_round_lot(holding.shares * 0.25), 100 if holding.shares >= 100 else holding.shares))

    if normalized_action == "buy":
        if market_price <= 0:
            return 0
        total_value = portfolio.total_value if portfolio else 0
        if total_value <= 0:
            return 100
        target_ratio = 0.05 if action == "add" else 0.10
        return max(_round_lot(total_value * target_ratio / market_price), 100)

    return 0


def _build_validation(
    requested_action: str,
    normalized_action: str,
    quantity: int,
    market_price: float,
    holding: Holding | None,
) -> dict[str, Any]:
    warnings: list[str] = []
    can_execute = True

    if market_price <= 0:
        can_execute = False
        warnings.append("无法获取有效价格")

    if quantity <= 0 and normalized_action != "hold":
        can_execute = False
        warnings.append("未能生成有效数量")

    if normalized_action == "sell":
        if not holding:
            can_execute = False
            warnings.append("当前无可卖出的持仓")
        elif quantity > holding.shares:
            can_execute = False
            warnings.append(f"卖出数量超过当前持仓 {holding.shares} 股")

    if normalized_action == "buy" and quantity > 0 and quantity < 100:
        warnings.append("A 股通常按 100 股整手交易")

    if requested_action in _INFO_ACTIONS:
        warnings.append("该动作属于治理/观察类，不会直接改动持仓")

    return {
        "tradable": is_tradable_action(requested_action),
        "can_execute": can_execute if is_tradable_action(requested_action) else False,
        "has_position": bool(holding),
        "current_shares": holding.shares if holding else 0,
        "market_price": round(market_price, 4) if market_price else 0,
        "normalized_action": normalized_action,
        "warnings": warnings,
    }


def _adjust_quantity_with_context(
    *,
    planned_quantity: int,
    normalized_action: str,
    market_price: float,
    portfolio: Portfolio,
    holding: Holding | None,
    stock_twin_context: dict[str, Any] | None,
    risk_snapshot: dict[str, Any] | None,
    regime_profile: dict[str, Any] | None,
) -> int:
    stock_twin_context = stock_twin_context or {}
    risk_snapshot = risk_snapshot or {}
    regime_profile = regime_profile or {}
    adjusted = planned_quantity

    if normalized_action == "buy" and market_price > 0 and portfolio.total_value:
        size_cap_pct = float(stock_twin_context.get("size_cap_pct", 12) or 12)
        portfolio_cap_pct = float(risk_snapshot.get("suggested_position_cap", size_cap_pct) or size_cap_pct)
        target_pct = min(size_cap_pct, portfolio_cap_pct)
        target_value = float(portfolio.total_value or 0) * target_pct / 100
        if target_value > 0:
            adjusted = min(adjusted, max(_round_lot(target_value / market_price), 100))
        if regime_profile.get("tone") == "defensive":
            adjusted = max(_round_lot(adjusted * 0.8), 100)

    if normalized_action == "sell" and holding:
        crowding_risk = float(stock_twin_context.get("crowding_risk", 0) or 0)
        if crowding_risk >= 65:
            adjusted = max(adjusted, _round_lot((holding.shares or 0) * 0.4))
            adjusted = min(adjusted, holding.shares or adjusted)

    return adjusted


async def _serialize_action_run(action_run: ActionRun) -> dict[str, Any]:
    return {
        "action_run_id": str(action_run.action_run_id),
        "decision_case_id": str(action_run.decision_case_id) if action_run.decision_case_id else None,
        "source_type": action_run.source_type,
        "requested_action": action_run.requested_action,
        "normalized_action": action_run.normalized_action,
        "stock_code": action_run.stock_code,
        "stock_name": action_run.stock_name or action_run.stock_code,
        "requested_quantity": action_run.requested_quantity,
        "requested_price": action_run.requested_price,
        "reference_price": action_run.reference_price,
        "status": action_run.status,
        "validation": action_run.validation or {},
        "plan": action_run.plan or {},
        "before_state": action_run.before_state or {},
        "after_state": action_run.after_state or {},
        "applied_changes": action_run.applied_changes or {},
        "error": action_run.error,
        "created_at": _serialize_dt(action_run.created_at),
        "updated_at": _serialize_dt(action_run.updated_at),
    }


async def _refresh_execution_entities(
    db: AsyncSession,
    *,
    execution: TradeExecution | None = None,
    action_run: ActionRun | None = None,
) -> None:
    if execution is not None:
        await db.refresh(execution)
    if action_run is not None:
        await db.refresh(action_run)


async def _serialize_execution(
    execution: TradeExecution | None,
    action_run: ActionRun | None,
) -> dict[str, Any]:
    current_price = 0.0
    pnl = 0.0
    pnl_pct = 0.0

    if execution:
        current_price = await get_stock_price(execution.stock_code) or execution.price or 0
        if current_price and execution.price and execution.quantity:
            if execution.action == "buy":
                pnl_pct = (current_price - execution.price) / execution.price * 100
                pnl = (current_price - execution.price) * execution.quantity
            elif execution.action == "sell":
                pnl_pct = (execution.price - current_price) / execution.price * 100
                pnl = (execution.price - current_price) * execution.quantity

    serialized_action = await _serialize_action_run(action_run) if action_run else None
    return {
        "execution_id": str(execution.execution_id) if execution else None,
        "insight_id": str(execution.insight_id) if execution and execution.insight_id else (str(action_run.insight_id) if action_run and action_run.insight_id else None),
        "decision_case_id": str(execution.decision_case_id) if execution and execution.decision_case_id else (str(action_run.decision_case_id) if action_run and action_run.decision_case_id else None),
        "stock_code": execution.stock_code if execution else action_run.stock_code if action_run else "",
        "stock_name": action_run.stock_name if action_run else (execution.stock_code if execution else ""),
        "action": execution.action if execution else action_run.normalized_action if action_run else "hold",
        "requested_action": action_run.requested_action if action_run else (execution.action if execution else "hold"),
        "quantity": execution.quantity if execution else action_run.requested_quantity if action_run else 0,
        "price": execution.price if execution else action_run.requested_price if action_run else 0,
        "status": execution.status if execution else action_run.status if action_run else "planned",
        "created_at": _serialize_dt(execution.created_at) if execution else serialized_action["created_at"] if serialized_action else None,
        "executed_at": _serialize_dt(execution.executed_at) if execution else None,
        "notes": execution.notes if execution else None,
        "pnl": round(pnl, 2),
        "pnl_pct": round(pnl_pct, 2),
        "current_price": round(current_price, 2),
        "action_run": serialized_action,
    }


async def plan_execution(
    user_id: str,
    stock_code: str,
    requested_action: str,
    db: AsyncSession,
    *,
    quantity: int | None = None,
    price: float | None = None,
    insight_id: str | None = None,
    task_id: str | None = None,
    decision_case_id: str | None = None,
    notes: str | None = None,
    source_type: str = "manual",
    auto_execute: bool = False,
    stock_name: str | None = None,
) -> dict[str, Any]:
    portfolio = await _get_portfolio(user_id, db)
    if not portfolio:
        raise ValueError("Portfolio not found")

    holding = await _get_holding(str(portfolio.portfolio_id), stock_code, db)
    holdings = await _get_holdings(str(portfolio.portfolio_id), db)
    info = await get_stock_info(stock_code)
    stock_name = stock_name or (holding.stock_name if holding else None) or info.get("name", stock_code)
    market_price = await get_stock_price(stock_code) or price or (holding.current_price if holding else 0) or 0
    normalized_action = normalize_action(requested_action)
    twin_portfolio_context = await get_portfolio_twin_context(user_id, db, refresh=False)
    regime_profile = await build_regime_profile(
        user_id,
        db,
        holdings=holdings,
        twin_context=twin_portfolio_context,
    )
    risk_snapshot = build_risk_snapshot(
        holdings,
        twin_context=twin_portfolio_context,
        regime_profile=regime_profile,
    )
    stock_twin_context = await get_stock_decision_context(user_id, stock_code, db, refresh=False)
    decision_case_id = await resolve_case_id(db, case_id=decision_case_id, insight_id=insight_id, task_id=task_id)
    if not decision_case_id:
        manual_case = await ensure_manual_case(
            user_id,
            db,
            stock_code=stock_code,
            stock_name=stock_name,
            requested_action=requested_action,
            notes=notes,
            regime_snapshot=regime_profile,
            twin_snapshot=stock_twin_context,
            risk_snapshot=risk_snapshot,
            source_trigger=source_type,
        )
        decision_case_id = str(manual_case.case_id)

    case = await get_case(decision_case_id, db) if decision_case_id else None
    selected_option = _match_case_option(case.action_options if case else None, requested_action, normalized_action)

    planned_quantity = _infer_quantity(requested_action, normalized_action, quantity, market_price, portfolio, holding)
    if selected_option and market_price > 0:
        if normalized_action == "buy":
            target_pct = float(selected_option.get("recommended_position_pct", 0) or 0)
            if target_pct > 0:
                planned_quantity = max(_round_lot(float(portfolio.total_value or 0) * target_pct / 100 / market_price), 100)
        elif normalized_action == "sell" and holding:
            reduction_pct = float(selected_option.get("suggested_reduction_pct", 0) or 0)
            if reduction_pct >= 99:
                planned_quantity = holding.shares or planned_quantity
            elif reduction_pct > 0:
                planned_quantity = max(_round_lot((holding.shares or 0) * reduction_pct / 100), 100 if (holding.shares or 0) >= 100 else 1)

    planned_quantity = _adjust_quantity_with_context(
        planned_quantity=planned_quantity,
        normalized_action=normalized_action,
        market_price=market_price,
        portfolio=portfolio,
        holding=holding,
        stock_twin_context=stock_twin_context,
        risk_snapshot=risk_snapshot,
        regime_profile=regime_profile,
    )
    validation = _build_validation(requested_action, normalized_action, planned_quantity, market_price, holding)
    estimated_amount = round((market_price or 0) * (planned_quantity or 0), 2)

    plan = {
        "estimated_amount": estimated_amount,
        "market_price": round(market_price or 0, 4),
        "suggested_quantity": planned_quantity,
        "source_type": source_type,
        "portfolio_value": round(portfolio.total_value or 0, 2),
        "regime_profile": regime_profile,
        "twin_context": stock_twin_context,
        "risk_snapshot": risk_snapshot,
        "selected_option": selected_option or {},
        "utility_summary": case.utility_summary if case else {},
    }

    execution: TradeExecution | None = None
    if validation["tradable"] and validation["can_execute"]:
        execution = TradeExecution(
            user_id=user_id,
            insight_id=insight_id,
            decision_case_id=decision_case_id,
            stock_code=stock_code,
            action=normalized_action,
            quantity=planned_quantity,
            price=round(price or market_price or 0, 4),
            status="pending",
            notes=notes,
        )
        db.add(execution)
        await db.flush()

    action_run = ActionRun(
        user_id=user_id,
        task_id=task_id,
        insight_id=insight_id,
        execution_id=str(execution.execution_id) if execution else None,
        decision_case_id=decision_case_id,
        source_type=source_type,
        requested_action=requested_action,
        normalized_action=normalized_action,
        stock_code=stock_code,
        stock_name=stock_name,
        requested_quantity=planned_quantity,
        requested_price=round(price or market_price or 0, 4) if (price or market_price) else None,
        reference_price=round(market_price or 0, 4) if market_price else None,
        status="ready" if execution else ("info_only" if not validation["tradable"] else "failed"),
        validation=validation,
        plan=plan,
        error=None if execution or not validation["tradable"] else "; ".join(validation["warnings"]),
    )
    db.add(action_run)
    await db.flush()

    await update_case_from_plan(
        decision_case_id,
        db,
        action_run=action_run,
        execution=execution,
    )

    if auto_execute and execution:
        return await apply_execution(str(execution.execution_id), db)

    if auto_execute and not execution:
        await db.commit()

    await db.commit()
    await _refresh_execution_entities(db, execution=execution, action_run=action_run)
    return await _serialize_execution(execution, action_run)


async def plan_execution_from_task(task_id: str, db: AsyncSession) -> dict[str, Any]:
    result = await db.execute(select(DecisionTask).where(DecisionTask.task_id == task_id))
    task = result.scalars().first()
    if not task:
        raise ValueError("Task not found")

    return await plan_execution(
        str(task.user_id),
        task.stock_code,
        task.action_type,
        db,
        insight_id=str(task.insight_id) if task.insight_id else None,
        task_id=str(task.task_id),
        source_type="task",
        notes=f"由决策任务生成：{task.condition_description or task.adopted_label or ''}".strip(),
        stock_name=task.stock_name,
    )


async def _apply_trade_to_holdings(
    execution: TradeExecution,
    portfolio: Portfolio,
    db: AsyncSession,
) -> dict[str, Any]:
    holding = await _get_holding(str(portfolio.portfolio_id), execution.stock_code, db)
    stock_info = await get_stock_info(execution.stock_code)
    stock_name = stock_info.get("name", execution.stock_code)
    current_price = execution.price or await get_stock_price(execution.stock_code) or 0
    amount = round((execution.quantity or 0) * current_price, 2)

    if execution.action == "buy":
        if holding:
            total_cost = (holding.cost_price or 0) * (holding.shares or 0) + amount
            total_shares = (holding.shares or 0) + (execution.quantity or 0)
            holding.cost_price = round(total_cost / total_shares, 4) if total_shares > 0 else current_price
            holding.shares = total_shares
            holding.current_price = current_price
            holding.stock_name = holding.stock_name or stock_name
        else:
            holding = Holding(
                portfolio_id=portfolio.portfolio_id,
                stock_code=execution.stock_code,
                stock_name=stock_name,
                shares=execution.quantity or 0,
                cost_price=current_price,
                current_price=current_price,
                market_value=amount,
                pnl_pct=0,
                industry=stock_info.get("industry", "其他"),
            )
            db.add(holding)
        change_label = "增持" if holding and holding.shares > (execution.quantity or 0) else "建仓"
    elif execution.action == "sell":
        if not holding:
            raise ValueError("当前无可卖出的持仓")
        if (execution.quantity or 0) > (holding.shares or 0):
            raise ValueError(f"卖出数量超过当前持仓 {holding.shares} 股")
        original_shares = holding.shares or 0
        holding.shares = original_shares - (execution.quantity or 0)
        holding.current_price = current_price
        if holding.shares <= 0:
            await db.delete(holding)
            change_label = "清仓"
        else:
            change_label = "减持" if holding.shares < original_shares else "卖出"
    else:
        change_label = "观察"

    trade = Trade(
        portfolio_id=portfolio.portfolio_id,
        stock_code=execution.stock_code,
        stock_name=stock_name,
        trade_type="buy" if execution.action == "buy" else "sell" if execution.action == "sell" else "hold",
        shares=execution.quantity or 0,
        price=current_price,
        amount=amount,
        trade_date=date.today(),
        trade_reason=execution.notes or "由执行中心确认",
        reason_type="from_insight" if execution.insight_id else "execution_center",
        insight_id=str(execution.insight_id) if execution.insight_id else None,
    )
    if execution.action in {"buy", "sell"}:
        db.add(trade)

    await db.flush()
    summary = await _recalculate_portfolio(portfolio, db)
    return {
        "change_label": change_label,
        "trade_type": trade.trade_type,
        "trade_amount": amount,
        "quantity": execution.quantity or 0,
        "portfolio": summary,
    }


async def apply_execution(execution_id: str, db: AsyncSession) -> dict[str, Any]:
    result = await db.execute(
        select(TradeExecution).where(TradeExecution.execution_id == execution_id)
    )
    execution = result.scalars().first()
    if not execution:
        raise ValueError("Execution not found")

    action_run_result = await db.execute(
        select(ActionRun).where(ActionRun.execution_id == execution_id)
    )
    action_run = action_run_result.scalars().first()

    if execution.status == "executed":
        return await _serialize_execution(execution, action_run)

    portfolio = await _get_portfolio(str(execution.user_id), db)
    if not portfolio:
        raise ValueError("Portfolio not found")

    before_state = await _build_portfolio_snapshot(portfolio, db)
    applied_changes: dict[str, Any] = {}

    try:
        applied_changes = await _apply_trade_to_holdings(execution, portfolio, db)
        execution.status = "executed"
        execution.executed_at = datetime.now(timezone.utc)

        after_state = await _build_portfolio_snapshot(portfolio, db)
        if action_run:
            action_run.status = "executed"
            action_run.before_state = before_state
            action_run.after_state = after_state
            action_run.applied_changes = applied_changes
            action_run.error = None

        if action_run and action_run.task_id:
            task_result = await db.execute(
                select(DecisionTask).where(DecisionTask.task_id == action_run.task_id)
            )
            task = task_result.scalars().first()
            if task:
                task.status = "executed"
                task.executed_at = datetime.now(timezone.utc)

        resolved_case_id = (
            str(execution.decision_case_id) if execution.decision_case_id
            else str(action_run.decision_case_id) if action_run and action_run.decision_case_id
            else None
        )
        if resolved_case_id:
            await update_case_from_execution(
                resolved_case_id,
                db,
                execution=execution,
                action_run=action_run,
            )

        await db.commit()
        await _refresh_execution_entities(db, execution=execution, action_run=action_run)
    except Exception as exc:
        execution.status = "cancelled"
        if action_run:
            action_run.status = "failed"
            action_run.error = str(exc)
        await db.commit()
        raise

    return await _serialize_execution(execution, action_run)


async def cancel_execution(execution_id: str, db: AsyncSession) -> dict[str, Any]:
    result = await db.execute(
        select(TradeExecution).where(TradeExecution.execution_id == execution_id)
    )
    execution = result.scalars().first()
    if not execution:
        raise ValueError("Execution not found")

    execution.status = "cancelled"
    action_run_result = await db.execute(
        select(ActionRun).where(ActionRun.execution_id == execution_id)
    )
    action_run = action_run_result.scalars().first()
    if action_run:
        action_run.status = "cancelled"
        if action_run.decision_case_id:
            case = await get_case(str(action_run.decision_case_id), db)
            if case:
                case.lifecycle_stage = "cancelled"
                case.status = "cancelled"
    await db.commit()
    await _refresh_execution_entities(db, execution=execution, action_run=action_run)
    return await _serialize_execution(execution, action_run)


async def list_action_runs(user_id: str, db: AsyncSession, limit: int = 50) -> list[dict[str, Any]]:
    result = await db.execute(
        select(ActionRun)
        .where(ActionRun.user_id == user_id)
        .order_by(ActionRun.created_at.desc())
        .limit(limit)
    )
    items = result.scalars().all()
    return [await _serialize_action_run(item) for item in items]
