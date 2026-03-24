"""
Operational Memory Service — PLTR-style persistent user memory.

Three layers:
1. Session memory  — inject recent conversation summaries into new chats
2. Fact extraction — after each conversation, AI extracts key facts → UserMemory
3. Decision memory — track insight adoption and record outcomes
"""
import json
from datetime import datetime
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models import UserMemory, Conversation, Insight
from backend.services.claude_service import _get_client


# ── Helper: get or create UserMemory ─────────────────────────────────────────

async def get_or_create_memory(user_id: str, db: AsyncSession) -> UserMemory:
    result = await db.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    mem = result.scalars().first()
    if not mem:
        mem = UserMemory(
            user_id=user_id,
            key_facts=[],
            adopted_decisions=[],
            inferred_risk="balanced",
            preference_summary="",
            playbook_patterns=[],
            calibration_profile={},
            recent_summaries=[],
        )
        db.add(mem)
        await db.flush()
    return mem


# ── Layer 1: Build memory context for system prompt ──────────────────────────

async def build_memory_context(user_id: str, db: AsyncSession) -> str:
    """
    Compose a memory block to inject into Claude's system prompt.
    Pulls from UserMemory: key_facts, recent_summaries, adopted_decisions.
    Returns an empty string if no memory exists yet.
    """
    result = await db.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    mem = result.scalars().first()
    if not mem:
        return ""

    parts = []

    if mem.key_facts:
        facts = "\n".join(f"• {f}" for f in mem.key_facts[-10:])
        parts.append(f"【关于用户的已知事实】\n{facts}")

    if mem.recent_summaries:
        summaries = "\n".join(
            f"• {s['date']}: {s['summary']}"
            for s in mem.recent_summaries[-3:]
        )
        parts.append(f"【近期对话摘要】\n{summaries}")

    if mem.preference_summary:
        parts.append(f"【用户行为偏好】\n{mem.preference_summary}")

    if mem.playbook_patterns:
        playbooks = "\n".join(
            f"• {p.get('title', '未命名案例')} / {p.get('review_window', '--')} / {p.get('return_pct', 0):+.2f}% / {p.get('verdict', 'unknown')}"
            for p in (mem.playbook_patterns or [])[-5:]
        )
        parts.append(f"【已学习到的策略复盘】\n{playbooks}")

    calibration = mem.calibration_profile or {}
    confidence_tracking = calibration.get("confidence_tracking") or {}
    weight_bias = calibration.get("weight_bias") or {}
    if confidence_tracking or weight_bias:
        snippets = []
        if confidence_tracking:
            latest_bucket = sorted(confidence_tracking.items())[-1]
            snippets.append(
                f"最近置信度桶 {latest_bucket[0]} 胜率 "
                f"{(latest_bucket[1].get('wins', 0) / max(latest_bucket[1].get('total', 1), 1)):.0%}"
            )
        if weight_bias.get("confidence_adjustment"):
            snippets.append(f"全局置信度偏置 {float(weight_bias.get('confidence_adjustment') or 0):+.2f}")
        analyzer_bias = weight_bias.get("analyzer_bias") or {}
        if analyzer_bias:
            top_analyzer = max(analyzer_bias.items(), key=lambda item: abs(float(item[1] or 0)))
            snippets.append(f"当前最强 analyzer 偏置 {top_analyzer[0]} {float(top_analyzer[1] or 0):+.2f}")
        if snippets:
            parts.append("【模型校准画像】\n" + "\n".join(f"• {item}" for item in snippets))

    adopted = [d for d in (mem.adopted_decisions or []) if d.get("adopted")]
    if adopted:
        decisions = "\n".join(
            f"• {d['date']} 采纳「{d['title']}」"
            + (f"，后续{'+' if d.get('outcome_pct', 0) >= 0 else ''}{d['outcome_pct']:.1f}%" if d.get('outcome_pct') is not None else "")
            for d in adopted[-5:]
        )
        parts.append(f"【历史决策记录】\n{decisions}")

    return "\n\n".join(parts)


# ── Layer 2: Extract facts after conversation ends ────────────────────────────

