"""
Workflow DAG Engine — defines analysis as a directed acyclic graph.
Steps run in parallel where dependencies allow; conditional branches skip unnecessary work.
"""
import asyncio
from dataclasses import dataclass, field
from typing import Callable, Optional, Any
from backend.services.lineage_service import PipelineTracker


@dataclass
class DAGNode:
    """A single node in the analysis DAG."""
    name: str
    func: Callable  # async fn(context: dict) -> dict
    depends_on: list[str] = field(default_factory=list)
    condition: Optional[Callable] = None  # sync fn(context: dict) -> bool; skip if False


class DAGRunner:
    """Execute a DAG of analysis steps with parallel execution and lineage tracking."""

    def __init__(self, nodes: list[DAGNode], tracker: PipelineTracker | None = None):
        self.nodes = {n.name: n for n in nodes}
        self.tracker = tracker
        self._validate()

    def _validate(self):
        """Ensure DAG is valid (no cycles, all dependencies exist)."""
        for name, node in self.nodes.items():
            for dep in node.depends_on:
                if dep not in self.nodes:
                    raise ValueError(f"DAG node '{name}' depends on unknown node '{dep}'")

        # Topological sort to detect cycles
        visited = set()
        temp = set()

        def visit(n: str):
            if n in temp:
                raise ValueError(f"DAG has cycle involving node '{n}'")
            if n in visited:
                return
            temp.add(n)
            for dep in self.nodes[n].depends_on:
                visit(dep)
            temp.remove(n)
            visited.add(n)

        for name in self.nodes:
            visit(name)

    async def run(self, context: dict) -> dict:
        """Execute the DAG. Returns merged context with all node outputs."""
        completed: set[str] = set()
        results: dict[str, Any] = dict(context)
        pending = set(self.nodes.keys())

        while pending:
            # Find nodes whose dependencies are all satisfied
            ready = []
            for name in list(pending):
                node = self.nodes[name]
                if all(dep in completed for dep in node.depends_on):
                    ready.append(name)

            if not ready:
                # Should not happen if DAG is valid
                raise RuntimeError(f"DAG deadlock: pending={pending}, completed={completed}")

            # Run all ready nodes in parallel
            tasks = []
            for name in ready:
                tasks.append(self._run_node(name, results))
                pending.discard(name)

            node_results = await asyncio.gather(*tasks, return_exceptions=True)

            for name, result in zip(ready, node_results):
                if isinstance(result, Exception):
                    print(f"[dag] Node '{name}' failed: {result}")
                    completed.add(name)
                    results[f"_error_{name}"] = str(result)
                    # Record failed step in lineage (sequential, safe for DB session)
                    if self.tracker:
                        sid = await self.tracker.start_step(name)
                        await self.tracker.fail_step(sid, str(result))
                else:
                    completed.add(name)
                    meta = {}
                    if isinstance(result, dict):
                        meta = result.pop("_dag_meta", {})
                        results.update(result)
                    # Record completed/skipped step in lineage (sequential)
                    if self.tracker and meta:
                        status = meta.get("status", "completed")
                        if status == "skipped":
                            await self.tracker.skip_step(name, meta.get("reason", ""))
                        else:
                            sid = await self.tracker.start_step(name)
                            await self.tracker.complete_step(sid, output_summary={
                                "keys": meta.get("output_keys", []),
                                "duration_ms": meta.get("duration_ms"),
                            })

        return results

    async def _run_node(self, name: str, context: dict) -> dict:
        """Execute a single DAG node. Lineage tracking is done after gather to avoid session races."""
        node = self.nodes[name]

        # Check condition
        if node.condition and not node.condition(context):
            return {"_dag_meta": {"name": name, "status": "skipped", "reason": "condition not met"}}

        import time
        start = time.monotonic()
        try:
            result = await node.func(context)
            elapsed = int((time.monotonic() - start) * 1000)
            if isinstance(result, dict):
                result["_dag_meta"] = {"name": name, "status": "completed", "duration_ms": elapsed,
                                       "output_keys": list(result.keys())}
            return result or {"_dag_meta": {"name": name, "status": "completed", "duration_ms": elapsed}}
        except Exception as e:
            elapsed = int((time.monotonic() - start) * 1000)
            raise type(e)(f"{e}") from e
