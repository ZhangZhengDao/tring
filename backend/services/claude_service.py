"""
Claude API service — wraps all Anthropic calls for StockMind.
- Watchlist scoring: claude-haiku-4-5 (cost-efficient batch)
- News impact analysis: claude-sonnet-4-6 (quality)
- User chat: claude-sonnet-4-6 streaming (quality)
"""
import json
import re
from typing import AsyncGenerator
import anthropic
from backend.config import settings


def _strip_code_block(raw: str) -> str:
    """Strip markdown code blocks from Claude's JSON output."""
    raw = raw.strip()
    m = re.match(r"^```(?:json)?\s*\n?(.*?)```\s*$", raw, re.DOTALL)
    if m:
        return m.group(1).strip()
    return raw

_client: anthropic.AsyncAnthropic | None = None


def _get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic(
            api_key=settings.anthropic_api_key,
            base_url=settings.anthropic_base_url,
        )
    return _client


# ── Watchlist Scoring ─────────────────────────────────────────────────────────

async def analyze_watchlist_stock(stock_code: str, user_portfolio: dict, market_data: dict) -> dict:
    """
    Score a single watchlist stock using claude-haiku (纯技术面分析).
    Returns structured JSON with score, signal, reason, etc.
    """
    tech = market_data.get("technical", {})
    ma = tech.get("ma", {})
    macd = tech.get("macd", {})
    kdj = tech.get("kdj", {})
    boll = tech.get("boll", {})
    atr = tech.get("atr", {})
    vwap = tech.get("vwap", {})
    fib = tech.get("fibonacci", {})

    # Check if user already holds this stock
    holdings = user_portfolio.get("holdings", [])
    held = next((h for h in holdings if h.get("code") == stock_code), None)
    if held:
        hold_context = f"""注意：用户已持有该股票！
持仓信息：仓位 {held.get('weight', 0):.1f}%，成本价 {held.get('cost_price', held.get('cost', 'N/A'))}，盈亏 {held.get('pnl_pct', 0):+.1f}%
请基于技术面判断应该「加仓」「持有」还是「减仓」，而非是否买入。
- signal 用 "buy" 表示建议加仓，"wait" 表示持有观望，"avoid" 表示建议减仓"""
    else:
        hold_context = "用户未持有该股票，请判断当前是否适合买入。"

    prompt = f"""你是一名纯技术分析师。仅基于以下技术指标分析该股票，不要考虑基本面。

{hold_context}

【股票技术数据】
代码：{stock_code}，当前价：{market_data.get("price", "N/A")}
日涨跌：{market_data.get("change_pct", 0):.2f}%，换手率：{market_data.get("turnover_rate", 0):.2f}%

【均线系统】
MA5={ma.get("ma5")}  MA10={ma.get("ma10")}  MA20={ma.get("ma20")}  MA60={ma.get("ma60")}
排列状态：{ma.get("alignment", "unknown")}

【MACD(12,26,9)】
DIF={macd.get("dif", 0)}  DEA={macd.get("dea", 0)}  柱状图={macd.get("histogram", 0)}
信号：{macd.get("signal", "neutral")}

【RSI(14)】{tech.get("rsi", "--")}

【KDJ(9,3,3)】
K={kdj.get("k", "--")}  D={kdj.get("d", "--")}  J={kdj.get("j", "--")}

【布林带(20,2)】
上轨={boll.get("upper", "--")}  中轨={boll.get("mid", "--")}  下轨={boll.get("lower", "--")}
当前位置：{boll.get("position", "mid")}

【ATR(14) — 波动幅度】
ATR={atr.get("atr", "--")}  波动率={atr.get("atr_pct", "--")}%  波动级别={atr.get("volatility", "--")}
2倍ATR止损参考：{atr.get("stop_loss_ref", "--")}  3倍ATR止盈参考：{atr.get("take_profit_ref", "--")}

【VWAP(20日) — 成交量加权均价】
VWAP={vwap.get("vwap", "--")}  偏离度={vwap.get("deviation_pct", "--")}%  位置={vwap.get("position", "--")}

【Fibonacci 回撤位】
近期高点={fib.get("swing_high", "--")}  低点={fib.get("swing_low", "--")}  趋势={fib.get("trend", "--")}
最近支撑={fib.get("nearest_support", "--")}  最近阻力={fib.get("nearest_resistance", "--")}
回撤位：{json.dumps(fib.get("levels", {}), ensure_ascii=False)}

【量价】
量比（5日/20日均量）：{tech.get("volume_ratio", 1.0)}
近60日价格位置：{tech.get("price_position", 50)}%（0=最低 100=最高）
支撑位：{tech.get("support", "--")}  压力位：{tech.get("resistance", "--")}

【近期新闻事件】
{chr(10).join(f"• {n.get('title','')}" for n in market_data.get("news", [])) or "无近期新闻"}

【用户持仓】
{json.dumps(user_portfolio, ensure_ascii=False)}

输出 JSON（只输出 JSON，不要其他内容）：
{{
  "score": 0到100的整数,
  "signal": "buy或wait或avoid",
  "title": "一句话技术结论（20字以内）",
  "reason": "技术分析详情（80字以内，必须引用具体指标数值，如已持有需说明加仓/持有/减仓理由）",
  "suggested_weight": "建议仓位如8-12%，不建议则为null",
  "reference_price": "参考买入价区间（基于Fibonacci支撑位/VWAP），不建议则为null",
  "stop_loss": "止损价参考（优先用2倍ATR，辅以Fibonacci支撑位），不建议则为null",
  "key_risks": ["技术风险1", "技术风险2"]
}}"""

    response = await _get_client().messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=600,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = _strip_code_block(response.content[0].text)
    return json.loads(raw)


