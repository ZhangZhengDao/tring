"""Utility-ranked decision engine."""
from __future__ import annotations

from typing import Any


_BUY_ACTIONS = {"buy", "add"}
_SELL_ACTIONS = {"sell", "reduce", "stoploss", "hedge"}
_HOLD_ACTIONS = {"hold", "monitor"}
_REBALANCE_ACTIONS = {"rebalance", "rebalance_smart", "diversify"}


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _get_option_size_factor(action: str, label: str) -> float:
    label = label or ""
    if action in {"buy", "add"}:
        if "5%" in label or "小仓位" in label or "试探" in label:
            return 0.55
        if "10%" in label or "标准" in label:
            return 1.0
        return 0.8
    if action == "reduce":
        return 0.4
    if action in {"sell", "stoploss"}:
        return 1.0
    return 0.0


def rank_decision_options(
    decision: dict[str, Any],
    *,
    hypothesis: dict[str, Any] | None = None,
    market_ctx: dict[str, Any] | None = None,
    stock_twin_context: dict[str, Any] | None = None,
    regime_profile: dict[str, Any] | None = None,
    risk_snapshot: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    market_ctx = market_ctx or {}
    stock_twin_context = stock_twin_context or {}
    regime_profile = regime_profile or {}
    risk_snapshot = risk_snapshot or {}
    stock_code = decision.get("related_stock")
    stock_market = market_ctx.get(stock_code, {}) if stock_code else {}

    thesis_score = float((hypothesis or {}).get("thesis_score", decision.get("confidence", 55)) or 55)
    if thesis_score <= 1.0:
        thesis_score *= 100
    hypothesis_confidence = float((hypothesis or {}).get("confidence", decision.get("confidence", 55)) or 55)
    if hypothesis_confidence <= 1.0:
        hypothesis_confidence *= 100

    crowding_risk = float(stock_twin_context.get("crowding_risk", 0) or 0)
    shared_theme_weight = float(stock_twin_context.get("shared_theme_weight", 0) or 0)
    portfolio_weight = float(stock_twin_context.get("portfolio_weight", 0) or 0)
    size_cap_pct = float(stock_twin_context.get("size_cap_pct", 10) or 10)
    suggested_cap = float(risk_snapshot.get("suggested_position_cap", size_cap_pct) or size_cap_pct)
    risk_score = float(risk_snapshot.get("risk_score", 0) or 0)
    regime_tone = regime_profile.get("tone", "neutral")
    size_multiplier = float(regime_profile.get("size_multiplier", 1.0) or 1.0)

    technical = stock_market.get("technical", {}) if isinstance(stock_market, dict) else {}
    atr = float((technical.get("atr") or {}).get("value", 0) or 0) if isinstance(technical.get("atr"), dict) else float(technical.get("atr", 0) or 0)
    change_pct = float(stock_market.get("change_pct", 0) or 0)
    turnover_rate = float(stock_market.get("turnover_rate", 0) or 0)

    ranked: list[dict[str, Any]] = []
    for option in (decision.get("options") or []):
        enriched = dict(option)
        action = str(option.get("action") or "monitor").lower()
        label = str(option.get("label") or "")
        base_signal = thesis_score * 0.52 + hypothesis_confidence * 0.28
        size_factor = _get_option_size_factor(action, label)

        expected_upside = base_signal * 0.55
        downside_risk = risk_score * 0.32 + crowding_risk * 0.22
        concentration_penalty = portfolio_weight * 0.3 + shared_theme_weight * 0.22
        regime_penalty = 0.0
        liquidity_cost = 4.0 + max(0.0, atr * 2.5) + (6.0 if turnover_rate and turnover_rate < 1 else 0.0)
        opportunity_cost = 4.0

        if action in _BUY_ACTIONS:
            expected_upside += 10 + max(0.0, change_pct) * 0.25 + size_factor * 6
            downside_risk += max(0.0, -change_pct) * 0.4
            if regime_tone == "defensive":
                regime_penalty += 14
            elif regime_tone == "neutral":
                regime_penalty += 4
            opportunity_cost = 2.0 if size_factor < 0.7 else 5.0
            enriched["recommended_position_pct"] = round(min(size_cap_pct, suggested_cap) * size_multiplier * max(0.45, size_factor), 1)
        elif action in _SELL_ACTIONS:
            expected_upside = risk_score * 0.52 + crowding_risk * 0.34 + (8 if regime_tone == "defensive" else 0)
            downside_risk = max(4.0, (100 - thesis_score) * 0.16)
            concentration_penalty = max(0.0, concentration_penalty * 0.2)
            regime_penalty = 8.0 if regime_tone == "offensive" and action in {"sell", "stoploss"} else 2.0
            liquidity_cost = max(2.0, liquidity_cost * 0.55)
            opportunity_cost = 9.0 if regime_tone == "offensive" and thesis_score > 65 else 4.0
            enriched["suggested_reduction_pct"] = round(100 if action in {"sell", "stoploss"} else max(20.0, min(60.0, 25 + crowding_risk * 0.35)), 1)
        elif action in _REBALANCE_ACTIONS:
            expected_upside = risk_score * 0.34 + shared_theme_weight * 0.28 + 18
            downside_risk = max(6.0, (100 - thesis_score) * 0.1)
            concentration_penalty = max(0.0, concentration_penalty * 0.15)
            regime_penalty = 0.0 if regime_tone != "offensive" else 2.0
            liquidity_cost = max(3.0, liquidity_cost * 0.7)
            opportunity_cost = 3.0
        elif action in _HOLD_ACTIONS:
            expected_upside = thesis_score * 0.24 + 8
            downside_risk = risk_score * 0.18 + crowding_risk * 0.12
            concentration_penalty = concentration_penalty * 0.08
            regime_penalty = 0.0
            liquidity_cost = 0.0
            opportunity_cost = 16.0 if thesis_score > 68 else 7.0
        else:
            expected_upside += 6

        utility_score = _clamp(
            expected_upside
            - downside_risk
            - concentration_penalty
            - regime_penalty
            - liquidity_cost
            - opportunity_cost,
            -40.0,
            100.0,
        )

        enriched["utility_breakdown"] = {
            "expected_upside": round(expected_upside, 2),
            "downside_risk": round(downside_risk, 2),
            "concentration_penalty": round(concentration_penalty, 2),
            "regime_penalty": round(regime_penalty, 2),
            "liquidity_slippage_cost": round(liquidity_cost, 2),
            "opportunity_cost": round(opportunity_cost, 2),
            "utility_score": round(utility_score, 2),
        }
        ranked.append(enriched)

    ranked.sort(key=lambda item: item.get("utility_breakdown", {}).get("utility_score", -999), reverse=True)
    for idx, item in enumerate(ranked, start=1):
        item["utility_rank"] = idx

    top = ranked[0] if ranked else {}
    second = ranked[1] if len(ranked) > 1 else {}
    summary = {
        "best_action": top.get("action"),
        "best_label": top.get("label"),
        "best_score": (top.get("utility_breakdown") or {}).get("utility_score"),
        "score_spread": round(
            float((top.get("utility_breakdown") or {}).get("utility_score", 0) or 0)
            - float((second.get("utility_breakdown") or {}).get("utility_score", 0) or 0),
            2,
        ) if second else None,
        "inputs": {
            "thesis_score": round(thesis_score, 1),
            "hypothesis_confidence": round(hypothesis_confidence, 1),
            "crowding_risk": round(crowding_risk, 1),
            "risk_score": round(risk_score, 1),
            "regime_tone": regime_tone,
            "size_cap_pct": round(min(size_cap_pct, suggested_cap) * size_multiplier, 2),
        },
        "methodology": [
            "utility = upside - downside - concentration - regime - liquidity - opportunity_cost",
            "买入/加仓会额外受到 crowding、regime 和建议仓位上限约束",
            "减仓/卖出会把风险释放收益纳入 expected_upside",
        ],
    }
    return ranked, summary
