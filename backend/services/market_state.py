"""
Market State Detection + Temporal Decay.
Detects bull/bear/sideways regime using Shanghai Composite Index.
Provides time-decay functions for signal scoring.
"""
import asyncio
import math
from datetime import datetime, timezone, timedelta

# Cached market state
_market_state_cache: dict = {}
_CACHE_TTL = 60 * 30  # 30 minutes


def _detect_market_state_sync() -> dict:
    """Detect market regime from Shanghai Composite (上证指数 sh000001).
    Uses MA20 vs MA60 crossover + recent volatility.
    """
    from backend.services.market_data import _fetch_tencent_klines, _fetch_tencent_quotes

    # Fetch Shanghai Composite K-lines (sh000001)
    # Use "000001.SH" so _tencent_code converts to "sh000001" correctly
    klines = _fetch_tencent_klines("000001.SH", 120)  # ~6 months
    if not klines or len(klines) < 60:
        return {"state": "sideways", "confidence": 0, "detail": "insufficient data"}

    closes = [float(k[2]) for k in klines if len(k) > 2]
    if len(closes) < 60:
        return {"state": "sideways", "confidence": 0, "detail": "insufficient data"}

    # Calculate MA20 and MA60
    ma20 = sum(closes[-20:]) / 20
    ma60 = sum(closes[-60:]) / 60
    current = closes[-1]

    # Recent volatility (20-day std / mean)
    recent = closes[-20:]
    mean = sum(recent) / len(recent)
    std = (sum((x - mean) ** 2 for x in recent) / len(recent)) ** 0.5
    volatility = std / mean * 100  # percentage

    # 10-day trend slope
    slope_10 = (closes[-1] - closes[-10]) / closes[-10] * 100 if len(closes) >= 10 else 0

    # Determine state
    if ma20 > ma60 * 1.01 and current > ma20 and slope_10 > 0:
        state = "bull"
        confidence = min(90, int(50 + (ma20 / ma60 - 1) * 500 + slope_10 * 3))
    elif ma20 < ma60 * 0.99 and current < ma20 and slope_10 < 0:
        state = "bear"
        confidence = min(90, int(50 + (1 - ma20 / ma60) * 500 + abs(slope_10) * 3))
    else:
        state = "sideways"
        confidence = max(30, 70 - int(abs(ma20 / ma60 - 1) * 1000))

    return {
        "state": state,
        "confidence": max(10, min(95, confidence)),
        "ma20": round(ma20, 2),
        "ma60": round(ma60, 2),
        "current": round(current, 2),
        "volatility_pct": round(volatility, 2),
        "slope_10d": round(slope_10, 2),
    }


async def detect_market_state(db=None) -> dict:
    """Detect current market regime (cached 30 min). Persists to MarketStateLog if db provided."""
    now = datetime.now().timestamp()
    if _market_state_cache and (now - _market_state_cache.get("_ts", 0)) < _CACHE_TTL:
        return _market_state_cache

    try:
        result = await asyncio.get_event_loop().run_in_executor(None, _detect_market_state_sync)
        result["_ts"] = now
        _market_state_cache.update(result)

        # Persist to history log
        if db:
            await _log_market_state(result, db)

        return result
    except Exception as e:
        print(f"[market_state] Detection error: {e}")
        return {"state": "sideways", "confidence": 0, "detail": str(e)}


async def _log_market_state(state: dict, db) -> None:
    """Save market state to history log (deduplicate: only if changed or >30min gap)."""
    try:
        from backend.models import MarketStateLog
        from sqlalchemy import select

        # Check last logged state
        result = await db.execute(
            select(MarketStateLog).order_by(MarketStateLog.detected_at.desc()).limit(1)
        )
        last = result.scalars().first()

        # Skip if same state and less than 30 minutes
        if last:
            elapsed = (datetime.now() - last.detected_at).total_seconds() if last.detected_at else 9999
            if last.state == state.get("state") and elapsed < 1800:
                return

        log = MarketStateLog(
            state=state.get("state", "sideways"),
            confidence=state.get("confidence", 0),
            ma20=state.get("ma20"),
            ma60=state.get("ma60"),
            current_price=state.get("current"),
            volatility_pct=state.get("volatility_pct"),
            slope_10d=state.get("slope_10d"),
        )
        db.add(log)
        await db.commit()
    except Exception as e:
        print(f"[market_state] Log error: {e}")


def get_state_multipliers(state: str) -> dict:
    """Return threshold adjustment multipliers based on market state.

    In bull markets: relax buy thresholds, tighten sell triggers.
    In bear markets: tighten stop-loss, raise buy quality bar.
    """
    if state == "bull":
        return {
            "stop_loss_mult": 0.90,       # Wider stops (price * 0.90 instead of 0.85)
            "buy_threshold_mult": 0.95,    # Slightly easier buy triggers
            "sell_threshold_mult": 1.05,   # Higher sell targets
            "concentration_tolerance": 5,  # Allow 5% more concentration
            "loss_tolerance": -3,          # Allow 3% more loss before warning
        }
    elif state == "bear":
        return {
            "stop_loss_mult": 0.92,       # Tighter stops (price * 0.92)
            "buy_threshold_mult": 1.05,    # Higher bar for buys
            "sell_threshold_mult": 0.98,   # Lower sell targets (exit sooner)
            "concentration_tolerance": -5, # 5% less concentration allowed
            "loss_tolerance": 3,           # Warn 3% sooner
        }
    else:  # sideways
        return {
            "stop_loss_mult": 0.85,
            "buy_threshold_mult": 1.0,
            "sell_threshold_mult": 1.03,
            "concentration_tolerance": 0,
            "loss_tolerance": 0,
        }


def apply_temporal_decay(score: float, created_at: datetime, half_life_days: float = 7.0) -> float:
    """Apply exponential decay to a score based on age.

    score * 2^(-age_days / half_life_days)

    A signal from 7 days ago has half its original weight.
    A signal from 14 days ago has 1/4 its weight.
    """
    now = datetime.now(timezone.utc)
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    age_days = (now - created_at).total_seconds() / 86400
    if age_days <= 0:
        return score

    decay_factor = math.pow(2, -age_days / half_life_days)
    return score * decay_factor


def get_decay_weight(created_at: datetime, half_life_days: float = 7.0) -> float:
    """Return just the decay weight (0-1) for a given timestamp."""
    return apply_temporal_decay(1.0, created_at, half_life_days)
