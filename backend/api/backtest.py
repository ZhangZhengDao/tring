"""AI Signal Backtesting API — tracks and evaluates signal accuracy."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import get_db, SignalHistory, Trade, Portfolio, Insight
from backend.services.market_data import get_stock_price

router = APIRouter(prefix="/api/backtest", tags=["backtest"])


@router.get("/{user_id}")
async def get_backtest_stats(user_id: str, db: AsyncSession = Depends(get_db)):
    """Get backtest statistics with quality metrics."""
    result = await db.execute(
        select(SignalHistory).where(SignalHistory.user_id == user_id)
        .order_by(SignalHistory.created_at.desc())
    )
    signals = result.scalars().all()

    if not signals:
        return {
            "total_signals": 0, "win_rate": 0,
            "avg_return_5d": 0, "avg_return_10d": 0, "avg_return_20d": 0,
            "buy_signals": 0, "wait_signals": 0, "avoid_signals": 0,
            "buy_win_rate": 0, "avoid_win_rate": 0,
            "recent_signals": [], "quality_grade": "N/A",
            "decision_accuracy": [],
        }

    total = len(signals)
    evaluated = [s for s in signals if s.is_correct is not None]
    correct = sum(1 for s in evaluated if s.is_correct)
    buy_sigs = [s for s in signals if s.signal == "buy"]
    wait_sigs = [s for s in signals if s.signal == "wait"]
    avoid_sigs = [s for s in signals if s.signal == "avoid"]
    buy_evaluated = [s for s in buy_sigs if s.is_correct is not None]
    avoid_evaluated = [s for s in avoid_sigs if s.is_correct is not None]
    buy_correct = sum(1 for s in buy_evaluated if s.is_correct)
    avoid_correct = sum(1 for s in avoid_evaluated if s.is_correct)

    def avg_ret(sigs, field):
        vals = [getattr(s, field) for s in sigs if getattr(s, field) is not None]
        return round(sum(vals) / len(vals), 2) if vals else 0

    # Quality grade
    win_rate = round(correct / len(evaluated) * 100, 1) if evaluated else 0
    if win_rate >= 65:
        quality_grade = "A"
    elif win_rate >= 55:
        quality_grade = "B"
    elif win_rate >= 45:
        quality_grade = "C"
    else:
        quality_grade = "D"

    # Decision accuracy by signal type
    decision_accuracy = []
    for sig_type, sig_list in [("buy", buy_sigs), ("wait", wait_sigs), ("avoid", avoid_sigs)]:
        if sig_list:
            sig_evaluated = [s for s in sig_list if s.is_correct is not None]
            sig_correct = sum(1 for s in sig_evaluated if s.is_correct)
            decision_accuracy.append({
                "signal": sig_type,
                "total": len(sig_list),
                "correct": sig_correct,
                "accuracy": round(sig_correct / len(sig_evaluated) * 100, 1) if sig_evaluated else 0,
                "avg_return_5d": avg_ret(sig_list, "return_5d"),
                "avg_return_10d": avg_ret(sig_list, "return_10d"),
            })

    recent = [{
        "id": str(s.id), "stock_code": s.stock_code, "stock_name": s.stock_name,
        "signal": s.signal, "ai_score": s.ai_score,
        "price_at_signal": s.price_at_signal,
        "return_5d": s.return_5d, "return_10d": s.return_10d, "return_20d": s.return_20d,
        "is_correct": s.is_correct,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    } for s in signals[:20]]

    return {
        "total_signals": total,
        "win_rate": win_rate,
        "avg_return_5d": avg_ret(signals, "return_5d"),
        "avg_return_10d": avg_ret(signals, "return_10d"),
        "avg_return_20d": avg_ret(signals, "return_20d"),
        "buy_signals": len(buy_sigs),
        "wait_signals": len(wait_sigs),
        "avoid_signals": len(avoid_sigs),
        "buy_win_rate": round(buy_correct / len(buy_evaluated) * 100, 1) if buy_evaluated else 0,
        "avoid_win_rate": round(avoid_correct / len(avoid_evaluated) * 100, 1) if avoid_evaluated else 0,
        "quality_grade": quality_grade,
        "decision_accuracy": decision_accuracy,
        "recent_signals": recent,
    }


@router.get("/{user_id}/quality")
async def get_ai_quality(user_id: str, db: AsyncSession = Depends(get_db)):
    """Get AI quality metrics and learned weight adjustments."""
    from backend.services.quality_feedback import get_learned_weights
    weights = await get_learned_weights(user_id, db)
    return weights


@router.post("/{user_id}/update-returns")
async def update_signal_returns(user_id: str, db: AsyncSession = Depends(get_db)):
    """Update return values for signals that need price checks.
    Checks 5d/10d/20d returns based on signal creation date.
    """
    from datetime import datetime, timedelta, timezone

    result = await db.execute(
        select(SignalHistory).where(
            SignalHistory.user_id == user_id,
            SignalHistory.price_at_signal.isnot(None),
        ).order_by(SignalHistory.created_at.desc()).limit(50)
    )
    signals = result.scalars().all()
    updated = 0

    for sig in signals:
        if not sig.created_at or not sig.price_at_signal:
            continue

        now = datetime.now(timezone.utc)
        created = sig.created_at.replace(tzinfo=timezone.utc) if sig.created_at.tzinfo is None else sig.created_at
        age_days = (now - created).days
        needs_update = False

        # Get current price
        price = await get_stock_price(sig.stock_code)
        if not price:
            continue

        if age_days >= 5 and sig.return_5d is None:
            sig.price_after_5d = price
            sig.return_5d = round((price - sig.price_at_signal) / sig.price_at_signal * 100, 2)
            needs_update = True

        if age_days >= 10 and sig.return_10d is None:
            sig.price_after_10d = price
            sig.return_10d = round((price - sig.price_at_signal) / sig.price_at_signal * 100, 2)
            needs_update = True

        if age_days >= 20 and sig.return_20d is None:
            sig.price_after_20d = price
            sig.return_20d = round((price - sig.price_at_signal) / sig.price_at_signal * 100, 2)
            needs_update = True

        # Determine if signal was correct
        if sig.return_5d is not None and sig.is_correct is None:
            if sig.signal == "buy":
                sig.is_correct = sig.return_5d > 0
            elif sig.signal == "avoid":
                sig.is_correct = sig.return_5d < 0
            else:
                sig.is_correct = abs(sig.return_5d) < 3  # "wait" is correct if price stayed flat
            needs_update = True

        if needs_update:
            updated += 1

    if updated:
        await db.commit()

    return {"updated": updated, "checked": len(signals)}


@router.get("/{user_id}/lineage")
async def get_lineage(user_id: str, db: AsyncSession = Depends(get_db)):
    """Get decision lineage: Insight → Trade → Return tracking."""
    # Get user's portfolios
    port_result = await db.execute(
        select(Portfolio).where(Portfolio.user_id == user_id)
    )
    portfolios = port_result.scalars().all()
    if not portfolios:
        return []

    portfolio_ids = [p.portfolio_id for p in portfolios]

    # Get trades with insight_id set
    trade_result = await db.execute(
        select(Trade).where(
            Trade.portfolio_id.in_(portfolio_ids),
            Trade.insight_id.isnot(None),
        ).order_by(Trade.created_at.desc())
    )
    trades = trade_result.scalars().all()

    if not trades:
        return []

    # Gather insight IDs and fetch insights
    insight_ids = list({t.insight_id for t in trades})
    insight_result = await db.execute(
        select(Insight).where(Insight.insight_id.in_(insight_ids))
    )
    insight_map = {str(ins.insight_id): ins for ins in insight_result.scalars().all()}

    # Build lineage records
    records = []
    for t in trades:
        ins = insight_map.get(str(t.insight_id))
        current_price = await get_stock_price(t.stock_code)
        return_pct = round((current_price - t.price) / t.price * 100, 2) if current_price and t.price else None

        records.append({
            "insight_title": ins.title if ins else "未知决策",
            "insight_urgency": ins.urgency if ins else "info",
            "insight_confidence": ins.confidence if ins else None,
            "trade_type": t.trade_type,
            "stock_code": t.stock_code,
            "stock_name": t.stock_name,
            "trade_price": t.price,
            "trade_date": t.trade_date.isoformat() if t.trade_date else None,
            "current_price": current_price,
            "return_pct": return_pct,
            "trade_amount": t.amount,
        })

    return records
