"""
Scheduled tasks — runs watchlist scans and insight generation automatically.
Uses APScheduler with AsyncIO.
"""
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import datetime, timezone

scheduler = AsyncIOScheduler()

async def scheduled_watchlist_scan():
    """Scan all users' watchlists. Runs on trading days at 9:35, 11:35, 15:05."""
    from backend.models.database import AsyncSessionLocal
    from backend.models import Watchlist, User
    from sqlalchemy import select
    from backend.api.watchlist import run_stock_scan

    print(f"[scheduler] Starting scheduled watchlist scan at {datetime.now(timezone.utc)}")
    try:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Watchlist))
            items = result.scalars().all()
            for w in items:
                try:
                    await run_stock_scan(str(w.watch_id), str(w.user_id), w.stock_code)
                except Exception as e:
                    print(f"[scheduler] Error scanning {w.stock_code}: {e}")
        print(f"[scheduler] Completed scan of {len(items)} stocks")
    except Exception as e:
        print(f"[scheduler] Scan failed: {e}")

async def scheduled_task_monitor():
    """Check pending decision tasks for all users. Runs every 10 min during trading hours."""
    from backend.models.database import AsyncSessionLocal
    from backend.models import DecisionTask, User
    from sqlalchemy import select
    from backend.services.task_monitor import check_pending_tasks, create_trigger_insight

    print(f"[scheduler] Starting task condition check at {datetime.now(timezone.utc)}")
    try:
        async with AsyncSessionLocal() as db:
            # Get users with pending tasks
            result = await db.execute(
                select(DecisionTask.user_id).where(DecisionTask.status == "pending").distinct()
            )
            user_ids = [row[0] for row in result.all()]
            total_triggered = 0
            for uid in user_ids:
                try:
                    triggered = await check_pending_tasks(str(uid), db)
                    for t in triggered:
                        await create_trigger_insight(str(uid), t, db)
                        total_triggered += 1
                except Exception as e:
                    print(f"[scheduler] Error checking tasks for {uid}: {e}")
        print(f"[scheduler] Task check complete: {total_triggered} tasks triggered for {len(user_ids)} users")
    except Exception as e:
        print(f"[scheduler] Task monitor failed: {e}")


async def scheduled_market_state_check():
    """Update cached market state. Runs every 30 min during trading hours."""
    from backend.services.market_state import detect_market_state
    try:
        state = await detect_market_state()
        print(f"[scheduler] Market state: {state.get('state')} (confidence={state.get('confidence')})")
    except Exception as e:
        print(f"[scheduler] Market state check failed: {e}")


async def scheduled_ontology_refresh():
    """Refresh ontology for all users' holdings. Runs weekly on Sunday."""
    from backend.models.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select
    from backend.services.ontology_service import refresh_ontology_for_holdings

    print(f"[scheduler] Starting weekly ontology refresh at {datetime.now(timezone.utc)}")
    try:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(User))
            users = result.scalars().all()
            total = 0
            for user in users:
                try:
                    count = await refresh_ontology_for_holdings(str(user.user_id), db)
                    total += count
                except Exception as e:
                    print(f"[scheduler] Ontology refresh error for {user.user_id}: {e}")
        print(f"[scheduler] Ontology refresh complete: {total} stocks updated")
    except Exception as e:
        print(f"[scheduler] Ontology refresh failed: {e}")


async def scheduled_insight_scan():
    """Generate insights for all users. Runs at 15:10 after market close."""
    from backend.models.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select
    from backend.services.proactive_engine import run_proactive_scan

    print(f"[scheduler] Starting scheduled insight generation at {datetime.now(timezone.utc)}")
    try:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(User))
            users = result.scalars().all()
            for user in users:
                try:
                    await run_proactive_scan(str(user.user_id), db, trigger="scheduled_scan")
                except Exception as e:
                    print(f"[scheduler] Error generating insights for {user.user_id}: {e}")
        print(f"[scheduler] Completed insight generation for {len(users)} users")
    except Exception as e:
        print(f"[scheduler] Insight generation failed: {e}")

