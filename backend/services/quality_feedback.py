"""AI Quality Feedback Loop — adjusts confidence weights based on historical signal accuracy."""
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models import SignalHistory, UserMemory, Insight


def _rate_to_delta(win_rate: float) -> float:
    if win_rate >= 0.7:
        return 0.06
    if win_rate >= 0.58:
        return 0.03
    if win_rate <= 0.35:
        return -0.06
    if win_rate <= 0.45:
        return -0.03
    return 0.0


async def get_learned_weights(user_id: str, db: AsyncSession) -> dict:
    """Calculate optimal confidence weights based on historical signal accuracy.

    Default weights: signal_strength=0.40, indicator_agreement=0.30, urgency=0.30
    Adjustments based on which signals have been most accurate.
    """
    # Get signal accuracy stats with temporal decay weighting
    # Recent signals matter more — fetch raw data for weighted calculation
    result = await db.execute(
        select(SignalHistory)
        .where(SignalHistory.user_id == user_id, SignalHistory.is_correct.isnot(None))
    )
    all_signals = result.scalars().all()

    # Apply temporal decay to weight recent outcomes more heavily
    from backend.services.market_state import get_decay_weight
    signal_buckets: dict[str, list] = {}
    for s in all_signals:
        signal_buckets.setdefault(s.signal, []).append(s)

    # Build stats compatible with the original format
    class _StatRow:
        def __init__(self, signal, total, correct, avg_return_5d):
            self.signal = signal
            self.total = total
            self.correct = correct
            self.avg_return_5d = avg_return_5d

    stats = []
    for signal, signals in signal_buckets.items():
        total_weight = 0
        correct_weight = 0
        return_sum = 0
        for s in signals:
            w = get_decay_weight(s.created_at, half_life_days=14) if s.created_at else 1.0
            total_weight += w
            if s.is_correct:
                correct_weight += w
            return_sum += (s.return_5d or 0) * w
        # Convert weighted sums to counts for compatibility
        stats.append(_StatRow(
            signal=signal,
            total=len(signals),
            correct=int(correct_weight / (total_weight / len(signals))) if total_weight > 0 else 0,
            avg_return_5d=return_sum / total_weight if total_weight > 0 else 0,
        ))

    if not stats or sum(s.total for s in stats) < 5:
        # Not enough data, return defaults
        memory_result = await db.execute(select(UserMemory).where(UserMemory.user_id == user_id))
        memory = memory_result.scalars().first()
        calibration_profile = memory.calibration_profile if memory else {}
        weight_bias = (calibration_profile or {}).get("weight_bias") or {}
        return {
            "signal_strength_w": 0.40,
            "indicator_agreement_w": 0.30,
            "urgency_w": 0.30,
            "confidence_adjustment": float(weight_bias.get("confidence_adjustment", 0) or 0),
            "data_quality": "insufficient",
            "total_evaluated": sum(s.total for s in stats) if stats else 0,
            "analyzer_bias": dict(weight_bias.get("analyzer_bias") or {}),
            "regime_bias": dict(weight_bias.get("regime_bias") or {}),
            "twin_bias": dict(weight_bias.get("twin_bias") or {}),
            "calibration_profile": calibration_profile or {},
        }

    total_signals = sum(s.total for s in stats)
    total_correct = sum(s.correct or 0 for s in stats)
    overall_accuracy = total_correct / total_signals if total_signals > 0 else 0.5

    # Calculate per-signal accuracy
    signal_accuracy = {}
    for s in stats:
        acc = (s.correct or 0) / s.total if s.total > 0 else 0.5
        signal_accuracy[s.signal] = {
            "accuracy": round(acc, 3),
            "total": s.total,
            "avg_return": round(s.avg_return_5d or 0, 2),
        }

    # Adjust weights based on which type of analysis has been most reliable
    # If buy signals are very accurate -> increase signal_strength weight
    # If avoid signals are very accurate -> increase indicator_agreement weight
    buy_acc = signal_accuracy.get("buy", {}).get("accuracy", 0.5)
    avoid_acc = signal_accuracy.get("avoid", {}).get("accuracy", 0.5)
    wait_acc = signal_accuracy.get("wait", {}).get("accuracy", 0.5)

    # Weight adjustments (max +/-0.10 from default)
    signal_w = 0.40
    indicator_w = 0.30
    urgency_w = 0.30

    if buy_acc > 0.7:
        signal_w += 0.05  # Strong buy signals -> trust signal strength more
        indicator_w -= 0.025
        urgency_w -= 0.025
    elif buy_acc < 0.4:
        signal_w -= 0.05  # Weak buy signals -> trust less
        indicator_w += 0.025
        urgency_w += 0.025

    if avoid_acc > 0.7:
        indicator_w += 0.05  # Good at avoiding bad stocks -> trust indicators
        signal_w -= 0.025
        urgency_w -= 0.025

    # Confidence adjustment: overall shift based on track record
    if overall_accuracy > 0.65:
        conf_adj = 10  # Boost all confidence by 10 points
    elif overall_accuracy > 0.55:
        conf_adj = 5
    elif overall_accuracy < 0.4:
        conf_adj = -10  # Reduce confidence -- model is underperforming
    elif overall_accuracy < 0.5:
        conf_adj = -5
    else:
        conf_adj = 0

    # Ensure weights sum to 1.0
    total = signal_w + indicator_w + urgency_w
    signal_w = round(signal_w / total, 3)
    indicator_w = round(indicator_w / total, 3)
    urgency_w = round(1 - signal_w - indicator_w, 3)

    memory_result = await db.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    memory = memory_result.scalars().first()
    calibration_profile = memory.calibration_profile if memory else {}
    weight_bias = dict((calibration_profile or {}).get("weight_bias") or {})
    analyzer_bias = dict(weight_bias.get("analyzer_bias") or {})
    regime_bias = dict(weight_bias.get("regime_bias") or {})
    twin_bias = dict(weight_bias.get("twin_bias") or {})
    conf_adj = round(conf_adj + float(weight_bias.get("confidence_adjustment", 0) or 0), 2)

    detector_stats = dict((calibration_profile or {}).get("detector_regime_stats") or {})
    for analyzer, tone_map in detector_stats.items():
        wins = 0
        total_obs = 0
        for tone_stats in (tone_map or {}).values():
            wins += int(tone_stats.get("wins", 0) or 0)
            total_obs += int(tone_stats.get("total", 0) or 0)
        if total_obs >= 3:
            analyzer_bias[analyzer] = round(float(analyzer_bias.get(analyzer, 0) or 0) + _rate_to_delta(wins / total_obs), 4)

    return {
        "signal_strength_w": signal_w,
        "indicator_agreement_w": indicator_w,
        "urgency_w": urgency_w,
        "confidence_adjustment": conf_adj,
        "data_quality": "good" if total_signals >= 20 else "moderate" if total_signals >= 10 else "limited",
        "total_evaluated": total_signals,
        "overall_accuracy": round(overall_accuracy, 3),
        "signal_accuracy": signal_accuracy,
        "analyzer_bias": analyzer_bias,
        "regime_bias": regime_bias,
        "twin_bias": twin_bias,
        "calibration_profile": calibration_profile or {},
    }


