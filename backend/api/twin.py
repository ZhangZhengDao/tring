"""Digital twin API for user operational graph."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import get_db
from backend.services.digital_twin import (
    build_user_twin,
    get_stock_impact,
    get_twin_entity,
    get_twin_graph,
)

router = APIRouter(prefix="/api/twin", tags=["twin"])


@router.get("/{user_id}")
async def twin_graph(user_id: str, refresh: bool = False, db: AsyncSession = Depends(get_db)):
    """Get persisted digital twin graph for a user."""
    return await get_twin_graph(user_id, db, refresh=refresh)


@router.post("/{user_id}/refresh")
async def refresh_twin(user_id: str, db: AsyncSession = Depends(get_db)):
    """Rebuild the user's digital twin and refresh ontology relations."""
    return await build_user_twin(user_id, db, refresh_ontology=True)


@router.get("/{user_id}/entity/{entity_key:path}")
async def twin_entity(user_id: str, entity_key: str, db: AsyncSession = Depends(get_db)):
    """Inspect one entity and its neighborhood in the twin graph."""
    return await get_twin_entity(user_id, entity_key, db)


@router.get("/{user_id}/stock/{stock_code}/impact")
async def stock_impact(user_id: str, stock_code: str, db: AsyncSession = Depends(get_db)):
    """Get local blast-radius / impact context for a stock inside the twin graph."""
    return await get_stock_impact(user_id, stock_code, db)
