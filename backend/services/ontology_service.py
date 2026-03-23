"""
Dynamic Ontology Layer — builds stock knowledge graph using AKShare.
Maps stocks to industries, concept boards, and index memberships.
"""
import asyncio
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from backend.services.semantic_layer import (
    get_macro_impact,
    get_sector_peers,
    get_stock_indexes,
    get_stock_sector,
)


# In-memory cache with TTL
_ontology_cache: dict[str, dict] = {}
_CACHE_TTL = 60 * 60 * 24  # 24 hours


def _fetch_stock_ontology_akshare(stock_code: str) -> list[dict]:
    """Fetch industry/concept/index relationships from AKShare (sync, run in executor)."""
    import akshare as ak

    code = stock_code.split(".")[0]
    relations = []

    # 1. Individual stock info → industry
    try:
        df = ak.stock_individual_info_em(symbol=code)
        if df is not None and not df.empty:
            for _, row in df.iterrows():
                item = str(row.get("item", ""))
                value = str(row.get("value", ""))
                if item == "行业" and value:
                    relations.append({
                        "relation_type": "industry",
                        "target": value,
                        "relation_source": "akshare",
                        "confidence": 0.95,
                        "metadata": {"source_table": "stock_individual_info_em"},
                    })
    except Exception as e:
        print(f"[ontology] stock_individual_info_em error for {code}: {e}")

    # 2. Industry board membership
    try:
        df = ak.stock_board_industry_name_em()
        if df is not None and not df.empty:
            for _, row in df.iterrows():
                board_name = row.get("板块名称", "")
                if not board_name:
                    continue
                try:
                    cons = ak.stock_board_industry_cons_em(symbol=board_name)
                    if cons is not None and not cons.empty:
                        codes_in_board = cons["代码"].astype(str).tolist()
                        if code in codes_in_board:
                            relations.append({
                                "relation_type": "industry",
                                "target": board_name,
                                "relation_source": "akshare",
                                "confidence": 0.88,
                                "metadata": {"source_table": "stock_board_industry_cons_em"},
                            })
                except Exception:
                    continue
    except Exception as e:
        print(f"[ontology] Industry board scan skipped (slow): {e}")

    # 3. Concept board membership — check top concept boards
    try:
        df = ak.stock_board_concept_name_em()
        if df is not None and not df.empty:
            # Only check first 50 concept boards to avoid excessive API calls
            for _, row in df.head(50).iterrows():
                board_name = row.get("板块名称", "")
                if not board_name:
                    continue
                try:
                    cons = ak.stock_board_concept_cons_em(symbol=board_name)
                    if cons is not None and not cons.empty:
                        codes_in_board = cons["代码"].astype(str).tolist()
                        if code in codes_in_board:
                            relations.append({
                                "relation_type": "concept",
                                "target": board_name,
                                "relation_source": "akshare",
                                "confidence": 0.84,
                                "metadata": {"source_table": "stock_board_concept_cons_em"},
                            })
                except Exception:
                    continue
    except Exception as e:
        print(f"[ontology] Concept board scan error: {e}")

    return relations


def _fetch_stock_ontology_fast(stock_code: str) -> list[dict]:
    """Fast ontology fetch — only gets individual stock info (industry).
    Use this for real-time requests; full scan is for scheduled jobs.
    """
    import akshare as ak

    code = stock_code.split(".")[0]
    relations = []

    try:
        df = ak.stock_individual_info_em(symbol=code)
        if df is not None and not df.empty:
            info_map = dict(zip(df["item"].astype(str), df["value"].astype(str)))
            if info_map.get("行业"):
                relations.append({
                    "relation_type": "industry",
                    "target": info_map["行业"],
                    "relation_source": "akshare",
                    "confidence": 0.92,
                    "metadata": {"source_table": "stock_individual_info_em"},
                })
    except Exception as e:
        print(f"[ontology] Fast fetch error for {code}: {e}")

    return relations


def _build_semantic_relations(stock_code: str) -> list[dict]:
    """Build low-latency semantic relations from local knowledge maps."""
    relations = []
    sector = get_stock_sector(stock_code)
    if sector:
        relations.append({
            "relation_type": "industry",
            "target": sector,
            "relation_source": "semantic_layer",
            "confidence": 0.82,
            "metadata": {"kind": "sector_map"},
        })

    for index_name in get_stock_indexes(stock_code):
        relations.append({
            "relation_type": "index",
            "target": index_name,
            "relation_source": "semantic_layer",
            "confidence": 0.78,
            "metadata": {"kind": "index_membership"},
        })

    for impact in get_macro_impact(stock_code):
        relations.append({
            "relation_type": "macro",
            "target": impact.get("factor"),
            "relation_source": "semantic_layer",
            "confidence": 0.74,
            "metadata": {
                "direction": impact.get("direction"),
                "note": impact.get("note"),
                "sector": sector,
            },
        })

    for peer_code in get_sector_peers(stock_code)[:4]:
        relations.append({
            "relation_type": "peer",
            "target": peer_code,
            "relation_source": "semantic_layer",
            "confidence": 0.66,
            "metadata": {"sector": sector},
        })

    return relations


