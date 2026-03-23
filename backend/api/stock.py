from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import get_db, StockAnalysis

router = APIRouter(prefix="/api/stock", tags=["stock"])


@router.get("/{code}/analysis")
async def get_stock_analysis(code: str, db: AsyncSession = Depends(get_db)):
    """获取个股分析缓存。"""
    result = await db.execute(
        select(StockAnalysis).where(StockAnalysis.stock_code == code)
    )
    analysis = result.scalars().first()
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found. Run a scan first.")
    return {
        "stock_code": analysis.stock_code,
        "stock_name": analysis.stock_name,
        "current_price": analysis.current_price,
        "pe_ttm": analysis.pe_ttm,
        "pb": analysis.pb,
        "pe_percentile": analysis.pe_percentile,
        "pb_percentile": analysis.pb_percentile,
        "profit_trend": analysis.profit_trend,
        "north_flow_5d": analysis.north_flow_5d,
        "risk_flags": analysis.risk_flags,
        "ai_summary": analysis.ai_summary,
        "updated_at": analysis.updated_at.isoformat() if analysis.updated_at else None,
    }
