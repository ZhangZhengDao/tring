from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from backend.models.database import engine, ensure_schema_compat
from backend.models import Base
from backend.api import portfolio, watchlist, insights, chat, stock, memory, kline, auth, backtest, risk, simtrade, scheduler_api, scenario, ws, tasks, ontology, lineage, sentiment, twin, cases, universe, control


DEMO_USER_ID = "00000000-0000-0000-0000-000000000001"
DEMO_PORTFOLIO_ID = "00000000-0000-0000-0000-000000000002"


@asynccontextmanager
async def lifespan(app: FastAPI):
    from backend.models.database import AsyncSessionLocal

    # Create tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await ensure_schema_compat(conn)

    # Seed demo user + portfolio
    async with AsyncSessionLocal() as session:
        from backend.models import User, Portfolio
        from sqlalchemy import select

        user_result = await session.execute(
            select(User).where(User.user_id == DEMO_USER_ID)
        )
        if not user_result.scalars().first():
            session.add(User(user_id=DEMO_USER_ID, email="demo@stockmind.ai", risk_profile="balanced"))
            await session.flush()

        port_result = await session.execute(
            select(Portfolio).where(Portfolio.portfolio_id == DEMO_PORTFOLIO_ID)
        )
        if not port_result.scalars().first():
            session.add(Portfolio(portfolio_id=DEMO_PORTFOLIO_ID, user_id=DEMO_USER_ID, name="我的持仓"))

        # Seed UserMemory for demo user
        from backend.models import UserMemory
        mem_result = await session.execute(
            select(UserMemory).where(UserMemory.user_id == DEMO_USER_ID)
        )
        if not mem_result.scalars().first():
            session.add(UserMemory(user_id=DEMO_USER_ID))

        await session.commit()

    # Start scheduler
    try:
        from backend.services.scheduler import setup_scheduler
        setup_scheduler()
    except Exception as e:
        print(f"[main] Scheduler setup failed (non-fatal): {e}")

    yield

    try:
        from backend.services.scheduler import shutdown_scheduler
        shutdown_scheduler()
    except Exception:
        pass
    await engine.dispose()


app = FastAPI(
    title="StockMind API",
    description="AI 投资决策平台后端接口",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "https://*.vercel.app"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(portfolio.router)
app.include_router(watchlist.router)
app.include_router(insights.router)
app.include_router(chat.router)
app.include_router(stock.router)
app.include_router(memory.router)
app.include_router(kline.router)
app.include_router(auth.router)
app.include_router(backtest.router)
app.include_router(risk.router)
app.include_router(simtrade.router)
app.include_router(scheduler_api.router)
app.include_router(scenario.router)
app.include_router(ws.router)
app.include_router(tasks.router)
app.include_router(ontology.router)
app.include_router(twin.router)
app.include_router(lineage.router)
app.include_router(sentiment.router)
app.include_router(cases.router)
app.include_router(universe.router)
app.include_router(control.router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "StockMind API v2.0"}
