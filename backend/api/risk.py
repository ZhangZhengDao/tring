from fastapi import APIRouter
from backend.services.risk_engine import analyze_portfolio_risk, calculate_advanced_risk

router = APIRouter(prefix="/api/risk", tags=["risk"])


@router.get("/{user_id}")
async def get_risk_analysis(user_id: str):
    """Get comprehensive risk analysis for user's portfolio."""
    return await analyze_portfolio_risk(user_id)


@router.get("/{user_id}/advanced")
async def get_advanced_risk(user_id: str):
    """Get advanced risk metrics: VaR, max drawdown, stress tests."""
    return await calculate_advanced_risk(user_id)


@router.get("/{user_id}/correlations")
async def get_portfolio_correlations(user_id: str):
    """Get portfolio correlation analysis - sector relationships and macro factor exposure."""
    from backend.models.database import AsyncSessionLocal
    from backend.models import Portfolio, Holding
    from backend.services.semantic_layer import (
        get_stock_sector, SECTOR_MAP, MACRO_SENSITIVITY, find_portfolio_correlations,
    )
    from sqlalchemy import select

    empty = {"sector_exposure": [], "macro_factors": [], "correlations": [], "diversification_score": 0, "sector_count": 0, "max_sector_weight": 0}

    async with AsyncSessionLocal() as db:
        port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
        portfolio = port_result.scalars().first()
        if not portfolio:
            return empty

        hold_result = await db.execute(select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id))
        holdings = hold_result.scalars().all()

        if not holdings:
            return empty

        # 1. Sector exposure with weight
        sector_weights: dict[str, float] = {}
        for h in holdings:
            sector = get_stock_sector(h.stock_code)
            if sector:
                sector_weights[sector] = sector_weights.get(sector, 0) + (h.weight or 0)

        sector_exposure = [{"sector": s, "weight": round(w, 1)} for s, w in sorted(sector_weights.items(), key=lambda x: -x[1])]

        # 2. Macro factor sensitivity
        # MACRO_SENSITIVITY has structure: {factor: {positive: [...], negative: [...]}}
        # where list items can contain parenthetical notes like "银行(净息差短期承压)"
        macro_factors = []
        for factor, effects in MACRO_SENSITIVITY.items():
            # Collect all affected sector names from both positive and negative
            all_affected_sectors: set[str] = set()
            for direction in ("positive", "negative"):
                for entry in effects.get(direction, []):
                    # Strip parenthetical notes: "银行(净息差短期承压)" -> "银行"
                    clean = entry.split("(")[0].strip()
                    all_affected_sectors.add(clean)

            exposed_weight = sum(sector_weights.get(s, 0) for s in all_affected_sectors)
            if exposed_weight > 0:
                macro_factors.append({
                    "factor": factor,
                    "exposed_weight": round(exposed_weight, 1),
                    "affected_sectors": [s for s in all_affected_sectors if s in sector_weights],
                    "risk_level": "high" if exposed_weight > 50 else "medium" if exposed_weight > 25 else "low",
                })
        macro_factors.sort(key=lambda x: -x["exposed_weight"])

        # 3. Cross-holding correlations
        holding_list = [{"stock_code": h.stock_code, "stock_name": h.stock_name or h.stock_code, "weight": h.weight or 0} for h in holdings]
        correlations = find_portfolio_correlations(holding_list)

        # 4. Diversification score (0-100, higher = more diversified)
        sector_count = len(sector_weights)
        max_weight = max(sector_weights.values()) if sector_weights else 100
        hhi = sum((w / 100) ** 2 for w in sector_weights.values()) * 10000  # Herfindahl index
        div_score = max(0, min(100, int(100 - hhi / 100)))

        return {
            "sector_exposure": sector_exposure,
            "macro_factors": macro_factors,
            "correlations": correlations,
            "diversification_score": div_score,
            "sector_count": sector_count,
            "max_sector_weight": round(max_weight, 1),
        }
