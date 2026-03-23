from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import get_db, UserMemory

router = APIRouter(prefix="/api/memory", tags=["memory"])


@router.get("/{user_id}")
async def get_memory(user_id: str, db: AsyncSession = Depends(get_db)):
    """返回用户的操作记忆摘要（供前端展示记忆状态）。"""
    result = await db.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    mem = result.scalars().first()
    if not mem:
        return {
            "has_memory": False,
            "key_facts": [],
            "recent_summaries": [],
            "preference_summary": "",
            "inferred_risk": "balanced",
            "decision_count": 0,
            "adopted_count": 0,
        }

    decisions = mem.adopted_decisions or []
    return {
        "has_memory": bool(mem.key_facts or mem.recent_summaries),
        "key_facts": mem.key_facts or [],
        "recent_summaries": mem.recent_summaries or [],
        "preference_summary": mem.preference_summary or "",
        "playbook_patterns": mem.playbook_patterns or [],
        "inferred_risk": mem.inferred_risk or "balanced",
        "decision_count": len(decisions),
        "adopted_count": sum(1 for d in decisions if d.get("adopted")),
        "updated_at": mem.updated_at.isoformat() if mem.updated_at else None,
    }


@router.delete("/{user_id}")
async def clear_memory(user_id: str, db: AsyncSession = Depends(get_db)):
    """清除用户记忆（调试用）。"""
    result = await db.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    mem = result.scalars().first()
    if mem:
        mem.key_facts = []
        mem.adopted_decisions = []
        mem.recent_summaries = []
        mem.preference_summary = ""
        mem.playbook_patterns = []
        mem.inferred_risk = "balanced"
        await db.commit()
    return {"success": True}
