"""
Proactive Analysis Engine — Palantir-style decision generation.

Scans portfolio + watchlist + market data, generates actionable Decision Cards.
Each decision has 2-3 options with projected portfolio impact.

Trigger: POST /api/insights/{user_id}/scan
"""
import json
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from backend.models import DecisionEvidence, Portfolio, Holding, Watchlist, Insight
from backend.services.market_data import get_stock_price, get_market_data_for_scoring, get_stock_info
from backend.services.claude_service import _get_client
from backend.services.semantic_layer import find_portfolio_correlations, get_correlation_context
from backend.services.decision_case_service import create_case_from_decision
from backend.services.decision_engine import rank_decision_options
from backend.services.digital_twin import get_portfolio_twin_context, get_stock_decision_context
from backend.services.inference_engine import materialize_inference
from backend.services.market_event_service import ingest_market_context_events
from backend.services.regime_engine import build_regime_profile
from backend.services.risk_engine import build_risk_snapshot
from backend.config import settings

# ── Adaptive Thresholds (G3) ─────────────────────────────────────────────────
# Default thresholds; adjusted per-user based on feedback history
_DEFAULT_THRESHOLDS = {
    "concentration_pct": 35,    # Industry concentration warning threshold
    "position_pct": 25,         # Single stock overweight threshold
    "loss_pct": -8,             # Loss position warning threshold
    "buy_score": 70,            # Watchlist buy signal minimum score
}


def _ontology_targets(ontology_ctx: dict, stock: str | None) -> list[str]:
    raw = (ontology_ctx or {}).get(stock, []) if stock else []
    targets: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            relation_type = item.get("relation_type")
            if relation_type in {"industry", "concept", "index", "macro", "peer"} and item.get("target"):
                targets.append(str(item["target"]))
        elif item:
            targets.append(str(item))
    return targets


def _build_decision_evidence(
    decision: dict,
    analyzer_name: str,
    portfolio: dict,
    market_ctx: dict,
    thresholds: dict,
    market_state: dict | None = None,
    ontology_ctx: dict | None = None,
    fundamental_ctx: dict | None = None,
    confidence_breakdown: dict | None = None,
    twin_context: dict | None = None,
    regime_profile: dict | None = None,
    risk_snapshot: dict | None = None,
    sentiment_ctx: dict | None = None,
) -> dict:
    stock = decision.get("related_stock")
    stock_market = market_ctx.get(stock, {}) if stock else {}
    technical = stock_market.get("technical", {}) if isinstance(stock_market, dict) else {}

    evidence = {
        "analyzer": analyzer_name,
        "market_state": {
            "state": (market_state or {}).get("state"),
            "confidence": (market_state or {}).get("confidence"),
        },
        "thresholds": thresholds,
        "technical_snapshot": {
            "rsi": technical.get("rsi"),
            "macd_signal": (technical.get("macd") or {}).get("signal") if isinstance(technical.get("macd"), dict) else None,
            "ma_alignment": (technical.get("ma") or {}).get("alignment") if isinstance(technical.get("ma"), dict) else None,
            "vwap_position": (technical.get("vwap") or {}).get("position") if isinstance(technical.get("vwap"), dict) else None,
            "price_change_pct": stock_market.get("change_pct"),
            "price_percentile": stock_market.get("price_percentile"),
        },
        "ontology_tags": _ontology_targets(ontology_ctx or {}, stock)[:8] if stock else [],
        "fundamental_snapshot": (fundamental_ctx or {}).get(stock, {}) if stock else {},
        "sentiment_snapshot": (sentiment_ctx or {}).get(stock, {}) if stock else {},
        "confidence_breakdown": confidence_breakdown or {},
        "twin_context": twin_context or {},
        "regime_profile": regime_profile or {},
        "risk_snapshot": risk_snapshot or {},
    }

    holdings = portfolio.get("holdings", [])
    if analyzer_name == "concentration_risk" and stock:
        holding = next((h for h in holdings if h.get("code") == stock), None)
        if holding:
            industry = holding.get("industry")
            evidence["observed_metric"] = {
                "industry": industry,
                "industry_weight": round(sum(h.get("weight", 0) for h in holdings if h.get("industry") == industry), 2),
                "stock_weight": holding.get("weight"),
            }
    elif analyzer_name == "position_sizing" and stock:
        holding = next((h for h in holdings if h.get("code") == stock), None)
        if holding:
            evidence["observed_metric"] = {
                "stock_weight": holding.get("weight"),
                "pnl_pct": holding.get("pnl_pct"),
                "cost": holding.get("cost"),
                "price": holding.get("price"),
            }
    elif analyzer_name == "loss_positions" and stock:
        holding = next((h for h in holdings if h.get("code") == stock), None)
        if holding:
            evidence["observed_metric"] = {
                "loss_pct": holding.get("pnl_pct"),
                "cost": holding.get("cost"),
                "price": holding.get("price"),
            }
    elif analyzer_name == "watchlist_opportunities" and stock:
        watch = next((w for w in portfolio.get("watchlist", []) if w.get("code") == stock), None)
        if watch:
            evidence["observed_metric"] = {
                "watch_score": watch.get("score"),
                "watch_signal": watch.get("signal"),
                "watch_title": watch.get("title"),
            }
    elif analyzer_name == "fundamental_risk" and stock:
        fin = ((fundamental_ctx or {}).get(stock, {}) or {}).get("financials", {})
        evidence["observed_metric"] = {
            "debt_ratio": fin.get("debt_ratio"),
            "roe": fin.get("roe"),
        }
    elif analyzer_name == "fund_flow" and stock:
        flow = ((fundamental_ctx or {}).get(stock, {}) or {}).get("fund_flow", {})
        evidence["observed_metric"] = {
            "net_flow_5d": flow.get("net_flow_5d"),
            "trend": flow.get("trend"),
        }
    elif analyzer_name == "correlation_risk":
        evidence["observed_metric"] = {
            "portfolio_correlations": find_portfolio_correlations(holdings),
        }
    elif analyzer_name == "claude_deep":
        evidence["observed_metric"] = {
            "context_holding_count": len(holdings),
            "context_market_keys": list(market_ctx.keys())[:8],
        }

    return {
        "evidence": evidence,
        "impact": {
            "options": [
                {"label": o.get("label"), "impact": o.get("impact"), "action": o.get("action")}
                for o in decision.get("options", [])
            ],
        },
    }


