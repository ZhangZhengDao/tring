"""Ontology API — query stock knowledge graph."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from backend.models import get_db
from backend.services.ontology_service import (
    build_ontology, get_stock_tags, get_related_stocks, summarize_ontology_relations,
)

router = APIRouter(prefix="/api/ontology", tags=["ontology"])


@router.get("/{stock_code}")
async def get_ontology(stock_code: str, db: AsyncSession = Depends(get_db)):
    """Get all ontology relations for a stock."""
    relations = await build_ontology(stock_code, db)
    tags = await get_stock_tags(stock_code, db)
    await db.commit()
    return {
        "stock_code": stock_code,
        "relations": relations,
        "tags": tags,
        "groups": summarize_ontology_relations(relations),
    }


@router.get("/{stock_code}/peers")
async def get_peers(stock_code: str, db: AsyncSession = Depends(get_db)):
    """Find peer stocks sharing industry/concept tags."""
    peers = await get_related_stocks(stock_code, db)
    await db.commit()
    return {"stock_code": stock_code, "peers": peers}
