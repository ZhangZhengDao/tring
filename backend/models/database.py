from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import text
from sqlalchemy.orm import DeclarativeBase
from backend.config import settings

_is_sqlite = settings.database_url.startswith("sqlite")

engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    **({} if _is_sqlite else {"pool_size": 10, "max_overflow": 20}),
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


async def ensure_schema_compat(conn) -> None:
    """Apply lightweight additive migrations for local/dev databases."""
    if _is_sqlite:
        async def sqlite_columns(table_name: str) -> set[str]:
            result = await conn.execute(text(f"PRAGMA table_info({table_name})"))
            return {row[1] for row in result.fetchall()}

        async def add_sqlite_column(table_name: str, column_name: str, ddl: str) -> None:
            columns = await sqlite_columns(table_name)
            if columns and column_name not in columns:
                await conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {ddl}"))

        await add_sqlite_column("stock_ontology", "relation_source", "relation_source TEXT DEFAULT 'system'")
        await add_sqlite_column("stock_ontology", "confidence", "confidence FLOAT DEFAULT 0.7")
        await add_sqlite_column("stock_ontology", "metadata", "metadata TEXT")

        await add_sqlite_column("user_memory", "playbook_patterns", "playbook_patterns TEXT")
        await add_sqlite_column("user_memory", "calibration_profile", "calibration_profile TEXT")
        await add_sqlite_column("insights", "decision_case_id", "decision_case_id TEXT")
        await add_sqlite_column("decision_tasks", "decision_case_id", "decision_case_id TEXT")
        await add_sqlite_column("trade_executions", "decision_case_id", "decision_case_id TEXT")
        await add_sqlite_column("action_runs", "decision_case_id", "decision_case_id TEXT")
        await add_sqlite_column("decision_evidence", "decision_case_id", "decision_case_id TEXT")
        await add_sqlite_column("decision_cases", "primary_hypothesis_id", "primary_hypothesis_id TEXT")
        await add_sqlite_column("decision_cases", "case_archetype", "case_archetype TEXT DEFAULT 'general'")
        await add_sqlite_column("decision_cases", "inference_summary", "inference_summary TEXT")
        await add_sqlite_column("decision_cases", "utility_summary", "utility_summary TEXT")
        await add_sqlite_column("twin_nodes", "as_of", "as_of DATETIME")
        await add_sqlite_column("twin_nodes", "valid_until", "valid_until DATETIME")
        await add_sqlite_column("twin_nodes", "provenance", "provenance TEXT")
        await add_sqlite_column("twin_nodes", "confidence", "confidence FLOAT DEFAULT 0.8")
        await add_sqlite_column("twin_edges", "as_of", "as_of DATETIME")
        await add_sqlite_column("twin_edges", "valid_until", "valid_until DATETIME")
        await add_sqlite_column("twin_edges", "provenance", "provenance TEXT")
        await add_sqlite_column("twin_edges", "confidence", "confidence FLOAT DEFAULT 0.75")
        return

    statements = [
        "ALTER TABLE IF EXISTS stock_ontology ADD COLUMN IF NOT EXISTS relation_source TEXT DEFAULT 'system'",
        "ALTER TABLE IF EXISTS stock_ontology ADD COLUMN IF NOT EXISTS confidence FLOAT DEFAULT 0.7",
        'ALTER TABLE IF EXISTS stock_ontology ADD COLUMN IF NOT EXISTS "metadata" TEXT',
        "ALTER TABLE IF EXISTS user_memory ADD COLUMN IF NOT EXISTS playbook_patterns JSONB DEFAULT '[]'",
        "ALTER TABLE IF EXISTS user_memory ADD COLUMN IF NOT EXISTS calibration_profile JSONB DEFAULT '{}'",
        "ALTER TABLE IF EXISTS insights ADD COLUMN IF NOT EXISTS decision_case_id TEXT",
        "ALTER TABLE IF EXISTS decision_tasks ADD COLUMN IF NOT EXISTS decision_case_id TEXT",
        "ALTER TABLE IF EXISTS trade_executions ADD COLUMN IF NOT EXISTS decision_case_id TEXT",
        "ALTER TABLE IF EXISTS action_runs ADD COLUMN IF NOT EXISTS decision_case_id TEXT",
        "ALTER TABLE IF EXISTS decision_evidence ADD COLUMN IF NOT EXISTS decision_case_id TEXT",
        "ALTER TABLE IF EXISTS decision_cases ADD COLUMN IF NOT EXISTS primary_hypothesis_id TEXT",
        "ALTER TABLE IF EXISTS decision_cases ADD COLUMN IF NOT EXISTS case_archetype TEXT DEFAULT 'general'",
        "ALTER TABLE IF EXISTS decision_cases ADD COLUMN IF NOT EXISTS inference_summary JSONB DEFAULT '{}'",
        "ALTER TABLE IF EXISTS decision_cases ADD COLUMN IF NOT EXISTS utility_summary JSONB DEFAULT '{}'",
        "ALTER TABLE IF EXISTS twin_nodes ADD COLUMN IF NOT EXISTS as_of TIMESTAMP",
        "ALTER TABLE IF EXISTS twin_nodes ADD COLUMN IF NOT EXISTS valid_until TIMESTAMP",
        "ALTER TABLE IF EXISTS twin_nodes ADD COLUMN IF NOT EXISTS provenance JSONB DEFAULT '{}'",
        "ALTER TABLE IF EXISTS twin_nodes ADD COLUMN IF NOT EXISTS confidence FLOAT DEFAULT 0.8",
        "ALTER TABLE IF EXISTS twin_edges ADD COLUMN IF NOT EXISTS as_of TIMESTAMP",
        "ALTER TABLE IF EXISTS twin_edges ADD COLUMN IF NOT EXISTS valid_until TIMESTAMP",
        "ALTER TABLE IF EXISTS twin_edges ADD COLUMN IF NOT EXISTS provenance JSONB DEFAULT '{}'",
        "ALTER TABLE IF EXISTS twin_edges ADD COLUMN IF NOT EXISTS confidence FLOAT DEFAULT 0.75",
    ]
    for statement in statements:
        await conn.execute(text(statement))


async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()