async def _get_adaptive_thresholds(user_id: str, db: AsyncSession) -> dict:
    """Adjust thresholds based on user's decision history (G3 self-adaptation).
    If user consistently ignores a type of warning, raise the threshold slightly.
    If user always acts on warnings, keep thresholds sensitive.
    """
    from backend.models import UserMemory
    result = await db.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    mem = result.scalars().first()
    if not mem or not mem.adopted_decisions:
        return dict(_DEFAULT_THRESHOLDS)

    thresholds = dict(_DEFAULT_THRESHOLDS)
    decisions = mem.adopted_decisions or []

    # Count adoption rates by urgency type
    urgent_decisions = [d for d in decisions if d.get("urgency") == "urgent"]
    warn_decisions = [d for d in decisions if d.get("urgency") == "warn"]

    # If user ignores >70% of warn-level decisions, relax thresholds
    if len(warn_decisions) >= 5:
        dismissed = sum(1 for d in warn_decisions if not d.get("adopted"))
        dismiss_rate = dismissed / len(warn_decisions)
        if dismiss_rate > 0.7:
            thresholds["concentration_pct"] = min(50, thresholds["concentration_pct"] + 5)
            thresholds["position_pct"] = min(35, thresholds["position_pct"] + 5)
            thresholds["loss_pct"] = max(-15, thresholds["loss_pct"] - 3)

    # If user acts on most urgent decisions, keep thresholds sensitive
    if len(urgent_decisions) >= 3:
        acted = sum(1 for d in urgent_decisions if d.get("adopted"))
        if acted / len(urgent_decisions) > 0.8:
            thresholds["loss_pct"] = min(-5, thresholds["loss_pct"] + 2)

    return thresholds


def _is_buy_case(decision: dict) -> bool:
    return any((opt.get("action") in {"buy", "add"}) for opt in (decision.get("options") or []))


def _is_reduce_case(decision: dict) -> bool:
    return any((opt.get("action") in {"reduce", "sell", "stoploss"}) for opt in (decision.get("options") or []))


def _apply_contextual_overrides(
    decision: dict,
    *,
    stock_twin_context: dict | None,
    regime_profile: dict | None,
    risk_snapshot: dict | None,
) -> dict | None:
    stock_twin_context = stock_twin_context or {}
    regime_profile = regime_profile or {}
    risk_snapshot = risk_snapshot or {}

    crowding_risk = float(stock_twin_context.get("crowding_risk", 0) or 0)
    size_cap_pct = float(stock_twin_context.get("size_cap_pct", 10) or 10)
    signal_bias = stock_twin_context.get("signal_bias", "neutral")
    tone = regime_profile.get("tone", "neutral")
    portfolio_risk = float(risk_snapshot.get("risk_score", 0) or 0)

    if _is_buy_case(decision):
        for option in decision.get("options", []):
            if option.get("action") in {"buy", "add"}:
                option["impact"] = f"{option.get('impact', '')}；结合孪生暴露，建议单票上限 {size_cap_pct:.1f}%".strip("；")
        if crowding_risk >= 75 and tone == "defensive":
            return None
        if crowding_risk >= 55 or portfolio_risk >= 65:
            decision["body"] = f"{decision.get('body', '')}\n\n数字孪生显示该标的与现有组合共享暴露较高，新增仓位应缩小并分批执行。".strip()
            if decision.get("urgency") == "opportunity":
                decision["urgency"] = "info"

    if _is_reduce_case(decision) and (crowding_risk >= 60 or tone == "defensive"):
        if decision.get("urgency") == "warn":
            decision["urgency"] = "urgent"
        decision["body"] = f"{decision.get('body', '')}\n\n当前 regime 偏防守，且该标的在组合网络中具有放大风险的倾向，减仓/止损优先级上调。".strip()

    return decision


async def run_proactive_scan(user_id: str, db: AsyncSession, trigger: str = "manual_scan") -> list[dict]:
    """
    Main entry: run all proactive analyzers and generate decision cards.
    Now uses DAG engine for parallel execution and pipeline lineage tracking.
    Returns list of generated insight dicts.
    """
    from backend.services.lineage_service import PipelineTracker
    from backend.services.dag_engine import DAGRunner, DAGNode
    from backend.services.market_state import detect_market_state, get_state_multipliers

    # Start lineage tracking
    tracker = PipelineTracker(db)
    run_id = await tracker.start_run(user_id, trigger)

    try:
        return await _run_scan_with_dag(user_id, db, tracker, trigger)
    except Exception as e:
        await tracker.fail_run(str(e))
        print(f"[proactive] Scan failed: {e}")
        raise
    finally:
        await db.commit()