# ── News Impact Analysis ──────────────────────────────────────────────────────

async def analyze_news_impact(news_content: str, user_portfolio: dict) -> dict:
    """
    Analyze news impact on user's portfolio using claude-sonnet (触发器 Step 3).
    Returns insight JSON or None if not relevant.
    """
    system = f"""你是用户的专属股票投资分析师。
用户当前持仓：{json.dumps(user_portfolio, ensure_ascii=False)}
分析新闻对该用户持仓的具体影响，输出结构化 JSON。"""

    prompt = f"""新闻内容：{news_content}

输出 JSON：
{{
  "is_relevant": true或false,
  "urgency": "urgent或warn或opportunity或info",
  "affected_stocks": ["受影响的持仓股票代码"],
  "title": "推送标题（30字以内，含具体数字）",
  "body": "详细说明（120字以内）",
  "actions": [{{"label": "按钮文字", "prompt": "用户点击后的提问"}}]
}}"""

    response = await _get_client().messages.create(
        model="claude-sonnet-4-6",
        max_tokens=700,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = _strip_code_block(response.content[0].text)
    return json.loads(raw)


# ── AI Chat (Streaming SSE) ───────────────────────────────────────────────────

async def chat_with_context(
    messages: list,
    portfolio: dict,
    risk_profile: str = "balanced",
    memory_context: str = "",
    case_context: str = "",
) -> AsyncGenerator[str, None]:
    """
    Streaming chat with user's portfolio + operational memory injected into system prompt.
    Uses claude-sonnet-4-6 for quality.
    """
    memory_block = f"\n{memory_context}\n" if memory_context else ""
    case_block = f"\n{case_context}\n" if case_context else ""

    system = f"""你是用户的专属技术分析师，擅长均线、MACD、RSI、KDJ、布林带、ATR、VWAP、Fibonacci回撤等技术指标分析。风格专业但易懂。你拥有关于该用户的持续记忆，能记住过去的对话和决策。
{memory_block}
{case_block}
【用户当前持仓】
{json.dumps(portfolio, ensure_ascii=False)}

【用户风险偏好】
{risk_profile}

【回答规则】
1. 所有建议必须基于技术面分析（均线、MACD、RSI、KDJ、布林带、ATR、VWAP、Fibonacci、量价关系）
2. 给出具体价格参考（优先用Fibonacci回撤位和VWAP，止损用2倍ATR，如"Fib支撑 178，VWAP 185，2xATR止损 172"）
3. 给出建仓/减仓的仓位比例建议
4. 说明技术逻辑（如"MACD金叉+量价配合"）并提示主要风险
5. 禁止使用"请咨询专业人士"等回避性表述
6. 不要做基本面分析（不谈 PE、净利润、营收等）
7. 如有历史对话记录，主动关联之前的讨论
8. 如果提供了“当前讨论的决策案例”，优先围绕该案例回答，必须显式引用 thesis / evidence / regime / twin / risk / review 中至少两类上下文
9. 当用户询问是否执行、如何执行、是否应该推迟时，要先结合案例里的 regime、twin crowding、风险上限来判断，再给出动作建议
10. 如果案例已有可执行动作，优先基于这些动作推演，不要偏离案例上下文重新发明完全无关的建议
11. 回答控制在 220 字以内"""

    # Filter to only valid message format
    valid_messages = [
        {"role": m["role"], "content": m["content"]}
        for m in messages
        if m.get("role") in ("user", "assistant") and m.get("content")
    ]

    # Use non-streaming with retry (proxy's streaming channel is unstable)
    import asyncio
    last_error = None
    for attempt in range(3):
        try:
            response = await _get_client().messages.create(
                model="claude-sonnet-4-6",
                max_tokens=600,
                system=system,
                messages=valid_messages,
            )
            full_text = response.content[0].text
            # Yield in chunks for SSE frontend
            chunk_size = 4
            for i in range(0, len(full_text), chunk_size):
                yield full_text[i:i + chunk_size]
            return
        except Exception as e:
            last_error = e
            if attempt < 2:
                await asyncio.sleep(1)
    raise last_error


# ── Portfolio Health Analysis ─────────────────────────────────────────────────

async def analyze_portfolio_health(portfolio: dict) -> dict:
    """
    Generate portfolio health score and AI recommendations.
    Called once daily per user (result cached).
    """
    prompt = f"""从技术面角度分析以下投资组合的健康状况（均线趋势、仓位集中度、盈亏状态），给出评分和建议。

【持仓数据】
{json.dumps(portfolio, ensure_ascii=False)}

输出 JSON：
{{
  "health_score": 0到100的整数,
  "risk_score": 0到100的整数（越高风险越大）,
  "summary": "技术面整体评价（50字以内）",
  "recommendations": [
    {{"action": "reduce或add或hold或sell", "stock": "股票代码", "reason": "技术面理由（30字以内）"}}
  ],
  "risk_warnings": ["技术面风险提示1", "技术面风险提示2"]
}}"""

    response = await _get_client().messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=800,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = _strip_code_block(response.content[0].text)
    return json.loads(raw)