async def extract_and_save_facts(
    user_id: str,
    conv_id: str,
    messages: list,
) -> None:
    """
    After a conversation ends, ask Claude to:
    1. Summarize the conversation (1 sentence)
    2. Extract new key facts about the user
    3. Infer behavioral risk level

    Saves results into UserMemory and Conversation.summary.
    Runs as a background task — does not block the response.
    """
    if not messages or len(messages) < 2:
        return

    # Only use the last 10 messages to keep prompt short
    recent = messages[-10:]
    dialogue = "\n".join(
        f"{'用户' if m['role'] == 'user' else 'AI'}: {m['content'][:200]}"
        for m in recent
        if m.get("role") and m.get("content")
    )

    prompt = f"""以下是一段投资对话，请分析并输出 JSON（只输出 JSON）：

{dialogue}

输出格式：
{{
  "summary": "本次对话一句话摘要（30字以内）",
  "new_facts": ["从对话中新发现的用户偏好或关键信息，每条20字以内，最多3条"],
  "inferred_risk": "conservative/balanced/aggressive 三选一"
}}"""

    try:
        response = await _get_client().messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        from backend.services.claude_service import _strip_code_block
        raw = _strip_code_block(response.content[0].text)
        result = json.loads(raw)
    except Exception as e:
        print(f"[memory] fact extraction failed: {e}")
        return

    from backend.models.database import AsyncSessionLocal
    async with AsyncSessionLocal() as save_db:
        mem = await get_or_create_memory(user_id, save_db)

        # Update key_facts (deduplicate, keep latest 20)
        existing = list(dict.fromkeys(mem.key_facts or []))
        for fact in result.get("new_facts", []):
            if fact and fact not in existing:
                existing.append(fact)
        mem.key_facts = existing[-20:]

        # Update inferred_risk
        inferred = result.get("inferred_risk", "balanced")
        if inferred in ("conservative", "balanced", "aggressive"):
            mem.inferred_risk = inferred

        # Update recent_summaries (keep last 5)
        summary_text = result.get("summary", "")
        if summary_text:
            summaries = list(mem.recent_summaries or [])
            summaries.append({
                "date": datetime.now().strftime("%Y-%m-%d"),
                "conv_id": conv_id,
                "summary": summary_text,
            })
            mem.recent_summaries = summaries[-5:]

        # Save summary to Conversation record
        conv_result = await save_db.execute(
            select(Conversation).where(Conversation.conv_id == conv_id)
        )
        conv = conv_result.scalars().first()
        if conv:
            conv.summary = summary_text

        await save_db.commit()
        print(f"[memory] saved facts for user {user_id}: {result.get('new_facts')}")


# ── Layer 3: Record insight decision → update memory ─────────────────────────

async def record_insight_decision(
    user_id: str,
    insight: Insight,
    adopted: bool,
    db: AsyncSession,
) -> None:
    """
    Called when user adopts or rejects an insight.
    Logs the decision into UserMemory.adopted_decisions.
    Also updates preference_summary via AI inference.
    """
    mem = await get_or_create_memory(user_id, db)

    decisions = list(mem.adopted_decisions or [])
    decisions.append({
        "insight_id": str(insight.insight_id),
        "title": insight.title,
        "related_stock": insight.related_stock,
        "urgency": insight.urgency,
        "adopted": adopted,
        "adopted_option": insight.adopted_option,
        "confidence": insight.confidence,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "outcome_pct": None,  # filled later by outcome tracker
    })
    mem.adopted_decisions = decisions[-50:]  # keep last 50

    # Refresh preference_summary every 5 decisions
    if len(decisions) % 5 == 0:
        await _refresh_preference_summary(mem, db)

    await db.commit()


async def _refresh_preference_summary(mem: UserMemory, db: AsyncSession) -> None:
    """Ask AI to summarize user's decision patterns."""
    decisions = mem.adopted_decisions or []
    if len(decisions) < 3:
        return

    adopted_titles = [d["title"] for d in decisions if d.get("adopted")]
    rejected_titles = [d["title"] for d in decisions if not d.get("adopted")]

    prompt = f"""根据以下用户的投资决策记录，用一句话总结其偏好特征（30字以内）：

采纳的建议：{adopted_titles[-10:]}
拒绝的建议：{rejected_titles[-10:]}

只输出一句话总结，不要其他内容。"""

    try:
        response = await _get_client().messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=100,
            messages=[{"role": "user", "content": prompt}],
        )
        mem.preference_summary = response.content[0].text.strip()
    except Exception as e:
        print(f"[memory] preference refresh failed: {e}")


# ── Layer 3b: Fill outcome_pct for past decisions ────────────────────────────

async def update_decision_outcomes(user_id: str, db: AsyncSession) -> None:
    """
    Called by a periodic task (e.g. weekly Celery job).
    For each adopted decision without outcome_pct, look up the related
    holding's current pnl vs. the date of the decision.
    """
    from backend.models import Portfolio, Holding
    mem = await get_or_create_memory(user_id, db)
    if not mem:
        return

    decisions = mem.adopted_decisions or []
    updated = False

    # Get current holdings for price reference
    portfolio_result = await db.execute(
        select(Portfolio).where(Portfolio.user_id == user_id)
    )
    portfolio = portfolio_result.scalars().first()
    if not portfolio:
        return

    holdings_result = await db.execute(
        select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
    )
    holdings = {h.stock_code: h for h in holdings_result.scalars().all()}

    for decision in decisions:
        if decision.get("outcome_pct") is not None:
            continue
        stock = decision.get("related_stock")
        if stock and stock in holdings:
            h = holdings[stock]
            decision["outcome_pct"] = round(h.pnl_pct, 2)
            updated = True

    if updated:
        mem.adopted_decisions = decisions
        await db.commit()
        print(f"[memory] updated outcomes for user {user_id}")