async def _run_scan_with_dag(user_id: str, db: AsyncSession, tracker, trigger: str) -> list[dict]:
    """Internal scan implementation with DAG and lineage."""
    from backend.services.market_state import detect_market_state, get_state_multipliers
    from backend.services.dag_engine import DAGRunner, DAGNode

    # 0. Clear old non-adopted insights
    step_id = await tracker.start_step("clear_old_insights")
    old_result = await db.execute(
        select(Insight).where(
            Insight.user_id == user_id,
            Insight.is_adopted.is_(None),
        )
    )
    old_items = old_result.scalars().all()
    for old in old_items:
        await db.delete(old)
    await db.flush()
    await tracker.complete_step(step_id, {"cleared": len(old_items)})

    # 1. Load portfolio + watchlist
    step_id = await tracker.start_step("load_portfolio")
    port_result = await db.execute(
        select(Portfolio).where(Portfolio.user_id == user_id)
    )
    portfolio = port_result.scalars().first()
    if not portfolio:
        await tracker.complete_step(step_id, {"status": "no_portfolio"})
        await tracker.complete_run({"decisions": 0, "reason": "no_portfolio"})
        return []

    hold_result = await db.execute(
        select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
    )
    holdings = hold_result.scalars().all()

    watch_result = await db.execute(
        select(Watchlist).where(Watchlist.user_id == user_id)
    )
    watchlist = watch_result.scalars().all()
    await tracker.complete_step(step_id, {"holdings": len(holdings), "watchlist": len(watchlist)})

    # 2. Fetch prices (tracked)
    step_id = await tracker.start_step("fetch_prices")
    for h in holdings:
        price = await get_stock_price(h.stock_code)
        if price and price > 0:
            h.current_price = price
            h.market_value = price * h.shares
            h.pnl_pct = ((price - h.cost_price) / h.cost_price * 100) if h.cost_price > 0 else 0

    total_value = sum(h.market_value for h in holdings) if holdings else 0
    for h in holdings:
        h.weight = (h.market_value / total_value * 100) if total_value > 0 else 0
    await tracker.complete_step(step_id, {"total_value": round(total_value, 0)})

    # Build context dicts
    portfolio_ctx = {
        "total_value": round(total_value, 0),
        "holdings": [
            {
                "code": h.stock_code, "name": h.stock_name or h.stock_code,
                "shares": h.shares, "cost": h.cost_price, "price": h.current_price,
                "value": round(h.market_value, 0), "weight": round(h.weight, 1),
                "pnl_pct": round(h.pnl_pct, 2), "industry": h.industry or "其他",
            }
            for h in holdings
        ],
    }

    watchlist_ctx = [
        {
            "code": w.stock_code, "name": w.stock_name or w.stock_code,
            "score": w.ai_score, "signal": w.signal,
            "title": w.signal_title,
        }
        for w in watchlist
    ]
    portfolio_ctx["watchlist"] = watchlist_ctx

    # 3. Parallel phase: market data + market state + ontology + fundamentals
    # Using DAG engine for parallel execution
    async def _fetch_market_data(ctx):
        market_ctx = {}
        news_ctx = []
        for h in holdings[:5]:
            try:
                data = await get_market_data_for_scoring(h.stock_code)
                if data:
                    market_ctx[h.stock_code] = {
                        "pe": data.get("pe"), "pb": data.get("pb"),
                        "pe_percentile": data.get("pe_percentile"),
                        "change_pct": data.get("change_pct"),
                        "price_percentile": data.get("price_percentile"),
                        "turnover_rate": data.get("turnover_rate"),
                        "technical": {k: v for k, v in data.get("technical", {}).items()
                                      if k in ("rsi", "macd", "ma", "atr", "vwap", "fibonacci")},
                    }
                    for n in data.get("news", [])[:2]:
                        news_ctx.append(f"{h.stock_name or h.stock_code}: {n.get('title', '')}")
            except Exception:
                pass
        return {"market_ctx": market_ctx, "news_ctx": news_ctx}

    async def _fetch_market_state(ctx):
        try:
            state = await detect_market_state()
            return {"market_state": state}
        except Exception as e:
            print(f"[proactive] Market state error: {e}")
            return {"market_state": {"state": "sideways", "confidence": 0}}

    async def _fetch_ontology(ctx):
        try:
            from backend.services.ontology_service import build_ontology
            ontology_ctx = {}
            for h in holdings[:5]:
                relations = await build_ontology(h.stock_code, db)
                if relations:
                    ontology_ctx[h.stock_code] = relations
            return {"ontology_ctx": ontology_ctx}
        except Exception as e:
            print(f"[proactive] Ontology error: {e}")
            return {"ontology_ctx": {}}

    async def _fetch_fundamentals(ctx):
        try:
            from backend.services.fundamental_data import get_fundamental_snapshot
            fund_ctx = {}
            for h in holdings[:3]:  # Top 3 only to avoid slowness
                snapshot = await get_fundamental_snapshot(h.stock_code)
                if snapshot:
                    fund_ctx[h.stock_code] = snapshot
            return {"fundamental_ctx": fund_ctx}
        except Exception as e:
            print(f"[proactive] Fundamental data error: {e}")
            return {"fundamental_ctx": {}}

    async def _fetch_sentiment(ctx):
        try:
            from backend.services.news_sentiment import fetch_and_score, get_sentiment_summary
            sentiment_ctx = {}
            for h in holdings[:5]:
                await fetch_and_score(h.stock_code, db, count=5)
                summary = await get_sentiment_summary(h.stock_code, db, days=7)
                if summary and summary.get("count", 0) > 0:
                    sentiment_ctx[h.stock_code] = {
                        "avg_score": summary["avg_score"],
                        "label": summary["label"],
                        "count": summary["count"],
                    }
            return {"sentiment_ctx": sentiment_ctx}
        except Exception as e:
            print(f"[proactive] Sentiment error: {e}")
            return {"sentiment_ctx": {}}

    dag = DAGRunner([
        DAGNode("market_data", _fetch_market_data),
        DAGNode("market_state", _fetch_market_state),
        DAGNode("ontology", _fetch_ontology),
        DAGNode("fundamentals", _fetch_fundamentals),
        DAGNode("sentiment", _fetch_sentiment),
    ], tracker=tracker)

    dag_result = await dag.run({})
    market_ctx = dag_result.get("market_ctx", {})
    news_ctx = dag_result.get("news_ctx", [])
    market_state = dag_result.get("market_state", {})
    ontology_ctx = dag_result.get("ontology_ctx", {})
    fundamental_ctx = dag_result.get("fundamental_ctx", {})
    sentiment_ctx = dag_result.get("sentiment_ctx", {})
    twin_portfolio_context = await get_portfolio_twin_context(user_id, db, refresh=False)
    regime_profile = await build_regime_profile(
        user_id,
        db,
        holdings=holdings,
        market_state=market_state,
        sentiment_ctx=sentiment_ctx,
        twin_context=twin_portfolio_context,
    )
    risk_snapshot = build_risk_snapshot(
        holdings,
        twin_context=twin_portfolio_context,
        regime_profile=regime_profile,
    )
    event_refs = await ingest_market_context_events(
        user_id,
        db,
        run_id=str(tracker.run_id) if tracker.run_id else None,
        portfolio_ctx=portfolio_ctx,
        market_ctx=market_ctx,
        fundamental_ctx=fundamental_ctx,
        sentiment_ctx=sentiment_ctx,
        ontology_ctx=ontology_ctx,
        market_state=market_state,
        news_ctx=news_ctx,
        twin_context=twin_portfolio_context,
        regime_profile=regime_profile,
        risk_snapshot=risk_snapshot,
    )

    print(f"[proactive] Market state: {market_state.get('state')} "
          f"(conf={market_state.get('confidence')})")

    # 4. Get adaptive thresholds with market state adjustment
    step_id = await tracker.start_step("adaptive_thresholds")
    thresholds = await _get_adaptive_thresholds(user_id, db)

    # Apply market state adjustments
    state_mults = get_state_multipliers(market_state.get("state", "sideways"))
    thresholds["concentration_pct"] += state_mults.get("concentration_tolerance", 0)
    thresholds["loss_pct"] += state_mults.get("loss_tolerance", 0)
    print(f"[proactive] Adjusted thresholds: {thresholds} (state={market_state.get('state')})")
    await tracker.complete_step(step_id, {"thresholds": thresholds})

    # 5. Run all analyzers
    step_id = await tracker.start_step("rule_analyzers")
    decisions = []

    analyzers = [
        _analyze_concentration_risk,
        _analyze_position_sizing,
        _analyze_loss_positions,
        _analyze_watchlist_opportunities,
        _analyze_portfolio_rebalance,
        _analyze_correlation_risk,
        _analyze_fundamental_risk,
        _analyze_fund_flow,
    ]

    for analyzer in analyzers:
        analyzer_name = analyzer.__name__.replace("_analyze_", "")
        try:
            result = await analyzer(portfolio_ctx, watchlist_ctx, market_ctx, holdings, thresholds,
                                    fundamental_ctx=fundamental_ctx, ontology_ctx=ontology_ctx)
            if result:
                items = result if isinstance(result, list) else [result]
                for item in items:
                    item["source_analyzer"] = analyzer_name
                    item["evidence_bundle"] = _build_decision_evidence(
                        item,
                        analyzer_name,
                        portfolio_ctx,
                        market_ctx,
                        thresholds,
                    market_state=market_state,
                    ontology_ctx=ontology_ctx,
                    fundamental_ctx=fundamental_ctx,
                    sentiment_ctx=sentiment_ctx,
                    regime_profile=regime_profile,
                    risk_snapshot=risk_snapshot,
                )
                decisions.extend(items)
        except TypeError:
            # Fallback for analyzers that don't accept new kwargs
            try:
                result = await analyzer(portfolio_ctx, watchlist_ctx, market_ctx, holdings, thresholds)
                if result:
                    items = result if isinstance(result, list) else [result]
                    for item in items:
                        item["source_analyzer"] = analyzer_name
                        item["evidence_bundle"] = _build_decision_evidence(
                            item,
                            analyzer_name,
                            portfolio_ctx,
                            market_ctx,
                            thresholds,
                            market_state=market_state,
                            ontology_ctx=ontology_ctx,
                            fundamental_ctx=fundamental_ctx,
                            sentiment_ctx=sentiment_ctx,
                            regime_profile=regime_profile,
                            risk_snapshot=risk_snapshot,
                        )
                    decisions.extend(items)
            except Exception as e:
                print(f"[proactive] Analyzer {analyzer.__name__} error: {e}")
        except Exception as e:
            print(f"[proactive] Analyzer {analyzer.__name__} error: {e}")

    await tracker.complete_step(step_id, {"rule_decisions": len(decisions)})

    # 6. Claude deep analysis (with enriched context)
    if holdings and settings.anthropic_api_key:
        step_id = await tracker.start_step("claude_deep_analysis")
        try:
            ai_decisions = await _claude_deep_analysis(
                portfolio_ctx, watchlist_ctx, market_ctx, news_ctx,
                market_state=market_state, ontology_ctx=ontology_ctx,
                fundamental_ctx=fundamental_ctx,
            )
            if ai_decisions:
                for d in ai_decisions:
                    d["source_analyzer"] = "claude_deep"
                    d["evidence_bundle"] = _build_decision_evidence(
                        d,
                        "claude_deep",
                        portfolio_ctx,
                        market_ctx,
                        thresholds,
                        market_state=market_state,
                        ontology_ctx=ontology_ctx,
                        fundamental_ctx=fundamental_ctx,
                        sentiment_ctx=sentiment_ctx,
                        regime_profile=regime_profile,
                        risk_snapshot=risk_snapshot,
                    )
                decisions.extend(ai_decisions)
            await tracker.complete_step(step_id, {"ai_decisions": len(ai_decisions) if ai_decisions else 0})
        except Exception as e:
            await tracker.fail_step(step_id, str(e))
            print(f"[proactive] Claude deep analysis error: {e}")

    # 7. Load learned weights
    step_id = await tracker.start_step("quality_feedback")
    from backend.services.quality_feedback import get_learned_weights
    learned_weights = await get_learned_weights(user_id, db)
    await tracker.complete_step(step_id, {
        "signal_w": learned_weights['signal_strength_w'],
        "quality": learned_weights['data_quality'],
    })

    contextual_decisions = []
    stock_twin_context_map: dict[str, dict] = {}
    for decision in decisions:
        stock_code = decision.get("related_stock")
        stock_context = None
        if stock_code:
            stock_context = stock_twin_context_map.get(stock_code)
            if stock_context is None:
                stock_context = await get_stock_decision_context(user_id, stock_code, db, refresh=False)
                stock_twin_context_map[stock_code] = stock_context
        adjusted = _apply_contextual_overrides(
            decision,
            stock_twin_context=stock_context,
            regime_profile=regime_profile,
            risk_snapshot=risk_snapshot,
        )
        if adjusted is None:
            continue
        adjusted["stock_twin_context"] = stock_context or {}
        contextual_decisions.append(adjusted)
    decisions = contextual_decisions

    # 8. Calculate confidence + save
    step_id = await tracker.start_step("save_decisions")
    saved = []
    for d in decisions:
        confidence, confidence_breakdown = _calc_decision_confidence(
            d,
            market_ctx,
            learned_weights=learned_weights,
            include_breakdown=True,
            regime_profile=regime_profile,
            stock_twin_context=d.get("stock_twin_context"),
        )
        d["confidence"] = confidence

        insight = Insight(
            user_id=user_id,
            urgency=d.get("urgency", "info"),
            title=d["title"],
            body=d["body"],
            actions=d.get("options", []),
            related_stock=d.get("related_stock"),
            is_read=False,
            is_adopted=None,
            confidence=confidence,
            source_analyzer=d.get("source_analyzer"),
        )
        db.add(insight)
        await db.flush()

        evidence_bundle = dict(d.get("evidence_bundle") or {})
        evidence_payload = dict(evidence_bundle.get("evidence") or {})
        evidence_payload["confidence_breakdown"] = confidence_breakdown
        evidence_payload["twin_context"] = d.get("stock_twin_context") or {}
        evidence_payload["regime_profile"] = regime_profile
        evidence_payload["risk_snapshot"] = risk_snapshot
        evidence_payload["event_refs"] = event_refs

        hypothesis, atoms, inference_summary = await materialize_inference(
            user_id,
            db,
            run_id=str(tracker.run_id) if tracker.run_id else None,
            decision=d,
            insight_id=str(insight.insight_id),
            event_refs=event_refs,
            regime_profile=regime_profile,
            stock_twin_context=d.get("stock_twin_context") or {},
            risk_snapshot=risk_snapshot,
            evidence_payload=evidence_payload,
        )
        ranked_options, utility_summary = rank_decision_options(
            d,
            hypothesis=inference_summary,
            market_ctx=market_ctx,
            stock_twin_context=d.get("stock_twin_context") or {},
            regime_profile=regime_profile,
            risk_snapshot=risk_snapshot,
        )
        d["options"] = ranked_options
        insight.actions = ranked_options

        case = await create_case_from_decision(
            user_id,
            d,
            insight,
            db,
            source_trigger=trigger,
            twin_snapshot=d.get("stock_twin_context") or twin_portfolio_context,
            risk_snapshot=risk_snapshot,
            regime_snapshot=regime_profile,
            evidence_payload=evidence_payload,
            primary_hypothesis_id=str(hypothesis.hypothesis_id),
            case_archetype=inference_summary.get("archetype"),
            inference_summary=inference_summary,
            utility_summary=utility_summary,
        )
        hypothesis.decision_case_id = str(case.case_id)
        for atom in atoms:
            atom.decision_case_id = str(case.case_id)

        db.add(DecisionEvidence(
            user_id=user_id,
            run_id=tracker.run_id,
            insight_id=str(insight.insight_id),
            decision_case_id=str(case.case_id),
            source_analyzer=d.get("source_analyzer", "unknown"),
            related_stock=d.get("related_stock"),
            title=d.get("title"),
            urgency=d.get("urgency"),
            evidence={
                **evidence_payload,
                "inference_summary": inference_summary,
                "utility_summary": utility_summary,
                "hypothesis_id": str(hypothesis.hypothesis_id),
                "atom_ids": [str(atom.atom_id) for atom in atoms],
            },
            impact=evidence_bundle.get("impact") or {},
        ))
        saved.append(d)

    await tracker.complete_step(step_id, {"saved": len(saved)})
    await tracker.complete_run({"total_decisions": len(saved), "market_state": market_state.get("state")})

    if saved:
        await db.commit()

    return saved


