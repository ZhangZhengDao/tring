"""Append-only market event fabric for upstream observations."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import MarketEvent


_DEFAULT_VALIDITY = {
    "market_state_snapshot": timedelta(hours=4),
    "regime_snapshot": timedelta(hours=12),
    "portfolio_twin_snapshot": timedelta(hours=12),
    "portfolio_risk_snapshot": timedelta(hours=4),
    "price_snapshot": timedelta(minutes=15),
    "fundamental_snapshot": timedelta(days=5),
    "sentiment_summary": timedelta(days=1),
    "ontology_snapshot": timedelta(days=2),
    "news_briefing": timedelta(hours=6),
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _subject_key(*, stock_code: str | None = None, subject_key: str | None = None) -> str:
    if subject_key:
        return subject_key
    if stock_code:
        return f"stock:{stock_code}"
    return "market:current"


def _normalize_dt(value: datetime | None) -> datetime:
    if value is None:
        return _now()
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _infer_valid_until(event_type: str, as_of: datetime, valid_until: datetime | None = None) -> datetime | None:
    if valid_until is not None:
        return _normalize_dt(valid_until)
    ttl = _DEFAULT_VALIDITY.get(event_type)
    return as_of + ttl if ttl else None


def _infer_confidence(event_type: str, payload: dict[str, Any] | None = None) -> float:
    payload = payload or {}
    base = {
        "market_state_snapshot": 0.82,
        "regime_snapshot": 0.74,
        "portfolio_twin_snapshot": 0.78,
        "portfolio_risk_snapshot": 0.79,
        "price_snapshot": 0.88,
        "fundamental_snapshot": 0.76,
        "sentiment_summary": 0.68,
        "ontology_snapshot": 0.84,
        "news_briefing": 0.62,
    }.get(event_type, 0.75)
    if event_type == "sentiment_summary" and int(payload.get("count", 0) or 0) >= 5:
        base += 0.06
    if event_type == "ontology_snapshot" and payload.get("change_summary"):
        base += 0.03
    return round(min(0.98, max(0.3, base)), 2)


async def get_latest_market_event(
    db: AsyncSession,
    *,
    subject_key: str,
    event_type: str,
    user_id: str | None = None,
) -> MarketEvent | None:
    stmt = (
        select(MarketEvent)
        .where(
            MarketEvent.subject_key == subject_key,
            MarketEvent.event_type == event_type,
        )
        .order_by(MarketEvent.as_of.desc(), MarketEvent.created_at.desc())
        .limit(1)
    )
    if user_id:
        stmt = stmt.where(MarketEvent.user_id == user_id)
    result = await db.execute(stmt)
    return result.scalars().first()


async def append_market_event(
    db: AsyncSession,
    *,
    event_type: str,
    source: str,
    subject_key: str | None = None,
    stock_code: str | None = None,
    user_id: str | None = None,
    run_id: str | None = None,
    title: str | None = None,
    payload: dict[str, Any] | None = None,
    provenance: dict[str, Any] | None = None,
    confidence: float | None = None,
    as_of: datetime | None = None,
    valid_until: datetime | None = None,
) -> MarketEvent:
    normalized_as_of = _normalize_dt(as_of)
    resolved_subject = _subject_key(stock_code=stock_code, subject_key=subject_key)
    event = MarketEvent(
        user_id=user_id,
        run_id=run_id,
        event_type=event_type,
        source=source,
        subject_key=resolved_subject,
        stock_code=stock_code,
        title=title,
        as_of=normalized_as_of,
        valid_until=_infer_valid_until(event_type, normalized_as_of, valid_until),
        confidence=confidence if confidence is not None else _infer_confidence(event_type, payload),
        provenance=provenance or {},
        payload=payload or {},
    )
    db.add(event)
    await db.flush()
    return event


def _diff_ontology_snapshot(previous: dict[str, Any] | None, current_tags: list[str]) -> dict[str, Any]:
    previous_tags = set((previous or {}).get("tags") or [])
    current_set = set(current_tags or [])
    added = sorted(current_set - previous_tags)
    removed = sorted(previous_tags - current_set)
    return {
        "added": added,
        "removed": removed,
        "changed": bool(added or removed),
    }


async def ingest_market_context_events(
    user_id: str,
    db: AsyncSession,
    *,
    run_id: str | None = None,
    portfolio_ctx: dict[str, Any] | None = None,
    market_ctx: dict[str, Any] | None = None,
    fundamental_ctx: dict[str, Any] | None = None,
    sentiment_ctx: dict[str, Any] | None = None,
    ontology_ctx: dict[str, Any] | None = None,
    market_state: dict[str, Any] | None = None,
    news_ctx: list[str] | None = None,
    twin_context: dict[str, Any] | None = None,
    regime_profile: dict[str, Any] | None = None,
    risk_snapshot: dict[str, Any] | None = None,
) -> dict[str, dict[str, str]]:
    market_ctx = market_ctx or {}
    fundamental_ctx = fundamental_ctx or {}
    sentiment_ctx = sentiment_ctx or {}
    ontology_ctx = ontology_ctx or {}
    portfolio_ctx = portfolio_ctx or {}
    now = _now()

    refs: dict[str, dict[str, str]] = {}

    async def _record(
        key: str,
        *,
        event_type: str,
        source: str,
        stock_code: str | None = None,
        title: str | None = None,
        payload: dict[str, Any] | None = None,
        provenance: dict[str, Any] | None = None,
        confidence: float | None = None,
        as_of: datetime | None = None,
        valid_until: datetime | None = None,
    ) -> None:
        event = await append_market_event(
            db,
            user_id=user_id,
            run_id=run_id,
            event_type=event_type,
            source=source,
            subject_key=key,
            stock_code=stock_code,
            title=title,
            payload=payload,
            provenance=provenance,
            confidence=confidence,
            as_of=as_of,
            valid_until=valid_until,
        )
        refs.setdefault(key, {})[event_type] = str(event.event_id)

    portfolio_key = f"portfolio:{user_id}"

    if market_state:
        await _record(
            "market:current",
            event_type="market_state_snapshot",
            source="market_state",
            title=f"市场状态 {market_state.get('state', 'unknown')}",
            payload=market_state,
            provenance={"service": "detect_market_state"},
            as_of=now,
        )

    if regime_profile:
        await _record(
            portfolio_key,
            event_type="regime_snapshot",
            source="regime_engine",
            title="组合 regime 快照",
            payload=regime_profile,
            provenance={"service": "build_regime_profile"},
            as_of=now,
        )

    if twin_context:
        await _record(
            portfolio_key,
            event_type="portfolio_twin_snapshot",
            source="digital_twin",
            title="组合数字孪生快照",
            payload=twin_context,
            provenance={"service": "get_portfolio_twin_context"},
            as_of=now,
        )

    if risk_snapshot:
        await _record(
            portfolio_key,
            event_type="portfolio_risk_snapshot",
            source="risk_engine",
            title="组合风险快照",
            payload=risk_snapshot,
            provenance={"service": "build_risk_snapshot"},
            as_of=now,
        )

    if news_ctx:
        await _record(
            "market:current",
            event_type="news_briefing",
            source="market_data",
            title="近期新闻摘录",
            payload={"headlines": news_ctx[:20]},
            provenance={"service": "get_market_data_for_scoring"},
            confidence=0.6,
            as_of=now,
        )

    stock_codes = sorted({
        *(stock.get("code") for stock in portfolio_ctx.get("holdings", []) if stock.get("code")),
        *(stock.get("code") for stock in portfolio_ctx.get("watchlist", []) if stock.get("code")),
        *market_ctx.keys(),
        *fundamental_ctx.keys(),
        *sentiment_ctx.keys(),
        *ontology_ctx.keys(),
    })

    for stock_code in stock_codes:
        subject = f"stock:{stock_code}"
        if stock_code in market_ctx:
            payload = dict(market_ctx.get(stock_code) or {})
            await _record(
                subject,
                event_type="price_snapshot",
                source="market_data",
                stock_code=stock_code,
                title=f"{stock_code} 行情快照",
                payload=payload,
                provenance={"service": "get_market_data_for_scoring", "fields": sorted(payload.keys())},
                as_of=now,
            )

        if stock_code in fundamental_ctx:
            payload = dict(fundamental_ctx.get(stock_code) or {})
            await _record(
                subject,
                event_type="fundamental_snapshot",
                source="fundamental_data",
                stock_code=stock_code,
                title=f"{stock_code} 基本面快照",
                payload=payload,
                provenance={"service": "get_fundamental_snapshot"},
                as_of=now,
            )

        if stock_code in sentiment_ctx:
            payload = dict(sentiment_ctx.get(stock_code) or {})
            await _record(
                subject,
                event_type="sentiment_summary",
                source="news_sentiment",
                stock_code=stock_code,
                title=f"{stock_code} 情绪摘要",
                payload=payload,
                provenance={"service": "get_sentiment_summary"},
                as_of=now,
            )

        if stock_code in ontology_ctx:
            relations = ontology_ctx.get(stock_code) or []
            tags = []
            for relation in relations:
                if isinstance(relation, dict):
                    relation_type = relation.get("relation_type")
                    if relation_type in {"industry", "concept", "index", "macro", "peer"}:
                        target = relation.get("target")
                        if target:
                            tags.append(target)
                elif isinstance(relation, str):
                    tags.append(relation)

            previous = await get_latest_market_event(
                db,
                subject_key=subject,
                event_type="ontology_snapshot",
                user_id=user_id,
            )
            change_summary = _diff_ontology_snapshot(previous.payload if previous else None, tags)
            payload = {
                "relations": relations,
                "tags": tags[:20],
                "change_summary": change_summary,
            }
            await _record(
                subject,
                event_type="ontology_snapshot",
                source="ontology_service",
                stock_code=stock_code,
                title=f"{stock_code} ontology 快照",
                payload=payload,
                provenance={"service": "build_ontology"},
                confidence=0.86,
                as_of=now,
            )

    return refs