async def scheduled_sentiment_scan():
    """Score news sentiment for all watchlist + holdings. Runs twice daily during trading hours."""
    from backend.models.database import AsyncSessionLocal
    from backend.models import Watchlist, Holding, Portfolio
    from sqlalchemy import select
    from backend.services.news_sentiment import fetch_and_score

    print(f"[scheduler] Starting sentiment scan at {datetime.now(timezone.utc)}")
    try:
        async with AsyncSessionLocal() as db:
            # Collect all unique stock codes
            codes = set()
            w_result = await db.execute(select(Watchlist.stock_code))
            for row in w_result.all():
                codes.add(row[0])

            p_result = await db.execute(select(Holding.stock_code))
            for row in p_result.all():
                codes.add(row[0])

            total = 0
            for code in codes:
                try:
                    results = await fetch_and_score(code, db, count=5)
                    total += len(results)
                except Exception as e:
                    print(f"[scheduler] Sentiment scan error for {code}: {e}")
        print(f"[scheduler] Sentiment scan complete: {total} items scored for {len(codes)} stocks")
    except Exception as e:
        print(f"[scheduler] Sentiment scan failed: {e}")


async def scheduled_case_reviews():
    """Run due T+1/T+5/T+20 reviews for all users."""
    from backend.models.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select
    from backend.services.decision_case_service import run_due_case_reviews

    print(f"[scheduler] Starting due case reviews at {datetime.now(timezone.utc)}")
    try:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(User.user_id))
            user_ids = [row[0] for row in result.all()]
            total = 0
            for user_id in user_ids:
                try:
                    total += len(await run_due_case_reviews(str(user_id), db))
                except Exception as e:
                    print(f"[scheduler] Case review error for {user_id}: {e}")
        print(f"[scheduler] Case reviews complete: {total} review(s)")
    except Exception as e:
        print(f"[scheduler] Case reviews failed: {e}")


def setup_scheduler():
    """Configure and start the scheduler. Called from app lifespan."""
    # Watchlist scan: Trading hours (China time UTC+8)
    # 9:35 AM, 11:35 AM, 3:05 PM CST = 1:35, 3:35, 7:05 UTC
    scheduler.add_job(
        scheduled_watchlist_scan,
        CronTrigger(hour="1,3,7", minute="35,35,5", day_of_week="mon-fri"),
        id="watchlist_scan",
        replace_existing=True,
    )

    # Task condition monitor: Every 10 min during trading hours
    # 9:30-11:30 and 13:00-15:00 CST = 1:30-3:30 and 5:00-7:00 UTC
    scheduler.add_job(
        scheduled_task_monitor,
        CronTrigger(hour="1-3,5-7", minute="*/10", day_of_week="mon-fri"),
        id="task_monitor",
        replace_existing=True,
    )

    # Insight generation: After market close 3:10 PM CST = 7:10 UTC
    scheduler.add_job(
        scheduled_insight_scan,
        CronTrigger(hour=7, minute=10, day_of_week="mon-fri"),
        id="insight_scan",
        replace_existing=True,
    )

    # Market state check: Every 30 min during trading hours
    scheduler.add_job(
        scheduled_market_state_check,
        CronTrigger(hour="1-3,5-7", minute="*/30", day_of_week="mon-fri"),
        id="market_state_check",
        replace_existing=True,
    )

    # Ontology refresh: Weekly on Sunday at 20:00 CST = 12:00 UTC
    scheduler.add_job(
        scheduled_ontology_refresh,
        CronTrigger(hour=12, minute=0, day_of_week="sun"),
        id="ontology_refresh",
        replace_existing=True,
    )

    # Sentiment scan: Twice daily during trading hours (10:00, 14:00 CST = 2:00, 6:00 UTC)
    scheduler.add_job(
        scheduled_sentiment_scan,
        CronTrigger(hour="2,6", minute=0, day_of_week="mon-fri"),
        id="sentiment_scan",
        replace_existing=True,
    )

    scheduler.add_job(
        scheduled_case_reviews,
        CronTrigger(hour="10", minute=15, day_of_week="mon-fri"),
        id="case_reviews",
        replace_existing=True,
    )

    scheduler.start()
    print("[scheduler] Scheduler started with trading-hour jobs")

def shutdown_scheduler():
    """Gracefully shutdown scheduler."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        print("[scheduler] Scheduler stopped")