# ── Rule-based Analyzers ─────────────────────────────────────────────────────

async def _analyze_concentration_risk(portfolio, watchlist, market, holdings, thresholds=None) -> list:
    """Detect industry concentration above threshold."""
    if not portfolio["holdings"]:
        return []
    threshold = (thresholds or _DEFAULT_THRESHOLDS).get("concentration_pct", 35)

    industry_weights = {}
    for h in portfolio["holdings"]:
        ind = h["industry"]
        industry_weights[ind] = industry_weights.get(ind, 0) + h["weight"]

    decisions = []
    for ind, weight in industry_weights.items():
        if weight > threshold:
            # Find the largest holding in this industry
            top_stock = max(
                [h for h in portfolio["holdings"] if h["industry"] == ind],
                key=lambda x: x["weight"]
            )
            target_weight = round(weight * 0.6, 0)  # Reduce to 60% of current

            decisions.append({
                "urgency": "warn",
                "title": f"{ind}行业集中度 {weight:.0f}%，超过安全阈值",
                "body": f"你的持仓中{ind}行业占比达 {weight:.0f}%，远超建议的 30% 上限。"
                         f"一旦该行业出现系统性风险，组合将承受过大回撤。"
                         f"建议将{ind}整体仓位降至 {target_weight:.0f}% 以下。",
                "related_stock": top_stock["code"],
                "options": [
                    {
                        "label": f"减仓{top_stock['name']}至 {max(top_stock['weight']-10, 5):.0f}%",
                        "action": "reduce",
                        "target_stock": top_stock["code"],
                        "impact": f"行业集中度降至 {weight - 10:.0f}%，风险评分预计下降 8-12 分",
                        "prompt": f"帮我制定{top_stock['name']}的减仓计划，目标仓位 {max(top_stock['weight']-10, 5):.0f}%",
                    },
                    {
                        "label": "用闲置资金买入其他行业分散",
                        "action": "diversify",
                        "impact": f"不减持现有持仓，通过增配科技/医药等行业稀释集中度",
                        "prompt": f"推荐 2-3 只非{ind}行业的优质股票，用于分散我的持仓风险",
                    },
                    {
                        "label": "暂不调整，设置预警线",
                        "action": "monitor",
                        "impact": f"保持现状，但当{ind}占比超 {weight + 5:.0f}% 时触发紧急预警",
                        "prompt": f"帮我设置{ind}行业集中度预警，阈值 {weight + 5:.0f}%",
                    },
                ],
            })
    return decisions


