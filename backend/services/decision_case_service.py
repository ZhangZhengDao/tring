"""Decision case lifecycle service."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import (
    ActionRun,
    CaseReview,
    DecisionCase,
    DecisionEvidence,
    DecisionTask,
    Insight,
    TradeExecution,
    UserMemory,
)
from backend.services.market_data import get_stock_price


_REVIEW_WINDOWS = {
    "T+1": 1,
    "T+5": 5,
    "T+20": 20,
}


def _serialize_dt(value: datetime | None) -> str | None:
    if not value:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _derive_case_type(decision: dict[str, Any]) -> str:
    urgency = (decision.get("urgency") or "").lower()
    action = ((decision.get("options") or [{}])[0] or {}).get("action", "monitor")
    if action in {"rebalance", "rebalance_smart", "diversify"}:
        return "rebalance"
    if urgency in {"warn", "urgent"}:
        return "risk"
    if urgency == "opportunity" or action in {"buy", "add"}:
        return "opportunity"
    return "thesis"


def _build_case_evidence_summary(
    decision: dict[str, Any],
    evidence_payload: dict[str, Any] | None,
    *,
    twin_snapshot: dict[str, Any] | None = None,
    risk_snapshot: dict[str, Any] | None = None,
    regime_snapshot: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    payload = evidence_payload or {}
    summary = [{
        "source": decision.get("source_analyzer") or payload.get("analyzer") or "unknown",
        "observed_metric": payload.get("observed_metric") or {},
        "market_state": payload.get("market_state") or {},
        "technical_snapshot": payload.get("technical_snapshot") or {},
        "confidence_breakdown": payload.get("confidence_breakdown") or {},
    }]
    if twin_snapshot:
        summary.append({
            "source": "digital_twin",
            "criticality_score": twin_snapshot.get("criticality_score"),
            "crowding_risk": twin_snapshot.get("crowding_risk"),
            "shared_relations": twin_snapshot.get("shared_relations") or [],
            "macro_tailwinds": twin_snapshot.get("macro_tailwinds") or [],
            "macro_headwinds": twin_snapshot.get("macro_headwinds") or [],
        })
    if risk_snapshot:
        summary.append({
            "source": "risk_engine",
            "risk_score": risk_snapshot.get("risk_score"),
            "warnings": (risk_snapshot.get("warnings") or [])[:3],
            "position_cap": risk_snapshot.get("suggested_position_cap"),
        })
    if regime_snapshot:
        summary.append({
            "source": "regime_engine",
            "state": regime_snapshot.get("state"),
            "tone": regime_snapshot.get("tone"),
            "size_multiplier": regime_snapshot.get("size_multiplier"),
            "notes": regime_snapshot.get("notes") or [],
        })
    return summary


async def create_case_from_decision(
    user_id: str,
    decision: dict[str, Any],
    insight: Insight,
    db: AsyncSession,
    *,
    source_trigger: str = "manual_scan",
    twin_snapshot: dict[str, Any] | None = None,
    risk_snapshot: dict[str, Any] | None = None,
    regime_snapshot: dict[str, Any] | None = None,
    evidence_payload: dict[str, Any] | None = None,
) -> DecisionCase:
    primary_option = ((decision.get("options") or [{}])[0] or {})
    case = DecisionCase(
        user_id=user_id,
        primary_stock_code=decision.get("related_stock"),
        primary_stock_name=(twin_snapshot or {}).get("stock_name"),
        case_type=_derive_case_type(decision),
        lifecycle_stage="detected",
        status="open",
        source_trigger=source_trigger,
        urgency=decision.get("urgency", "info"),
        title=decision.get("title", "未命名决策案例"),
        thesis=decision.get("body", ""),
        recommendation=primary_option.get("label") or decision.get("title", ""),
        primary_action=primary_option.get("action") or "monitor",
        confidence=int(decision.get("confidence") or 0),
        regime_snapshot=regime_snapshot or {},
        twin_snapshot=twin_snapshot or {},
        risk_snapshot=risk_snapshot or {},
        evidence_summary=_build_case_evidence_summary(
            decision,
            evidence_payload,
            twin_snapshot=twin_snapshot,
            risk_snapshot=risk_snapshot,
            regime_snapshot=regime_snapshot,
        ),
        action_options=decision.get("options") or [],
    )
    db.add(case)
    await db.flush()
    insight.decision_case_id = str(case.case_id)
    return case


async def get_case(case_id: str, db: AsyncSession) -> DecisionCase | None:
    result = await db.execute(select(DecisionCase).where(DecisionCase.case_id == case_id))
    return result.scalars().first()


async def resolve_case_id(
    db: AsyncSession,
    *,
    case_id: str | None = None,
    insight_id: str | None = None,
    task_id: str | None = None,
) -> str | None:
    if case_id:
        return case_id
    if insight_id:
        result = await db.execute(select(Insight).where(Insight.insight_id == insight_id))
        insight = result.scalars().first()
        if insight and insight.decision_case_id:
            return str(insight.decision_case_id)
    if task_id:
        result = await db.execute(select(DecisionTask).where(DecisionTask.task_id == task_id))
        task = result.scalars().first()
        if task and task.decision_case_id:
            return str(task.decision_case_id)
        if task and task.insight_id:
            return await resolve_case_id(db, insight_id=str(task.insight_id))
    return None


async def mark_case_adopted(case_id: str, db: AsyncSession, *, selected_option: str | None = None) -> None:
    case = await get_case(case_id, db)
    if not case:
        return
    case.status = "active"
    case.lifecycle_stage = "adopted"
    if selected_option:
        case.recommendation = selected_option


async def link_task_to_case(task: DecisionTask, db: AsyncSession, *, case_id: str | None = None) -> str | None:
    resolved_case_id = case_id or (str(task.decision_case_id) if task.decision_case_id else None)
    if not resolved_case_id and task.insight_id:
        resolved_case_id = await resolve_case_id(db, insight_id=str(task.insight_id))
    if not resolved_case_id:
        return None
    task.decision_case_id = resolved_case_id
    await mark_case_adopted(resolved_case_id, db, selected_option=task.adopted_label)
    return resolved_case_id


async def ensure_manual_case(
    user_id: str,
    db: AsyncSession,
    *,
    stock_code: str,
    stock_name: str | None,
    requested_action: str,
    notes: str | None = None,
    regime_snapshot: dict[str, Any] | None = None,
    twin_snapshot: dict[str, Any] | None = None,
    risk_snapshot: dict[str, Any] | None = None,
    source_trigger: str = "manual",
) -> DecisionCase:
    case = DecisionCase(
        user_id=user_id,
        primary_stock_code=stock_code,
        primary_stock_name=stock_name or stock_code,
        case_type="manual",
        lifecycle_stage="planned",
        status="active",
        source_trigger=source_trigger,
        urgency="info",
        title=f"手动{requested_action} {stock_name or stock_code}",
        thesis=notes or f"从执行入口发起的 {requested_action} 操作",
        recommendation=requested_action,
        primary_action=requested_action,
        confidence=55,
        regime_snapshot=regime_snapshot or {},
        twin_snapshot=twin_snapshot or {},
        risk_snapshot=risk_snapshot or {},
        evidence_summary=[{
            "source": "manual",
            "notes": notes or "",
        }],
        action_options=[{
            "label": requested_action,
            "action": requested_action,
            "target_stock": stock_code,
            "impact": "由用户手动发起",
            "prompt": notes or "",
        }],
    )
    db.add(case)
    await db.flush()
    return case


async def update_case_from_plan(
    case_id: str,
    db: AsyncSession,
    *,
    action_run: ActionRun | None = None,
    execution: TradeExecution | None = None,
) -> None:
    case = await get_case(case_id, db)
    if not case:
        return
    case.status = "active"
    case.lifecycle_stage = "planned"
    summary = dict(case.outcome_summary or {})
    if action_run:
        summary["last_plan"] = {
            "requested_action": action_run.requested_action,
            "normalized_action": action_run.normalized_action,
            "requested_quantity": action_run.requested_quantity,
            "reference_price": action_run.reference_price,
            "status": action_run.status,
            "updated_at": _serialize_dt(action_run.updated_at),
        }
    if execution:
        summary["execution_status"] = execution.status
        summary["entry_price"] = execution.price
        summary["entry_quantity"] = execution.quantity
    case.outcome_summary = summary


async def schedule_case_reviews(
    case_id: str,
    user_id: str,
    db: AsyncSession,
    *,
    base_price: float | None,
    regime_snapshot: dict[str, Any] | None = None,
    twin_snapshot: dict[str, Any] | None = None,
) -> None:
    existing_result = await db.execute(select(CaseReview).where(CaseReview.case_id == case_id))
    existing = {item.review_window for item in existing_result.scalars().all()}
    now = datetime.now(timezone.utc)
    for label, offset in _REVIEW_WINDOWS.items():
        if label in existing:
            continue
        db.add(CaseReview(
            case_id=case_id,
            user_id=user_id,
            review_window=label,
            due_at=now + timedelta(days=offset),
            status="pending",
            base_price=base_price,
            regime_snapshot=regime_snapshot or {},
            twin_snapshot=twin_snapshot or {},
            review_notes={},
        ))


async def update_case_from_execution(
    case_id: str,
    db: AsyncSession,
    *,
    execution: TradeExecution,
    action_run: ActionRun | None = None,
) -> None:
    case = await get_case(case_id, db)
    if not case:
        return

    case.status = "active"
    case.lifecycle_stage = "executed"
    summary = dict(case.outcome_summary or {})
    summary.update({
        "execution_status": execution.status,
        "entry_price": execution.price,
        "entry_quantity": execution.quantity,
        "executed_at": _serialize_dt(execution.executed_at),
        "requested_action": action_run.requested_action if action_run else execution.action,
    })
    case.outcome_summary = summary
    await schedule_case_reviews(
        str(case.case_id),
        str(case.user_id),
        db,
        base_price=execution.price,
        regime_snapshot=case.regime_snapshot or {},
        twin_snapshot=case.twin_snapshot or {},
    )


async def _append_playbook_pattern(user_id: str, pattern: dict[str, Any], db: AsyncSession) -> None:
    result = await db.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    memory = result.scalars().first()
    if not memory:
        memory = UserMemory(user_id=user_id)
        db.add(memory)
        await db.flush()
    patterns = list(memory.playbook_patterns or [])
    patterns.append(pattern)
    memory.playbook_patterns = patterns[-30:]


def _derive_review_verdict(return_pct: float | None) -> str:
    if return_pct is None:
        return "unknown"
    if return_pct >= 3:
        return "positive"
    if return_pct <= -3:
        return "negative"
    if abs(return_pct) < 1:
        return "flat"
    return "mixed"


async def run_due_case_reviews(user_id: str, db: AsyncSession) -> list[dict[str, Any]]:
    result = await db.execute(
        select(CaseReview).where(
            CaseReview.user_id == user_id,
            CaseReview.status == "pending",
            CaseReview.due_at <= datetime.now(timezone.utc),
        )
    )
    due_reviews = result.scalars().all()
    completed: list[dict[str, Any]] = []

    for review in due_reviews:
        case = await get_case(str(review.case_id), db)
        if not case or not case.primary_stock_code:
            review.status = "skipped"
            continue

        observed_price = await get_stock_price(case.primary_stock_code)
        if not observed_price or not review.base_price:
            review.status = "skipped"
            continue

        return_pct = round((observed_price - review.base_price) / review.base_price * 100, 2)
        verdict = _derive_review_verdict(return_pct)
        review.observed_price = observed_price
        review.return_pct = return_pct
        review.outcome = verdict
        review.status = "completed"
        review.completed_at = datetime.now(timezone.utc)
        review.review_notes = {
            "thesis": case.thesis,
            "regime_state": (case.regime_snapshot or {}).get("state"),
            "crowding_risk": (case.twin_snapshot or {}).get("crowding_risk"),
            "primary_action": case.primary_action,
        }

        outcome_summary = dict(case.outcome_summary or {})
        review_results = list(outcome_summary.get("reviews") or [])
        review_results.append({
            "review_window": review.review_window,
            "return_pct": return_pct,
            "outcome": verdict,
        })
        outcome_summary["reviews"] = review_results[-10:]
        outcome_summary["latest_return_pct"] = return_pct
        outcome_summary["latest_review_window"] = review.review_window
        case.outcome_summary = outcome_summary
        case.lifecycle_stage = "reviewing" if review.review_window != "T+20" else "closed"
        if review.review_window == "T+20":
            case.status = "closed"
            case.closed_at = datetime.now(timezone.utc)

        learning_summary = dict(case.learning_summary or {})
        learning_summary.update({
            "verdict": verdict,
            "best_review_window": max(
                review_results,
                key=lambda item: item.get("return_pct", -10_000),
            )["review_window"] if review_results else review.review_window,
            "regime_fit": (case.regime_snapshot or {}).get("tone"),
            "notes": [
                f"{review.review_window} 收益 {return_pct:+.2f}%",
                f"共享暴露风险 {(case.twin_snapshot or {}).get('crowding_risk', 0)}",
            ],
        })
        case.learning_summary = learning_summary

        await _append_playbook_pattern(str(case.user_id), {
            "case_id": str(case.case_id),
            "title": case.title,
            "review_window": review.review_window,
            "return_pct": return_pct,
            "verdict": verdict,
            "regime": (case.regime_snapshot or {}).get("state"),
            "action": case.primary_action,
        }, db)

        completed.append({
            "review_id": str(review.review_id),
            "case_id": str(case.case_id),
            "review_window": review.review_window,
            "return_pct": return_pct,
            "outcome": verdict,
        })

    if completed:
        await db.commit()
    return completed


async def _load_case_children(case_ids: list[str], db: AsyncSession) -> dict[str, dict[str, list[Any]]]:
    bundles = {case_id: {"insights": [], "tasks": [], "actions": [], "executions": [], "evidence": [], "reviews": []} for case_id in case_ids}
    if not case_ids:
        return bundles

    insight_result = await db.execute(select(Insight).where(Insight.decision_case_id.in_(case_ids)))
    for item in insight_result.scalars().all():
        bundles[str(item.decision_case_id)]["insights"].append(item)

    task_result = await db.execute(select(DecisionTask).where(DecisionTask.decision_case_id.in_(case_ids)))
    for item in task_result.scalars().all():
        bundles[str(item.decision_case_id)]["tasks"].append(item)

    action_result = await db.execute(select(ActionRun).where(ActionRun.decision_case_id.in_(case_ids)))
    for item in action_result.scalars().all():
        bundles[str(item.decision_case_id)]["actions"].append(item)

    execution_result = await db.execute(select(TradeExecution).where(TradeExecution.decision_case_id.in_(case_ids)))
    for item in execution_result.scalars().all():
        bundles[str(item.decision_case_id)]["executions"].append(item)

    evidence_result = await db.execute(select(DecisionEvidence).where(DecisionEvidence.decision_case_id.in_(case_ids)))
    for item in evidence_result.scalars().all():
        bundles[str(item.decision_case_id)]["evidence"].append(item)

    review_result = await db.execute(select(CaseReview).where(CaseReview.case_id.in_(case_ids)))
    for item in review_result.scalars().all():
        bundles[str(item.case_id)]["reviews"].append(item)

    return bundles


def _serialize_case(case: DecisionCase, bundle: dict[str, list[Any]]) -> dict[str, Any]:
    reviews = sorted(bundle.get("reviews", []), key=lambda item: item.due_at or datetime.min)
    actions = sorted(bundle.get("actions", []), key=lambda item: item.created_at or datetime.min, reverse=True)
    latest_action = actions[0] if actions else None
    latest_review = reviews[-1] if reviews else None

    return {
        "case_id": str(case.case_id),
        "user_id": str(case.user_id),
        "title": case.title,
        "primary_stock_code": case.primary_stock_code,
        "primary_stock_name": case.primary_stock_name,
        "case_type": case.case_type,
        "lifecycle_stage": case.lifecycle_stage,
        "status": case.status,
        "source_trigger": case.source_trigger,
        "urgency": case.urgency,
        "thesis": case.thesis,
        "recommendation": case.recommendation,
        "primary_action": case.primary_action,
        "confidence": case.confidence,
        "regime_snapshot": case.regime_snapshot or {},
        "twin_snapshot": case.twin_snapshot or {},
        "risk_snapshot": case.risk_snapshot or {},
        "evidence_summary": case.evidence_summary or [],
        "action_options": case.action_options or [],
        "outcome_summary": case.outcome_summary or {},
        "learning_summary": case.learning_summary or {},
        "opened_at": _serialize_dt(case.opened_at),
        "updated_at": _serialize_dt(case.updated_at),
        "closed_at": _serialize_dt(case.closed_at),
        "counts": {
            "insights": len(bundle.get("insights", [])),
            "tasks": len(bundle.get("tasks", [])),
            "actions": len(bundle.get("actions", [])),
            "executions": len(bundle.get("executions", [])),
            "evidence": len(bundle.get("evidence", [])),
            "reviews": len(bundle.get("reviews", [])),
        },
        "latest_action": {
            "requested_action": latest_action.requested_action,
            "status": latest_action.status,
            "created_at": _serialize_dt(latest_action.created_at),
        } if latest_action else None,
        "latest_review": {
            "review_window": latest_review.review_window,
            "status": latest_review.status,
            "return_pct": latest_review.return_pct,
            "completed_at": _serialize_dt(latest_review.completed_at),
        } if latest_review else None,
        "insights": [
            {
                "insight_id": str(item.insight_id),
                "title": item.title,
                "urgency": item.urgency,
                "is_adopted": item.is_adopted,
                "confidence": item.confidence,
                "triggered_at": _serialize_dt(item.triggered_at),
            }
            for item in sorted(bundle.get("insights", []), key=lambda i: i.triggered_at or datetime.min, reverse=True)
        ],
        "tasks": [
            {
                "task_id": str(item.task_id),
                "action_type": item.action_type,
                "status": item.status,
                "condition_description": item.condition_description,
                "created_at": _serialize_dt(item.created_at),
            }
            for item in sorted(bundle.get("tasks", []), key=lambda i: i.created_at or datetime.min, reverse=True)
        ],
        "actions": [
            {
                "action_run_id": str(item.action_run_id),
                "requested_action": item.requested_action,
                "normalized_action": item.normalized_action,
                "status": item.status,
                "requested_quantity": item.requested_quantity,
                "reference_price": item.reference_price,
                "created_at": _serialize_dt(item.created_at),
            }
            for item in actions
        ],
        "executions": [
            {
                "execution_id": str(item.execution_id),
                "action": item.action,
                "status": item.status,
                "quantity": item.quantity,
                "price": item.price,
                "executed_at": _serialize_dt(item.executed_at),
            }
            for item in sorted(bundle.get("executions", []), key=lambda i: i.created_at or datetime.min, reverse=True)
        ],
        "evidence": [
            {
                "evidence_id": str(item.evidence_id),
                "source_analyzer": item.source_analyzer,
                "title": item.title,
                "evidence": item.evidence or {},
                "created_at": _serialize_dt(item.created_at),
            }
            for item in sorted(bundle.get("evidence", []), key=lambda i: i.created_at or datetime.min, reverse=True)
        ],
        "reviews": [
            {
                "review_id": str(item.review_id),
                "review_window": item.review_window,
                "due_at": _serialize_dt(item.due_at),
                "status": item.status,
                "base_price": item.base_price,
                "observed_price": item.observed_price,
                "return_pct": item.return_pct,
                "outcome": item.outcome,
                "completed_at": _serialize_dt(item.completed_at),
                "review_notes": item.review_notes or {},
            }
            for item in reviews
        ],
    }


async def list_cases(user_id: str, db: AsyncSession, *, limit: int = 30) -> list[dict[str, Any]]:
    await run_due_case_reviews(user_id, db)
    result = await db.execute(
        select(DecisionCase)
        .where(DecisionCase.user_id == user_id)
        .order_by(DecisionCase.updated_at.desc(), DecisionCase.opened_at.desc())
        .limit(limit)
    )
    cases = result.scalars().all()
    case_ids = [str(case.case_id) for case in cases]
    bundles = await _load_case_children(case_ids, db)
    return [_serialize_case(case, bundles[str(case.case_id)]) for case in cases]


async def get_case_detail(case_id: str, db: AsyncSession) -> dict[str, Any] | None:
    case = await get_case(case_id, db)
    if not case:
        return None
    await run_due_case_reviews(str(case.user_id), db)
    case = await get_case(case_id, db)
    if not case:
        return None
    bundles = await _load_case_children([case_id], db)
    return _serialize_case(case, bundles[case_id])
