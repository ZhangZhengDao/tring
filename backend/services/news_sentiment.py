"""
News Sentiment Analysis Engine.
Fetches financial news, scores sentiment via Claude Haiku, persists results.
"""
import asyncio
import json
from datetime import datetime, timezone, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from backend.models import NewsSentiment
from backend.services.claude_service import _get_client, _strip_code_block
from backend.config import settings

# In-memory cache to avoid re-scoring same headlines
_scored_titles: set[str] = set()
_SCORED_CACHE_MAX = 2000


def _fetch_akshare_news(stock_code: str, count: int = 10) -> list[dict]:
    """Fetch news from AKShare (sync, uses EastMoney source)."""
    try:
        import akshare as ak
        code = stock_code.split(".")[0]
        df = ak.stock_news_em(symbol=code)
        if df is None or df.empty:
            return []
        cols = df.columns.tolist()
        # Columns: 关键词, 新闻标题, 新闻内容, 发布时间, 文章来源, 新闻链接
        results = []
        for _, row in df.head(count).iterrows():
            results.append({
                "title": str(row.iloc[1]) if len(cols) > 1 else "",
                "time": str(row.iloc[3]) if len(cols) > 3 else "",
                "source": str(row.iloc[4]) if len(cols) > 4 else "",
                "url": str(row.iloc[5]) if len(cols) > 5 else "",
            })
        return results
    except Exception as e:
        print(f"[sentiment] AKShare news fetch error: {e}")
        return []


async def fetch_and_score(stock_code: str, db: AsyncSession, count: int = 10) -> list[dict]:
    """Fetch news for a stock and score sentiment. Returns list of scored items."""
    loop = asyncio.get_event_loop()
    news = await loop.run_in_executor(None, _fetch_akshare_news, stock_code, count)
    if not news:
        return []

    # Filter out already-scored titles
    new_items = [n for n in news if n.get("title") and n["title"] not in _scored_titles]
    if not new_items:
        return []

    # Batch score via Claude Haiku
    scored = await _score_sentiment_batch(new_items)

    # Persist to DB
    results = []
    for item in scored:
        title = item.get("title", "")
        sentiment = NewsSentiment(
            stock_code=stock_code,
            title=title,
            source=item.get("source", ""),
            url=item.get("url", ""),
            sentiment_score=item.get("score", 0.0),
            sentiment_label=item.get("label", "neutral"),
            published_at=_parse_time(item.get("time", "")),
        )
        db.add(sentiment)
        results.append({
            "title": title,
            "source": item.get("source", ""),
            "score": item.get("score", 0.0),
            "label": item.get("label", "neutral"),
            "time": item.get("time", ""),
        })

        # Track scored titles
        _scored_titles.add(title)
        if len(_scored_titles) > _SCORED_CACHE_MAX:
            _scored_titles.clear()

    await db.commit()
    return results


async def _score_sentiment_batch(news_items: list[dict]) -> list[dict]:
    """Score a batch of news items using Claude Haiku."""
    if not settings.anthropic_api_key or not news_items:
        # Fallback: keyword-based scoring
        return [_keyword_score(n) for n in news_items]

    titles = [n.get("title", "") for n in news_items]
    prompt = f"""对以下A股新闻标题进行情绪分析，评分范围 -1.0（极度利空）到 1.0（极度利好），0 为中性。

新闻列表：
{json.dumps(titles, ensure_ascii=False)}

输出 JSON 数组（只输出JSON），每项格式：
{{"title": "标题", "score": 0.5, "label": "positive/negative/neutral"}}

评分标准：
- 利好（业绩增长、政策支持、资金流入、技术突破）→ 0.3~1.0
- 利空（亏损、处罚、减持、诉讼、退市风险）→ -1.0~-0.3
- 中性（人事变动、日常公告、无明确方向）→ -0.3~0.3"""

    try:
        response = await _get_client().messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=800,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = _strip_code_block(response.content[0].text)
        scored = json.loads(raw)
        if not isinstance(scored, list):
            scored = [scored]

        # Merge scores back with original items
        score_map = {s.get("title", ""): s for s in scored}
        results = []
        for n in news_items:
            title = n.get("title", "")
            s = score_map.get(title, {})
            results.append({
                **n,
                "score": s.get("score", 0.0),
                "label": s.get("label", "neutral"),
            })
        return results
    except Exception as e:
        print(f"[sentiment] Claude scoring error: {e}")
        return [_keyword_score(n) for n in news_items]


