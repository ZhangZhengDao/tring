import json
import asyncio
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import get_db, Conversation, Portfolio, Holding
from backend.models.database import AsyncSessionLocal
from backend.services.claude_service import chat_with_context
from backend.services.decision_case_service import get_case_detail
from backend.services.memory_service import build_memory_context, extract_and_save_facts

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatMessage(BaseModel):
    role: str  # user / assistant
    content: str


class ChatRequest(BaseModel):
    messages: List[ChatMessage]
    conv_id: Optional[str] = None
    case_id: Optional[str] = None


async def get_portfolio_snapshot(user_id: str, db: AsyncSession) -> dict:
    """Build portfolio JSON snapshot for Claude system prompt."""
    result = await db.execute(
        select(Portfolio).where(Portfolio.user_id == user_id)
    )
    portfolio = result.scalars().first()
    if not portfolio:
        return {}

    holdings_result = await db.execute(
        select(Holding).where(Holding.portfolio_id == portfolio.portfolio_id)
    )
    holdings = holdings_result.scalars().all()

    return {
        "total_value": portfolio.total_value,
        "total_cost": portfolio.total_cost,
        "pnl_pct": ((portfolio.total_value - portfolio.total_cost) / portfolio.total_cost * 100)
        if portfolio.total_cost > 0
        else 0,
        "holdings": [
            {
                "code": h.stock_code,
                "name": h.stock_name,
                "shares": h.shares,
                "cost_price": h.cost_price,
                "current_price": h.current_price,
                "weight": round(h.weight or 0, 1),
                "pnl_pct": round(h.pnl_pct or 0, 2),
                "industry": h.industry,
                "ai_signal": h.ai_signal,
            }
            for h in holdings
        ],
    }


def _compact_json(value, limit: int = 240) -> str:
    if value in (None, "", [], {}):
        return "-"
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else f"{text[:limit]}..."


async def get_case_chat_context(user_id: str, case_id: str, db: AsyncSession) -> tuple[dict, str]:
    case = await get_case_detail(case_id, db)
    if not case or case.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="Case not found")

    evidence_lines = []
    for item in (case.get("evidence_summary") or [])[:4]:
        source = item.get("source") or "unknown"
        if source == "digital_twin":
            detail = (
                f"criticality={item.get('criticality_score')} crowding={item.get('crowding_risk')} "
                f"shared={','.join(item.get('shared_relations') or []) or '-'}"
            )
        elif source == "risk_engine":
            detail = (
                f"risk_score={item.get('risk_score')} "
                f"position_cap={item.get('position_cap')} "
                f"warnings={_compact_json(item.get('warnings') or [], 160)}"
            )
        elif source == "regime_engine":
            detail = (
                f"state={item.get('state')} tone={item.get('tone')} "
                f"size_multiplier={item.get('size_multiplier')}"
            )
        else:
            detail = _compact_json(item, 200)
        evidence_lines.append(f"- {source}: {detail}")

    action_lines = [
        f"- {item.get('label')}: action={item.get('action')} impact={item.get('impact') or '-'}"
        for item in (case.get("action_options") or [])[:4]
    ]
    review_lines = [
        f"- {item.get('review_window')}: status={item.get('status')} return={item.get('return_pct')}"
        for item in (case.get("reviews") or [])[-3:]
    ]

    case_context = f"""【当前讨论的决策案例】
case_id: {case.get("case_id")}
标题: {case.get("title")}
阶段/状态: {case.get("lifecycle_stage")} / {case.get("status")}
类型: {case.get("case_type")}
标的: {case.get("primary_stock_name") or case.get("primary_stock_code") or "组合级"}
主动作: {case.get("primary_action")}
推荐: {case.get("recommendation")}
置信度: {case.get("confidence")}

【Case Thesis】
{case.get("thesis") or "-"}

【Regime Snapshot】
{_compact_json(case.get("regime_snapshot") or {}, 320)}

【Twin Snapshot】
{_compact_json(case.get("twin_snapshot") or {}, 360)}

【Risk Snapshot】
{_compact_json(case.get("risk_snapshot") or {}, 360)}

【关键证据】
{chr(10).join(evidence_lines) if evidence_lines else "-"}

【可执行动作】
{chr(10).join(action_lines) if action_lines else "-"}

【最近执行/结果】
latest_action: {_compact_json(case.get("latest_action"), 160)}
latest_review: {_compact_json(case.get("latest_review"), 160)}
outcome_summary: {_compact_json(case.get("outcome_summary") or {}, 220)}
learning_summary: {_compact_json(case.get("learning_summary") or {}, 220)}

【复盘窗口】
{chr(10).join(review_lines) if review_lines else "-"}
"""
    return case, case_context