async def _analyze_position_sizing(portfolio, watchlist, market, holdings, thresholds=None) -> list:
    """Detect single-stock overweight above threshold."""
    threshold = (thresholds or _DEFAULT_THRESHOLDS).get("position_pct", 25)
    decisions = []
    for h in portfolio["holdings"]:
        if h["weight"] > threshold:
            decisions.append({
                "urgency": "warn",
                "title": f"{h['name']}仓位 {h['weight']:.0f}%，单票风险过高",
                "body": f"{h['name']}当前占组合 {h['weight']:.0f}%，"
                         f"盈亏 {h['pnl_pct']:+.1f}%。"
                         f"单一持仓超过 25% 会使组合波动率显著增大，建议控制在 15-20%。",
                "related_stock": h["code"],
                "options": [
                    {
                        "label": f"分批减仓至 20%",
                        "action": "reduce",
                        "target_stock": h["code"],
                        "impact": f"释放约 ¥{h['value'] * (h['weight'] - 20) / h['weight']:,.0f} 资金，降低组合波动 15-20%",
                        "prompt": f"帮我制定{h['name']}分批减仓计划，目标从 {h['weight']:.0f}% 降到 20%",
                    },
                    {
                        "label": f"设置{h['name']}止盈止损",
                        "action": "stoploss",
                        "target_stock": h["code"],
                        "impact": f"保留仓位但锁定风险边界，避免利润回吐或亏损扩大",
                        "prompt": f"帮我为{h['name']}制定止盈止损策略，当前成本 {h['cost']:.2f}",
                    },
                ],
            })
    return decisions


