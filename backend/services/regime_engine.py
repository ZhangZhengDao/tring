"""Dynamic regime engine combining market state, sentiment, twin crowding, and portfolio posture."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import Holding, Portfolio, UserMemory
from backend.services.digital_twin import get_portfolio_twin_context
from backend.services.market_state import detect_market_state, get_state_multipliers


async def build_regime_profile(
    user_id: str,
    db: AsyncSession,
    *,
    holdings: list[Any] | None = None,
    market_state: dict[str, Any] | None = None,
    sentiment_ctx: dict[str, Any] | None = None,
    twin_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if market_state is None:
        market_state = await detect_market_state(db=db)
    if twin_context is None:
        twin_context = await get_portfolio_twin_context(user_id, db, refresh=False)

    if holdings is None:
        portfolio_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
        portfolio = portfolio_result.scalars().first()
        holdings = []
        if portfolio:
            holding_result = await db.execute(select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id))
            holdings = holding_result.scalars().all()

    avg_sentiment = 0.0
    sentiment_coverage = 0
    if sentiment_ctx:
        scores = [float(v.get("avg_score", 0) or 0) for v in sentiment_ctx.values() if isinstance(v, dict)]
        if scores:
            avg_sentiment = sum(scores) / len(scores)
            sentiment_coverage = len(scores)

    max_weight = 0.0
    holding_count = 0
    if holdings:
        holding_count = len(holdings)
        max_weight = max(float(getattr(h, "weight", 0) or 0) for h in holdings)

    crowding_score = float((twin_context or {}).get("crowding_score", 0) or 0)
    state = (market_state or {}).get("state", "sideways")
    multipliers = get_state_multipliers(state)
    memory_result = await db.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    memory = memory_result.scalars().first()
    calibration_profile = memory.calibration_profile if memory else {}
    regime_bias = dict(((calibration_profile or {}).get("weight_bias") or {}).get("regime_bias") or {})

    tone = "neutral"
    if state == "bear" or avg_sentiment < -0.12 or crowding_score >= 60:
        tone = "defensive"
    elif state == "bull" and avg_sentiment > 0.08 and crowding_score < 45:
        tone = "offensive"

    score_weights = {
        "technical": 0.34,
        "fundamental": 0.26,
        "flow": 0.20,
        "sentiment": 0.20,
    }
    size_multiplier = 1.0
    stop_loss_buffer = multipliers.get("stop_loss_mult", 0.85)
    review_bias = "balanced"

    if tone == "defensive":
        score_weights = {
            "technical": 0.28,
            "fundamental": 0.30,
            "flow": 0.16,
            "sentiment": 0.26,
        }
        size_multiplier = 0.72 if crowding_score >= 60 else 0.82
        review_bias = "fast_fail"
    elif tone == "offensive":
        score_weights = {
            "technical": 0.38,
            "fundamental": 0.24,
            "flow": 0.22,
            "sentiment": 0.16,
        }
        size_multiplier = 1.08 if crowding_score < 35 else 0.96
        review_bias = "trend_follow"

    if max_weight > 30:
        size_multiplier *= 0.92
    if holding_count and holding_count < 4:
        size_multiplier *= 0.95

    tone_bias = float(regime_bias.get(tone, 0) or 0)
    if tone == "defensive" and tone_bias < -0.03:
        size_multiplier *= 0.9
        score_weights["fundamental"] = round(score_weights["fundamental"] + 0.03, 3)
        score_weights["technical"] = round(max(0.18, score_weights["technical"] - 0.02), 3)
        review_bias = "fast_fail"
    elif tone == "offensive" and tone_bias > 0.03:
        size_multiplier *= 1.04
        score_weights["technical"] = round(score_weights["technical"] + 0.02, 3)
        score_weights["sentiment"] = round(max(0.1, score_weights["sentiment"] - 0.01), 3)
        review_bias = "trend_follow"

    weight_sum = sum(score_weights.values())
    if weight_sum > 0:
        score_weights = {key: round(value / weight_sum, 3) for key, value in score_weights.items()}
        residual = round(1 - sum(score_weights.values()), 3)
        score_weights["sentiment"] = round(score_weights.get("sentiment", 0) + residual, 3)

    notes: list[str] = []
    if crowding_score >= 60:
        notes.append("组合存在较高共享暴露，新增仓位应缩小")
    if avg_sentiment <= -0.12:
        notes.append("新闻情绪偏负面，优先考虑防守和减仓")
    elif avg_sentiment >= 0.12:
        notes.append("情绪面偏积极，可接受更高趋势权重")
    if state == "bear":
        notes.append("大盘处于弱势区间，止损和复盘节奏应更快")
    elif state == "bull":
        notes.append("大盘顺风，可适度放宽趋势持有容忍度")
    if tone_bias:
        notes.append(f"历史校准对 {tone} regime 的权重偏置 {tone_bias:+.2f}")

    return {
        "state": state,
        "confidence": int((market_state or {}).get("confidence", 0) or 0),
        "tone": tone,
        "avg_sentiment": round(avg_sentiment, 3),
        "sentiment_coverage": sentiment_coverage,
        "crowding_score": round(crowding_score, 2),
        "max_weight": round(max_weight, 2),
        "score_weights": score_weights,
        "size_multiplier": round(size_multiplier, 3),
        "stop_loss_buffer": stop_loss_buffer,
        "review_bias": review_bias,
        "notes": notes,
        "calibration_bias": round(tone_bias, 4),
    }
