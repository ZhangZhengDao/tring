"""Lineage API — query pipeline execution history."""
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import ActionRun, DecisionEvidence, get_db, MarketStateLog
from backend.services.lineage_service import get_pipeline_runs
from backend.services.market_state import detect_market_state
from backend.services.execution_service import list_action_runs

router = APIRouter(prefix="/api/lineage", tags=["lineage"])


@router.get("/market-state/current")
async def get_market_state(db: AsyncSession = Depends(get_db)):
    """Get current market state detection result (also persists to log)."""
    state = await detect_market_state(db=db)
    return state


@router.get("/market-state/history")
async def get_market_state_history(days: int = 30, db: AsyncSession = Depends(get_db)):
    """Get historical market state detections."""
    cutoff = datetime.now() - timedelta(days=days)
    result = await db.execute(
        select(MarketStateLog).where(
            MarketStateLog.detected_at >= cutoff
        ).order_by(MarketStateLog.detected_at.desc()).limit(200)
    )
    items = result.scalars().all()
    return {
        "history": [
            {
                "state": i.state,
                "confidence": i.confidence,
                "ma20": i.ma20,
                "ma60": i.ma60,
                "current_price": i.current_price,
                "volatility_pct": i.volatility_pct,
                "slope_10d": i.slope_10d,
                "detected_at": i.detected_at.isoformat() if i.detected_at else None,
            }
            for i in items
        ],
        "total": len(items),
    }


@router.get("/{user_id}/actions")
async def get_action_runs(user_id: str, limit: int = 30, db: AsyncSession = Depends(get_db)):
    """Get recent action workflow records for a user."""
    items = await list_action_runs(user_id, db, limit=limit)
    return {"actions": items, "total": len(items)}


@router.get("/{user_id}/evidence")
async def get_decision_evidence(user_id: str, limit: int = 30, db: AsyncSession = Depends(get_db)):
    """Get recent structured decision evidence rows for a user."""
    result = await db.execute(
        select(DecisionEvidence)
        .where(DecisionEvidence.user_id == user_id)
        .order_by(DecisionEvidence.created_at.desc())
        .limit(limit)
    )
    items = result.scalars().all()
    return {
        "items": [
            {
                "evidence_id": str(item.evidence_id),
                "run_id": str(item.run_id) if item.run_id else None,
                "insight_id": str(item.insight_id) if item.insight_id else None,
                "decision_case_id": str(item.decision_case_id) if item.decision_case_id else None,
                "source_analyzer": item.source_analyzer,
                "related_stock": item.related_stock,
                "title": item.title,
                "urgency": item.urgency,
                "evidence": item.evidence or {},
                "impact": item.impact or {},
                "created_at": item.created_at.isoformat() if item.created_at else None,
            }
            for item in items
        ],
        "total": len(items),
    }


@router.get("/{user_id}")
async def get_runs(user_id: str, limit: int = 20, db: AsyncSession = Depends(get_db)):
    """Get recent pipeline runs for a user."""
    runs = await get_pipeline_runs(user_id, db, limit=limit)
    return {"runs": runs, "total": len(runs)}