async def _analyze_loss_positions(portfolio, watchlist, market, holdings, thresholds=None) -> list:
    """Detect positions with loss exceeding threshold."""
    threshold = (thresholds or _DEFAULT_THRESHOLDS).get("loss_pct", -8)
    decisions = []
    for h in portfolio["holdings"]:
        if h["pnl_pct"] < threshold:
            decisions.append({
                "urgency": "urgent",
                "title": f"{h['name']}已亏损 {h['pnl_pct']:.1f}%，需要决策",
                "body": f"{h['name']}买入成本 ¥{h['cost']:.2f}，"
                         f"当前价 ¥{h['price']:.2f}，浮亏 {h['pnl_pct']:.1f}%。"
                         f"持续持有可能面临更大回撤，建议评估是否止损。",
                "related_stock": h["code"],
                "options": [
                    {
                        "label": "立即止损，控制回撤",
                        "action": "sell",
                        "target_stock": h["code"],
                        "impact": f"锁定亏损 {h['pnl_pct']:.1f}%（约 ¥{h['value'] * abs(h['pnl_pct']) / 100:,.0f}），释放 ¥{h['value']:,.0f} 资金",
                        "prompt": f"帮我制定{h['name']}的止损方案，是一次性清仓还是分批减持",
                    },
                    {
                        "label": "补仓摊低成本",
                        "action": "add",
                        "target_stock": h["code"],
                        "impact": f"若补仓 {h['weight']:.0f}% 等额资金，成本可降至约 ¥{(h['cost'] + h['price']) / 2:.2f}",
                        "prompt": f"分析{h['name']}是否值得补仓，当前基本面如何",
                    },
                    {
                        "label": "观望，设置更严格止损线",
                        "action": "monitor",
                        "target_stock": h["code"],
                        "impact": f"设定 -15% 强制止损线（¥{h['cost'] * 0.85:.2f}），超过则自动提醒",
                        "prompt": f"帮我为{h['name']}设置 -15% 的止损预警线",
                    },
                ],
            })
    return decisions


async def _analyze_watchlist_opportunities(portfolio, watchlist, market, holdings, thresholds=None) -> list:
    """Detect watchlist stocks with buy signal and high score."""
    min_score = (thresholds or _DEFAULT_THRESHOLDS).get("buy_score", 70)
    decisions = []
    for w in watchlist:
        if w["signal"] == "buy" and w["score"] and w["score"] >= min_score:
            decisions.append({
                "urgency": "opportunity",
                "title": f"{w['name']} AI 评分 {w['score']}，建议买入",
                "body": f"自选股 {w['name']}（{w['code']}）综合评分达到 {w['score']} 分，"
                         f"触发买入信号。{w.get('title', '')}",
                "related_stock": w["code"],
                "options": [
                    {
                        "label": f"小仓位试探（5%）",
                        "action": "buy",
                        "target_stock": w["code"],
                        "impact": f"投入约 ¥{portfolio['total_value'] * 0.05:,.0f}，若上涨 10% 贡献组合 +0.5%",
                        "prompt": f"帮我制定{w['name']}的建仓计划，目标仓位 5%",
                    },
                    {
                        "label": f"标准建仓（10%）",
                        "action": "buy",
                        "target_stock": w["code"],
                        "impact": f"投入约 ¥{portfolio['total_value'] * 0.10:,.0f}，成为组合重要组成",
                        "prompt": f"帮我制定{w['name']}的建仓计划，目标仓位 10%，分几批买入",
                    },
                    {
                        "label": "加入关注，等更好价格",
                        "action": "monitor",
                        "impact": "不操作，设置价格提醒，等回调至支撑位再考虑",
                        "prompt": f"{w['name']}的关键支撑位在哪里，帮我设置买入提醒价",
                    },
                ],
            })
    return decisions


async def _analyze_portfolio_rebalance(portfolio, watchlist, market, holdings, thresholds=None) -> list:
    """Suggest rebalancing if positions drifted significantly from target."""
    if len(portfolio["holdings"]) < 2:
        return []

    # Check if any position has drifted > 10% from equal weight
    n = len(portfolio["holdings"])
    equal_weight = 100 / n
    drifted = [h for h in portfolio["holdings"] if abs(h["weight"] - equal_weight) > 15]

    if not drifted or n > 8:  # Don't suggest equal weight for too many positions
        return []

    high = max(portfolio["holdings"], key=lambda x: x["weight"])
    low = min(portfolio["holdings"], key=lambda x: x["weight"])

    if high["weight"] - low["weight"] < 20:
        return []

    return [{
        "urgency": "info",
        "title": f"持仓失衡：{high['name']} {high['weight']:.0f}% vs {low['name']} {low['weight']:.0f}%",
        "body": f"最大持仓（{high['name']}）与最小持仓（{low['name']}）权重差距达 "
                f"{high['weight'] - low['weight']:.0f} 个百分点。"
                f"可考虑再平衡以分散风险。",
        "related_stock": None,
        "options": [
            {
                "label": "一键再平衡（均等权重）",
                "action": "rebalance",
                "impact": f"每只股票调整至约 {equal_weight:.0f}%，降低单票依赖",
                "prompt": f"帮我制定再平衡方案，目标为各持仓等权重约 {equal_weight:.0f}%",
            },
            {
                "label": "按风险评分调整权重",
                "action": "rebalance_smart",
                "impact": "AI 评分高的股票给更高权重，低评分的减仓",
                "prompt": "根据每只持仓股票的 AI 评分，帮我设计最优权重分配方案",
            },
        ],
    }]


# ── Correlation Risk Analyzer (Semantic Layer) ──────────────────────────────

async def _analyze_correlation_risk(portfolio, watchlist, market, holdings, thresholds=None) -> list:
    """Detect correlated positions using semantic layer."""
    correlations = find_portfolio_correlations(portfolio["holdings"])
    decisions = []
    for c in correlations:
        if c["combined_weight"] > 30:
            decisions.append({
                "urgency": "warn",
                "title": f"{c['sector']}板块持仓相关性过高 ({c['combined_weight']:.0f}%)",
                "body": c["message"],
                "related_stock": None,
                "options": [
                    {
                        "label": f"减持一只{c['sector']}股票",
                        "action": "reduce",
                        "impact": f"降低板块相关性，分散系统性风险",
                        "prompt": f"我持有的{c['sector']}股票有{'、'.join(c['stocks'])}，应该减持哪只？",
                    },
                    {
                        "label": "保持但设置板块止损",
                        "action": "monitor",
                        "impact": f"不调仓，但当{c['sector']}板块整体跌幅超5%时触发预警",
                        "prompt": f"帮我设置{c['sector']}板块的整体止损预警",
                    },
                ],
            })
    return decisions


# ── Fundamental + Fund Flow Analyzers ────────────────────────────────────────

