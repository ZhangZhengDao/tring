"""
Decision Lineage — tracks every pipeline run with steps, inputs, outputs, timing.
Provides full audit trail from data fetch → analysis → decision → outcome.
"""
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from backend.models import PipelineRun, PipelineStep
from backend.models.models import new_uuid


class PipelineTracker:
    """Context-manager-style tracker for pipeline execution lineage."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self._run_id: str | None = None
        self._step_starts: dict[str, datetime] = {}

    async def start_run(self, user_id: str, trigger: str) -> str:
        """Start a new pipeline run. Returns run_id."""
        run = PipelineRun(
            user_id=user_id,
            trigger=trigger,
            status="running",
        )
        self.db.add(run)
        await self.db.flush()
        self._run_id = str(run.run_id)
        return self._run_id

    async def start_step(self, step_name: str, input_summary: dict | None = None) -> str:
        """Start a step within the current run. Returns step_id."""
        if not self._run_id:
            raise ValueError("No active run. Call start_run() first.")

        now = datetime.now(timezone.utc)
        step = PipelineStep(
            run_id=self._run_id,
            step_name=step_name,
            status="running",
            input_summary=input_summary,
            started_at=now,
        )
        self.db.add(step)
        await self.db.flush()
        step_id = str(step.step_id)
        self._step_starts[step_id] = now
        return step_id

    async def complete_step(self, step_id: str, output_summary: dict | None = None) -> None:
        """Mark a step as completed with output summary."""
        result = await self.db.execute(
            select(PipelineStep).where(PipelineStep.step_id == step_id)
        )
        step = result.scalars().first()
        if not step:
            return

        now = datetime.now(timezone.utc)
        start = self._step_starts.get(step_id, now)
        duration = int((now - start).total_seconds() * 1000)

        step.status = "completed"
        step.output_summary = output_summary
        step.duration_ms = duration

    async def fail_step(self, step_id: str, error: str) -> None:
        """Mark a step as failed."""
        result = await self.db.execute(
            select(PipelineStep).where(PipelineStep.step_id == step_id)
        )
        step = result.scalars().first()
        if not step:
            return

        now = datetime.now(timezone.utc)
        start = self._step_starts.get(step_id, now)
        duration = int((now - start).total_seconds() * 1000)

        step.status = "failed"
        step.error = error
        step.duration_ms = duration

    async def skip_step(self, step_name: str, reason: str = "") -> str:
        """Record a skipped step."""
        if not self._run_id:
            raise ValueError("No active run.")

        step = PipelineStep(
            run_id=self._run_id,
            step_name=step_name,
            status="skipped",
            output_summary={"reason": reason} if reason else None,
            duration_ms=0,
        )
        self.db.add(step)
        await self.db.flush()
        return str(step.step_id)

    async def complete_run(self, summary: dict | None = None) -> None:
        """Mark the run as completed."""
        if not self._run_id:
            return

        result = await self.db.execute(
            select(PipelineRun).where(PipelineRun.run_id == self._run_id)
        )
        run = result.scalars().first()
        if run:
            run.status = "completed"
            run.completed_at = datetime.now(timezone.utc)
            run.summary = summary

    async def fail_run(self, error: str) -> None:
        """Mark the run as failed."""
        if not self._run_id:
            return

        result = await self.db.execute(
            select(PipelineRun).where(PipelineRun.run_id == self._run_id)
        )
        run = result.scalars().first()
        if run:
            run.status = "failed"
            run.completed_at = datetime.now(timezone.utc)
            run.summary = {"error": error}

    @property
    def run_id(self) -> str | None:
        return self._run_id


async def get_pipeline_runs(user_id: str, db: AsyncSession, limit: int = 20) -> list[dict]:
    """Get recent pipeline runs for a user."""
    result = await db.execute(
        select(PipelineRun)
        .where(PipelineRun.user_id == user_id)
        .order_by(PipelineRun.started_at.desc())
        .limit(limit)
    )
    runs = result.scalars().all()

    output = []
    for run in runs:
        # Get steps for this run
        step_result = await db.execute(
            select(PipelineStep)
            .where(PipelineStep.run_id == run.run_id)
            .order_by(PipelineStep.started_at)
        )
        steps = step_result.scalars().all()

        output.append({
            "run_id": str(run.run_id),
            "trigger": run.trigger,
            "status": run.status,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "duration_ms": int((run.completed_at - run.started_at).total_seconds() * 1000)
                if run.completed_at and run.started_at else None,
            "summary": run.summary,
            "steps": [
                {
                    "step_id": str(s.step_id),
                    "step_name": s.step_name,
                    "status": s.status,
                    "duration_ms": s.duration_ms,
                    "input_summary": s.input_summary,
                    "output_summary": s.output_summary,
                    "error": s.error,
                }
                for s in steps
            ],
        })

    return output
