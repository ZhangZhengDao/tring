"""Inference engine that turns detector evidence atoms into a thesis."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import EvidenceAtom, Hypothesis


def _decision_actions(decision: dict[str, Any]) -> set[str]:
    return {str(opt.get("action") or "").lower() for opt in (decision.get("options") or [])}


def _decision_direction(decision: dict[str, Any]) -> str:
    actions = _decision_actions(decision)
    if actions & {"buy", "add"}:
        return "bullish"
    if actions & {"sell", "reduce", "stoploss", "hedge"}:
        return "bearish"
    if actions & {"rebalance", "rebalance_smart", "diversify"}:
        return "neutral"
    return "neutral"


def _classify_atom_for_decision(atom_direction: str | None, decision_direction: str, atom_type: str) -> str:
    if atom_type == "contradiction":
        return "contradictory"
    if atom_direction in {None, "", "neutral"}:
        return "context"
    if decision_direction == "neutral":
        return "supporting" if atom_direction in {"risk_on", "risk_off"} else "context"
    if decision_direction == "bullish":
        return "supporting" if atom_direction in {"bullish", "risk_on"} else "contradictory"
    return "supporting" if atom_direction in {"bearish", "risk_off"} else "contradictory"


def _infer_archetype(decision: dict[str, Any]) -> str:
    analyzer = str(decision.get("source_analyzer") or "")
    actions = _decision_actions(decision)
    if analyzer == "watchlist_opportunities" or actions & {"buy"}:
        return "breakout_entry"
    if analyzer in {"loss_positions", "concentration_risk", "position_sizing"} or actions & {"sell", "reduce", "stoploss"}:
        return "risk_reduction"
    if analyzer in {"fundamental_risk", "fund_flow"}:
        return "quality_rotation"
    if actions & {"rebalance", "rebalance_smart", "diversify"}:
        return "portfolio_rebalance"
    if analyzer == "claude_deep":
        return "strategic_thesis"
    return "general"


def _infer_horizon(decision: dict[str, Any], regime_profile: dict[str, Any] | None = None) -> str:
    regime_profile = regime_profile or {}
    analyzer = str(decision.get("source_analyzer") or "")
    urgency = str(decision.get("urgency") or "info")
    tone = regime_profile.get("tone", "neutral")
    if analyzer in {"loss_positions", "fund_flow"} or urgency == "urgent":
        return "short"
    if analyzer in {"fundamental_risk", "claude_deep"}:
        return "medium"
    if tone == "offensive":
        return "swing"
    return "medium"


def _statement_from_payload(label: str, payload: dict[str, Any] | None) -> str | None:
    payload = payload or {}
    if not payload:
        return None
    parts = [f"{key}={value}" for key, value in payload.items() if value not in (None, "", [], {})]
    if not parts:
        return None
    return f"{label}: " + " / ".join(parts[:4])


def _event_id_for(event_refs: dict[str, dict[str, str]] | None, stock_code: str | None, event_type: str) -> str | None:
    if not event_refs:
        return None
    if stock_code:
        event_id = (event_refs.get(f"stock:{stock_code}") or {}).get(event_type)
        if event_id:
            return event_id
    return (event_refs.get("portfolio:global") or {}).get(event_type)


async def materialize_inference(
    user_id: str,
    db: AsyncSession,
    *,
    run_id: str | None,
    decision: dict[str, Any],
    insight_id: str,
    event_refs: dict[str, dict[str, str]] | None = None,
    regime_profile: dict[str, Any] | None = None,
    stock_twin_context: dict[str, Any] | None = None,
    risk_snapshot: dict[str, Any] | None = None,
    evidence_payload: dict[str, Any] | None = None,
) -> tuple[Hypothesis, list[EvidenceAtom], dict[str, Any]]:
    evidence_payload = evidence_payload or {}
    regime_profile = regime_profile or {}
    stock_twin_context = stock_twin_context or {}
    risk_snapshot = risk_snapshot or {}
    stock_code = decision.get("related_stock")
    detector = decision.get("source_analyzer") or "unknown"
    decision_direction = _decision_direction(decision)
    archetype = _infer_archetype(decision)
    horizon = _infer_horizon(decision, regime_profile)

    atom_specs: list[dict[str, Any]] = [{
        "detector_name": detector,
        "atom_type": "signal",
        "direction": decision_direction,
        "statement": decision.get("title") or decision.get("body") or "检测到一个交易信号",
        "strength": max(0.35, min(0.95, float(decision.get("confidence", 60) or 60) / 100)),
        "confidence": max(0.45, min(0.95, float(decision.get("confidence", 60) or 60) / 100)),
        "payload": {
            "urgency": decision.get("urgency"),
            "options": [
                {"label": opt.get("label"), "action": opt.get("action")}
                for opt in (decision.get("options") or [])
            ],
        },
        "event_id": _event_id_for(event_refs, stock_code, "price_snapshot"),
    }]

    observed_metric = evidence_payload.get("observed_metric") or {}
    observed_statement = _statement_from_payload("观测指标", observed_metric)
    if observed_statement:
        atom_specs.append({
            "detector_name": detector,
            "atom_type": "signal",
            "direction": decision_direction,
            "statement": observed_statement,
            "strength": 0.62,
            "confidence": 0.78,
            "payload": observed_metric,
            "event_id": _event_id_for(event_refs, stock_code, "fundamental_snapshot") or _event_id_for(event_refs, stock_code, "price_snapshot"),
        })

    market_state = evidence_payload.get("market_state") or {}
    if market_state.get("state"):
        state = str(market_state.get("state"))
        atom_direction = "risk_on" if state == "bull" else "risk_off" if state == "bear" else "neutral"
        atom_specs.append({
            "detector_name": "market_state",
            "atom_type": "context",
            "direction": atom_direction,
            "statement": f"市场状态为 {state}，置信度 {market_state.get('confidence', 0)}",
            "strength": 0.48,
            "confidence": max(0.45, min(0.92, float(market_state.get("confidence", 0) or 0) / 100)),
            "payload": market_state,
            "event_id": (event_refs.get("market:current") or {}).get("market_state_snapshot") if event_refs else None,
        })

    technical_snapshot = evidence_payload.get("technical_snapshot") or {}
    technical_statement = _statement_from_payload("技术面", technical_snapshot)
    if technical_statement:
        tech_direction = decision_direction
        rsi = technical_snapshot.get("rsi")
        if isinstance(rsi, (int, float)):
            if decision_direction == "bullish" and rsi >= 72:
                tech_direction = "bearish"
            elif decision_direction == "bearish" and rsi <= 28:
                tech_direction = "bullish"
        atom_specs.append({
            "detector_name": "technical_model",
            "atom_type": "signal",
            "direction": tech_direction,
            "statement": technical_statement,
            "strength": 0.58,
            "confidence": 0.74,
            "payload": technical_snapshot,
            "event_id": _event_id_for(event_refs, stock_code, "price_snapshot"),
        })

    fundamental_snapshot = evidence_payload.get("fundamental_snapshot") or {}
    if fundamental_snapshot:
        financials = fundamental_snapshot.get("financials") or {}
        flow = fundamental_snapshot.get("fund_flow") or {}
        debt_ratio = float(financials.get("debt_ratio", 0) or 0)
        roe = float(financials.get("roe", 0) or 0)
        net_flow = float(flow.get("net_flow_5d", 0) or 0)
        direction = "neutral"
        if debt_ratio >= 65 or net_flow <= -1:
            direction = "bearish"
        elif roe >= 10 or net_flow >= 1:
            direction = "bullish"
        atom_specs.append({
            "detector_name": "fundamental_model",
            "atom_type": "signal",
            "direction": direction,
            "statement": _statement_from_payload("基本面/资金流", {"roe": roe, "debt_ratio": debt_ratio, "net_flow_5d": net_flow}) or "基本面快照",
            "strength": 0.6,
            "confidence": 0.72,
            "payload": fundamental_snapshot,
            "event_id": _event_id_for(event_refs, stock_code, "fundamental_snapshot"),
        })

    sentiment_snapshot = evidence_payload.get("sentiment_snapshot") or {}
    if sentiment_snapshot:
        avg_score = float(sentiment_snapshot.get("avg_score", 0) or 0)
        direction = "bullish" if avg_score > 0.12 else "bearish" if avg_score < -0.12 else "neutral"
        atom_specs.append({
            "detector_name": "sentiment_model",
            "atom_type": "context",
            "direction": direction,
            "statement": f"新闻情绪 {sentiment_snapshot.get('label', 'neutral')}，均值 {avg_score:+.2f}",
            "strength": min(0.7, 0.45 + abs(avg_score)),
            "confidence": 0.66,
            "payload": sentiment_snapshot,
            "event_id": _event_id_for(event_refs, stock_code, "sentiment_summary"),
        })

    if stock_twin_context:
        crowding_risk = float(stock_twin_context.get("crowding_risk", 0) or 0)
        criticality = float(stock_twin_context.get("criticality_score", 0) or 0)
        direction = "bearish" if crowding_risk >= 55 else "bullish" if stock_twin_context.get("signal_bias") == "offensive" else "neutral"
        atom_specs.append({
            "detector_name": "digital_twin",
            "atom_type": "context",
            "direction": direction,
            "statement": f"孪生上下文: crowding={crowding_risk:.1f}, criticality={criticality:.1f}",
            "strength": min(0.78, 0.42 + crowding_risk / 200),
            "confidence": 0.81,
            "payload": {
                "crowding_risk": crowding_risk,
                "criticality_score": criticality,
                "shared_relations": stock_twin_context.get("shared_relations") or [],
                "macro_tailwinds": stock_twin_context.get("macro_tailwinds") or [],
                "macro_headwinds": stock_twin_context.get("macro_headwinds") or [],
            },
            "event_id": _event_id_for(event_refs, stock_code, "ontology_snapshot"),
        })

    if risk_snapshot:
        atom_specs.append({
            "detector_name": "risk_engine",
            "atom_type": "context",
            "direction": "bearish" if float(risk_snapshot.get("risk_score", 0) or 0) >= 60 else "neutral",
            "statement": f"组合风险分 {risk_snapshot.get('risk_score', 0)}，建议单票上限 {risk_snapshot.get('suggested_position_cap', 0)}%",
            "strength": min(0.8, 0.4 + float(risk_snapshot.get("risk_score", 0) or 0) / 200),
            "confidence": 0.79,
            "payload": {
                "risk_score": risk_snapshot.get("risk_score"),
                "warnings": (risk_snapshot.get("warnings") or [])[:4],
                "suggested_position_cap": risk_snapshot.get("suggested_position_cap"),
            },
            "event_id": (event_refs.get(f"portfolio:{user_id}") or {}).get("portfolio_risk_snapshot") if event_refs else None,
        })

    atoms: list[EvidenceAtom] = []
    supporting: list[dict[str, Any]] = []
    contradictory: list[dict[str, Any]] = []
    net_strength = 0.0

    for spec in atom_specs:
        classification = _classify_atom_for_decision(spec.get("direction"), decision_direction, spec.get("atom_type", "context"))
        payload = dict(spec.get("payload") or {})
        payload["classification"] = classification
        atom = EvidenceAtom(
            user_id=user_id,
            run_id=run_id,
            event_id=spec.get("event_id"),
            insight_id=insight_id,
            detector_name=spec["detector_name"],
            stock_code=stock_code,
            atom_type=spec["atom_type"],
            direction=spec.get("direction"),
            statement=spec["statement"],
            strength=round(float(spec.get("strength", 0.5) or 0.5), 3),
            confidence=round(float(spec.get("confidence", 0.7) or 0.7), 3),
            payload=payload,
        )
        db.add(atom)
        atoms.append(atom)

        atom_summary = {
            "detector": atom.detector_name,
            "statement": atom.statement,
            "strength": atom.strength,
            "confidence": atom.confidence,
            "classification": classification,
        }
        signed_strength = atom.strength * atom.confidence
        if classification == "supporting":
            supporting.append(atom_summary)
            net_strength += signed_strength
        elif classification == "contradictory":
            contradictory.append(atom_summary)
            net_strength -= signed_strength

    await db.flush()

    base_score = float(decision.get("confidence", 55) or 55) / 100
    thesis_score = min(0.96, max(0.08, base_score + net_strength * 0.22))
    confidence = min(0.97, max(0.35, 0.45 + abs(net_strength) * 0.18 + len(atoms) * 0.03))

    invalidation_conditions = []
    if decision_direction == "bullish":
        invalidation_conditions.extend([
            "市场 tone 转为 defensive 且新闻情绪持续转负",
            "共享暴露继续上升并超过建议仓位上限",
        ])
    elif decision_direction == "bearish":
        invalidation_conditions.extend([
            "基本面/资金流快速修复，负面证据消失",
            "市场转强且同类风险信号明显缓和",
        ])
    else:
        invalidation_conditions.extend([
            "关键证据方向性明显收敛，继续观察价值下降",
            "组合风险结构发生变化，需要重新评估优先级",
        ])

    hypothesis_text = (
        decision.get("body")
        or decision.get("title")
        or f"{stock_code or '组合'} 出现新的 {archetype} 交易假设"
    )
    hypothesis = Hypothesis(
        user_id=user_id,
        run_id=run_id,
        primary_stock_code=stock_code,
        hypothesis_type=decision.get("urgency", "thesis"),
        archetype=archetype,
        thesis=hypothesis_text,
        thesis_score=round(thesis_score, 3),
        confidence=round(confidence, 3),
        supporting_evidence=supporting[:6],
        contradictory_evidence=contradictory[:6],
        invalidation_conditions=invalidation_conditions[:4],
        recommended_horizon=horizon,
        payload={
            "decision_direction": decision_direction,
            "detector": detector,
            "atom_count": len(atoms),
            "regime_tone": regime_profile.get("tone"),
            "crowding_risk": stock_twin_context.get("crowding_risk"),
            "risk_score": risk_snapshot.get("risk_score"),
        },
    )
    db.add(hypothesis)
    await db.flush()

    summary = {
        "hypothesis_id": str(hypothesis.hypothesis_id),
        "archetype": archetype,
        "thesis": hypothesis.thesis,
        "thesis_score": round(thesis_score * 100, 1),
        "confidence": round(confidence * 100, 1),
        "recommended_horizon": horizon,
        "supporting_evidence": supporting[:4],
        "contradictory_evidence": contradictory[:4],
        "invalidation_conditions": invalidation_conditions[:4],
        "atom_ids": [str(atom.atom_id) for atom in atoms],
    }
    return hypothesis, atoms, summary
