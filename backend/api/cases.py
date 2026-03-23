"""Decision case lifecycle API."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import get_db
from backend.services.decision_case_service import get_case_detail, list_cases, run_due_case_reviews
from backend.services.execution_service import plan_execution


router = APIRouter(prefix="/api/cases", tags=["cases"])


class CasePlanRequest(BaseModel):
    action_label: str | None = None
    auto_execute: bool = False
    notes: str | None = None


@router.get("/{user_id}")
async def get_cases(user_id: str, limit: int = 30, db: AsyncSession = Depends(get_db)):
    return {
        "items": await list_cases(user_id, db, limit=limit),
    }


@router.get("/detail/{case_id}")
async def get_case_by_id(case_id: str, db: AsyncSession = Depends(get_db)):
    item = await get_case_detail(case_id, db)
    if not item:
        raise HTTPException(status_code=404, detail="Case not found")
    return item


@router.post("/detail/{case_id}/plan")
async def plan_case_execution(case_id: str, body: CasePlanRequest, db: AsyncSession = Depends(get_db)):
    case = await get_case_detail(case_id, db)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found")

    options = case.get("action_options") or []
    selected = None
    if body.action_label:
        selected = next((item for item in options if item.get("label") == body.action_label), None)
    if not selected and options:
        selected = options[0]

    requested_action = (selected or {}).get("action") or case.get("primary_action") or "monitor"
    stock_code = (selected or {}).get("target_stock") or case.get("primary_stock_code")
    if not stock_code:
        raise HTTPException(status_code=400, detail="This case has no executable stock target")

    execution = await plan_execution(
        case["user_id"],
        stock_code,
        requested_action,
        db,
        insight_id=(case.get("insights") or [{}])[0].get("insight_id") if case.get("insights") else None,
        decision_case_id=case_id,
        notes=body.notes or (selected or {}).get("prompt") or case.get("recommendation"),
        source_type="case_console",
        auto_execute=body.auto_execute,
        stock_name=case.get("primary_stock_name"),
    )
    return execution


@router.post("/{user_id}/reviews/run")
async def run_case_reviews(user_id: str, db: AsyncSession = Depends(get_db)):
    reviews = await run_due_case_reviews(user_id, db)
    return {"completed": reviews, "count": len(reviews)}
