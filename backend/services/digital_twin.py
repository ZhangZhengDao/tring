"""Persisted user-level digital twin graph built from portfolio state and ontology."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import (
    DecisionCase,
    DecisionTask,
    Holding,
    Insight,
    Portfolio,
    TwinEdge,
    TwinNode,
    Watchlist,
)
from backend.services.market_state import detect_market_state
from backend.services.ontology_service import build_ontology


def _portfolio_key(portfolio_id: str) -> str:
    return f"portfolio:{portfolio_id}"


def _stock_key(stock_code: str) -> str:
    return f"stock:{stock_code}"


def _task_key(task_id: str) -> str:
    return f"task:{task_id}"


def _insight_key(insight_id: str) -> str:
    return f"insight:{insight_id}"


def _market_key() -> str:
    return "market:current"


def _case_key(case_id: str) -> str:
    return f"case:{case_id}"


def _relation_key(entity_type: str, target: str) -> str:
    return f"{entity_type}:{target}"


def _merge_tags(existing: list[str], new_tags: list[str]) -> list[str]:
    merged = list(existing or [])
    for tag in new_tags or []:
        if tag and tag not in merged:
            merged.append(tag)
    return merged


def _merge_provenance(existing: dict[str, Any] | None, new_data: dict[str, Any] | None) -> dict[str, Any]:
    existing = dict(existing or {})
    new_data = dict(new_data or {})
    existing_sources = list(existing.get("sources") or [])
    new_sources = list(new_data.get("sources") or [])
    merged_sources = list(dict.fromkeys(existing_sources + new_sources))
    merged = {**existing, **new_data}
    if merged_sources:
        merged["sources"] = merged_sources
    return merged


def _normalize_dt(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _upsert_node(
    nodes: dict[str, dict[str, Any]],
    *,
    entity_key: str,
    entity_type: str,
    name: str,
    status: str = "active",
    tags: list[str] | None = None,
    state: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
    as_of: datetime | None = None,
    valid_until: datetime | None = None,
    provenance: dict[str, Any] | None = None,
    confidence: float | None = None,
) -> dict[str, Any]:
    as_of = _normalize_dt(as_of)
    valid_until = _normalize_dt(valid_until)
    node = nodes.get(entity_key)
    if not node:
        node = {
            "entity_key": entity_key,
            "entity_type": entity_type,
            "name": name,
            "status": status,
            "tags": list(tags or []),
            "state": dict(state or {}),
            "metrics": dict(metrics or {}),
            "as_of": as_of,
            "valid_until": valid_until,
            "provenance": dict(provenance or {}),
            "confidence": round(float(confidence if confidence is not None else 0.8), 3),
        }
        nodes[entity_key] = node
        return node

    node["name"] = node.get("name") or name
    if status and (node.get("status") in (None, "active") or status != "active"):
        node["status"] = status
    node["tags"] = _merge_tags(node.get("tags", []), tags or [])
    node["state"] = {**(node.get("state") or {}), **(state or {})}
    node["metrics"] = {**(node.get("metrics") or {}), **(metrics or {})}
    current_as_of = _normalize_dt(node.get("as_of"))
    current_valid_until = _normalize_dt(node.get("valid_until"))
    if as_of and (current_as_of is None or as_of > current_as_of):
        node["as_of"] = as_of
    if valid_until and (current_valid_until is None or valid_until > current_valid_until):
        node["valid_until"] = valid_until
    node["provenance"] = _merge_provenance(node.get("provenance"), provenance)
    if confidence is not None:
        node["confidence"] = round(max(float(node.get("confidence", 0) or 0), float(confidence or 0)), 3)
    return node


def _upsert_edge(
    edges: dict[tuple[str, str, str], dict[str, Any]],
    *,
    source_key: str,
    target_key: str,
    relation_type: str,
    weight: float = 1.0,
    metadata: dict[str, Any] | None = None,
    as_of: datetime | None = None,
    valid_until: datetime | None = None,
    provenance: dict[str, Any] | None = None,
    confidence: float | None = None,
) -> dict[str, Any]:
    as_of = _normalize_dt(as_of)
    valid_until = _normalize_dt(valid_until)
    edge_key = (source_key, target_key, relation_type)
    edge = edges.get(edge_key)
    if not edge:
        edge = {
            "source_key": source_key,
            "target_key": target_key,
            "relation_type": relation_type,
            "weight": round(float(weight or 0), 4),
            "metadata": dict(metadata or {}),
            "as_of": as_of,
            "valid_until": valid_until,
            "provenance": dict(provenance or {}),
            "confidence": round(float(confidence if confidence is not None else 0.75), 3),
        }
        edges[edge_key] = edge
        return edge

    edge["weight"] = round(max(edge.get("weight", 0), float(weight or 0)), 4)
    edge["metadata"] = {**(edge.get("metadata") or {}), **(metadata or {})}
    current_as_of = _normalize_dt(edge.get("as_of"))
    current_valid_until = _normalize_dt(edge.get("valid_until"))
    if as_of and (current_as_of is None or as_of > current_as_of):
        edge["as_of"] = as_of
    if valid_until and (current_valid_until is None or valid_until > current_valid_until):
        edge["valid_until"] = valid_until
    edge["provenance"] = _merge_provenance(edge.get("provenance"), provenance)
    if confidence is not None:
        edge["confidence"] = round(max(float(edge.get("confidence", 0) or 0), float(confidence or 0)), 3)
    return edge


def _relation_node_spec(relation: dict[str, Any]) -> tuple[str, str, str]:
    relation_type = relation.get("relation_type")
    target = relation.get("target") or "unknown"
    if relation_type == "industry":
        return _relation_key("sector", target), "sector", target
    if relation_type == "concept":
        return _relation_key("theme", target), "theme", target
    if relation_type == "index":
        return _relation_key("index", target), "index", target
    if relation_type == "macro":
        return _relation_key("macro", target), "macro", target
    if relation_type == "peer":
        return _stock_key(target), "stock", target
    return _relation_key("entity", target), "entity", target


def _serialize_node(node: TwinNode) -> dict[str, Any]:
    return {
        "entity_key": node.entity_key,
        "entity_type": node.entity_type,
        "name": node.name,
        "status": node.status,
        "tags": node.tags or [],
        "state": node.state or {},
        "metrics": node.metrics or {},
        "as_of": node.as_of.isoformat() if node.as_of else None,
        "valid_until": node.valid_until.isoformat() if node.valid_until else None,
        "provenance": node.provenance or {},
        "confidence": node.confidence,
        "updated_at": node.updated_at.isoformat() if node.updated_at else None,
    }


def _serialize_edge(edge: TwinEdge) -> dict[str, Any]:
    return {
        "source_key": edge.source_key,
        "target_key": edge.target_key,
        "relation_type": edge.relation_type,
        "weight": edge.weight,
        "metadata": edge.edge_metadata or {},
        "as_of": edge.as_of.isoformat() if edge.as_of else None,
        "valid_until": edge.valid_until.isoformat() if edge.valid_until else None,
        "provenance": edge.provenance or {},
        "confidence": edge.confidence,
        "updated_at": edge.updated_at.isoformat() if edge.updated_at else None,
    }


def _summarize_graph(nodes: list[dict[str, Any]], edges: list[dict[str, Any]], market_state: dict[str, Any] | None = None) -> dict[str, Any]:
    counts = Counter(node["entity_type"] for node in nodes)
    stock_nodes = [node for node in nodes if node["entity_type"] == "stock"]
    task_nodes = [node for node in nodes if node["entity_type"] == "task"]
    insight_nodes = [node for node in nodes if node["entity_type"] == "insight"]

    focus_stocks = []
    for node in stock_nodes:
        metrics = node.get("metrics") or {}
        portfolio_weight = float(metrics.get("portfolio_weight") or 0)
        pending_tasks = int(metrics.get("pending_tasks") or 0)
        triggered_tasks = int(metrics.get("triggered_tasks") or 0)
        insight_count = int(metrics.get("insight_count") or 0)
        watchlisted = bool(metrics.get("watchlisted"))
        score = (
            portfolio_weight * 1.35
            + pending_tasks * 14
            + triggered_tasks * 18
            + insight_count * 8
            + (10 if watchlisted else 0)
        )
        focus_stocks.append({
            "entity_key": node["entity_key"],
            "stock_code": str(node["entity_key"]).split(":", 1)[-1],
            "stock_name": node["name"],
            "focus_score": round(score, 1),
            "portfolio_weight": round(portfolio_weight, 2),
            "pending_tasks": pending_tasks,
            "triggered_tasks": triggered_tasks,
            "insight_count": insight_count,
            "watchlisted": watchlisted,
        })
    focus_stocks.sort(key=lambda item: item["focus_score"], reverse=True)

    return {
        "node_count": len(nodes),
        "edge_count": len(edges),
        "entity_breakdown": dict(counts),
        "held_stocks": sum(1 for node in stock_nodes if (node.get("metrics") or {}).get("portfolio_weight", 0) > 0),
        "watched_stocks": sum(1 for node in stock_nodes if (node.get("metrics") or {}).get("watchlisted")),
        "active_tasks": sum(1 for node in task_nodes if node.get("status") in {"pending", "triggered"}),
        "open_insights": sum(1 for node in insight_nodes if node.get("status") in {"open", "adopted"}),
        "market_state": market_state,
        "focus_stocks": focus_stocks[:6],
    }


async def _load_graph(user_id: str, db: AsyncSession) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    node_result = await db.execute(
        select(TwinNode).where(TwinNode.user_id == user_id).order_by(TwinNode.entity_type, TwinNode.name)
    )
    edge_result = await db.execute(
        select(TwinEdge).where(TwinEdge.user_id == user_id).order_by(TwinEdge.relation_type, TwinEdge.source_key)
    )
    nodes = [_serialize_node(node) for node in node_result.scalars().all()]
    edges = [_serialize_edge(edge) for edge in edge_result.scalars().all()]
    return nodes, edges


async def build_user_twin(
    user_id: str,
    db: AsyncSession,
    *,
    refresh_ontology: bool = False,
) -> dict[str, Any]:
    portfolio_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
    portfolio = portfolio_result.scalars().first()

    holdings: list[Holding] = []
    if portfolio:
        holding_result = await db.execute(
            select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
        )
        holdings = holding_result.scalars().all()

    watch_result = await db.execute(
        select(Watchlist).where(Watchlist.user_id == user_id).order_by(Watchlist.created_at.desc())
    )
    watchlist = watch_result.scalars().all()

    task_result = await db.execute(
        select(DecisionTask).where(DecisionTask.user_id == user_id).order_by(DecisionTask.created_at.desc())
    )
    tasks = task_result.scalars().all()

    case_result = await db.execute(
        select(DecisionCase).where(DecisionCase.user_id == user_id).order_by(DecisionCase.updated_at.desc()).limit(30)
    )
    cases = case_result.scalars().all()

    insight_result = await db.execute(
        select(Insight).where(Insight.user_id == user_id).order_by(Insight.triggered_at.desc()).limit(40)
    )
    insights = insight_result.scalars().all()

    market_state = await detect_market_state()
    as_of = datetime.now(timezone.utc)
    default_valid_until = as_of + timedelta(days=1)

    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[tuple[str, str, str], dict[str, Any]] = {}

    portfolio_key = _portfolio_key(str(portfolio.portfolio_id) if portfolio else user_id)
    _upsert_node(
        nodes,
        entity_key=portfolio_key,
        entity_type="portfolio",
        name=portfolio.name if portfolio else "我的组合",
        metrics={
            "total_value": round(float(portfolio.total_value or 0), 2) if portfolio else 0,
            "risk_score": int(portfolio.risk_score or 0) if portfolio else 0,
            "health_score": int(portfolio.health_score or 0) if portfolio else 0,
            "holding_count": len(holdings),
            "watch_count": len(watchlist),
        },
        as_of=as_of,
        valid_until=default_valid_until,
        provenance={"sources": ["portfolio"], "entity": "portfolio"},
        confidence=0.94,
    )

    market_key = _market_key()
    _upsert_node(
        nodes,
        entity_key=market_key,
        entity_type="market",
        name="当前市场状态",
        status=market_state.get("state", "sideways"),
        tags=[market_state.get("state", "sideways")],
        state=market_state,
        metrics={"confidence": market_state.get("confidence", 0)},
        as_of=as_of,
        valid_until=as_of + timedelta(hours=6),
        provenance={"sources": ["market_state"], "entity": "market"},
        confidence=max(0.45, min(0.95, float(market_state.get("confidence", 0) or 0) / 100)),
    )
    _upsert_edge(
        edges,
        source_key=market_key,
        target_key=portfolio_key,
        relation_type="context_for",
        weight=(market_state.get("confidence", 0) or 0) / 100,
        metadata={"state": market_state.get("state")},
        as_of=as_of,
        valid_until=as_of + timedelta(hours=6),
        provenance={"sources": ["market_state"]},
        confidence=max(0.45, min(0.95, float(market_state.get("confidence", 0) or 0) / 100)),
    )

    stock_codes: set[str] = set()

    for holding in holdings:
        stock_key = _stock_key(holding.stock_code)
        stock_codes.add(holding.stock_code)
        _upsert_node(
            nodes,
            entity_key=stock_key,
            entity_type="stock",
            name=holding.stock_name or holding.stock_code,
            tags=_merge_tags([holding.industry] if holding.industry else [], ["held"]),
            state={
                "stock_code": holding.stock_code,
                "stock_name": holding.stock_name,
                "current_price": holding.current_price,
                "cost_price": holding.cost_price,
                "pnl_pct": holding.pnl_pct,
                "ai_signal": holding.ai_signal,
            },
            metrics={
                "portfolio_weight": round(float(holding.weight or 0), 2),
                "shares": int(holding.shares or 0),
                "market_value": round(float(holding.market_value or 0), 2),
                "watchlisted": False,
                "pending_tasks": 0,
                "triggered_tasks": 0,
                "insight_count": 0,
            },
            as_of=as_of,
            valid_until=default_valid_until,
            provenance={"sources": ["holding"], "entity": "stock"},
            confidence=0.93,
        )
        _upsert_edge(
            edges,
            source_key=portfolio_key,
            target_key=stock_key,
            relation_type="holds",
            weight=float(holding.weight or 0),
            metadata={
                "shares": int(holding.shares or 0),
                "market_value": round(float(holding.market_value or 0), 2),
                "pnl_pct": round(float(holding.pnl_pct or 0), 2),
            },
            as_of=as_of,
            valid_until=default_valid_until,
            provenance={"sources": ["holding"]},
            confidence=0.93,
        )

    for watch in watchlist:
        stock_key = _stock_key(watch.stock_code)
        stock_codes.add(watch.stock_code)
        existing_metrics = (nodes.get(stock_key) or {}).get("metrics") or {}
        _upsert_node(
            nodes,
            entity_key=stock_key,
            entity_type="stock",
            name=watch.stock_name or watch.stock_code,
            tags=["watched", watch.signal] if watch.signal else ["watched"],
            state={
                "stock_code": watch.stock_code,
                "signal": watch.signal,
                "signal_title": watch.signal_title,
                "reference_price": watch.reference_price,
                "stop_loss": watch.stop_loss,
            },
            metrics={
                **existing_metrics,
                "watchlisted": True,
                "watch_score": int(watch.ai_score or 0),
            },
            as_of=as_of,
            valid_until=default_valid_until,
            provenance={"sources": ["watchlist"], "entity": "stock"},
            confidence=0.83,
        )
        _upsert_edge(
            edges,
            source_key=portfolio_key,
            target_key=stock_key,
            relation_type="watches",
            weight=max(0.1, float(watch.ai_score or 0) / 100),
            metadata={
                "signal": watch.signal,
                "signal_title": watch.signal_title,
            },
            as_of=as_of,
            valid_until=default_valid_until,
            provenance={"sources": ["watchlist"]},
            confidence=max(0.35, min(0.86, float(watch.ai_score or 0) / 100)),
        )

    for task in tasks:
        stock_key = _stock_key(task.stock_code)
        stock_codes.add(task.stock_code)
        current_metrics = (nodes.get(stock_key) or {}).get("metrics") or {}
        pending_tasks = int(current_metrics.get("pending_tasks") or 0)
        triggered_tasks = int(current_metrics.get("triggered_tasks") or 0)
        _upsert_node(
            nodes,
            entity_key=stock_key,
            entity_type="stock",
            name=task.stock_name or task.stock_code,
            tags=[task.action_type, f"task:{task.status}"],
            state={"stock_code": task.stock_code},
            metrics={
                **current_metrics,
                "pending_tasks": pending_tasks + (1 if task.status == "pending" else 0),
                "triggered_tasks": triggered_tasks + (1 if task.status == "triggered" else 0),
            },
            as_of=as_of,
            valid_until=_normalize_dt(task.expires_at) or default_valid_until,
            provenance={"sources": ["decision_task"], "entity": "stock"},
            confidence=0.82,
        )

        task_key = _task_key(str(task.task_id))
        _upsert_node(
            nodes,
            entity_key=task_key,
            entity_type="task",
            name=task.adopted_label or f"{task.action_type} {task.stock_name or task.stock_code}",
            status=task.status,
            tags=[task.action_type, task.condition_type],
            state={
                "stock_code": task.stock_code,
                "condition_type": task.condition_type,
                "condition_value": task.condition_value,
                "condition_description": task.condition_description,
                "note": task.note,
            },
            metrics={
                "has_expiry": bool(task.expires_at),
                "price_at_creation": task.price_at_creation,
            },
            as_of=_normalize_dt(task.created_at) or as_of,
            valid_until=_normalize_dt(task.expires_at) or default_valid_until,
            provenance={"sources": ["decision_task"], "entity": "task"},
            confidence=0.84,
        )
        _upsert_edge(
            edges,
            source_key=portfolio_key,
            target_key=task_key,
            relation_type="monitors",
            metadata={"status": task.status},
            as_of=_normalize_dt(task.created_at) or as_of,
            valid_until=_normalize_dt(task.expires_at) or default_valid_until,
            provenance={"sources": ["decision_task"]},
            confidence=0.84,
        )
        _upsert_edge(
            edges,
            source_key=task_key,
            target_key=stock_key,
            relation_type="targets",
            weight=1.0,
            metadata={
                "status": task.status,
                "action_type": task.action_type,
                "condition_type": task.condition_type,
                "condition_value": task.condition_value,
            },
            as_of=_normalize_dt(task.created_at) or as_of,
            valid_until=_normalize_dt(task.expires_at) or default_valid_until,
            provenance={"sources": ["decision_task"]},
            confidence=0.84,
        )

    for insight in insights:
        target_key = portfolio_key
        if insight.related_stock:
            target_key = _stock_key(insight.related_stock)
            stock_codes.add(insight.related_stock)
            current_metrics = (nodes.get(target_key) or {}).get("metrics") or {}
            _upsert_node(
                nodes,
                entity_key=target_key,
                entity_type="stock",
                name=insight.related_stock,
                state={"stock_code": insight.related_stock},
                metrics={
                    **current_metrics,
                    "insight_count": int(current_metrics.get("insight_count") or 0) + 1,
                    "latest_insight_confidence": int(insight.confidence or 0),
                },
                as_of=_normalize_dt(insight.triggered_at) or as_of,
                valid_until=default_valid_until,
                provenance={"sources": ["insight"], "entity": "stock"},
                confidence=max(0.45, min(0.95, float(insight.confidence or 0) / 100)),
            )

        insight_key = _insight_key(str(insight.insight_id))
        _upsert_node(
            nodes,
            entity_key=insight_key,
            entity_type="insight",
            name=insight.title,
            status="adopted" if insight.is_adopted else "open",
            tags=[insight.urgency, insight.source_analyzer or "analysis"],
            state={
                "body": insight.body,
                "related_stock": insight.related_stock,
                "adopted_option": insight.adopted_option,
            },
            metrics={
                "confidence": int(insight.confidence or 0),
                "is_read": bool(insight.is_read),
            },
            as_of=_normalize_dt(insight.triggered_at) or as_of,
            valid_until=default_valid_until,
            provenance={"sources": ["insight"], "entity": "insight"},
            confidence=max(0.45, min(0.95, float(insight.confidence or 0) / 100)),
        )
        _upsert_edge(
            edges,
            source_key=insight_key,
            target_key=target_key,
            relation_type="advises" if insight.related_stock else "alerts",
            weight=max(0.1, float(insight.confidence or 50) / 100),
            metadata={
                "urgency": insight.urgency,
                "analyzer": insight.source_analyzer,
                "is_adopted": bool(insight.is_adopted),
            },
            as_of=_normalize_dt(insight.triggered_at) or as_of,
            valid_until=default_valid_until,
            provenance={"sources": ["insight"]},
            confidence=max(0.45, min(0.95, float(insight.confidence or 0) / 100)),
        )

    for case in cases:
        case_key = _case_key(str(case.case_id))
        _upsert_node(
            nodes,
            entity_key=case_key,
            entity_type="case",
            name=case.title,
            status=case.lifecycle_stage,
            tags=[case.case_type, case.urgency, case.status],
            state={
                "primary_stock_code": case.primary_stock_code,
                "recommendation": case.recommendation,
                "source_trigger": case.source_trigger,
            },
            metrics={
                "confidence": int(case.confidence or 0),
            },
            as_of=_normalize_dt(case.updated_at) or _normalize_dt(case.opened_at) or as_of,
            valid_until=default_valid_until if case.status != "closed" else _normalize_dt(case.closed_at) or default_valid_until,
            provenance={"sources": ["decision_case"], "entity": "case"},
            confidence=max(0.45, min(0.95, float(case.confidence or 0) / 100)),
        )
        _upsert_edge(
            edges,
            source_key=portfolio_key,
            target_key=case_key,
            relation_type="tracks",
            weight=max(0.1, float(case.confidence or 50) / 100),
            metadata={"status": case.status, "stage": case.lifecycle_stage},
            as_of=_normalize_dt(case.updated_at) or _normalize_dt(case.opened_at) or as_of,
            valid_until=default_valid_until if case.status != "closed" else _normalize_dt(case.closed_at) or default_valid_until,
            provenance={"sources": ["decision_case"]},
            confidence=max(0.45, min(0.95, float(case.confidence or 0) / 100)),
        )
        if case.primary_stock_code:
            stock_codes.add(case.primary_stock_code)
            stock_key = _stock_key(case.primary_stock_code)
            existing_metrics = (nodes.get(stock_key) or {}).get("metrics") or {}
            _upsert_node(
                nodes,
                entity_key=stock_key,
                entity_type="stock",
                name=case.primary_stock_name or case.primary_stock_code,
                state={"stock_code": case.primary_stock_code},
                metrics={
                    **existing_metrics,
                    "portfolio_weight": float(existing_metrics.get("portfolio_weight", 0) or 0),
                    "watchlisted": bool(existing_metrics.get("watchlisted", False)),
                    "pending_tasks": int(existing_metrics.get("pending_tasks", 0) or 0),
                    "triggered_tasks": int(existing_metrics.get("triggered_tasks", 0) or 0),
                    "insight_count": int(existing_metrics.get("insight_count", 0) or 0),
                },
                as_of=_normalize_dt(case.updated_at) or _normalize_dt(case.opened_at) or as_of,
                valid_until=default_valid_until,
                provenance={"sources": ["decision_case"], "entity": "stock"},
                confidence=max(0.45, min(0.95, float(case.confidence or 0) / 100)),
            )
            _upsert_edge(
                edges,
                source_key=case_key,
                target_key=stock_key,
                relation_type="focuses_on",
                weight=max(0.1, float(case.confidence or 50) / 100),
                metadata={"primary_action": case.primary_action},
                as_of=_normalize_dt(case.updated_at) or _normalize_dt(case.opened_at) or as_of,
                valid_until=default_valid_until,
                provenance={"sources": ["decision_case"]},
                confidence=max(0.45, min(0.95, float(case.confidence or 0) / 100)),
            )

    for stock_code in sorted(stock_codes):
        relations = await build_ontology(stock_code, db, full_scan=refresh_ontology)
        stock_key = _stock_key(stock_code)
        for relation in relations:
            relation_type = relation.get("relation_type")
            confidence = float(relation.get("confidence") or 0.7)
            metadata = relation.get("metadata") or {}
            relation_source = relation.get("relation_source") or "system"

            if relation_type == "peer":
                peer_key, _, peer_name = _relation_node_spec(relation)
                _upsert_node(
                    nodes,
                    entity_key=peer_key,
                    entity_type="stock",
                    name=peer_name,
                    tags=["peer"],
                    state={"stock_code": relation.get("target")},
                    metrics={
                        "portfolio_weight": 0,
                        "watchlisted": False,
                        "pending_tasks": 0,
                        "triggered_tasks": 0,
                        "insight_count": 0,
                    },
                    as_of=as_of,
                    valid_until=as_of + timedelta(days=2),
                    provenance={"sources": [relation_source], "entity": "peer"},
                    confidence=confidence,
                )
                _upsert_edge(
                    edges,
                    source_key=stock_key,
                    target_key=peer_key,
                    relation_type="peer_of",
                    weight=confidence,
                    metadata={**metadata, "source": relation_source},
                    as_of=as_of,
                    valid_until=as_of + timedelta(days=2),
                    provenance={"sources": [relation_source]},
                    confidence=confidence,
                )
                continue

            relation_key, entity_type, entity_name = _relation_node_spec(relation)
            relation_tags = [relation_type]
            if relation_type == "macro" and metadata.get("direction"):
                relation_tags.append(str(metadata["direction"]))
            _upsert_node(
                nodes,
                entity_key=relation_key,
                entity_type=entity_type,
                name=entity_name,
                tags=relation_tags,
                state={
                    "relation_source": relation_source,
                    "metadata": metadata,
                },
                metrics={"confidence": round(confidence, 2)},
                as_of=as_of,
                valid_until=as_of + timedelta(days=2),
                provenance={"sources": [relation_source], "entity": relation_type},
                confidence=confidence,
            )
            _upsert_edge(
                edges,
                source_key=stock_key,
                target_key=relation_key,
                relation_type="exposed_to" if relation_type == "macro" else "belongs_to",
                weight=confidence,
                metadata={
                    **metadata,
                    "relation_type": relation_type,
                    "source": relation_source,
                },
                as_of=as_of,
                valid_until=as_of + timedelta(days=2),
                provenance={"sources": [relation_source]},
                confidence=confidence,
            )

        if market_state.get("state"):
            _upsert_edge(
                edges,
                source_key=market_key,
                target_key=stock_key,
                relation_type="prices",
                weight=max(0.1, float((nodes.get(stock_key) or {}).get("metrics", {}).get("portfolio_weight", 0)) / 100),
                metadata={"state": market_state.get("state")},
                as_of=as_of,
                valid_until=as_of + timedelta(hours=6),
                provenance={"sources": ["market_state"]},
                confidence=max(0.45, min(0.95, float(market_state.get("confidence", 0) or 0) / 100)),
            )

    await db.execute(delete(TwinEdge).where(TwinEdge.user_id == user_id))
    await db.execute(delete(TwinNode).where(TwinNode.user_id == user_id))

    for node in nodes.values():
        db.add(TwinNode(
            user_id=user_id,
            entity_key=node["entity_key"],
            entity_type=node["entity_type"],
            name=node["name"],
            status=node.get("status", "active"),
            tags=node.get("tags") or [],
            state=node.get("state") or {},
            metrics=node.get("metrics") or {},
            as_of=node.get("as_of"),
            valid_until=node.get("valid_until"),
            provenance=node.get("provenance") or {},
            confidence=node.get("confidence", 0.8),
        ))

    for edge in edges.values():
        db.add(TwinEdge(
            user_id=user_id,
            source_key=edge["source_key"],
            target_key=edge["target_key"],
            relation_type=edge["relation_type"],
            weight=edge.get("weight", 1.0),
            edge_metadata=edge.get("metadata") or {},
            as_of=edge.get("as_of"),
            valid_until=edge.get("valid_until"),
            provenance=edge.get("provenance") or {},
            confidence=edge.get("confidence", 0.75),
        ))

    await db.commit()

    node_list, edge_list = await _load_graph(user_id, db)
    return {
        "user_id": user_id,
        "summary": _summarize_graph(node_list, edge_list, market_state),
        "nodes": node_list,
        "edges": edge_list,
    }


async def get_twin_graph(user_id: str, db: AsyncSession, *, refresh: bool = False) -> dict[str, Any]:
    if refresh:
        return await build_user_twin(user_id, db, refresh_ontology=True)

    nodes, edges = await _load_graph(user_id, db)
    if not nodes:
        return await build_user_twin(user_id, db, refresh_ontology=False)

    market_state = next((node.get("state") for node in nodes if node.get("entity_type") == "market"), None)
    return {
        "user_id": user_id,
        "summary": _summarize_graph(nodes, edges, market_state),
        "nodes": nodes,
        "edges": edges,
    }


async def get_twin_entity(user_id: str, entity_key: str, db: AsyncSession) -> dict[str, Any]:
    nodes, edges = await _load_graph(user_id, db)
    if not nodes:
        await build_user_twin(user_id, db, refresh_ontology=False)
        nodes, edges = await _load_graph(user_id, db)

    node_map = {node["entity_key"]: node for node in nodes}
    entity = node_map.get(entity_key)
    outgoing = [edge for edge in edges if edge["source_key"] == entity_key]
    incoming = [edge for edge in edges if edge["target_key"] == entity_key]
    neighbor_keys = {edge["target_key"] for edge in outgoing} | {edge["source_key"] for edge in incoming}
    neighbors = [node_map[key] for key in neighbor_keys if key in node_map]

    return {
        "entity": entity,
        "outgoing": outgoing,
        "incoming": incoming,
        "neighbors": neighbors,
    }


async def get_stock_impact(user_id: str, stock_code: str, db: AsyncSession) -> dict[str, Any]:
    stock_key = _stock_key(stock_code)
    context = await get_twin_entity(user_id, stock_key, db)
    entity = context.get("entity")
    if not entity:
        return {
            "stock": None,
            "summary": {},
            "incoming": [],
            "outgoing": [],
            "neighbors": [],
            "related_positions": [],
        }

    node_map = {node["entity_key"]: node for node in context.get("neighbors", [])}
    outgoing = context.get("outgoing", [])
    incoming = context.get("incoming", [])

    thematic_targets = {
        edge["target_key"]: edge
        for edge in outgoing
        if edge["relation_type"] in {"belongs_to", "exposed_to"}
    }

    sibling_result = await db.execute(
        select(TwinEdge).where(
            TwinEdge.user_id == user_id,
            TwinEdge.target_key.in_(list(thematic_targets.keys()) or ["__none__"]),
            TwinEdge.source_key != stock_key,
            TwinEdge.relation_type.in_(["belongs_to", "exposed_to"]),
        )
    )
    sibling_edges = sibling_result.scalars().all()

    related_positions: dict[str, dict[str, Any]] = {}
    for edge in sibling_edges:
        if not edge.source_key.startswith("stock:"):
            continue
        sibling_key = edge.source_key
        sibling_node = node_map.get(sibling_key)
        if not sibling_node:
            node_row = await db.execute(
                select(TwinNode).where(TwinNode.user_id == user_id, TwinNode.entity_key == sibling_key)
            )
            sibling = node_row.scalars().first()
            sibling_node = _serialize_node(sibling) if sibling else None
            if sibling_node:
                node_map[sibling_key] = sibling_node
        if not sibling_node:
            continue

        relation_label = edge.target_key.split(":", 1)[-1]
        current = related_positions.setdefault(sibling_key, {
            "entity_key": sibling_key,
            "stock_code": sibling_key.split(":", 1)[-1],
            "stock_name": sibling_node["name"],
            "portfolio_weight": float((sibling_node.get("metrics") or {}).get("portfolio_weight", 0)),
            "shared_relations": [],
        })
        if relation_label not in current["shared_relations"]:
            current["shared_relations"].append(relation_label)

    tailwinds = []
    headwinds = []
    for edge in outgoing:
        if edge["relation_type"] != "exposed_to":
            continue
        target = node_map.get(edge["target_key"])
        direction = (edge.get("metadata") or {}).get("direction")
        if direction == "positive":
            tailwinds.append(target["name"] if target else edge["target_key"])
        elif direction == "negative":
            headwinds.append(target["name"] if target else edge["target_key"])

    related_positions_list = list(related_positions.values())
    related_positions_list.sort(key=lambda item: item["portfolio_weight"], reverse=True)

    incoming_task_edges = [edge for edge in incoming if edge["relation_type"] == "targets"]
    incoming_insight_edges = [edge for edge in incoming if edge["relation_type"] == "advises"]

    return {
        "stock": entity,
        "summary": {
            "portfolio_weight": float((entity.get("metrics") or {}).get("portfolio_weight", 0)),
            "watchlisted": bool((entity.get("metrics") or {}).get("watchlisted")),
            "pending_tasks": int((entity.get("metrics") or {}).get("pending_tasks", 0)),
            "triggered_tasks": int((entity.get("metrics") or {}).get("triggered_tasks", 0)),
            "insight_count": int((entity.get("metrics") or {}).get("insight_count", 0)),
            "shared_theme_holdings": len(related_positions_list),
            "shared_theme_weight": round(sum(item["portfolio_weight"] for item in related_positions_list), 2),
            "macro_tailwinds": tailwinds,
            "macro_headwinds": headwinds,
        },
        "incoming": incoming,
        "outgoing": outgoing,
        "neighbors": list(node_map.values()),
        "related_positions": related_positions_list[:8],
        "linked_tasks": incoming_task_edges,
        "linked_insights": incoming_insight_edges,
    }


async def get_portfolio_twin_context(user_id: str, db: AsyncSession, *, refresh: bool = False) -> dict[str, Any]:
    graph = await get_twin_graph(user_id, db, refresh=refresh)
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    node_map = {node["entity_key"]: node for node in nodes}

    exposures: dict[tuple[str, str], dict[str, Any]] = {}
    for edge in edges:
        if not str(edge.get("source_key", "")).startswith("stock:"):
            continue
        if edge.get("relation_type") not in {"belongs_to", "exposed_to"}:
            continue
        stock_node = node_map.get(edge["source_key"]) or {}
        stock_weight = float((stock_node.get("metrics") or {}).get("portfolio_weight", 0) or 0)
        if stock_weight <= 0:
            continue

        target_node = node_map.get(edge["target_key"]) or {}
        entity_type = target_node.get("entity_type", "entity")
        target_name = target_node.get("name") or edge["target_key"]
        key = (entity_type, target_name)
        bucket = exposures.setdefault(key, {
            "entity_type": entity_type,
            "name": target_name,
            "total_weight": 0.0,
            "members": [],
            "confidence_sum": 0.0,
            "count": 0,
        })
        bucket["total_weight"] += stock_weight
        bucket["confidence_sum"] += float(edge.get("confidence", 0) or 0)
        bucket["count"] += 1
        bucket["members"].append({
            "stock_code": edge["source_key"].split(":", 1)[-1],
            "stock_name": stock_node.get("name"),
            "portfolio_weight": round(stock_weight, 2),
        })

    shared_exposures = []
    for item in exposures.values():
        dedup_members = sorted(item["members"], key=lambda m: m["portfolio_weight"], reverse=True)
        shared_exposures.append({
            "entity_type": item["entity_type"],
            "name": item["name"],
            "total_weight": round(item["total_weight"], 2),
            "member_count": len(dedup_members),
            "avg_confidence": round(item["confidence_sum"] / max(item["count"], 1), 3),
            "members": dedup_members[:5],
        })
    shared_exposures.sort(key=lambda item: (item["total_weight"], item["member_count"]), reverse=True)

    focus_stocks = graph.get("summary", {}).get("focus_stocks", [])
    critical_nodes = [item for item in focus_stocks if item.get("portfolio_weight", 0) > 0][:5]
    crowding_score = min(
        100.0,
        round(
            (shared_exposures[0]["total_weight"] if shared_exposures else 0)
            + sum(float(item.get("portfolio_weight", 0) or 0) for item in critical_nodes[:3]) * 0.45,
            2,
        ),
    )

    return {
        "crowding_score": crowding_score,
        "critical_nodes": critical_nodes,
        "shared_exposures": shared_exposures[:12],
        "focus_stocks": focus_stocks[:8],
        "market_state": graph.get("summary", {}).get("market_state"),
        "as_of": next((node.get("as_of") for node in nodes if node.get("entity_type") == "portfolio"), None),
    }


async def get_stock_decision_context(user_id: str, stock_code: str, db: AsyncSession, *, refresh: bool = False) -> dict[str, Any]:
    if refresh:
        await build_user_twin(user_id, db, refresh_ontology=False)

    impact = await get_stock_impact(user_id, stock_code, db)
    stock = impact.get("stock") or {}
    summary = impact.get("summary") or {}
    related_positions = impact.get("related_positions") or []
    shared_relations = sorted({
        relation
        for item in related_positions
        for relation in item.get("shared_relations", [])
    })
    macro_tailwinds = summary.get("macro_tailwinds") or []
    macro_headwinds = summary.get("macro_headwinds") or []
    portfolio_weight = float(summary.get("portfolio_weight", 0) or 0)
    shared_theme_weight = float(summary.get("shared_theme_weight", 0) or 0)
    pending_tasks = int(summary.get("pending_tasks", 0) or 0)
    insight_count = int(summary.get("insight_count", 0) or 0)

    criticality_score = min(
        100.0,
        round(
            portfolio_weight * 1.6
            + shared_theme_weight * 0.75
            + pending_tasks * 12
            + insight_count * 5,
            2,
        ),
    )
    macro_skew = len(macro_headwinds) - len(macro_tailwinds)
    crowding_risk = min(
        100.0,
        round(shared_theme_weight + max(macro_skew, 0) * 8 + max(pending_tasks - 1, 0) * 10, 2),
    )
    size_cap_pct = round(
        max(
            4.0,
            18.0 - shared_theme_weight * 0.18 - max(macro_skew, 0) * 2 - portfolio_weight * 0.12,
        ),
        1,
    )

    if crowding_risk >= 65 or macro_skew >= 2:
        signal_bias = "defensive"
    elif len(macro_tailwinds) > len(macro_headwinds) and shared_theme_weight < 25:
        signal_bias = "offensive"
    else:
        signal_bias = "neutral"

    return {
        "stock_code": stock_code,
        "stock_name": stock.get("name") or summary.get("stock_name") or stock_code,
        "portfolio_weight": portfolio_weight,
        "shared_theme_weight": shared_theme_weight,
        "shared_relations": shared_relations[:8],
        "criticality_score": criticality_score,
        "crowding_risk": crowding_risk,
        "size_cap_pct": size_cap_pct,
        "signal_bias": signal_bias,
        "macro_tailwinds": macro_tailwinds,
        "macro_headwinds": macro_headwinds,
        "pending_tasks": pending_tasks,
        "insight_count": insight_count,
        "related_positions": related_positions[:6],
        "as_of": stock.get("as_of"),
        "valid_until": stock.get("valid_until"),
        "provenance": stock.get("provenance") or {},
        "confidence": stock.get("confidence"),
    }
