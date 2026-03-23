"""Unified universe view combining holdings, watchlist, cases, tasks, and twin context."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import DecisionCase, DecisionTask, Holding, Insight, Portfolio, Watchlist
from backend.services.digital_twin import get_portfolio_twin_context, get_stock_decision_context


async def build_universe(user_id: str, db: AsyncSession) -> dict[str, Any]:
    portfolio_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
    portfolio = portfolio_result.scalars().first()

    holdings: list[Holding] = []
    if portfolio:
        holding_result = await db.execute(select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id))
        holdings = holding_result.scalars().all()

    watch_result = await db.execute(select(Watchlist).where(Watchlist.user_id == user_id))
    watchlist = watch_result.scalars().all()
    insight_result = await db.execute(select(Insight).where(Insight.user_id == user_id).order_by(Insight.triggered_at.desc()).limit(100))
    insights = insight_result.scalars().all()
    task_result = await db.execute(select(DecisionTask).where(DecisionTask.user_id == user_id).order_by(DecisionTask.created_at.desc()))
    tasks = task_result.scalars().all()
    case_result = await db.execute(select(DecisionCase).where(DecisionCase.user_id == user_id).order_by(DecisionCase.updated_at.desc()))
    cases = case_result.scalars().all()

    twin_portfolio_context = await get_portfolio_twin_context(user_id, db, refresh=False)

    items: dict[str, dict[str, Any]] = {}

    for holding in holdings:
        items[holding.stock_code] = {
            "stock_code": holding.stock_code,
            "stock_name": holding.stock_name or holding.stock_code,
            "statuses": ["held"],
            "holding": {
                "shares": holding.shares,
                "weight": round(float(holding.weight or 0), 2),
                "market_value": round(float(holding.market_value or 0), 2),
                "pnl_pct": round(float(holding.pnl_pct or 0), 2),
                "industry": holding.industry or "未知",
            },
            "watch": None,
            "latest_insight": None,
            "open_tasks": [],
            "cases": [],
            "twin": None,
        }

    for watch in watchlist:
        item = items.setdefault(watch.stock_code, {
            "stock_code": watch.stock_code,
            "stock_name": watch.stock_name or watch.stock_code,
            "statuses": [],
            "holding": None,
            "watch": None,
            "latest_insight": None,
            "open_tasks": [],
            "cases": [],
            "twin": None,
        })
        if "watched" not in item["statuses"]:
            item["statuses"].append("watched")
        item["watch"] = {
            "signal": watch.signal,
            "ai_score": int(watch.ai_score or 0),
            "signal_title": watch.signal_title,
            "reference_price": watch.reference_price,
        }

    for insight in insights:
        if not insight.related_stock:
            continue
        item = items.setdefault(insight.related_stock, {
            "stock_code": insight.related_stock,
            "stock_name": insight.related_stock,
            "statuses": [],
            "holding": None,
            "watch": None,
            "latest_insight": None,
            "open_tasks": [],
            "cases": [],
            "twin": None,
        })
        if item["latest_insight"] is None:
            item["latest_insight"] = {
                "insight_id": str(insight.insight_id),
                "decision_case_id": str(insight.decision_case_id) if insight.decision_case_id else None,
                "title": insight.title,
                "urgency": insight.urgency,
                "is_adopted": insight.is_adopted,
                "confidence": insight.confidence,
                "triggered_at": insight.triggered_at.isoformat() if insight.triggered_at else None,
            }

    for task in tasks:
        item = items.setdefault(task.stock_code, {
            "stock_code": task.stock_code,
            "stock_name": task.stock_name or task.stock_code,
            "statuses": [],
            "holding": None,
            "watch": None,
            "latest_insight": None,
            "open_tasks": [],
            "cases": [],
            "twin": None,
        })
        if task.status in {"pending", "triggered"}:
            item["open_tasks"].append({
                "task_id": str(task.task_id),
                "decision_case_id": str(task.decision_case_id) if task.decision_case_id else None,
                "action_type": task.action_type,
                "status": task.status,
                "condition_description": task.condition_description,
            })

    for case in cases:
        if not case.primary_stock_code:
            continue
        item = items.setdefault(case.primary_stock_code, {
            "stock_code": case.primary_stock_code,
            "stock_name": case.primary_stock_name or case.primary_stock_code,
            "statuses": [],
            "holding": None,
            "watch": None,
            "latest_insight": None,
            "open_tasks": [],
            "cases": [],
            "twin": None,
        })
        item["cases"].append({
            "case_id": str(case.case_id),
            "title": case.title,
            "case_type": case.case_type,
            "status": case.status,
            "lifecycle_stage": case.lifecycle_stage,
            "confidence": case.confidence,
            "updated_at": case.updated_at.isoformat() if case.updated_at else None,
        })

    ordered_items = []
    for stock_code, item in items.items():
        item["twin"] = await get_stock_decision_context(user_id, stock_code, db, refresh=False)
        if item["cases"]:
            item["statuses"].append("case")
        if item["open_tasks"]:
            item["statuses"].append("task")
        ordered_items.append(item)

    ordered_items.sort(
        key=lambda item: (
            float((item.get("holding") or {}).get("weight", 0) or 0),
            float((item.get("watch") or {}).get("ai_score", 0) or 0),
            float((item.get("twin") or {}).get("criticality_score", 0) or 0),
        ),
        reverse=True,
    )

    return {
        "summary": {
            "total_stocks": len(ordered_items),
            "held_count": sum(1 for item in ordered_items if item.get("holding")),
            "watched_count": sum(1 for item in ordered_items if item.get("watch")),
            "open_case_count": sum(len(item.get("cases") or []) for item in ordered_items),
            "open_task_count": sum(len(item.get("open_tasks") or []) for item in ordered_items),
            "crowding_score": twin_portfolio_context.get("crowding_score", 0),
        },
        "items": ordered_items,
        "shared_exposures": twin_portfolio_context.get("shared_exposures") or [],
    }