async def _analyze_fundamental_risk(portfolio, watchlist, market, holdings, thresholds=None, **kwargs) -> list:
    """Detect fundamental anomalies: high debt ratio, negative ROE."""
    fundamental_ctx = kwargs.get("fundamental_ctx", {})
    if not fundamental_ctx:
        return []

    decisions = []
    for h in portfolio["holdings"]:
        fund = fundamental_ctx.get(h["code"], {}).get("financials", {})
        if not fund:
            continue

        debt_ratio = fund.get("debt_ratio", 0)
        roe = fund.get("roe", 0)

        if debt_ratio > 70:
            decisions.append({
                "urgency": "warn",
                "title": f"{h['name']}负债率 {debt_ratio:.0f}%，财务风险偏高",
                "body": f"{h['name']}资产负债率达 {debt_ratio:.0f}%，ROE={roe:.1f}%。"
                         f"高负债在加息周期中会加大偿债压力。",
                "related_stock": h["code"],
                "options": [
                    {
                        "label": "减仓降低风险敞口",
                        "action": "reduce",
                        "target_stock": h["code"],
                        "impact": f"降低高负债个股对组合的拖累风险",
                        "prompt": f"分析{h['name']}的财务健康状况，是否应该减持",
                    },
                    {
                        "label": "持续观察财报",
                        "action": "monitor",
                        "target_stock": h["code"],
                        "impact": "关注下季度财报改善情况",
                        "prompt": f"帮我监控{h['name']}的负债变化趋势",
                    },
                ],
            })
    return decisions


async def _analyze_fund_flow(portfolio, watchlist, market, holdings, thresholds=None, **kwargs) -> list:
    """Detect large net fund outflow warning."""
    fundamental_ctx = kwargs.get("fundamental_ctx", {})
    if not fundamental_ctx:
        return []

    decisions = []
    for h in portfolio["holdings"]:
        flow = fundamental_ctx.get(h["code"], {}).get("fund_flow", {})
        if not flow:
            continue

        net_5d = flow.get("net_flow_5d", 0)
        trend = flow.get("trend", "")

        if net_5d < -1 and trend == "outflow":  # 净流出超1亿
            decisions.append({
                "urgency": "warn",
                "title": f"{h['name']}近5日主力净流出 {abs(net_5d):.1f} 亿",
                "body": f"{h['name']}连续多日出现主力资金净流出，"
                         f"5日累计净流出 {abs(net_5d):.1f} 亿元。"
                         f"主力撤退可能预示短期调整风险。",
                "related_stock": h["code"],
                "options": [
                    {
                        "label": "先减仓观望",
                        "action": "reduce",
                        "target_stock": h["code"],
                        "impact": "降低仓位避免跟随主力下跌",
                        "prompt": f"分析{h['name']}的资金流向，主力是否在出货",
                    },
                    {
                        "label": "逢低加仓（逆向）",
                        "action": "add",
                        "target_stock": h["code"],
                        "impact": "主力洗盘后可能反弹，低吸机会",
                        "prompt": f"判断{h['name']}的资金流出是主力洗盘还是出货",
                    },
                    {
                        "label": "设置止损观察",
                        "action": "monitor",
                        "target_stock": h["code"],
                        "impact": "不操作，但设定止损防止亏损扩大",
                        "prompt": f"帮我为{h['name']}设置止损线，考虑资金流出趋势",
                    },
                ],
            })
    return decisions


# ── Confidence Calculation (E4) ──────────────────────────────────────────────

def _calc_decision_confidence(
    decision: dict,
    market_ctx: dict,
    learned_weights: dict | None = None,
    include_breakdown: bool = False,
    regime_profile: dict | None = None,
    stock_twin_context: dict | None = None,
):
    """Calculate confidence score for a decision card.
    Confidence = signal_strength(40%) + indicator_agreement(30%) + urgency_weight(30%)
    Weights are adjusted automatically via the quality feedback loop when learned_weights is provided.
    """
    # Use learned weights from quality feedback loop if available
    if learned_weights:
        signal_w = learned_weights.get("signal_strength_w", 0.40)
        agreement_w = learned_weights.get("indicator_agreement_w", 0.30)
        urgency_w = learned_weights.get("urgency_w", 0.30)
        conf_adj = learned_weights.get("confidence_adjustment", 0)
        analyzer_bias = dict(learned_weights.get("analyzer_bias") or {})
        regime_bias = dict(learned_weights.get("regime_bias") or {})
        twin_bias = dict(learned_weights.get("twin_bias") or {})
    else:
        signal_w, agreement_w, urgency_w = 0.40, 0.30, 0.30
        conf_adj = 0
        analyzer_bias = {}
        regime_bias = {}
        twin_bias = {}

    stock = decision.get("related_stock")
    tech = market_ctx.get(stock, {}).get("technical", {}) if stock else {}

    # 1. Signal strength: How extreme are the indicators?
    signal_score = 50
    if tech:
        rsi = tech.get("rsi", 50) if isinstance(tech.get("rsi"), (int, float)) else 50
        macd_sig = tech.get("macd", {}).get("signal", "neutral") if isinstance(tech.get("macd"), dict) else "neutral"
        if rsi > 75 or rsi < 25:
            signal_score += 20  # Extreme RSI = higher confidence
        elif rsi > 65 or rsi < 35:
            signal_score += 10
        if macd_sig in ("golden_cross", "death_cross"):
            signal_score += 15  # Cross signals are clear
        elif macd_sig in ("bullish", "bearish"):
            signal_score += 5
    signal_score = min(100, signal_score)

    # 2. Multi-indicator agreement (30%): Do indicators point same direction?
    agreement_score = 50
    if tech:
        bullish_count = 0
        bearish_count = 0
        rsi_val = tech.get("rsi", 50) if isinstance(tech.get("rsi"), (int, float)) else 50
        macd_sig = tech.get("macd", {}).get("signal", "neutral") if isinstance(tech.get("macd"), dict) else "neutral"
        ma_align = tech.get("ma", {}).get("alignment", "mixed") if isinstance(tech.get("ma"), dict) else "mixed"
        vwap_pos = tech.get("vwap", {}).get("position", "near") if isinstance(tech.get("vwap"), dict) else "near"

        if ma_align == "bullish": bullish_count += 1
        elif ma_align == "bearish": bearish_count += 1
        if macd_sig in ("golden_cross", "bullish"): bullish_count += 1
        elif macd_sig in ("death_cross", "bearish"): bearish_count += 1
        if rsi_val < 40: bearish_count += 1
        elif rsi_val > 60: bullish_count += 1
        if vwap_pos == "above": bullish_count += 1
        elif vwap_pos == "below": bearish_count += 1

        max_agree = max(bullish_count, bearish_count)
        if max_agree >= 4:
            agreement_score = 95
        elif max_agree >= 3:
            agreement_score = 80
        elif max_agree >= 2:
            agreement_score = 60

    # 3. Urgency weight (30%): Higher urgency = based on clearer signals
    urgency_scores = {"urgent": 85, "warn": 70, "opportunity": 65, "info": 45}
    urgency_score = urgency_scores.get(decision.get("urgency", "info"), 50)

    regime_profile = regime_profile or {}
    stock_twin_context = stock_twin_context or {}
    context_adjustment = 0
    if decision.get("related_stock"):
        crowding_risk = float(stock_twin_context.get("crowding_risk", 0) or 0)
        tone = regime_profile.get("tone", "neutral")
        if _is_buy_case(decision):
            if tone == "defensive":
                context_adjustment -= 6
            if crowding_risk > 60:
                context_adjustment -= 8
        elif _is_reduce_case(decision):
            if tone == "defensive":
                context_adjustment += 6
            if crowding_risk > 60:
                context_adjustment += 4

        analyzer_adjustment = float(analyzer_bias.get(decision.get("source_analyzer"), 0) or 0) * 25
        regime_adjustment = float(regime_bias.get(tone, 0) or 0) * 20
        shared_relations = stock_twin_context.get("shared_relations") or []
        shared_bias = 0.0
        if shared_relations:
            bias_values = [float(twin_bias.get(relation, 0) or 0) for relation in shared_relations[:4]]
            if bias_values:
                shared_bias = sum(bias_values) / len(bias_values) * 18
        context_adjustment += int(round(analyzer_adjustment + regime_adjustment + shared_bias))
    else:
        tone = regime_profile.get("tone", "neutral")
        context_adjustment += int(round(float(regime_bias.get(tone, 0) or 0) * 18))

    confidence = int(signal_score * signal_w + agreement_score * agreement_w + urgency_score * urgency_w)
    confidence = max(10, min(95, confidence + conf_adj))
    confidence = max(10, min(95, confidence + context_adjustment))
    if include_breakdown:
        return confidence, {
            "signal_score": signal_score,
            "agreement_score": agreement_score,
            "urgency_score": urgency_score,
            "context_adjustment": context_adjustment,
            "weights": {
                "signal_strength": signal_w,
                "indicator_agreement": agreement_w,
                "urgency": urgency_w,
                "adjustment": conf_adj,
            },
            "calibration": {
                "analyzer_bias": analyzer_bias.get(decision.get("source_analyzer")),
                "regime_bias": regime_bias.get((regime_profile or {}).get("tone", "neutral")),
                "shared_relation_bias": {
                    relation: twin_bias.get(relation)
                    for relation in (stock_twin_context or {}).get("shared_relations", [])[:4]
                },
            },
        }
    return confidence