def _dedupe_relations(relations: list[dict]) -> list[dict]:
    merged: dict[tuple[str, str], dict] = {}
    for relation in relations:
        relation_type = relation.get("relation_type")
        target = relation.get("target")
        if not relation_type or not target:
            continue

        key = (relation_type, target)
        source = relation.get("relation_source") or "system"
        confidence = round(float(relation.get("confidence") or 0.7), 2)
        metadata = dict(relation.get("metadata") or {})
        sources = metadata.get("sources") or []
        if source not in sources:
            sources.append(source)
        metadata["sources"] = sources

        if key not in merged:
            merged[key] = {
                "relation_type": relation_type,
                "target": target,
                "relation_source": source,
                "confidence": confidence,
                "metadata": metadata,
            }
            continue

        current = merged[key]
        current["confidence"] = round(max(float(current.get("confidence") or 0), confidence), 2)
        current["metadata"] = {**(current.get("metadata") or {}), **metadata}
        merged_sources = list(dict.fromkeys((current["metadata"].get("sources") or []) + sources))
        current["metadata"]["sources"] = merged_sources
        if source == "akshare" or current.get("relation_source") == "system":
            current["relation_source"] = source

    return list(merged.values())


def summarize_ontology_relations(relations: list[dict]) -> dict:
    """Group ontology relations into UI-friendly buckets."""
    groups = {
        "industry": [],
        "concept": [],
        "index": [],
        "macro_positive": [],
        "macro_negative": [],
        "peer": [],
    }

    for relation in relations:
        item = {
            "target": relation.get("target"),
            "confidence": round(float(relation.get("confidence") or 0), 2),
            "source": relation.get("relation_source"),
            "metadata": relation.get("metadata") or {},
        }
        relation_type = relation.get("relation_type")
        if relation_type == "macro":
            direction = (relation.get("metadata") or {}).get("direction")
            if direction == "positive":
                groups["macro_positive"].append(item)
            elif direction == "negative":
                groups["macro_negative"].append(item)
            continue
        if relation_type in groups:
            groups[relation_type].append(item)

    return groups


async def build_ontology(stock_code: str, db: AsyncSession, full_scan: bool = False) -> list[dict]:
    """Build ontology for a stock with source, confidence, and relation metadata."""
    from backend.models import StockOntology

    # Check cache
    cached = _ontology_cache.get(stock_code)
    if cached and (datetime.now().timestamp() - cached.get("_ts", 0)) < _CACHE_TTL:
        return cached.get("relations", [])

    # Fetch from AKShare
    fetch_fn = _fetch_stock_ontology_akshare if full_scan else _fetch_stock_ontology_fast
    try:
        relations = await asyncio.get_event_loop().run_in_executor(None, fetch_fn, stock_code)
    except Exception as e:
        print(f"[ontology] Build error for {stock_code}: {e}")
        relations = []
    relations.extend(_build_semantic_relations(stock_code))

    if not relations:
        # Try DB fallback
        result = await db.execute(
            select(StockOntology).where(StockOntology.stock_code == stock_code)
        )
        db_rels = result.scalars().all()
        relations = [{
            "relation_type": r.relation_type,
            "target": r.target,
            "relation_source": r.relation_source,
            "confidence": r.confidence,
            "metadata": r.relation_metadata or {},
        } for r in db_rels]
        if relations:
            _ontology_cache[stock_code] = {"relations": relations, "_ts": datetime.now().timestamp()}
        return relations

    unique = _dedupe_relations(relations)

    # Persist to DB (replace old entries)
    await db.execute(
        delete(StockOntology).where(StockOntology.stock_code == stock_code)
    )
    for r in unique:
        db.add(StockOntology(
            stock_code=stock_code,
            relation_type=r["relation_type"],
            target=r["target"],
            relation_source=r.get("relation_source") or "system",
            confidence=float(r.get("confidence") or 0.7),
            relation_metadata=r.get("metadata") or {},
        ))
    await db.flush()

    _ontology_cache[stock_code] = {"relations": unique, "_ts": datetime.now().timestamp()}
    return unique


async def get_stock_tags(stock_code: str, db: AsyncSession) -> list[str]:
    """Return all tags (industry + concept names) for a stock."""
    relations = await build_ontology(stock_code, db)
    return [
        r["target"]
        for r in relations
        if r.get("relation_type") in {"industry", "concept", "index"}
    ]


async def get_related_stocks(stock_code: str, db: AsyncSession) -> list[dict]:
    """Find peer stocks that share industry/concept with the given stock."""
    from backend.models import StockOntology

    tags = await get_stock_tags(stock_code, db)
    if not tags:
        return []

    # Find stocks sharing at least one tag
    result = await db.execute(
        select(StockOntology).where(
            StockOntology.target.in_(tags),
            StockOntology.stock_code != stock_code,
            StockOntology.relation_type.in_(["industry", "concept", "index"]),
        )
    )
    rows = result.scalars().all()

    # Group by stock and count shared tags
    stock_tags: dict[str, list[str]] = {}
    for r in rows:
        stock_tags.setdefault(r.stock_code, []).append(r.target)

    peers = [
        {"stock_code": code, "shared_tags": shared, "relevance": len(shared)}
        for code, shared in stock_tags.items()
    ]
    peers.sort(key=lambda x: x["relevance"], reverse=True)
    return peers[:10]


async def refresh_ontology_for_holdings(user_id: str, db: AsyncSession) -> int:
    """Refresh ontology for all stocks in a user's portfolio. Returns count updated."""
    from backend.models import Portfolio, Holding

    port_result = await db.execute(select(Portfolio).where(Portfolio.user_id == user_id))
    portfolio = port_result.scalars().first()
    if not portfolio:
        return 0

    hold_result = await db.execute(
        select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
    )
    holdings = hold_result.scalars().all()

    count = 0
    for h in holdings:
        try:
            rels = await build_ontology(h.stock_code, db, full_scan=False)
            if rels:
                count += 1
        except Exception as e:
            print(f"[ontology] Refresh error for {h.stock_code}: {e}")

    await db.commit()
    return count