def _keyword_score(news: dict) -> dict:
    """Simple keyword-based sentiment fallback."""
    title = news.get("title", "")
    positive = ["增长", "利好", "突破", "创新高", "盈利", "涨停", "加仓", "回购", "分红"]
    negative = ["下跌", "亏损", "减持", "处罚", "退市", "暴跌", "跌停", "违规", "诉讼"]

    score = 0.0
    for w in positive:
        if w in title:
            score += 0.3
    for w in negative:
        if w in title:
            score -= 0.3
    score = max(-1.0, min(1.0, score))
    label = "positive" if score > 0.15 else ("negative" if score < -0.15 else "neutral")
    return {**news, "score": round(score, 2), "label": label}


def _parse_time(time_str: str) -> datetime | None:
    """Best-effort parse of various time formats."""
    if not time_str:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%m-%d %H:%M"):
        try:
            return datetime.strptime(time_str, fmt)
        except ValueError:
            continue
    return None


async def get_sentiment_summary(stock_code: str, db: AsyncSession, days: int = 7) -> dict:
    """Aggregate sentiment summary for a stock over recent days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    result = await db.execute(
        select(NewsSentiment).where(
            NewsSentiment.stock_code == stock_code,
            NewsSentiment.analyzed_at >= cutoff,
        ).order_by(NewsSentiment.analyzed_at.desc())
    )
    items = result.scalars().all()

    if not items:
        return {"stock_code": stock_code, "count": 0, "avg_score": 0, "label": "neutral", "items": []}

    scores = [i.sentiment_score for i in items if i.sentiment_score is not None]
    avg = sum(scores) / len(scores) if scores else 0
    pos = sum(1 for s in scores if s > 0.15)
    neg = sum(1 for s in scores if s < -0.15)
    label = "positive" if avg > 0.15 else ("negative" if avg < -0.15 else "neutral")

    return {
        "stock_code": stock_code,
        "count": len(items),
        "avg_score": round(avg, 3),
        "label": label,
        "positive_count": pos,
        "negative_count": neg,
        "neutral_count": len(scores) - pos - neg,
        "items": [
            {
                "title": i.title,
                "source": i.source,
                "score": i.sentiment_score,
                "label": i.sentiment_label,
                "time": i.analyzed_at.isoformat() if i.analyzed_at else None,
            }
            for i in items[:20]
        ],
    }


async def detect_sentiment_shift(stock_code: str, db: AsyncSession) -> dict | None:
    """Compare recent 3-day sentiment vs prior 7-day. Returns shift info if significant."""
    now = datetime.now(timezone.utc)
    recent_cutoff = now - timedelta(days=3)
    prior_cutoff = now - timedelta(days=10)

    recent_result = await db.execute(
        select(NewsSentiment.sentiment_score).where(
            NewsSentiment.stock_code == stock_code,
            NewsSentiment.analyzed_at >= recent_cutoff,
        )
    )
    recent_scores = [r[0] for r in recent_result.all() if r[0] is not None]

    prior_result = await db.execute(
        select(NewsSentiment.sentiment_score).where(
            NewsSentiment.stock_code == stock_code,
            NewsSentiment.analyzed_at >= prior_cutoff,
            NewsSentiment.analyzed_at < recent_cutoff,
        )
    )
    prior_scores = [r[0] for r in prior_result.all() if r[0] is not None]

    if not recent_scores or not prior_scores:
        return None

    recent_avg = sum(recent_scores) / len(recent_scores)
    prior_avg = sum(prior_scores) / len(prior_scores)
    shift = recent_avg - prior_avg

    if abs(shift) < 0.3:
        return None

    return {
        "stock_code": stock_code,
        "recent_avg": round(recent_avg, 3),
        "prior_avg": round(prior_avg, 3),
        "shift": round(shift, 3),
        "direction": "improving" if shift > 0 else "deteriorating",
        "recent_count": len(recent_scores),
        "prior_count": len(prior_scores),
    }
