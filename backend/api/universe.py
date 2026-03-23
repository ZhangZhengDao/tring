"""Unified universe API."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import get_db
from backend.services.universe_service import build_universe


router = APIRouter(prefix="/api/universe", tags=["universe"])


@router.get("/{user_id}")
async def get_universe(user_id: str, db: AsyncSession = Depends(get_db)):
    return await build_universe(user_id, db)
