"""Control console API aggregating cases, lineage, actions, and chat prompts."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import get_db
from backend.services.decision_case_service import list_cases
from backend.services.digital_twin import get_portfolio_twin_context
from backend.services.execution_service import list_action_runs
from backend.services.lineage_service import get_pipeline_runs
from backend.services.market_state import detect_market_state


router = APIRouter(prefix="/api/control", tags=["control"])


@router.get("/{user_id}")
async def get_control_console(user_id: str, db: AsyncSession = Depends(get_db)):
    cases = await list_cases(user_id, db, limit=8)
    actions = await list_action_runs(user_id, db, limit=10)
    runs = await get_pipeline_runs(user_id, db, limit=8)
    twin_context = await get_portfolio_twin_context(user_id, db, refresh=False)
    market_state = await detect_market_state(db=db)

    prompts = []
    for item in cases[:4]:
        prompts.append({
            "case_id": item["case_id"],
            "label": f"解释 {item['title']}",
            "prompt": f"请解释决策案例「{item['title']}」的核心 thesis、关键证据、regime 判断，以及为什么推荐 {item['recommendation']}。",
        })
        if item.get("primary_stock_code"):
            prompts.append({
                "case_id": item["case_id"],
                "label": f"执行 {item['primary_stock_code']}",
                "prompt": f"基于决策案例「{item['title']}」，为 {item['primary_stock_code']} 给出一份具体的模拟执行方案，包含仓位、分批、止损和复盘点。",
            })

    return {
        "market_state": market_state,
        "twin_context": twin_context,
        "cases": cases,
        "actions": actions,
        "runs": runs,
        "chat_prompts": prompts[:8],
    }
