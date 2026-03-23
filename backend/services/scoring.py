"""
AI Scoring Algorithm — 纯技术面四维评分
维度       权重   指标
趋势形态   30%   MA 多空排列 + 价格相对均线位置
动量指标   25%   MACD 金叉/死叉 + RSI 超买超卖
量价配合   25%   量比 + 换手率 + 量价背离检测
波动位置   20%   BOLL 位置 + 价格百分位
"""
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.services.market_data import get_market_data_for_scoring
from backend.services.claude_service import analyze_watchlist_stock
from backend.models import Portfolio, Holding


async def score_stock(stock_code: str, user_id: str, db: AsyncSession) -> dict:
    """Full scoring pipeline for a single stock."""

    # 1. Get user portfolio for context
    portfolio_result = await db.execute(
        select(Portfolio).where(Portfolio.user_id == user_id)
    )
    portfolio = portfolio_result.scalars().first()
    user_portfolio = {}
    if portfolio:
        holdings_result = await db.execute(
            select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
        )
        holdings = holdings_result.scalars().all()
        user_portfolio = {
            "total_value": portfolio.total_value,
            "holdings": [
                {"code": h.stock_code, "name": h.stock_name, "weight": h.weight, "pnl_pct": h.pnl_pct}
                for h in holdings
            ],
        }

    # 2. Fetch market data (now includes technical indicators)
    market_data = await get_market_data_for_scoring(stock_code)
    if not market_data:
        return _default_score()

    # 3. Rule-based technical scoring
    rule_score = _rule_based_score(market_data)

    # 4. Claude deep analysis (technical-focused)
    try:
        result = await analyze_watchlist_stock(stock_code, user_portfolio, market_data)
        return result
    except Exception as e:
        print(f"[scoring] Claude error for {stock_code}: {e}")
        return _score_from_rules(rule_score, market_data)