async def get_analyzer_accuracy(analyzer_name: str, user_id: str, db: AsyncSession) -> dict:
    """Compute per-analyzer hit rate based on adopted insight outcomes."""
    result = await db.execute(
        select(Insight).where(
            Insight.user_id == user_id,
            Insight.source_analyzer == analyzer_name,
            Insight.is_adopted.isnot(None),
        )
    )
    insights = result.scalars().all()
    if not insights:
        return {"analyzer": analyzer_name, "total": 0, "accuracy": 0, "avg_confidence": 0}

    adopted = [i for i in insights if i.is_adopted]
    with_outcome = [i for i in adopted if i.outcome_pct is not None]
    correct = sum(1 for i in with_outcome if i.outcome_pct and i.outcome_pct > 0)
    avg_conf = sum(i.confidence or 0 for i in insights) / len(insights) if insights else 0

    return {
        "analyzer": analyzer_name,
        "total": len(insights),
        "adopted": len(adopted),
        "with_outcome": len(with_outcome),
        "correct": correct,
        "accuracy": round(correct / len(with_outcome), 3) if with_outcome else 0,
        "avg_confidence": round(avg_conf, 1),
    }


async def get_all_analyzer_stats(user_id: str, db: AsyncSession) -> dict:
    """Returns accuracy metrics for all analyzers that have generated insights."""
    # Get distinct analyzer names
    result = await db.execute(
        select(Insight.source_analyzer).where(
            Insight.user_id == user_id,
            Insight.source_analyzer.isnot(None),
        ).distinct()
    )
    analyzer_names = [r[0] for r in result.all() if r[0]]

    stats = {}
    for name in analyzer_names:
        stats[name] = await get_analyzer_accuracy(name, user_id, db)

    # Also compute overall
    all_result = await db.execute(
        select(Insight).where(
            Insight.user_id == user_id,
            Insight.is_adopted == True,
            Insight.outcome_pct.isnot(None),
        )
    )
    all_insights = all_result.scalars().all()
    overall_correct = sum(1 for i in all_insights if i.outcome_pct and i.outcome_pct > 0)

    return {
        "analyzers": stats,
        "overall": {
            "total_with_outcome": len(all_insights),
            "correct": overall_correct,
            "accuracy": round(overall_correct / len(all_insights), 3) if all_insights else 0,
        },
    }