@router.post("/{user_id}")
async def chat(
    user_id: str,
    body: ChatRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """AI 对话（流式 SSE 响应）。携带操作记忆，对话结束后异步提炼事实。"""
    from backend.models import User

    user_result = await db.execute(select(User).where(User.user_id == user_id))
    user = user_result.scalars().first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    portfolio_snapshot = await get_portfolio_snapshot(user_id, db)
    case_detail = None
    case_context = ""
    if body.case_id:
        case_detail, case_context = await get_case_chat_context(user_id, body.case_id, db)
        portfolio_snapshot = {
            **portfolio_snapshot,
            "decision_case": {
                "case_id": case_detail.get("case_id"),
                "title": case_detail.get("title"),
                "primary_stock_code": case_detail.get("primary_stock_code"),
                "lifecycle_stage": case_detail.get("lifecycle_stage"),
                "status": case_detail.get("status"),
            },
        }
    messages = [m.model_dump() for m in body.messages]
    risk_profile = user.risk_profile

    # Load operational memory context
    memory_context = await build_memory_context(user_id, db)

    # Create / load conversation record before streaming starts
    if body.conv_id:
        conv_result = await db.execute(
            select(Conversation).where(Conversation.conv_id == body.conv_id)
        )
        conv = conv_result.scalars().first()
        if conv:
            conv.messages = messages
            conv.portfolio_snapshot = portfolio_snapshot
            await db.commit()
        conv_id = body.conv_id
    else:
        conv = Conversation(
            user_id=user_id,
            messages=messages,
            portfolio_snapshot=portfolio_snapshot,
        )
        db.add(conv)
        await db.commit()
        await db.refresh(conv)
        conv_id = str(conv.conv_id)

    has_memory = bool(memory_context)

    # Generator uses its own session — avoids closed-session bug
    async def event_stream():
        full_response = ""
        try:
            # Send memory status flag so frontend can show indicator
            yield f"data: {json.dumps({'has_memory': has_memory, 'conv_id': conv_id, 'case_id': body.case_id, 'case_title': case_detail.get('title') if case_detail else None})}\n\n"

            async for chunk in chat_with_context(
                messages, portfolio_snapshot, risk_profile, memory_context, case_context=case_context
            ):
                full_response += chunk
                yield f"data: {json.dumps({'text': chunk, 'conv_id': conv_id})}\n\n"

            # Save assistant reply with a fresh session
            async with AsyncSessionLocal() as save_db:
                conv_result = await save_db.execute(
                    select(Conversation).where(Conversation.conv_id == conv_id)
                )
                saved_conv = conv_result.scalars().first()
                if saved_conv:
                    updated = list(saved_conv.messages or [])
                    updated.append({"role": "assistant", "content": full_response})
                    saved_conv.messages = updated
                    await save_db.commit()

            # Async: extract facts and update memory (non-blocking)
            all_messages = list(messages) + [{"role": "assistant", "content": full_response}]
            asyncio.ensure_future(
                extract_and_save_facts(user_id, conv_id, all_messages)
            )

            yield f"data: {json.dumps({'done': True})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{user_id}/history")
async def get_conversations(user_id: str, limit: int = 10, db: AsyncSession = Depends(get_db)):
    """获取对话历史列表。"""
    result = await db.execute(
        select(Conversation)
        .where(Conversation.user_id == user_id)
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
    )
    convs = result.scalars().all()
    return [
        {
            "conv_id": str(c.conv_id),
            "message_count": len(c.messages) if c.messages else 0,
            "last_message": c.messages[-1]["content"][:50] if c.messages else "",
            "created_at": c.created_at.isoformat(),
            "updated_at": c.updated_at.isoformat(),
        }
        for c in convs
    ]