def _rule_based_score(market_data: dict) -> float:
    """
    纯技术面规则评分。
    趋势形态 30% + 动量指标 25% + 量价配合 25% + 波动位置 20% = 100%
    """
    tech = market_data.get("technical", {})
    if not tech:
        return 50.0

    score = 0.0

    # 趋势形态 (30%): MA 排列 + 价格在均线上方
    ma = tech.get("ma", {})
    alignment = ma.get("alignment", "mixed")
    if alignment == "bullish":
        trend_score = 90
    elif alignment == "mixed":
        # Check if price is above MA20
        ma20 = ma.get("ma20")
        price = market_data.get("price", 0)
        if ma20 and price > ma20:
            trend_score = 65
        else:
            trend_score = 40
    elif alignment == "bearish":
        trend_score = 15
    else:
        trend_score = 50
    score += trend_score * 0.30

    # 动量指标 (25%): MACD + RSI
    macd = tech.get("macd", {})
    rsi = tech.get("rsi", 50)
    macd_signal = macd.get("signal", "neutral")
    if macd_signal == "golden_cross":
        momentum_score = 90
    elif macd_signal == "bullish":
        momentum_score = 70
    elif macd_signal == "death_cross":
        momentum_score = 15
    elif macd_signal == "bearish":
        momentum_score = 30
    else:
        momentum_score = 50
    # RSI adjustment
    if rsi > 80:
        momentum_score -= 20  # 超买
    elif rsi < 20:
        momentum_score += 15  # 超卖反弹机会
    elif rsi < 40:
        momentum_score -= 5
    momentum_score = max(0, min(100, momentum_score))
    score += momentum_score * 0.25

    # 量价配合 (25%): 量比 + 换手率
    vol_ratio = tech.get("volume_ratio", 1.0)
    turnover = market_data.get("turnover_rate", 0)
    if vol_ratio > 2.0:
        volume_score = 75  # 显著放量
    elif vol_ratio > 1.3:
        volume_score = 65  # 温和放量
    elif vol_ratio > 0.7:
        volume_score = 50  # 正常
    else:
        volume_score = 30  # 缩量
    # 换手率过高可能有风险
    if turnover > 15:
        volume_score -= 15
    elif turnover > 8:
        volume_score -= 5
    volume_score = max(0, min(100, volume_score))
    score += volume_score * 0.25

    # 波动位置 (20%): BOLL 位置 + ATR波动 + Fibonacci位置 + 价格百分位
    boll = tech.get("boll", {})
    boll_pos = boll.get("position", "mid")
    price_pos = tech.get("price_position", 50)
    atr_data = tech.get("atr", {})
    fib_data = tech.get("fibonacci", {})

    if boll_pos == "below_lower":
        band_score = 80  # 超跌反弹机会
    elif boll_pos == "lower_half":
        band_score = 65
    elif boll_pos == "upper_half":
        band_score = 45
    elif boll_pos == "above_upper":
        band_score = 20  # 超涨风险
    else:
        band_score = 50

    # ATR volatility adjustment — 高波动降低评分（风险大）
    atr_vol = atr_data.get("volatility", "medium")
    if atr_vol == "very_high":
        band_score -= 10
    elif atr_vol == "high":
        band_score -= 5
    elif atr_vol == "low":
        band_score += 5  # 低波动更稳定

    # Fibonacci — 接近支撑位加分，接近阻力位减分
    fib_support = fib_data.get("nearest_support", 0)
    fib_resist = fib_data.get("nearest_resistance", 0)
    price = market_data.get("price", 0)
    if fib_support > 0 and fib_resist > 0 and fib_resist > fib_support:
        fib_range = fib_resist - fib_support
        if fib_range > 0:
            fib_pos = (price - fib_support) / fib_range
            if fib_pos < 0.2:
                band_score += 8  # 接近 Fib 支撑
            elif fib_pos > 0.8:
                band_score -= 8  # 接近 Fib 阻力

    # VWAP position — 价格在VWAP之上偏强，之下偏弱
    vwap_pos = tech.get("vwap", {}).get("position", "near")
    if vwap_pos == "above":
        band_score += 3
    elif vwap_pos == "below":
        band_score -= 3

    # Price percentile: lower = more room to grow
    if price_pos < 20:
        band_score += 10
    elif price_pos > 80:
        band_score -= 10
    band_score = max(0, min(100, band_score))
    score += band_score * 0.20

    return score


def _score_from_rules(rule_score: float, market_data: dict) -> dict:
    score = int(rule_score)
    if score >= 70:
        signal = "buy"
    elif score >= 45:
        signal = "wait"
    else:
        signal = "avoid"

    tech = market_data.get("technical", {})
    rsi = tech.get("rsi", "--")
    macd_sig = tech.get("macd", {}).get("signal", "neutral")
    macd_label = {"golden_cross": "金叉", "death_cross": "死叉", "bullish": "多头", "bearish": "空头"}.get(macd_sig, "中性")
    atr_data = tech.get("atr", {})
    fib_data = tech.get("fibonacci", {})

    return {
        "score": score,
        "signal": signal,
        "title": f"技术评分 {score} 分",
        "reason": f"RSI={rsi}，MACD {macd_label}，ATR波动{atr_data.get('atr_pct', '--')}%，基于均线/量价/布林带/ATR/Fibonacci综合评分（AI 暂不可用）",
        "suggested_weight": None,
        "reference_price": None,
        "stop_loss": f"{atr_data.get('stop_loss_ref', '--')}" if atr_data.get('stop_loss_ref') else None,
        "key_risks": [],
    }


def _default_score() -> dict:
    return {
        "score": 50,
        "signal": "wait",
        "title": "数据获取中",
        "reason": "正在获取市场数据，请稍后重新扫描",
        "suggested_weight": None,
        "reference_price": None,
        "stop_loss": None,
        "key_risks": [],
    }