# ── Claude Deep Analysis ─────────────────────────────────────────────────────

async def _claude_deep_analysis(
    portfolio: dict, watchlist: list, market: dict, news_ctx: list[str] | None = None,
    market_state: dict | None = None, ontology_ctx: dict | None = None,
    fundamental_ctx: dict | None = None,
) -> list:
    """
    Use Claude to generate high-level strategic decisions
    that rule-based analyzers might miss.
    Now enriched with market state, ontology, and fundamental context.
    """
    # Build news section
    news_section = "\n".join(f"• {n}" for n in news_ctx) if news_ctx else "无近期新闻"

    # Build market state section
    state_section = ""
    if market_state:
        state_label = {"bull": "牛市", "bear": "熊市", "sideways": "震荡市"}.get(
            market_state.get("state", ""), "未知")
        state_section = f"\n【大盘环境】{state_label}（置信度{market_state.get('confidence', 0)}%），" \
                        f"上证MA20={market_state.get('ma20', '--')}，MA60={market_state.get('ma60', '--')}，" \
                        f"波动率={market_state.get('volatility_pct', '--')}%"

    # Build ontology section
    ontology_section = ""
    if ontology_ctx:
        parts = []
        for code, tags in ontology_ctx.items():
            parts.append(f"{code}: {', '.join(tags[:5])}")
        if parts:
            ontology_section = f"\n【股票关联标签】\n" + "\n".join(parts)

    # Build fundamental section
    fund_section = ""
    if fundamental_ctx:
        parts = []
        for code, data in fundamental_ctx.items():
            fin = data.get("financials", {})
            flow = data.get("fund_flow", {})
            if fin or flow:
                info = []
                if fin.get("roe"):
                    info.append(f"ROE={fin['roe']:.1f}%")
                if fin.get("debt_ratio"):
                    info.append(f"负债率={fin['debt_ratio']:.0f}%")
                if flow.get("net_flow_5d"):
                    info.append(f"5日净流{'入' if flow['net_flow_5d'] > 0 else '出'}{abs(flow['net_flow_5d']):.1f}亿")
                if info:
                    parts.append(f"{code}: {', '.join(info)}")
        if parts:
            fund_section = f"\n【基本面快照】\n" + "\n".join(parts)

    prompt = f"""你是一个综合主动决策分析系统。结合技术面、基本面、资金面和市场环境，生成 1-2 个关键决策卡片。

【当前持仓】
{json.dumps(portfolio, ensure_ascii=False)}

【自选股观察】
{json.dumps(watchlist, ensure_ascii=False)}

【市场技术数据】
{json.dumps(market, ensure_ascii=False)}

【近期新闻事件】
{news_section}{state_section}{ontology_section}{fund_section}

【要求】
- 找出最紧迫的 1-2 个需要用户决策的问题
- 不要重复以下已有分析：行业集中度、单票超重、亏损止损、自选股买入机会、资金流出预警、负债率预警
- 仅分析上述持仓和自选股中的股票，不要引入任何其他股票代码
- 综合考虑技术面（均线、RSI、MACD、ATR、VWAP、Fibonacci等）、大盘环境、资金流向
- 如果是熊市环境，给出更保守的建议；牛市环境可适当积极
- 每个决策给出 2-3 个具体可执行的选项

输出 JSON 数组（只输出 JSON）：
[
  {{
    "urgency": "urgent/warn/opportunity/info",
    "title": "决策标题（25字以内，含具体数值）",
    "body": "分析内容（80字以内，引用具体指标）",
    "related_stock": "相关股票代码或null",
    "options": [
      {{
        "label": "选项按钮文字（15字以内）",
        "action": "操作类型(reduce/add/sell/buy/hedge/monitor)",
        "impact": "预估影响（30字以内，含具体数字）",
        "prompt": "用户选择后跳转到AI助手的提问内容"
      }}
    ]
  }}
]"""

    response = await _get_client().messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=1000,
        messages=[{"role": "user", "content": prompt}],
    )
    from backend.services.claude_service import _strip_code_block
    raw = _strip_code_block(response.content[0].text)
    result = json.loads(raw)
    return result if isinstance(result, list) else [result]
