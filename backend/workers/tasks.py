"""Celery task entrypoints that mirror the built-in scheduler jobs."""
from __future__ import annotations

import asyncio

from backend.services.scheduler import (
    scheduled_insight_scan,
    scheduled_market_state_check,
    scheduled_ontology_refresh,
    scheduled_sentiment_scan,
    scheduled_task_monitor,
    scheduled_watchlist_scan,
)
from backend.workers.celery_app import celery_app


def _run(coro):
    return asyncio.run(coro)


@celery_app.task(name="stockmind.watchlist_scan")
def run_watchlist_scan():
    _run(scheduled_watchlist_scan())
    return {"status": "ok", "job": "watchlist_scan"}


@celery_app.task(name="stockmind.task_monitor")
def run_task_monitor():
    _run(scheduled_task_monitor())
    return {"status": "ok", "job": "task_monitor"}


@celery_app.task(name="stockmind.market_state_check")
def run_market_state_check():
    _run(scheduled_market_state_check())
    return {"status": "ok", "job": "market_state_check"}


@celery_app.task(name="stockmind.ontology_refresh")
def run_ontology_refresh():
    _run(scheduled_ontology_refresh())
    return {"status": "ok", "job": "ontology_refresh"}


@celery_app.task(name="stockmind.insight_scan")
def run_insight_scan():
    _run(scheduled_insight_scan())
    return {"status": "ok", "job": "insight_scan"}


@celery_app.task(name="stockmind.sentiment_scan")
def run_sentiment_scan():
    _run(scheduled_sentiment_scan())
    return {"status": "ok", "job": "sentiment_scan"}
