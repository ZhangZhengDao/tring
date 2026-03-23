"""Sentiment Analysis API — query and trigger news sentiment scoring."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from backend.models import get_db
from backend.services.news_sentiment import fetch_and_score, get_sentiment_summary, detect_sentiment_shift

router = APIRouter(prefix="/api/sentiment", tags=["sentiment"])


@router.get("/{stock_code}")
async def get_sentiment(stock_code: str, days: int = 7, db: AsyncSession = Depends(get_db)):
    """Get sentiment summary for a stock. Fetches + scores new news if needed."""
    # Trigger a fresh fetch + score
    await fetch_and_score(stock_code, db, count=10)
    summary = await get_sentiment_summary(stock_code, db, days=days)
    return summary


@router.get("/{stock_code}/summary")
async def get_summary(stock_code: str, days: int = 7, db: AsyncSession = Depends(get_db)):
    """Get aggregated sentiment summary (no new fetch)."""
    return await get_sentiment_summary(stock_code, db, days=days)


@router.get("/{stock_code}/shift")
async def get_shift(stock_code: str, db: AsyncSession = Depends(get_db)):
    """Detect sentiment shift for a stock."""
    shift = await detect_sentiment_shift(stock_code, db)
    if shift:
        return shift
    return {"stock_code": stock_code, "shift": 0, "direction": "stable", "message": "No significant shift detected"}
