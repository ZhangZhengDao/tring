"""API endpoints for managing scheduled tasks."""
from fastapi import APIRouter
from backend.services.scheduler import scheduler

router = APIRouter(prefix="/api/scheduler", tags=["scheduler"])

@router.get("/jobs")
async def list_jobs():
    """List all scheduled jobs and their next run times."""
    jobs = []
    for job in scheduler.get_jobs():
        jobs.append({
            "id": job.id,
            "name": job.name or job.id,
            "next_run": job.next_run_time.isoformat() if job.next_run_time else None,
            "trigger": str(job.trigger),
        })
    return {"jobs": jobs, "running": scheduler.running}

@router.post("/trigger/{job_id}")
async def trigger_job(job_id: str):
    """Manually trigger a scheduled job."""
    job = scheduler.get_job(job_id)
    if not job:
        return {"error": "Job not found"}
    job.modify(next_run_time=None)  # Run immediately
    return {"message": f"Job {job_id} triggered"}

@router.get("/cache/stats")
async def cache_stats():
    """Get cache statistics."""
    from backend.services.cache import get_cache
    c = await get_cache()
    if hasattr(c, '_data'):
        return {"type": "dict", "keys": len(c._data)}
    try:
        info = await c.info("memory")
        return {"type": "redis", "used_memory": info.get("used_memory_human", "unknown")}
    except Exception:
        return {"type": "redis", "status": "connected"}
